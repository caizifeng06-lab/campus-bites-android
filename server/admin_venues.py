"""Scoped, two-person changes to the existing campus menu hierarchy.

The caller holds the transaction and provides authentication, request deduplication
and the management event log. No student records are queried here.
"""
import json
from uuid import uuid4

if __package__:
    from . import admin_api, catalog_store as store, media, policy, public_api, venue
else:
    import admin_api
    import catalog_store as store
    import media
    import policy
    import public_api
    import venue

LEVELS=('campus','place','floor','window','dish','spec','offer')


def install(c):
    c.execute("""CREATE TABLE IF NOT EXISTS admin_venue_nodes(
        id TEXT PRIMARY KEY, campus TEXT NOT NULL, record TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS admin_venue_retired(
        offer_id TEXT PRIMARY KEY REFERENCES menu_offers, version INTEGER NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS admin_venue_changes(
        id TEXT PRIMARY KEY, campus TEXT NOT NULL, author TEXT NOT NULL REFERENCES users(uid),
        reviewer TEXT REFERENCES users(uid), proposal TEXT NOT NULL, result TEXT NOT NULL)""")
    c.execute("CREATE INDEX IF NOT EXISTS managed_venues ON admin_venue_nodes(campus)")
    c.execute("CREATE INDEX IF NOT EXISTS managed_requests ON admin_venue_changes(campus)")


def require(ok,status=400,code='invalid_venue'):
    if not ok:
        raise store.Problem(status,code)


def authorize(c,user,site):
    require(user and user['role']=='maintainer',403,'forbidden')
    require(type(site) is str and site in policy.get(c)['campuses'])
    store._scope(c,user['name'],site)


def node(kind,key,parent,name,**fields):
    return dict(nodeType=kind,id=key,parentId=parent,name=name,disabled=False,ambiguous=False)|fields


def tree(c,site):
    """Virtual dish/spec nodes scope a shared menu_dishes key to one window.
    No write-on-read. Unverified locations are deliberately split by offer.
    """
    saved={key:json.loads(raw) for key,raw in c.execute(
        "SELECT id,record FROM admin_venue_nodes WHERE campus=?",(site,))}
    root=store.identity('campus',site)
    nodes={root:node('campus',root,None,site)}
    for row in saved.values():
        if row['nodeType'] in ('floor','dish','spec'):
            nodes[row['id']]=row
    def put(kind,key,parent,name,**fields):
        nodes[key]=node(kind,key,parent,name,disabled=saved.get(key,{}).get('disabled',False),**fields)
    for key,name in c.execute("SELECT id,name FROM menu_places WHERE campus=?",(site,)):
        put('place',key,root,name)
    rows=c.execute("""SELECT w.id,w.place_id,w.stall,w.state,o.id,o.dish_id,d.name,d.category,
                    o.spec,json_extract(o.seed,'$.kind'),coalesce(f.floor,''),r.version,ar.version
        FROM menu_windows w JOIN menu_places p ON p.id=w.place_id
        LEFT JOIN menu_offers o ON o.window_id=w.id LEFT JOIN menu_dishes d ON d.id=o.dish_id
        LEFT JOIN venue_details f ON f.offer_id=o.id LEFT JOIN menu_retired r ON r.offer_id=o.id
        LEFT JOIN admin_venue_retired ar ON ar.offer_id=o.id
        WHERE p.campus=? ORDER BY w.id,o.id""",(site,)).fetchall()
    floors={}
    for row in rows:
        floors.setdefault(row[0],set()).add(row[10])
    for wid,pid,stall,state,oid,did,dish,category,spec,kind,level,retired,managed in rows:
        ambiguous=bool(not stall or store.AMBIGUOUS.search(stall) or kind=='周边' or len(floors[wid])>1)
        window=store.identity('unknown',wid,oid or '') if ambiguous else wid
        fid=saved.get(window,{}).get('parentId')
        if fid not in nodes or nodes[fid]['parentId']!=pid or (level and nodes[fid]['name']!=level):
            fid=store.identity('floor',pid,level)
            nodes.setdefault(fid,node('floor',fid,pid,level or '楼层待核实',unverified=not level))
        put('window',window,fid,stall or '窗口待核实',ambiguous=ambiguous,operating=state or '开放')
        if not oid:
            continue
        sid=saved.get(oid,{}).get('parentId') or store.identity('spec',oid)
        local=saved.get(sid,{}).get('parentId') or store.identity('dish',window,did)
        put('dish',local,window,dish,category=category)
        put('spec',sid,local,spec or '未标规格',unverified=not spec)
        put('offer',oid,sid,dish,retired=retired is not None and managed!=retired)
    return nodes


