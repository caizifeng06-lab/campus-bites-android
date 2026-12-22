"""US19/16. Private room snapshots and opt-in counters, serialized by the caller."""
from collections import defaultdict
from hashlib import sha256
import json
import re
import secrets

if __package__:
    from . import catalog_store as store, ledger, policy, public_api as api, ranking
else:
    import catalog_store as store
    import ledger
    import policy
    import public_api as api
    import ranking

Problem = store.Problem
PREVIEW_TTL, ROOM_TTL, OFFLINE = 300, 900, 180
MIN_SAMPLE = 5
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
SCHEMA = """
CREATE TABLE IF NOT EXISTS room_previews(
  uid TEXT PRIMARY KEY REFERENCES users(uid), ticket TEXT UNIQUE, context TEXT, fingerprint TEXT, expires INTEGER
);
CREATE TABLE IF NOT EXISTS rooms(
  code TEXT PRIMARY KEY, host TEXT NOT NULL REFERENCES users(uid), campus TEXT, day TEXT, period TEXT,
  capacity INTEGER, expires INTEGER, version INTEGER, proposal TEXT, notice TEXT
);
CREATE TABLE IF NOT EXISTS room_members(
  uid TEXT PRIMARY KEY REFERENCES users(uid), code TEXT REFERENCES rooms ON DELETE CASCADE,
  context TEXT, accepted TEXT, fingerprint TEXT, touched INTEGER, confirmed INTEGER, outdated INTEGER
);
CREATE INDEX IF NOT EXISTS room_participants ON room_members(code);
CREATE INDEX IF NOT EXISTS room_liveness ON room_members(touched);
CREATE INDEX IF NOT EXISTS room_deadline ON rooms(expires);
CREATE INDEX IF NOT EXISTS room_ticket_deadline ON room_previews(expires);
CREATE TABLE IF NOT EXISTS heat_consent(
  uid TEXT PRIMARY KEY REFERENCES users(uid), views INTEGER NOT NULL, meals INTEGER NOT NULL, version INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS heat_views(
  uid TEXT REFERENCES users(uid), window TEXT REFERENCES menu_windows, at INTEGER NOT NULL, PRIMARY KEY(uid,window)
);
CREATE TABLE IF NOT EXISTS heat_meals(
  uid TEXT, meal TEXT, window TEXT REFERENCES menu_windows, day TEXT, at INTEGER NOT NULL,
  PRIMARY KEY(uid,meal), FOREIGN KEY(uid,meal) REFERENCES meals(uid,id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS heat_view_counts ON heat_views(window,at,uid);
CREATE INDEX IF NOT EXISTS heat_meal_counts ON heat_meals(window,day,uid);
CREATE INDEX IF NOT EXISTS heat_view_deadline ON heat_views(at);
CREATE INDEX IF NOT EXISTS heat_meal_deadline ON heat_meals(at);
"""


def install(conn):
    for statement in SCHEMA.split(';'):
        if statement.strip():
            conn.execute(statement)


def require(ok, status=400, name='bad_fields'):
    if not ok:
        raise Problem(status,name)


def exact(data,*keys):
    require(set(data)==set(keys))


def version(data):
    require(type(data.get('version')) is int and data['version']>=0)
    return data['version']


def checked_scope(conn,uid,context):
    require(type(context) is dict and context.get('action','rank')=='rank'
            and not {'revision','offer','previous'} & context.keys()
            and all(type(context.get(k)) is int for k in api.PINS))
    ledger.check_snapshot(conn,uid)
    state=ledger.state(conn,uid)
    cfg,meta,filters=ranking._request(conn,state,context)
    require(meta['day']==policy.today(conn,meta['campus']),409,'changed')
    return state,cfg,meta,filters


def decision_scope(meta,f):
    # Compare meaning, not transport details such as whole yuan vs cents,
    # set order, or the position in the home recommendation carousel.
    scalar=('budgetCents','budgetSource','strict','strictSource','place','light','yesterday',
            'yesterdayPlace','explore','lockTag','anchor')
    sets=('exclude','skipped','avoidCategories','softLikes')
    return (tuple(meta[k] for k in ('campus','day','period')),
            tuple(f[k] for k in scalar),tuple(frozenset(f[k]) for k in sets))


