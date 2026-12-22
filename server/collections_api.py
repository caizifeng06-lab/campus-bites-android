"""Personal lists, daily menus and expiring, explicitly redacted snapshots.

All calls run in the authenticated request transaction. Nothing here records a meal.
"""
from datetime import date
import hashlib
import json
import re
import secrets
from uuid import uuid4

if __package__:
    from . import catalog_store as store, ledger, policy, ranking
else:
    import catalog_store as store
    import ledger
    import policy
    import ranking

TABLES = {'lists': ('list_entries', 'entries'), 'plans': ('plan_slots', 'slots')}
TARGETS = {'offer': 'id', 'window': 'windowId', 'place': 'placeId'}
Problem = store.Problem


def install(conn):
    # Preserve server.initialize's surrounding transaction.
    for table, (children, _) in TABLES.items():
        conn.execute(f"""CREATE TABLE IF NOT EXISTS {table}(
            id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(uid) ON DELETE CASCADE,
            revision INTEGER NOT NULL, header TEXT NOT NULL, updated INTEGER NOT NULL)""")
        conn.execute(f"CREATE INDEX IF NOT EXISTS {table}_owner ON {table}(owner,updated)")
        conn.execute(f"""CREATE TABLE IF NOT EXISTS {children}(
            parent TEXT NOT NULL REFERENCES {table}(id) ON DELETE CASCADE,
            position INTEGER NOT NULL, item TEXT NOT NULL, PRIMARY KEY(parent, position))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS share_grants(
        code TEXT PRIMARY KEY, kind TEXT NOT NULL, parent TEXT NOT NULL,
        snapshot TEXT NOT NULL, expires INTEGER NOT NULL, revoked INTEGER)""")
    conn.execute("CREATE INDEX IF NOT EXISTS granted_document ON share_grants(kind,parent)")
    conn.execute("""CREATE TABLE IF NOT EXISTS collection_requests(
        owner TEXT NOT NULL REFERENCES users(uid) ON DELETE CASCADE, request_id TEXT NOT NULL,
        digest TEXT NOT NULL, receipt TEXT NOT NULL, PRIMARY KEY(owner,request_id))""")


def need(ok, status=400, code='invalid_collection'):
    if not ok:
        raise Problem(status, code)


def exact(data, keys, optional=()):
    need(type(data) is dict and set(keys) <= data.keys() <= set(keys) | set(optional))


def text(value, size, empty=False):
    need(type(value) is str and value.isprintable() and len(value)<=size and (empty or value.strip()))
    return value.strip()


def identifier(value):
    try:
        return store.identifier(value)
    except (ValueError, Problem):
        raise Problem(400,'invalid_collection') from None


def code_of(value):
    need(type(value) is str and re.fullmatch('[a-fA-F0-9]{16}',value))
    return value.upper()


