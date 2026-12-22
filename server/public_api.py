"""Snapshot-bound public reads shared by anonymous and signed-in clients."""
from datetime import date
from urllib.parse import parse_qsl

if __package__:
    from . import catalog_store as store, media, policy
else:
    import catalog_store as store, media, policy

Problem = store.Problem
PINS = ('catalog_version','media_version','config_version')


def params(query):
    try:
        pairs = parse_qsl(query, keep_blank_values=True, strict_parsing=True, max_num_fields=16, errors='strict')
    except ValueError:
        raise Problem(400,'bad_query') from None
    result = dict(pairs)
    if len(result)!=len(pairs) or any(not v.strip() or len(v)>128 for v in result.values()):
        raise Problem(400,'bad_query')
    return result


def context(conn, campus=None, expected=None):
    if not store.current(conn):
        raise Problem(503,'not_initialized')
    try:
        config = policy.get(conn,campus)
    except ValueError:
        raise Problem(400 if campus else 503,'bad_query' if campus else 'not_initialized') from None
    if campus and campus not in config['campuses']:
        raise Problem(400,'bad_query')
    info = dict(schema_version=config['schema_version'],catalog_version=store.current(conn),
                config_version=config['config_version'],media_version=media.version(conn),
                server_time=policy.now(), campus=campus or '',day=policy.today(conn,campus))
    if expected:
        for key in PINS:
            if key in expected and str(expected[key]) != str(info[key]):
                raise Problem(409,'changed',**info)
    return config,info


def detail(conn, campus, day, period, uid):
    uid = store.identifier(uid)
    row = next(store.select_items(conn,campus,day,period,uid,include_nearby=True),None)
    if not row:
        raise Problem(404,'offer_gone')
    return row


def rated_offers(conn, rows, places=None):
    """Copy public response rows. Never add mutable scores to the source or to audit records."""
    if __package__:
        from . import reviews
    else:
        import reviews
    rows = list(rows)
    if not rows:
        return []
    scores = reviews.summaries(conn,"offer",[r["id"] for r in rows])
    if places is None:
        places = reviews.summaries(conn,"place",[r["placeId"] for r in rows])
    return [dict(r,ratingSummary=scores[r["id"]],placeRatingSummary=places[r["placeId"]]) for r in rows]


def compare(items):
    first,second=items
    valid = (first['spec'].strip() and first['spec']==second['spec']
             and all(x['status']=='供应' and x['priceCents'] is not None for x in items))
    return dict(items=items,differenceCents=(first['priceCents']-second['priceCents']) if valid else None)


