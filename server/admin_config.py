"""US31. Restricted configuration lifecycle. Caller owns the WSGI transaction."""
import hashlib
import json
import re
from uuid import uuid4

if __package__:
    from . import policy, public_api, catalog_store as store
else:
    import policy
    import public_api
    import catalog_store as store

Problem=store.Problem
ROOT='/v2/admin/config'
STATES={'draft':'pending','withdrawn':'withdrawn','published':'approved','rejected':'rejected'}
EDITABLE=frozenset('''budgets defaultBudget tags tastes spice categories cuisines periods slots holidays allergens
    weights recentDays feedbackThreshold topN announcement flags pins imageMode searchFields synonyms sorts
    homeSections help ingredientHint empty ttlSeconds'''.split()) | policy.REVIEW_DEFAULTS.keys()
UNITS={'budgets':'元','defaultBudget':'元','slots':'业务日起分钟','ttlSeconds':'秒','recentDays':'天',
       'reviewTrendDays':'天','reviewWeightPercent':'%','pins':'Unix 秒'}
SCHEMA="""
CREATE TABLE IF NOT EXISTS admin_config_info (
  draft INTEGER PRIMARY KEY REFERENCES config_drafts(id), id TEXT UNIQUE NOT NULL,
  restore INTEGER, created INTEGER, reason TEXT NOT NULL, trace TEXT,
  decided INTEGER, explanation TEXT, decision_trace TEXT
);
CREATE TABLE IF NOT EXISTS admin_config_receipts (
  actor TEXT NOT NULL, request TEXT NOT NULL, digest BLOB NOT NULL, campus TEXT NOT NULL, response TEXT NOT NULL,
  PRIMARY KEY(actor,request)
);
CREATE INDEX IF NOT EXISTS config_queue ON config_drafts(campus,state,id);
"""


def install(conn):
    for statement in SCHEMA.split(';'):
        if statement.strip():
            conn.execute(statement)
    # Existing CLI drafts retain their integer keys and immutable audit trails.
    for row in conn.execute("""SELECT d.id,min(a.stamp) FROM config_drafts d
            LEFT JOIN config_audit a ON a.draft=d.id AND a.action='draft'
            WHERE NOT EXISTS(SELECT 1 FROM admin_config_info i WHERE i.draft=d.id) GROUP BY d.id""").fetchall():
        conn.execute("INSERT INTO admin_config_info(draft,id,created,reason) VALUES(?,?,?,'')",
                     (row[0],str(uuid4()),row[1]))


def check(condition,status=400,code='bad_fields'):
    if not condition:
        raise Problem(status,code)


def positive(x):
    check(type(x) is int and 1<=x<=2**62)
    return x


def authorize(conn,actor,campus):
    check(type(campus) is str and campus and campus==campus.strip())
    try:
        policy._authorize(conn,actor,campus)
        # An author may have lost access while their draft was awaiting review.
        check(conn.execute('''SELECT 1 FROM users u LEFT JOIN admin_access a ON u.uid=a.uid
                    WHERE u.name=? AND coalesce(a.enabled,1)=1''',(actor,)).fetchone(),403,'forbidden')
    except PermissionError:
        raise Problem(403,'scope_denied') from None


def release(conn,campus,version):
    row=conn.execute('SELECT * FROM config_releases WHERE campus=? AND version=?',(campus,version)).fetchone()
    check(row,404,'unknown_release')
    return row


def values(row):
    return policy.REVIEW_DEFAULTS | json.loads(row['payload'])


def difference(before,after):
    return [dict(field=k,before=before.get(k),after=after[k],unit=UNITS.get(k,''))
            for k in sorted(after) if before.get(k)!=after[k]]


def effective(conn,campus):
    cfg=policy.get(conn,campus)
    row=release(conn,campus,cfg['config_version'])
    return dict(campus=campus,config_version=row['version'],starts=row['starts'],ends=row['ends'],
                values=values(row),editable=sorted(EDITABLE),server_time=policy.now())


def validate(conn,campus,base,patch,start,end):
    check(type(patch) is dict and patch and patch.keys()<=EDITABLE,422,'invalid_patch')
    try:
        before,after=policy._check(conn,campus,base,patch,start,end)
    except ValueError as err:
        if str(err) in ('version_conflict','pending_interval'):
            raise Problem(409,'changed',config_version=policy.get(conn,campus)['config_version']) from None
        raise Problem(422,'invalid_config') from None
    except (TypeError,IndexError,KeyError,OverflowError):
        raise Problem(422,'invalid_config') from None
    check(set(before['allergens'])<=set(after['allergens']) and
          {'香辣','不辣'} & set(before['tags']) <= set(after['tags']),422,'unsafe_restriction')
    return before,after