def chain(nodes,key):
    while key:
        entry=nodes[key]
        yield entry
        key=entry['parentId']


def inactive(nodes,key):
    return any(x['disabled'] or x.get('retired') for x in chain(nodes,key))


def subtree(nodes,key):
    return [k for k in nodes if any(r['id']==key for r in chain(nodes,k))]


def read(c,user,path,q):
    site=q.get('campus')
    authorize(c,user,site)
    version=store.current(c)
    if path=='venue-changes':
        require(not q.keys()-{'campus','state','cursor','limit'})
        state=q.get('state')
        require(state in (None,'pending','approved','rejected'))
        items=[]
        for author,raw in c.execute("""SELECT author,result FROM admin_venue_changes
                    WHERE campus=? ORDER BY rowid DESC""",(site,)):
            r=json.loads(raw)
            if state and r['state']!=state:
                continue
            mine=author==user['uid']
            items.append(dict(r,mine=mine,canReview=not mine and r['state']=='pending',
                              stale=r['state']=='pending' and r['base']!=version))
    else:
        require(path=='venues',404,'unknown_endpoint')
        require(not q.keys()-{'campus','nodeType','parentId','limit','cursor','catalog_version'})
        if 'catalog_version' in q:
            require(q['catalog_version']==str(version),409,'changed')
        nodes=tree(c,site)
        kind=q.get('nodeType')
        parent=q.get('parentId')
        require(not kind or kind in LEVELS)
        require(not parent or parent in nodes,404,'unknown_venue')
        items=[]
        for k,row in nodes.items():
            if parent and row['parentId']!=parent:
                continue
            if kind and kind!=row['nodeType']:
                continue
            if not parent and not kind and row['nodeType']!='place':
                continue
            items.append(dict(row,nodeId=k,campus=site,revision=version,
                              state='disabled' if inactive(nodes,k) else 'active'))
        items.sort(key=lambda v:(v['name'],v['id']))
    return dict(admin_api.page(items,q),campus=site,catalog_version=version)


def duplicate(nodes,item):
    if item['nodeType']=='window':
        floor=nodes[item['parentId']]
    for other in nodes.values():
        if item['id']==other['id'] or item['nodeType']!=other['nodeType']:
            continue
        same=other['parentId']==item['parentId']
        if item['nodeType']=='window':
            # Legacy window lookup addresses a stall by place, not by floor.
            same=nodes[other['parentId']]['parentId']==floor['parentId']
        if same and (item['nodeType']=='offer' or store.normalized(other['name'])==store.normalized(item['name'])):
            raise store.Problem(409,'duplicate_venue')