def pool(conn,uid,context,required_scope=None):
    """Resolve all eligible places, including those below the regular top three."""
    state,cfg,meta,filters=checked_scope(conn,uid,context)
    if required_scope is not None:
        require(decision_scope(meta,filters)==required_scope,409,'room_changed')
    rows=list(store.select_items(conn,meta['campus'],meta['day'],meta['period']))
    signals=ranking._signals(cfg,meta,state,rows)
    if filters.get('explore'):
        signals['activity']=ranking.explore.recent(conn,state,meta['day'])
        signals['anchor']=next((r for r in rows if r['id']==filters['anchor']),None)
    eligible=[r for r in rows if not ranking._unavailable(r,meta)
              and not ranking._exclude(r,filters,signals,False)]
    signals['offerPoints']=ranking._offer_points(conn,eligible,cfg)
    places=defaultdict(list)
    for row in eligible:
        places[row['placeId']].append(ranking._ranked(row,cfg,filters,signals,None))
    digest=[]
    for key in sorted(places):
        places[key].sort(key=ranking._order)
        digest.extend((key,row['id'],row['revision'],row['priceCents'],row['score']) for row in places[key])
    # Choosing a dish writes private history only. Invalidate only a changed menu or outcome.
    fingerprint=sha256(store.dump(digest).encode()).hexdigest()
    return meta,places,fingerprint


def project(places,keys):
    return [dict(placeId=k,place=places[k][0]['place'],items=places[k][:3]) for k in keys]


def common_order(scores):
    """Maximise the worst personal best, then total fit. IDs break exact ties."""
    common=set.intersection(*(set(d) for d in scores)) if scores else set()
    def order(key):
        best=[s[key] for s in scores]
        return -min(best),-sum(best),key
    return sorted(common,key=order)


def reset(conn,code,notice,proposal=None):
    conn.execute('UPDATE rooms SET version=version+1,proposal=?,notice=? WHERE code=?',(proposal,notice,code))
    conn.execute('UPDATE room_members SET confirmed=0 WHERE code=?',(code,))


def purge(conn,now):
    conn.execute('DELETE FROM room_previews WHERE expires<=?',(now,))
    conn.execute('DELETE FROM rooms WHERE expires<=?',(now,))
    for code,uid,host in conn.execute('''SELECT m.code,m.uid,r.host FROM room_members m JOIN rooms r
                       ON r.code=m.code WHERE m.touched<=?''',(now-OFFLINE,)).fetchall():
        if uid==host:
            conn.execute('DELETE FROM rooms WHERE code=?',(code,))
        else:
            conn.execute('DELETE FROM room_members WHERE uid=?',(uid,))
            reset(conn,code,'offline')
    conn.execute('DELETE FROM heat_views WHERE at<=?',(now-86400,))
    conn.execute('DELETE FROM heat_meals WHERE at<=?',(now-86400,))


def snapshot(conn,uid,code,now,current=None):
    mine=conn.execute('SELECT * FROM room_members WHERE uid=? AND code=?',(uid,code)).fetchone()
    require(mine,404,'room_unavailable')
    room=conn.execute('SELECT * FROM rooms WHERE code=?',(code,)).fetchone()
    fresh=None
    if current is not None:
        try:
            _,_,scope,filters=checked_scope(conn,uid,current)
            fresh=decision_scope(scope,filters)
        except Problem as error:
            if error.status!=409:
                raise
            # The caller's menu is stale. Allow refresh/leave without returning
            # recommendations selected under a different set of conditions.
            fresh=()
    conn.execute('UPDATE room_members SET touched=? WHERE uid=?',(now,uid))
    _,meta=api.context(conn,room['campus'])
    members=conn.execute('SELECT * FROM room_members WHERE code=?',(code,)).fetchall()
    scores=[]
    own={}
    changed=False
    needs=False
    for member in members:
        who=member['uid']
        if member['outdated']:
            needs |= who==uid
            continue
        try:
            _,places,digest=pool(conn,who,json.loads(member['context']),fresh if who==uid else None)
            ids=json.loads(member['accepted'])
            valid=member['fingerprint']==digest and set(ids)<=places.keys()
        except Problem:
            valid=False  # Do not surface another participant's failure details.
        if not valid:
            changed=True
            needs |= who==uid
            conn.execute('UPDATE room_members SET outdated=1 WHERE uid=?',(who,))
            # A fresh preview and an explicit update are required to rejoin.
            conn.execute('DELETE FROM room_previews WHERE uid=?',(who,))
            continue
        scores.append({key:places[key][0]['score'] for key in ids})
        if who==uid:
            own=places
    if changed:
        reset(conn,code,'changed')
        room=conn.execute('SELECT * FROM rooms WHERE code=?',(code,)).fetchone()
    ready=len(scores)==len(members)==room['capacity']
    common=common_order(scores) if ready else []
    confirmed=sum(m['confirmed'] for m in members) if room['proposal'] else 0
    state=('changed' if len(scores)!=len(members) else 'waiting' if not ready else 'empty' if not common
           else 'agreed' if confirmed==len(members) else 'proposed' if room['proposal'] else 'ready')
    return dict(meta,day=room['day'],period=room['period'],state=state,code=code,version=room['version'],
                expiresAt=room['expires'],members=len(members),capacity=room['capacity'],owner=room['host']==uid,
                proposal=room['proposal'],confirmed=confirmed,mineConfirmed=bool(room['proposal'] and mine['confirmed']),
                needsUpdate=needs,notice=room['notice'],accepted=json.loads(mine['accepted']),
                places=project(own,common))