def plan(conn,actor,body,save):
    keys={'campus','base','patch','restoreVersion','starts','ends'}
    if save:
        keys.update(('requestId','reason'))
    check(body.keys()<=keys and 'campus' in body and ('patch' in body)!=('restoreVersion' in body))
    campus=body['campus']
    authorize(conn,actor,campus)
    current=effective(conn,campus)
    base=positive(body.get('base',current['config_version']))
    check(base==current['config_version'],409,'changed')
    start,end=body.get('starts'),body.get('ends')
    target=body.get('restoreVersion')
    if 'restoreVersion' in body:
        previous=release(conn,campus,positive(target))
        check(target<base and previous['starts']<=policy.now(),409,'not_historical')
        patch={k:v for k,v in values(previous).items() if current['values'].get(k)!=v}
    else:
        patch=body['patch']
    before,after=validate(conn,campus,base,patch,start,end)
    warnings=[]
    if start is not None:
        warnings.append('预约生效，复核须在开始前完成')
    if end is not None:
        warnings.append('到期将以新版本恢复原值')
    if 'ttlSeconds' in patch:
        warnings.append('变更核实有效期不会延长旧供给')
    return dict(campus=campus,base=base,patch=patch,starts=start,ends=end,restoreVersion=target,
                diff=difference(before,after),warnings=warnings,scope='仅本校区')


DETAIL="""SELECT d.actor,d.campus,d.base,d.patch,d.starts,d.ends,d.state,i.*
          FROM admin_config_info i JOIN config_drafts d ON d.id=i.draft"""


def lookup(conn,actor,key):
    row=conn.execute(DETAIL+' WHERE i.id=?',(store.identifier(key),)).fetchone()
    check(row,404,'unknown_draft')
    authorize(conn,actor,row['campus'])
    return row


def draft_view(conn,row,actor,detailed=True):
    campus=row['campus']
    version=policy.get(conn,campus)['config_version']
    mine=row['actor']==actor
    pending=row['state']=='draft'
    stale=pending and (version!=row['base'] or
                       (row['starts'] is not None and row['starts']<policy.now()) or
                       (row['ends'] is not None and row['ends']<=policy.now()))
    can_review=pending and not stale and not mine
    if can_review:
        try:
            authorize(conn,row['actor'],campus)
        except Problem:
            can_review=False
    result=dict(id=row['id'],campus=campus,state=STATES[row['state']],base=row['base'],
                revision=1 if pending else 2,config_version=version,restoreVersion=row['restore'],
                starts=row['starts'],ends=row['ends'],createdAt=row['created'],decidedAt=row['decided'],
                mine=mine,author='本人' if mine else '校区维护者',canReview=can_review,
                canWithdraw=pending and mine,stale=stale,scope='仅本校区',traceId=row['decision_trace'] or row['trace'])
    if detailed:
        before=values(release(conn,campus,row['base']))
        patch=json.loads(row['patch'])
        result.update(diff=difference(before,before|patch),reason=row['reason'],patch=patch,
                      explanation=row['explanation'],submissionTraceId=row['trace'])
    return result


def save_draft(conn,actor,body,trace):
    data=plan(conn,actor,body,True)
    campus=data['campus']
    num=policy.draft(conn,actor,campus,data['base'],data['patch'],data['starts'],data['ends'])
    key=str(uuid4())
    conn.execute("""INSERT INTO admin_config_info(draft,id,restore,created,reason,trace)
                    VALUES(?,?,?,?,?,?)""",(num,key,data['restoreVersion'],policy.now(),body['reason'],trace))
    return draft_view(conn,lookup(conn,actor,key),actor)


def decide(conn,actor,key,action,body,trace):
    withdraw=action=='withdraw'
    check(set(body)=={'requestId','base','reason'} | (set() if withdraw else {'ok'}))
    if not withdraw:
        check(type(body['ok']) is bool)
    row=lookup(conn,actor,key)
    campus,num=row['campus'],row['draft']
    check((row['actor']==actor)==withdraw,403,'forbidden' if withdraw else 'self_review')
    check(row['state']=='draft' and body['base']==1,409,'draft_changed')
    published=None
    if withdraw:
        policy.withdraw(conn,actor,num)
    else:
        authorize(conn,row['actor'],campus)
        check(row['base']==policy.get(conn,campus)['config_version'],409,'changed')
        if body['ok']:
            check((row['starts'] is None or row['starts']>=policy.now()) and
                  (row['ends'] is None or row['ends']>policy.now()),409,'schedule_expired')
            validate(conn,campus,row['base'],json.loads(row['patch']),row['starts'],row['ends'])
            published=policy.publish(conn,actor,num)
        else:
            conn.execute("UPDATE config_drafts SET state='rejected' WHERE id=?",(num,))
            policy._audit(conn,actor,campus,'reject',num,row['base'])
    conn.execute('UPDATE admin_config_info SET decided=?,explanation=?,decision_trace=? WHERE draft=?',
                 (policy.now(),body['reason'],trace,num))
    result=draft_view(conn,lookup(conn,actor,key),actor)
    if published is not None:
        result['effectiveVersion']=result['config_version']
        result['config_version']=published
    return result