def plan(c,user,data,*,key=None):
    require(not data.keys()-{'campus','nodeType','nodeId','name','floor','parentId','base','action',
                             'requestId','reason','category'})
    site=data.get('campus')
    authorize(c,user,site)
    action=data.get('action')
    kind=data.get('nodeType')
    require(action in ('create','move','rename','disable','restore') and kind in LEVELS[1:])
    base=data.get('base',store.current(c))
    require(type(base) is int and base>=0)
    require(base==store.current(c),409,'changed')
    nodes=tree(c,site)
    parent=data.get('parentId')
    if parent is not None:
        parent=store.identifier(parent)
        require(parent in nodes,404,'unknown_venue')
    name=data.get('name',data.get('floor') if kind=='floor' else None)
    old=None
    if action=='create':
        if kind=='place' and not parent:
            parent=store.identity('campus',site)
        require(parent)
        if kind=='offer':
            require(nodes[parent]['nodeType']=='spec')
            name=nodes[nodes[parent]['parentId']]['name']
        name=venue._text(name,100 if kind in ('window','spec') else 80)
        key=key or str(uuid4())
        if kind=='place':
            key=store.identity('校内',site,name)
        item=node(kind,key,parent,name)
        if kind=='dish':
            category=data.get('category','其他')
            require(category in policy.get(c,site)['categories'] or category=='其他')
            item['category']=category
        if kind=='floor':
            item['unverified']=False
    else:
        key=store.identifier(data.get('nodeId'))
        require(key in nodes,404,'unknown_venue')
        old=nodes[key]
        require(old['nodeType']==kind)
        require(not old['ambiguous'],400,'ambiguous_window')
        require(not old.get('retired'),409,'retired')
        item=old.copy()
        if action=='rename':
            require(kind!='offer')
            item['name']=venue._text(name,100 if kind in ('window','spec') else 80)
            if kind in ('floor','spec'):
                item['unverified']=False
        elif action=='move':
            require(parent and kind!='place')
            item['parentId']=parent
        else:
            item['disabled']=action=='disable'
        require(old!=item,409,'unchanged_venue')
    # The shorthand parentId=place can target an existing, unambiguous floor.
    if kind=='window' and nodes[item['parentId']]['nodeType']=='place':
        pid=item['parentId']
        floors=[r['id'] for r in nodes.values() if r['nodeType']=='floor' and r['parentId']==pid
                and ('floor' not in data or r['name']==data['floor'])]
        require(len(floors)==1,409,'ambiguous_floor')
        item['parentId']=floors[0]
    target=item['parentId']
    require(nodes[target]['nodeType']==LEVELS[LEVELS.index(kind)-1])
    require(not inactive(nodes,target),409,'inactive_parent')
    if action in ('move','create'):
        require(not any(r['ambiguous'] for r in chain(nodes,target)),400,'ambiguous_window')
    if old and action!='restore':
        require(not old['disabled'],409,'inactive_venue')
    if kind=='window':
        require(not store.AMBIGUOUS.search(item['name']),400,'ambiguous_window')
        if not old:
            key=item['id']=store.identity(nodes[target]['parentId'],item['name'])
    if not old:
        require(key not in nodes,409,'duplicate_venue')
    if action in ('create','move','rename'):
        duplicate(nodes,item)
    if action=='create':
        require(not c.execute("SELECT 1 FROM admin_venue_nodes WHERE id=?",(key,)).fetchone(),409,'duplicate_venue')
    if old:
        require(item!=old,409,'unchanged_venue')
    nodes[key]=item
    branch=subtree(nodes,key)
    affected=sorted(k for k in branch if nodes[k]['nodeType']=='offer')
    windows=[k for k in branch if nodes[k]['nodeType']=='window']
    if kind=='floor' and action=='move':
        for wid in windows:
            duplicate(nodes,nodes[wid])
    if kind in ('floor','window','dish','spec','offer') and action in ('rename','move'):
        require(not any(r['ambiguous'] for r in chain(nodes,key)) and
                not any(nodes[w]['ambiguous'] for w in windows),400,'ambiguous_window')
    reset=action in ('restore','move') or (action=='rename' and kind in ('dish','spec'))
    detach=action=='move' or (action=='rename' and kind in ('dish','spec'))
    previous=old or {}
    diff=[dict(field=k,before=previous.get(k),after=item[k]) for k in item if item[k]!=previous.get(k)]
    # Count only menu evidence references. Student records are never queried.
    touched=set(affected)
    refs=sum(1 for r in c.execute("SELECT json_extract(record,'$.item.id') FROM menu_changes WHERE campus=?",(site,))
             if r[0] in touched)
    summary=dict(campus=site,nodeId=key,nodeType=kind,action=action,base=base,
                 affectedOffers=len(affected),affectedWindows=len(windows),historicalReferences=refs,
                 diff=diff,requiresVerification=reset,withdrawMedia=detach,catalog_version=base,
                 warnings=['位置未核实，禁止按同名窗口批量操作'] if any(nodes[w]['ambiguous'] for w in windows) else [])
    return nodes,branch,affected,summary