def read(conn, path, query):
    if __package__:
        from . import reviews
    else:
        import reviews
    p=params(query)
    campus=p.get('campus')
    cfg,meta=context(conn,campus,p)
    if path == '/v2/bootstrap':
        if p.keys()-{'campus'}:
            raise Problem(400,'bad_query')
        places={site:[] for site in cfg['campuses']}
        delivery=set()
        rows=conn.execute("""SELECT DISTINCT p.campus,p.name,p.id,json_extract(o.seed,'$.kind'),
                    json_extract(o.seed,'$.delivery')
                    FROM menu_places p JOIN menu_windows w ON w.place_id=p.id
                    JOIN menu_offers o ON o.window_id=w.id
                    LEFT JOIN menu_retired r ON r.offer_id=o.id
                    WHERE r.offer_id IS NULL ORDER BY p.campus,p.name""")
        ids={site:{} for site in places}
        for site,name,pid,kind,hint in rows:
            if kind=='校内' and site in places:
                values=ids[site].setdefault(name,[])
                if pid not in values:
                    values.append(pid)
            if kind=='校内' and site in places and name not in places[site]:
                places[site].append(name)
            if hint:
                delivery.add((site,name))
        return {**cfg, **meta,'currentPeriod':policy.current_period(conn,campus),
                'rating_version':reviews.version(conn),
                'places':places.get(campus,[]),'placesByCampus':places,'placeIdsByCampus':ids,'deliveryPlaces':len(delivery)}

    allowed={'campus','day','period','rating_version',*PINS}
    if path == '/v1/menus':
        allowed.update(('q','kind','place','offset','limit','version','sort','category','stall'))
    elif path == '/v2/compare':
        allowed.update(('left','right'))
    if p.keys()-allowed or (path!='/v1/menus' and not {'campus','day','period'}<=p.keys()):
        raise Problem(400,'bad_query')
    day=p.get('day',meta['day'])
    period=p.get('period',policy.current_period(conn,campus))
    try:
        if date.fromisoformat(day).isoformat()!=day:
            raise ValueError
    except ValueError:
        raise Problem(400,'bad_query') from None
    if 'period' in p and period not in cfg['periods']:
        raise Problem(400,'bad_query')
    meta.update(day=day,period=period)
    meta['rating_version']=reviews.version(conn)
    if 'rating_version' in p:
        raw=p['rating_version']
        if not raw.isascii() or not raw.isdecimal() or raw.startswith('0'):
            raise Problem(400,'bad_query')
        if raw!=str(meta['rating_version']):
            raise Problem(409,'changed',**meta)
    if path == '/v1/catalog':
        return dict(meta, version=meta['catalog_version'],
                    items=rated_offers(conn,store.select_items(conn,campus,day,period)))
    if path.startswith('/v2/offers/'):
        row=detail(conn,campus,day,period,path[len('/v2/offers/'):])
        return dict(meta, item=rated_offers(conn,[row])[0])
    if path == '/v2/compare':
        if p.get('left')==p.get('right'):
            raise Problem(400,'two_offers_required')
        pair=[detail(conn,campus,day,period,p.get(k)) for k in ['left','right']]
        return dict(meta,**compare(rated_offers(conn,pair)))
    if path != '/v1/menus':
        raise Problem(404,'unknown_endpoint')
    if ('kind' in p and p['kind'] not in cfg['placeTypes']) or ('sort' in p and p['sort'] not in cfg['sorts']):
        raise Problem(400,'bad_query')
    offset,limit=p.get('offset','0'),p.get('limit','30')
    if not offset.isdecimal() or not limit.isdecimal() or not 1<=int(limit)<=100:
        raise Problem(400,'bad_query')
    offset,limit=int(offset),int(limit)
    pattern=p.get('q','').casefold()
    matches=[]
    for row in store.select_items(conn,campus,day,period,include_nearby=True):
        if any(k in p and row[k]!=p[k] for k in ('kind','place','category','stall')):
            continue
        fields={'菜名':[row['name']], '别名':row['aliases'], '地点':[row['place'],row['floor'],row['audience']],
                '窗口':[row['stall']], '类别':[row['category']]}
        if pattern and not any(pattern in text.casefold() for k in cfg['searchFields'] for text in fields[k]):
            continue
        matches.append(row)
    if p.get('sort') in ('价格升序','价格降序'):
        sign = 1 if p['sort']=='价格升序' else -1
        matches.sort(key=lambda r:(r['priceCents'] is None,sign*(r['priceCents'] or 0),r['id']))
    if p.get('sort')=='核实时间':
        matches.sort(key=lambda r:(-r['verifiedAt'],r['id']))
    # Expiry can invalidate a snapshot even if there were no writes.
    import hashlib
    import json
    matches=rated_offers(conn,matches)
    signature=[meta[k] for k in (*PINS,'rating_version','day','period','campus')]
    signature.append(sorted((k,v) for k,v in p.items() if k not in (*PINS,"rating_version","offset","limit","version")))
    signature.extend((r['id'],r['revision'],r['status'],r['verifiedAt'],r['ingredientState'],
                      (r.get('media') or {}).get('url'),r['ratingSummary']['trend'],
                      r['placeRatingSummary']['trend']) for r in matches)
    version=hashlib.sha256(json.dumps(signature).encode()).hexdigest()[:24]
    if 'version' in p and p['version']!=version:
        raise Problem(409,'changed',**meta)
    return dict(meta,version=version,total=len(matches),offset=offset,limit=limit,items=matches[offset:offset+limit])