def participate(conn,uid,op,data,now):
    extras={'create':['capacity'],'join':['code'],'update':['code','version']}
    exact(data,'ticket','placeIds',*extras[op])
    ids=data['placeIds']
    require(type(ids) is list and 1<=len(ids)<=200 and all(store.identifier(v) for v in ids)
            and len(set(ids))==len(ids) and type(data['ticket']) is str)
    preview=conn.execute('SELECT * FROM room_previews WHERE ticket=?',(data['ticket'],)).fetchone()
    require(preview,409,'preview_expired')
    require(preview['uid']==uid,403,'forbidden')
    context=json.loads(preview['context'])
    meta,places,digest=pool(conn,uid,context)
    require(digest==preview['fingerprint'] and set(ids)<=places.keys(),409,'changed')
    scope=tuple(meta[k] for k in ('campus','day','period'))
    active=conn.execute('SELECT code FROM room_members WHERE uid=?',(uid,)).fetchone()
    if op=='create':
        require(not active,409,'active_room')
        seats=data['capacity']
        require(type(seats) is int and 2<=seats<=6)
        while True:
            code=''.join(secrets.choice(ALPHABET) for _ in range(8))
            if not conn.execute('SELECT 1 FROM rooms WHERE code=?',(code,)).fetchone():
                break
        conn.execute('INSERT INTO rooms VALUES(?,?,?,?,?,?,?,0,NULL,?)',(code,uid,*scope,seats,now+ROOM_TTL,''))
    else:
        code=data['code']
        room=conn.execute('SELECT * FROM rooms WHERE code=?',(code,)).fetchone()
        require(room,404,'room_unavailable')
        require(scope==(room['campus'],room['day'],room['period']),409,'room_scope')
        if op=='join':
            require(not active,409,'active_room')
            members=conn.execute('SELECT context FROM room_members WHERE code=?',(code,)).fetchall()
            require(len(members)<room['capacity'],409,'room_full')
            require(all(all(json.loads(m[0])[k]==meta[k] for k in api.PINS) for m in members),409,'changed')
        else:
            require(active and active[0]==code,404,'room_unavailable')
            require(version(data)==room['version'],409,'room_changed')
    conn.execute('INSERT OR REPLACE INTO room_members VALUES(?,?,?,?,?,?,0,0)',
                 (uid,code,preview['context'],store.dump(ids),digest,now))
    conn.execute('DELETE FROM room_previews WHERE uid=?',(uid,))
    reset(conn,code,op)
    return snapshot(conn,uid,code,now)