def packed(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def checksum(value):
    return hashlib.sha256(packed(value).encode()).hexdigest()


def owner_document(c, owner, kind, key, base=None):
    key = identifier(key)
    row = c.execute(f"SELECT * FROM {kind} WHERE owner=? AND id=?", (owner,key)).fetchone()
    need(row,404,'collection_not_found')
    if base is not None:
        need(type(base) is int and base==row['revision'],409,'collection_changed')
    child,field=TABLES[kind]
    items = [json.loads(r[0]) for r in c.execute(
        f"SELECT item FROM {child} WHERE parent=? ORDER BY position",(key,))]
    return dict(json.loads(row['header']), **{field:items}), row['revision']


def persist(c,owner,kind,doc,key=None,base=0):
    child,field=TABLES[kind]
    header = packed({k:v for k,v in doc.items() if k!=field})
    if key is None:
        key=str(uuid4())
        c.execute(f"INSERT INTO {kind} VALUES(?,?,1,?,?)",(key,owner,header,policy.now()))
    else:
        changed=c.execute(f"UPDATE {kind} SET header=?,revision=revision+1,updated=? "
                          "WHERE id=? AND owner=? AND revision=?",(header,policy.now(),key,owner,base))
        need(changed.rowcount==1,409,'collection_changed')
        c.execute(f"DELETE FROM {child} WHERE parent=?",(key,))
    c.executemany(f"INSERT INTO {child} VALUES(?,?,?)",[(key,n,packed(i)) for n,i in enumerate(doc[field])])
    return dict(id=key,revision=base+1)


def scope_for(c,state,scope):
    allowed=ranking.FIELDS-{'seen','action','previous','offer','revision','rating_version',*ranking.api.PINS}
    exact(scope,(),allowed)
    site=scope.get('campus') or state['profile'].get('campus') or policy.get(c)['campus']
    need(type(site) is str and site in policy.get(c)['campuses'])
    cfg=policy.get(c,site)
    return dict(campus=site,day=policy.today(c,site),period=policy.current_period(c,site) or cfg['periods'][0]) | scope


def catalog(c,state,scope,score=False):
    cfg,meta,f=ranking._request(c,state,scope)
    rows=list(store.select_items(c,meta['campus'],meta['day'],meta['period'],include_nearby=True))
    signals=ranking._signals(cfg,meta,state,rows)
    if f['explore']:
        signals['activity']=ranking.explore.recent(c,state,meta['day'])
        signals['anchor']=next((r for r in rows if r['id']==f['anchor']),None)
    available=[]
    for row in rows:
        row['reason']=ranking._unavailable(row,meta) or ranking._exclude(row,f,signals,False) or ''
        if row.get('supplyState')=='expired':
            row['reason']='核实已过期，开餐时请复核'
        if not row['reason']:
            available.append(row)
    if score:
        signals['offerPoints']=ranking._offer_points(c,available,cfg)
        for row in available:
            row['score']=ranking._ranked(row,cfg,f,signals,None)['score']
    return rows


def card(row):
    fields=('id','name','campus','place','stall','spec','source','supplySource','priceCents','checked',
            'period','verifiedAt','expiresAt','revision','reason','media','status','kind','placeId','windowId')
    data={k:row.get(k) for k in fields}
    if row.get('status')!='供应':
        data['priceCents']=None
    return data


def target(row,kind):
    name={'offer':row['name'],'place':row['place'],'window':row['stall']}[kind]
    return dict(kind=kind,id=row[TARGETS[kind]],name=name,place=row['place'],
                stall=row['stall'] if kind!='place' else '',spec=row['spec'] if kind=='offer' else '')


def options(c,state,scope,body):
    exact(body,(),('q','scope','favorite','offset','kind'))
    query=text(body.get('q',''),48,True).casefold()
    favorite=body.get('favorite',False)
    only=body.get('kind','')
    offset=body.get('offset',0)
    need(type(favorite) is bool and type(offset) is int and 0<=offset<=100000 and
         type(only) is str and (not only or only in TARGETS))
    rows=catalog(c,state,scope)
    rows.sort(key=lambda x:(x['id'] not in state['favorites'],bool(x['reason']),x['name'],x['id']))
    result={}
    for row in rows:
        if query not in ' '.join((row['name'],row['place'],row['stall'],row['spec'])).casefold():
            continue
        for kind,key in TARGETS.items():
            if not row[key] or (only and kind!=only) or (favorite and (kind!='offer' or row['id'] not in state['favorites'])):
                continue
            entry=target(row,kind)
            if kind=='offer':
                entry.update(favorite=row['id'] in state['favorites'],detail=card(row))
            result.setdefault((kind,row[key]),entry)
    return dict(items=list(result.values())[offset:offset+24],total=len(result),offset=offset)


def header(c,document):
    site=document['campus']
    need(site in policy.get(c)['campuses'])
    return dict(title=text(document['title'],32),campus=site)


def normalize_list(c,doc,old):
    exact(doc,('title','campus','entries'))
    meta=header(c,doc)
    need(type(doc['entries']) is list and len(doc['entries'])<=60)
    site=meta['campus']
    known={(e['kind'],e['id']):e for e in old.get('entries',[]) if old['campus']==site}
    for row in store.select_items(c,site,policy.today(c,site),'',include_nearby=True):
        for kind,key in TARGETS.items():
            if row[key]:
                known[kind,row[key]]=target(row,kind)
    entries={}
    for entry in doc['entries']:
        exact(entry,('kind','id'),('note',))
        kind=entry['kind']
        need(type(kind) is str and kind in TARGETS)
        key=(kind,identifier(entry['id']))
        need(key in known and key not in entries)
        entries[key]=dict(known[key],note=text(entry.get('note',''),120,True))
    return dict(meta,entries=list(entries.values()))


def show_list(c,state,doc,scope):
    rows=catalog(c,state,scope)
    available=set()
    entries=[]
    for e in doc['entries']:
        matches=[row for row in rows if row[TARGETS[e['kind']]]==e['id']]
        valid=[r for r in matches if not r['reason']]
        available.update(r['id'] for r in valid)
        reason=('校区不同，请切换到'+doc['campus'] if doc['campus']!=scope['campus'] else
                '原条目已下架' if not matches else '' if valid else matches[0]['reason'])
        detail=card((valid or matches)[0]) if matches and doc['campus']==scope['campus'] else None
        if detail:
            e=e|target((valid or matches)[0],e['kind'])
        entries.append(dict(e,available=len(valid),reason=reason,detail=detail))
    return dict(doc,entries=entries,available=len(available) if scope['campus']==doc['campus'] else 0)


def limits(source,key,maximum):
    cents=ranking.limit_cents(source,key,maximum*100)
    if cents is None:
        return {}
    return {key+'Cents':cents} if key+'Cents' in source else {key:cents//100}


def identity(row):
    return {k:row[k] for k in ('name','place','stall','spec')}


def normalize_plan(c,owner,doc,old):
    exact(doc,('title','campus','day','slots'),('dayBudget','dayBudgetCents','sourceListId','placeId'))
    plan=header(c,doc) | limits(doc,'dayBudget',2000)
    try:
        day=date.fromisoformat(doc['day'])
    except (TypeError,ValueError):
        raise Problem(400,'bad_day') from None
    need(day.isoformat()==doc['day'] and day.toordinal()>90)
    plan.update(day=doc['day'],slots=[])
    site=doc['campus']
    rows={row['id']:row for row in store.select_items(c,site,doc['day'],'',include_nearby=True)}
    if 'sourceListId' in doc:
        listed,_=owner_document(c,owner,'lists',doc['sourceListId'])
        need(listed['campus']==site)
        plan['sourceListId']=doc['sourceListId']
    if 'placeId' in doc:
        place=identifier(doc['placeId'])
        need(any(r['placeId']==place for r in rows.values()))
        plan['placeId']=place
    periods=set(policy.get(c,site)['periods'])
    need(type(doc['slots']) is list and 1<=len(doc['slots'])<=len(periods))
    previous={slot['period']:slot for slot in old.get('slots',[])}
    for item in doc['slots']:
        exact(item,('period',),('offer','manual','locked','budget','budgetCents'))
        meal=item['period']
        need(type(meal) is str and meal in periods)
        periods.remove(meal)
        oldslot=previous.pop(meal,{})
        locked=item.get('locked',False)
        manual=text(item.get('manual',''),48,True)
        key=item.get('offer','')
        need(type(locked) is bool and type(key) is str and not (manual and key))
        entry=dict(period=meal,locked=locked,manual=manual,offer=key)|limits(item,'budget',500)
        if oldslot.get('locked') and locked:
            need(all(entry[k]==oldslot[k] for k in ('offer','manual')),409,'locked_meal')
        if key:
            if key in rows:
                entry.update(identity(rows[key]))
            else:
                need(oldslot.get('offer')==key and site==old.get('campus'))
                entry.update(identity(oldslot))
        plan['slots'].append(entry)
    need(not any(slot.get('locked') for slot in previous.values()),409,'locked_meal')
    return plan


def public_plan(doc,body):
    # No source list, private budget, ranking, lock or trace of author.
    fields=('period','offer','manual','name','place','stall','spec')
    return dict(title=doc['title'],campus=doc['campus'],day=doc['day'],
                slots=[{k:r[k] for k in fields if k in r} for r in doc['slots']])


def copy_plan(doc,result):
    # Retain the daily structure. Invalid choices become gaps, never confirmations.
    slots=[]
    for item,shown in zip(doc['slots'],result['slots']):
        if item['offer'] and shown['reason']:
            item=dict(period=item['period'],manual='',offer='')
        slots.append(dict(item,locked=False))
    return dict(doc,slots=slots)


def optimize(options,balance,locked_names):
    """Choose max coverage, then personalized fit with a two-point repeat penalty.

    A more expensive choice with the same name and no better score cannot win.
    At present supply windows do not overlap, so typically only one pool is live.
    """
    pools=[]
    for pool in options:
        cheapest={}
        kept=[]
        for row in sorted(pool,key=ranking._order):
            name=store.normalized(row['name'])
            if row['priceCents']<cheapest.get(name,balance+1):
                cheapest[name]=row['priceCents']
                kept.append(row)
        pools.append(kept)
    best=()
    winner=[]
    def visit(chosen,names,remain,count,points):
        nonlocal best,winner
        pos=len(chosen)
        if best and count+len(pools)-pos<best[0]:
            return
        if pos==len(pools):
            value=(count,round(points,2),len(names),remain)
            if value>best:
                best,winner=value,chosen
            return
        for row in pools[pos]:
            if row['priceCents']<=remain:
                name=store.normalized(row['name'])
                visit(chosen+[row],names|{name},remain-row['priceCents'],count+1,
                      points+row['score']-(2 if name in names else 0))
        visit(chosen+[None],names,remain,count,points)
    visit([],{store.normalized(n) for n in locked_names},balance,0,0)
    return winner


def show_plan(c,owner,state,doc,scope,generate=False):
    site=doc['campus']
    source=None
    extra={}
    if 'sourceListId' in doc:
        try:
            listed,_=owner_document(c,owner,'lists',doc['sourceListId'])
            source={(e['kind'],e['id']) for e in listed['entries']}
            extra['sourceTitle']=listed['title']
        except Problem as err:
            if err.status!=404:
                raise
            source=set()
            extra['sourceTitle']='原清单已移除，请重新选择'
    slots=[]
    pools=[]
    reasons=[]
    for item in doc['slots']:
        current=dict(scope,day=doc['day'],period=item['period'])
        slot_cap=ranking.limit_cents(item)
        if slot_cap is not None:
            requested=ranking.limit_cents(current)
            current.pop('budget',None)
            current['budgetCents']=min(requested or 50000,slot_cap)
        rows=catalog(c,state,current,score=True) if scope['campus']==site else []
        if doc.get('placeId'):
            extra['sourcePlace']=next((r['place'] for r in rows if r['placeId']==doc['placeId']),'原地点已移除')
        selected=None
        pool=[]
        for row in rows:
            if doc.get('placeId') and doc['placeId']!=row['placeId']:
                row['reason']='不在指定地点'
            if source is not None and not any((k,row[col]) in source for k,col in TARGETS.items()):
                row['reason']='不在指定清单'
            if row['id']==item['offer']:
                selected=row
            if not row['reason']:
                pool.append(row)
        pool.sort(key=ranking._order)
        pools.append(pool)
        why=('校区不同，请切换到'+site if site!=scope['campus'] else
             '暂无核实供应，开餐时请复核' if not any(r['status']=='供应' for r in rows) else
             '清单已空或已移除' if source==set() else
             '单餐预算不足' if any(r['reason']=='超预算' for r in rows) else '暂无符合条件的菜')
        reasons.append(why)
        reason=('手填计划，食材与价格待核实' if item['manual'] else
                selected['reason'] if selected else
                '原菜已下架' if item['offer'] and site==scope['campus'] else
                '待选择' if pool else why)
        current_item=item|identity(selected) if selected else item
        slots.append(dict(current_item,detail=card(selected) if selected else None,reason=reason))
    cap=ranking.limit_cents(doc,'dayBudget',200000) or 200000
    remaining=cap
    reserved=[]
    free=[]
    for pos,slot in sorted(enumerate(slots),key=lambda p:not p[1].get('locked')):
        if generate and not slot.get('locked'):
            free.append(pos)
        elif not slot['reason']:
            price=slot['detail']['priceCents']
            if price>remaining:
                slot['reason']='全日预算不足'
            else:
                remaining-=price
                reserved.append(slot['detail']['name'])
    choices=optimize([pools[i] for i in free],remaining,reserved)
    for i,row in zip(free,choices):
        old=slots[i]
        new=dict(period=old['period'],locked=False,manual='',offer='',detail=None,
                 reason='全日预算不足' if pools[i] else reasons[i])
        new.update(limits(old,'budget',500))
        if row:
            new.update(identity(row),detail=card(row),offer=row['id'],reason='')
            remaining-=row['priceCents']
        slots[i]=new
    for slot,pool in zip(slots,pools):
        spare=remaining+(0 if slot['reason'] else slot['detail']['priceCents'])
        slot['suggestion']=next((card(r) for r in pool if r['id']!=slot['offer'] and r['priceCents']<=spare),None)
    return dict(doc,slots=slots,available=sum(not r['reason'] for r in slots),totalCents=cap-remaining,**extra)


def public_version(kind,doc,body):
    days=body['days']
    need(type(days) is int and days in (1,3,7,30))
    if kind=='plans':
        return public_plan(doc,body)
    selected,notes=body['selected'],body['notes']
    for indices in (selected,notes):
        need(type(indices) is list and len(indices)<=60 and
             all(type(n) is int and 0<=n<len(doc['entries']) for n in indices)
             and len(indices)==len(set(indices)))
    need(selected and set(notes)<=set(selected))
    entries=[]
    for pos,e in enumerate(doc['entries']):
        if pos in selected:
            entries.append(dict(e,note=e['note'] if pos in notes else ''))
    return dict(title=doc['title'],campus=doc['campus'],entries=entries)


def granted(c,kind,code):
    row=c.execute("SELECT * FROM share_grants WHERE kind=? AND code=?",(kind,code_of(code))).fetchone()
    need(row and row['revoked'] is None and policy.now()<row['expires'],410,'share_expired')
    return json.loads(row['snapshot']),row['expires']


def execute(c,owner,kind,op,body):
    if op=='index':
        child,field=TABLES[kind]
        result=[]
        for row in c.execute(f"""SELECT d.*,(SELECT count(*) FROM {child} WHERE parent=d.id) AS size
                                  FROM {kind} d WHERE owner=? ORDER BY updated DESC,rowid DESC""",(owner,)):
            h=json.loads(row['header'])
            result.append(dict(id=row['id'],revision=row['revision'],title=h['title'],campus=h['campus'],
                               day=h.get('day',''),count=row['size']))
        return dict(items=result)
    if op in ('preview','share'):
        keys=['id','baseRevision','days']+(['selected','notes'] if kind=='lists' else [])
        exact(body,keys+(['previewHash'] if op=='share' else []))
        need(type(body['baseRevision']) is int)
        doc,rev=owner_document(c,owner,kind,body['id'],body['baseRevision'])
        public=public_version(kind,doc,body)
        digest=checksum([kind,body['id'],rev,public,body['days']])
        if op=='preview':
            return dict(document=public,previewHash=digest,days=body['days'])
        need(body['previewHash']==digest,409,'collection_changed')
        code=secrets.token_hex(8).upper()
        expires=policy.now()+body['days']*86400
        c.execute("INSERT INTO share_grants VALUES(?,?,?,?,?,NULL)",
                  (code,kind,body['id'],packed(public),expires))
        return dict(code=code,expiresAt=expires)
    if op=='revoke':
        exact(body,('id','code'))
        owner_document(c,owner,kind,body['id'])
        change=c.execute("UPDATE share_grants SET revoked=?,snapshot='{}' WHERE kind=? AND parent=? AND code=?",
                         (policy.now(),kind,body['id'],code_of(body['code'])))
        need(change.rowcount==1,410,'share_expired')
        return dict(revoked=True)
    if op=='delete':
        exact(body,('id','baseRevision'))
        need(type(body['baseRevision']) is int)
        owner_document(c,owner,kind,body['id'],body['baseRevision'])
        c.execute("DELETE FROM share_grants WHERE kind=? AND parent=?",(kind,body['id']))
        c.execute(f"DELETE FROM {kind} WHERE owner=? AND id=?",(owner,body['id']))
        return dict(deleted=True)
    state=ledger.personal_state(c,owner)
    scope=scope_for(c,state,body.get('scope',{}))
    if op=='options':
        return options(c,state,scope,body)
    if op in ('read','open','copy'):
        own=op=='read'
        exact(body,('id',) if own else ('code',),('scope',))
        if own:
            doc,rev=owner_document(c,owner,kind,body['id'])
            grants=[dict(code=g[0],expiresAt=g[1]) for g in c.execute(
                "SELECT code,expires FROM share_grants WHERE kind=? AND parent=? AND revoked IS NULL AND expires>?",
                (kind,body['id'],policy.now()))]
            extra=dict(id=body['id'],revision=rev,grants=grants)
        else:
            doc,expires=granted(c,kind,body['code'])
            extra=dict(expiresAt=expires,source='好友分享')
        if kind=='lists':
            result=show_list(c,state,doc,scope)
        else:
            result=show_plan(c,owner,state,doc,scope)
        if op=='copy':
            if kind=='plans':
                doc=copy_plan(doc,result)
            return persist(c,owner,kind,doc)
        return dict(result,**extra)
    if op=='save':
        exact(body,('baseRevision','document'),('id','scope'))
        key,base=body.get('id'),body['baseRevision']
        need(type(base) is int and base>=0 and (base==0)==(key is None))
        old={} if key is None else owner_document(c,owner,kind,key,base)[0]
        doc=(normalize_list(c,body['document'],old) if kind=='lists' else
             normalize_plan(c,owner,body['document'],old))
        return persist(c,owner,kind,doc,key,base)
    if kind=='plans' and op in ('generate','check'):
        exact(body,('document',),('scope',))
        doc=normalize_plan(c,owner,body['document'],{})
        return show_plan(c,owner,state,doc,scope,generate=op=='generate')
    raise Problem(404,'unknown_endpoint')


def route(conn,user,method,path,body,query):
    need(user is not None,401,'session_expired')
    need(type(body) is dict and not query)
    match=re.fullmatch(r'/v2/(lists|plans)(?:/([a-z]+))?',path)
    need(match,404,'unknown_endpoint')
    kind,action=match.groups()
    need((method=='GET' and not action and not body) or (method=='POST' and action and action!='index'),
         405,'bad_method')
    op=action or 'index'
    owner=user['uid']
    if op not in ('save','share','revoke','delete','copy'):
        return execute(conn,owner,kind,op,body)
    key=identifier(body.get('requestId'))
    digest=checksum([path,body])
    old=conn.execute("SELECT digest,receipt FROM collection_requests WHERE owner=? AND request_id=?",
                     (owner,key)).fetchone()
    if old:
        need(old[0]==digest,409,'collection_changed')
        receipt=json.loads(old[1])
        if op=='share':
            granted(conn,kind,receipt['code'])
        return dict(receipt,replay=True)
    result=execute(conn,owner,kind,op,{k:v for k,v in body.items() if k!='requestId'})
    conn.execute("INSERT INTO collection_requests VALUES(?,?,?,?)",(owner,key,digest,packed(result)))
    return dict(result,replay=False)