def publish(c,user,nodes,branch,offers,preview):
    site=preview['campus']
    version=store.bump(c)
    action=preview['action']
    key=preview['nodeId']
    kind=preview['nodeType']
    changed=nodes[key]
    # Persist local parent identities along the affected paths only.
    for k in set(branch)|{r['id'] for r in chain(nodes,key)}:
        r=nodes[k]
        if r['nodeType']!='campus':
            c.execute("""INSERT INTO admin_venue_nodes VALUES(?,?,?)
                ON CONFLICT(id) DO UPDATE SET record=excluded.record""",(k,site,store.dump(r)))
    if kind=='place':
        c.execute("""INSERT INTO menu_places VALUES(?,?,?)
            ON CONFLICT(id) DO UPDATE SET name=excluded.name""",(key,site,changed['name']))
    for wid in branch:
        window=nodes[wid]
        if window['nodeType']!='window' or window['ambiguous']:
            continue
        place=nodes[window['parentId']]['parentId']
        c.execute("""INSERT INTO menu_windows(id,place_id,stall) VALUES(?,?,?)
            ON CONFLICT(id) DO UPDATE SET place_id=excluded.place_id,stall=excluded.stall""",
            (wid,place,window['name']))
    for oid in offers:
        _,spec,dish,window,floor,place,_=chain(nodes,oid)
        wid=window['id']
        variant='' if spec.get('unverified') else spec['name']
        if kind=='offer' and action=='create':
            seed=dict(id=oid,name=dish['name'],category=dish['category'],campus=site,kind='校内',
                      place=place['name'],stall=window['name'],spec=variant,price=None,status='待核实',
                      source='校园维护组',date=policy.today(c,site),url='')
            c.execute("INSERT OR IGNORE INTO menu_dishes VALUES(?,?,?)",
                      (dish['id'],dish['name'],dish['category']))
            c.execute("INSERT INTO menu_offers VALUES(?,?,?,?,?,?)",
                      (oid,wid,dish['id'],variant,store.dump(seed),version))
            c.execute("INSERT INTO menu_ids VALUES(?,?)",(oid,oid))
        elif action in ('move','rename') and kind in ('dish','spec','offer'):
            # Never change the shared global dish (possibly referenced on another campus).
            c.execute("""INSERT INTO menu_dishes VALUES(?,?,?) ON CONFLICT(id)
                         DO UPDATE SET name=excluded.name,category=excluded.category""",
                      (dish['id'],dish['name'],dish['category']))
            c.execute("UPDATE menu_offers SET dish_id=?,window_id=?,spec=? WHERE id=?",
                      (dish['id'],wid,variant,oid))
        if not window['ambiguous'] and (action in ('create','move') or kind=='floor'):
            label='' if floor.get('unverified') else floor['name']
            c.execute("""INSERT INTO venue_details VALUES(?,?,'','[]') ON CONFLICT(offer_id)
                DO UPDATE SET floor=excluded.floor""",(oid,label))
        if preview['withdrawMedia'] and media.inventory(c,oid)['asset']:
            media.change(c,user['name'],oid,None,media.version(c),'场所归属、菜名或规格变化，原图待重新复核')
        if preview['requiresVerification']:
            c.execute("INSERT OR REPLACE INTO admin_venue_reset VALUES(?,?)",(oid,version))
        if inactive(nodes,oid):
            added=c.execute("INSERT OR IGNORE INTO menu_retired VALUES(?,?)",(oid,version))
            if added.rowcount:
                c.execute("INSERT INTO admin_venue_retired VALUES(?,?)",(oid,version))
        elif action=='restore':
            c.execute("""DELETE FROM menu_retired WHERE offer_id=? AND version=(
                      SELECT version FROM admin_venue_retired WHERE offer_id=?)""",(oid,oid))
            c.execute("DELETE FROM admin_venue_retired WHERE offer_id=?",(oid,))
        c.execute("UPDATE menu_offers SET revision=? WHERE id=?",(version,oid))
    return version


def review(c,user,ref,data):
    require(set(data)=={'requestId','base','ok','reason'} and type(data['ok']) is bool and
            type(data['base']) is int and data['base']>=0)
    row=c.execute("SELECT * FROM admin_venue_changes WHERE id=?",(store.identifier(ref),)).fetchone()
    require(row,404,'unknown_change')
    authorize(c,user,row['campus'])
    require(row['author']!=user['uid'],403,'self_review')
    require(row['reviewer'] is None,409,'already_reviewed')
    result=json.loads(row['result'])
    require(data['base']==result['base'],409,'changed')
    approved=data['ok']
    if approved:
        nodes,branch,offers,info=plan(c,user,json.loads(row['proposal']),key=result['nodeId'])
        require(all(info[k]==result[k] for k in ('diff','affectedOffers','affectedWindows','nodeId')),409,'changed')
        publish(c,user,nodes,branch,offers,info)
    result.update(state='approved' if approved else 'rejected',catalog_version=store.current(c),
                  media_version=media.version(c),reviewed=policy.now(),explanation=venue._text(data['reason'],160),
                  traceId=data['requestId'])
    done=c.execute("UPDATE admin_venue_changes SET reviewer=?,result=? WHERE id=? AND reviewer IS NULL",
                   (user['uid'],store.dump(result),ref))
    require(done.rowcount==1,409,'already_reviewed')
    return result


def route(c,user,method,path,body,query):
    short=path.removeprefix('/v2/admin/')
    if method=='GET':
        require(not body)
        return read(c,user,short,public_api.params(query))
    require(method=='POST' and not query and type(body) is dict)
    if short=='venue-changes/preview':
        require('requestId' not in body)
        return dict(plan(c,user,body)[3],preview=True)
    key=store.identifier(body.get('requestId'))
    reason=venue._text(body.get('reason'),160)
    if short=='venue-changes':
        require('base' in body)
        info=plan(c,user,body)[3]
        result=dict(info,id=str(uuid4()),state='pending',traceId=key,reason=reason,at=policy.now())
        c.execute("INSERT INTO admin_venue_changes VALUES(?,?,?,NULL,?,?)",
                  (result['id'],info['campus'],user['uid'],store.dump(body),store.dump(result)))
        return result
    parts=short.split('/')
    require(len(parts)==3 and parts[0]=='venue-changes' and parts[2]=='review',404,'unknown_endpoint')
    return review(c,user,parts[1],body)