def rooms(conn,uid,op,data,now):
    closed=dict(state='closed',server_time=now)
    if op=='preview':
        exact(data,'context')
        meta,places,digest=pool(conn,uid,data['context'])
        ticket=secrets.token_urlsafe(24)
        conn.execute('INSERT OR REPLACE INTO room_previews VALUES(?,?,?,?,?)',
                     (uid,ticket,store.dump(data['context']),digest,now+PREVIEW_TTL))
        return dict(meta,ticket=ticket,expiresAt=now+PREVIEW_TTL,
                    places=project(places,sorted(places,key=lambda k:(places[k][0]['place'],k))))
    current=None
    if op in ('resume','poll','propose','confirm') and 'context' in data:
        data=data.copy()
        current=data.pop('context')
        require(type(current) is dict)
    if op=='resume':
        exact(data)
        mine=conn.execute('SELECT code FROM room_members WHERE uid=?',(uid,)).fetchone()
        return snapshot(conn,uid,mine[0],now,current) if mine else closed
    code=data.get('code')
    if op!='create':
        require(type(code) is str and re.fullmatch('['+ALPHABET+']{8}',code))
    if op in ('create','join','update'):
        return participate(conn,uid,op,data,now)
    if op=='poll':
        exact(data,'code')
        return snapshot(conn,uid,code,now,current)
    require(op in ('propose','confirm','reject','leave','cancel'),404,'unknown_endpoint')
    exact(data,'code','version',*(['placeId'] if op=='propose' else []))
    result=snapshot(conn,uid,code,now,current)
    require(version(data)==result['version'],409,'room_changed')
    if op in ('leave','cancel'):
        require(op=='leave' or result['owner'],403,'forbidden')
        if result['owner']:
            conn.execute('DELETE FROM rooms WHERE code=?',(code,))
        else:
            conn.execute('DELETE FROM room_members WHERE uid=?',(uid,))
            reset(conn,code,'leave')
        conn.execute('DELETE FROM room_previews WHERE uid=?',(uid,))
        return closed
    if op=='propose':
        key=store.identifier(data['placeId'])
        require(result['state']=='ready' and key in {p['placeId'] for p in result['places']},409,'room_changed')
        reset(conn,code,'propose',key)
    elif op=='reject':
        require(result['proposal'],409,'room_changed')
        reset(conn,code,'rejected')
    else:
        require(result['state']=='proposed' and not result['mineConfirmed'],409,'room_changed')
        conn.execute('UPDATE room_members SET confirmed=1 WHERE uid=?',(uid,))
        conn.execute('UPDATE rooms SET version=version+1 WHERE code=?',(code,))
    return snapshot(conn,uid,code,now)


def route(conn,user,method,path,body,query):
    require(user and user['uid'],401,'session_expired')
    require(method=='POST' and not query and type(body) is dict)
    require(not body.keys() & {'uid','user','owner'},403,'forbidden')
    parts=path.split('/')
    require(len(parts)==4 and parts[:2]==['','v2'] and parts[2] in ('rooms','heat'),404,'unknown_endpoint')
    now=policy.now()
    purge(conn,now)
    fn=rooms if parts[2]=='rooms' else heat
    return fn(conn,user['uid'],parts[3],body,now)


def consent(conn,uid):
    row=conn.execute('SELECT views,meals,version FROM heat_consent WHERE uid=?',(uid,)).fetchone()
    return (dict(views=row[0]==1,meals=row[1]==1,version=row[2]) if row
            else dict(views=False,meals=False,version=0))


def _window(conn,campus,offer):
    row=conn.execute("""SELECT w.id,w.stall FROM menu_windows w JOIN menu_places p ON p.id=w.place_id
        JOIN menu_offers o ON o.window_id=w.id WHERE o.id=? AND p.campus=?
        AND json_extract(o.seed,'$.kind')='校内'
        AND NOT EXISTS(SELECT 1 FROM menu_retired r WHERE r.offer_id=o.id)""",(offer,campus)).fetchone()
    return row[0] if row and row[1] and not store.AMBIGUOUS.search(row[1]) else None