def history_item(conn,row,current,pending):
    before=values(release(conn,row['campus'],row['previous'])) if row['previous'] else {}
    active=row['version']==current
    scheduled=row['starts']>policy.now() and (row['ends'] is None or row['ends']>row['starts'])
    after=values(row)
    restore=False
    if not pending and row['version']<current and row['starts']<=policy.now():
        live=values(release(conn,row['campus'],current))
        try:
            validate(conn,row['campus'],current,{k:v for k,v in after.items() if live.get(k)!=v},None,None)
            restore=True
        except Problem:
            pass
    return dict(config_version=row['version'],starts=row['starts'],ends=row['ends'],previous=row['previous'],
                state='active' if active else 'scheduled' if scheduled else 'historical',
                draftId=row['id'],traceId=row['decision_trace'],restoreVersion=row['restore'],
                canRestore=restore,reason=row['explanation'],diff=difference(before,after))


def page(conn,actor,params,history):
    allowed={'campus','limit','cursor'} | (set() if history else {'status'})
    check(params.keys()<=allowed)
    campus=params.get('campus')
    authorize(conn,actor,campus)
    limit=params.get('limit','20')
    check(re.fullmatch('[1-9][0-9]{0,2}',limit) and int(limit)<=100)
    limit=int(limit)
    status=params.get('status')
    check(status is None or status in STATES.values())
    current=policy.get(conn,campus)['config_version']
    revision=conn.execute('SELECT max(id) FROM config_audit WHERE campus=?',(campus,)).fetchone()[0]
    marker=hashlib.sha256(store.dump([campus,history,status,current,revision,limit]).encode()).hexdigest()[:24]
    offset=0
    if 'cursor' in params:
        cursor=re.fullmatch('([a-f0-9]{24})-([0-9]{1,10})',params['cursor'])
        check(cursor,400,'bad_cursor')
        check(cursor[1]==marker,409,'changed')
        offset=int(cursor[2])
    args=[campus]
    if history:
        sql="""SELECT r.*,i.id,i.decision_trace,i.restore,i.explanation FROM config_releases r
            LEFT JOIN admin_config_info i ON r.draft=i.draft WHERE r.campus=? ORDER BY r.version DESC"""
    else:
        sql=DETAIL+' WHERE d.campus=?'
        if status:
            sql+=' AND d.state=?'
            args.append(next(k for k,v in STATES.items() if v==status))
        sql+=' ORDER BY d.id DESC'
    total=conn.execute('SELECT count(*) FROM ('+sql+')',args).fetchone()[0]
    check(not offset or offset<total,409,'changed')
    rows=conn.execute(sql+' LIMIT ? OFFSET ?',args+[limit,offset]).fetchall()
    if history:
        pending=conn.execute("""SELECT 1 FROM config_releases WHERE campus=? AND starts>?
                    AND (ends IS NULL OR ends>starts)""",(campus,policy.now())).fetchone()
        items=[history_item(conn,row,current,pending) for row in rows]
    else:
        items=[draft_view(conn,row,actor,False) for row in rows]
    return dict(campus=campus,config_version=current,total=total,items=items,
                nextCursor=marker+'-'+str(offset+limit) if offset+limit<total else None)


def route(conn,user,method,path,body,query):
    check(user and user['role']=='maintainer',403,'forbidden')
    actor=user['name']
    check(not {'owner','user','actor','role','uid'} & body.keys(),403,'forbidden')
    params=public_api.params(query)
    if method=='GET':
        check(not body)
        if path==ROOT:
            check(set(params)=={'campus'})
            authorize(conn,actor,params['campus'])
            return effective(conn,params['campus'])
        if path in (ROOT+'/drafts',ROOT+'/history'):
            return page(conn,actor,params,path.endswith('/history'))
        if re.fullmatch(ROOT+'/drafts/[^/]+',path):
            check(not params)
            return draft_view(conn,lookup(conn,actor,path.split('/')[-1]),actor)
        raise Problem(404,'unknown_endpoint')
    check(method=='POST' and not params)
    if path==ROOT+'/preview':
        return plan(conn,actor,body,False)
    review=re.fullmatch(ROOT+'/drafts/([^/]+)/(withdraw|review)',path)
    check(path==ROOT+'/drafts' or review,404,'unknown_endpoint')
    positive(body.get('base'))
    request=store.identifier(body.get('requestId'))
    try:
        policy._text(body.get('reason'),160)
    except ValueError:
        raise Problem(400,'invalid_reason') from None
    digest=hashlib.sha256(store.dump([path,body]).encode()).digest()
    previous=conn.execute('SELECT * FROM admin_config_receipts WHERE actor=? AND request=?',(actor,request)).fetchone()
    if previous:
        authorize(conn,actor,previous['campus'])
        check(previous['digest']==digest,409,'request_id_reused')
        return json.loads(previous['response'])
    trace=str(uuid4())
    try:
        response=(decide(conn,actor,review[1],review[2],body,trace) if review
                  else save_draft(conn,actor,body,trace))
    except PermissionError:
        raise Problem(403,'scope_denied') from None
    except ValueError:
        raise Problem(409,'changed') from None
    conn.execute('INSERT INTO admin_config_receipts VALUES(?,?,?,?,?)',
                 (actor,request,digest,response['campus'],store.dump(response)))
    return response