def on_meal(conn,user,body,data):
    """Called only in the ledger transaction. Never infer consent from a prior meal."""
    uid=user['uid']
    entry=body['data']
    if ('offer' not in entry or 'id' in entry or data.get('replay') is not False
            or data.get('resource')!='meals' or not consent(conn,uid)['meals']):
        return
    meal=data['result']
    campus=entry['context']['campus']
    now=policy.now()
    if (meal.get('source')!='推荐' or meal.get('offer')!=entry['offer'] or
            meal['day']!=policy.today(conn,campus) or meal['period']!=policy.current_period(conn,campus) or
            not now-5<=meal['at']//1000<=now):
        return
    window=_window(conn,campus,meal['offer'])
    if window:
        conn.execute('DELETE FROM heat_meals WHERE at<=?',(now-86400,))
        conn.execute('INSERT OR IGNORE INTO heat_meals VALUES(?,?,?,?,?)',
                     (uid,meal['id'],window,meal['day'],now))


def heat_summary(conn,campus,place_id):
    """Shared anonymous window projection. The caller authenticates and scopes its role."""
    require(type(campus) is str and campus)
    _,meta=api.context(conn,campus)
    day,now=meta['day'],meta['server_time']
    rows=conn.execute("""SELECT DISTINCT p.id,p.name,w.id,w.stall FROM menu_places p
        JOIN menu_windows w ON p.id=w.place_id JOIN menu_offers o ON o.window_id=w.id
        WHERE p.campus=? AND json_extract(o.seed,'$.kind')='校内'
        AND NOT EXISTS(SELECT 1 FROM menu_retired r WHERE r.offer_id=o.id)
        ORDER BY p.name,p.id,w.stall,w.id""",(campus,)).fetchall()
    places={}
    for key,name,window,stall in rows:
        places[key]=name
    if place_id is None:
        place_id=next(iter(places),None)
    else:
        require(store.identifier(place_id) in places,404,'unknown_place')
    def protected(n):
        return n if n>=MIN_SAMPLE else None
    items=[]
    for key,name,window,stall in rows:
        if key!=place_id or not stall or store.AMBIGUOUS.search(stall):
            continue
        views=conn.execute("""SELECT count(DISTINCT v.uid) FROM heat_views v JOIN heat_consent c ON c.uid=v.uid
            WHERE c.views=1 AND v.window=? AND v.at>? AND v.at<=?""",(window,now-86400,now)).fetchone()[0]
        meals=conn.execute("""SELECT count(DISTINCT h.uid) FROM heat_meals h
            JOIN heat_consent c ON c.uid=h.uid JOIN meals m ON m.uid=h.uid AND m.id=h.meal
            WHERE c.meals=1 AND h.window=? AND h.day=? AND m.day=h.day AND m.source='推荐'
            AND h.at>? AND h.at<=?""",(window,day,now-86400,now)).fetchone()[0]
        items.append(dict(windowId=window,stall=stall,views24h=protected(views),consentedToday=protected(meals)))
    return dict(meta,placeId=place_id,place=places.get(place_id),items=items,
                places=[dict(placeId=key,place=name) for key,name in places.items()],
                threshold=MIN_SAMPLE,viewsSince=now-86400,updatedAt=now)


def heat(conn,uid,op,data,now):
    old=consent(conn,uid)
    if op=='consent':
        exact(data,'views','meals','version')
        require(type(data['views']) is bool and type(data['meals']) is bool)
        require(version(data)==old['version'],409,'consent_changed')
        conn.execute("INSERT OR REPLACE INTO heat_consent VALUES(?,?,?,?)",
                     (uid,data['views'],data['meals'],old['version']+1))
        if not data['views']:
            conn.execute('DELETE FROM heat_views WHERE uid=?',(uid,))
        if not data['meals']:
            conn.execute('DELETE FROM heat_meals WHERE uid=?',(uid,))
        return dict(consent=consent(conn,uid),server_time=now)
    if op=='settings':
        exact(data)
        return dict(consent=old,server_time=now)
    if op=='read':
        require(set(data) in ({'campus'},{'campus','placeId'}))
        if 'placeId' in data:
            store.identifier(data['placeId'])
        return dict(heat_summary(conn,data['campus'],data.get('placeId')),consent=old)
    require(op=='visit',404,'unknown_endpoint')
    exact(data,'campus','offer','version')
    require(version(data)==old['version'],409,'consent_changed')
    require(old['views'],403,'consent_required')
    require(type(data['campus']) is str and data['campus'])
    window=_window(conn,data['campus'],store.identifier(data['offer']))
    require(window,404,'unknown_window')
    conn.execute('INSERT OR REPLACE INTO heat_views VALUES(?,?,?)',(uid,window,now))
    return dict(ok=True,server_time=now)
