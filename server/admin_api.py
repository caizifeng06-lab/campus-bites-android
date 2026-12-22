"""US31: scoped operations for the isolated management client. No personal ledger reads."""
from datetime import date
import json
import hashlib
import re
if __package__:
    from . import catalog_store as store, companions, policy, public_api, admin_config, admin_media, admin_venues, meal_assistant
else:
    import catalog_store as store, companions, policy, public_api, admin_config, admin_media, admin_venues, meal_assistant


def install(c):
    admin_config.install(c)
    admin_media.install(c)
    admin_venues.install(c)
    # Operator authority is separately provisioned, never granted by signing up or by this API.
    c.execute("CREATE TABLE IF NOT EXISTS admin_operators(uid TEXT PRIMARY KEY REFERENCES users(uid))")
    c.execute("""CREATE TABLE IF NOT EXISTS admin_events(
        actor TEXT REFERENCES users(uid),request TEXT, fingerprint TEXT, path TEXT, campus TEXT,
        created INTEGER, trace TEXT, reason TEXT, result TEXT, PRIMARY KEY(actor,request))""")


def require(ok,status=400,code="bad_query"):
    if not ok:
        raise store.Problem(status,code)


def access(c,uid):
    return c.execute("SELECT enabled,revision FROM admin_access WHERE uid=?",(uid,)).fetchone() or (1,1)


def scopes(c,name):
    return [r[0] for r in c.execute("SELECT campus FROM menu_scopes WHERE owner=? ORDER BY campus",(name,))]


def page(items,q):
    limit=q.get("limit","30")
    offset=q.get("cursor","0")
    require(re.fullmatch("[0-9]{1,3}",limit) and 1<=int(limit)<=100 and re.fullmatch("[0-9]{1,10}",offset))
    start=int(offset)
    end=start+int(limit)
    return dict(items=items[start:end],total=len(items),nextCursor=str(end) if end<len(items) else None)


def accounts(c,user,method,path,body,q):
    require(c.execute("SELECT 1 FROM admin_operators WHERE uid=?",(user["uid"],)).fetchone(),403,"forbidden")
    if method=="GET" and path=="users":
        require(not q.keys()-{"role","campus","q","enabled","limit","cursor"})
        require(q.get("enabled","true") in ("true","false"))
        rows=[]
        for uid,name,role in c.execute("SELECT uid,name,role FROM users ORDER BY uid"):
            enabled,revision=access(c,uid)
            sites=scopes(c,name)
            if q.get("q","") not in uid or ("campus" in q and q["campus"] not in sites):
                continue
            if q.get("role",role)==role and ("enabled" not in q or (q["enabled"]=="true")==bool(enabled)):
                rows.append(dict(uid=uid,role=role,scopes=sites,enabled=bool(enabled),revision=revision))
        return page(rows,q)
    require(method=="POST" and re.fullmatch("users/[A-Za-z0-9_-]{1,128}/access",path) and not q)
    uid=path.split("/")[1]
    target=c.execute("SELECT name FROM users WHERE uid=?",(uid,)).fetchone()
    require(target,404,"unknown_user")
    require(user["uid"]!=uid and not c.execute("SELECT 1 FROM admin_operators WHERE uid=?",(uid,)).fetchone(),
            403,"forbidden")
    require(set(body)=={"base","requestId","reason","role","enabled","scopes"})
    role,sites=body["role"],body["scopes"]
    require(role in ("maintainer","student") and type(sites) is list and
            all(type(s) is str and s in policy.get(c)["campuses"] for s in sites)
            and len(set(sites))==len(sites) and bool(sites)==(role=="maintainer")
            and type(body["enabled"]) is bool and type(body["base"]) is int)
    store.field(body["reason"],160)
    _,rev=access(c,uid)
    require(body["base"]==rev,409,"changed")
    c.execute("INSERT OR REPLACE INTO admin_access VALUES(?,?,?)",(uid,body["enabled"],rev+1))
    c.execute("UPDATE users SET role=? WHERE uid=?",(role,uid))
    c.execute("DELETE FROM menu_scopes WHERE owner=?",(target[0],))
    c.executemany("INSERT INTO menu_scopes VALUES(?,?)",[(target[0],site) for site in sites])
    revoked=c.execute("DELETE FROM sessions WHERE owner=?",(target[0],)).rowcount
    return dict(revision=rev+1,revokedSessions=revoked,traceId=body["requestId"])


def scoped(site,sites):
    require(site in sites,403,"forbidden")
    return site


def change(c,user,sites,key):
    row=c.execute("SELECT record,owner,campus FROM menu_changes WHERE id=?",(store.identifier(key),)).fetchone()
    require(row and row["campus"] in sites,403,"forbidden")
    record=json.loads(row["record"])
    item=record["item"]
    current=next(store.select_items(c,row["campus"],item["checked"],item["period"],item["id"],True),None)
    mine=row["owner"]==user["name"]
    return dict(record,current=current,mine=mine,canReview=not mine and record["result"]=="待审核")


def reverse(c,user,sites,key,body):
    require(set(body) in ({"requestId","base","reason"},{"requestId","base","reason","targetVersion"}))
    original=change(c,user,sites,key)
    item=original["current"]
    require(original["operation"]=="价格变更" and original["result"]=="已采纳" and
            item and original["old"].get("price") is not None,409,"cannot_revert")
    # Every approval advances the shared catalog. The approved snapshot carries
    # this offer's actual published revision, which can skip many other offers.
    require(type(body["base"]) is int and body["base"]==item["revision"]==original["item"]["revision"]
            and type(body.get("targetVersion",0)) is int and
            body.get("targetVersion",original["baseRevision"])==original["baseRevision"],409,"changed")
    proposal=store.create(c,user,dict(id=body["requestId"],operation="价格变更",proof=body["reason"],
                                      item=dict(item,price=original["old"]["price"])))
    return dict(state="pending",traceId=proposal["id"],original=key,campus=item["campus"])


def read(c,user,sites,path,q,expires,revision):
    if path=="session":
        require(not q)
        permissions=["changes","summary","config","media","venues","review-reports","audit"]
        if c.execute("SELECT 1 FROM admin_operators WHERE uid=?",(user["uid"],)).fetchone():
            permissions.append("users")
        return dict(uid=user["uid"],role="maintainer",scopes=sites,permissions=permissions,
                    expires=expires,authRevision=revision)
    if path.startswith("changes/"):
        require(not q)
        return change(c,user,sites,path.split("/",1)[1])
    site=scoped(q.get("campus"),sites)
    if path=="summary":
        require(not q.keys()-{"campus","day","period","placeId"})
        day=q.get("day",policy.today(c,site))
        period=q.get("period",policy.current_period(c,site))
        require(date.fromisoformat(day).isoformat()==day and period in policy.get(c,site)["periods"])
        menu=list(store.select_items(c,site,day,period))
        active=[r for r in menu if r["status"]=="供应"]
        pending=c.execute("""SELECT count(*) FROM menu_changes WHERE campus=?
            AND json_extract(record,'$.result')='待审核'""",(site,)).fetchone()[0]
        return dict(campus=site,day=day,period=period,total=len(menu),verified=len(active),
                    missingImages=sum(not r.get("media") for r in active),pending=pending,asOf=policy.now(),
                    heat=companions.heat_summary(c,site,q.get("placeId")))
    require(path in ("audit","changes"),404,"unknown_endpoint")
    allowed={"campus","limit","cursor","entityId","traceId","resource","from","to"} if path=="audit" else {
        "campus","limit","cursor","day","period","operation","result","q"}
    require(not q.keys()-allowed)
    items=[]
    for raw,owner in c.execute("SELECT record,owner FROM menu_changes WHERE campus=? ORDER BY rowid DESC",(site,)):
        r=json.loads(raw)
        item=r["item"]
        if path=="changes":
            if any(k in q and q[k]!=v for k,v in (("day",item.get("checked")),("period",item.get("period")),
                    ("operation",r["operation"]),("result",r["result"]))):
                continue
            if q.get("q","") not in " ".join(item.get(k,"") for k in ("name","place","stall")):
                continue
            mine=owner==user["name"]
            items.append(dict(r,mine=mine,canReview=not mine and r["result"]=="待审核"))
        else:
            items.append(dict(id=r["id"],traceId=r["id"],resource="changes",entityId=item["id"],
                              at=(r["reviewed"] or r["at"])//1000,reason=r["explanation"] or r["proof"],
                              result=r["result"],operation=r["operation"]))
    if path=="audit":
        for key,route,at,trace,reason in c.execute(
                "SELECT request,path,created,trace,reason FROM admin_events WHERE campus=?",(site,)):
            items.append(dict(id=key,traceId=trace,resource=route.split("/")[0],entityId=route.split("/")[-2 if route.endswith(("/actions","/review","/revert")) else -1],
                              at=at,reason=reason,operation=route))
        start,end=int(q.get("from",0)),int(q.get("to",2**63-1))
        require(0<=start<=end)
        items=[r for r in items if start<=r["at"]<=end and all(k not in q or r[k]==q[k]
                for k in ("entityId","traceId","resource"))]
        items.sort(key=lambda r:r["at"],reverse=True)
    return page(items,q)


def route(c,user,method,path,body,query,expires):
    sites=scopes(c,user["name"])
    enabled,revision=access(c,user["uid"])
    require(enabled and user["role"]=="maintainer" and sites,403,"forbidden")
    short=path.removeprefix("/v2/admin/")
    module=short.split("/")[0]
    q=public_api.params(query)
    key=body.get("requestId")
    if key is not None:
        try:
            store.identifier(key)
        except ValueError:
            raise store.Problem(400,"bad_request_id") from None
        fingerprint=hashlib.sha256(store.dump([method,path,body,q,sites,revision]).encode()).hexdigest()
        old=c.execute("SELECT fingerprint,result FROM admin_events WHERE actor=? AND request=?",
                      (user["uid"],key)).fetchone()
        if old:
            require(old[0]==fingerprint,409,"request_id_reused")
            return json.loads(old[1])
    if module in ("venues","venue-changes"):
        result=admin_venues.route(c,user,method,path,body,query)
    elif module in ("media","review-reports"):
        result=admin_media.route(c,user,method,path,body,query)
    elif module=="config":
        result=admin_config.route(c,user,method,path,body,query)
        if method=="GET" and short=="config" and c.execute(
                "SELECT 1 FROM admin_operators WHERE uid=?", (user["uid"],)).fetchone():
            result={**result,"assistantUsage":meal_assistant.engine.usage()}
    elif module=="users":
        result=accounts(c,user,method,short,body,q)
    elif method=="POST" and re.fullmatch("audit/[^/]+/revert",short):
        require(not query)
        result=reverse(c,user,sites,short.split("/")[1],body)
    elif method=="GET":
        return read(c,user,sites,short,q,expires,revision)
    else:
        raise store.Problem(404,"unknown_endpoint")
    if key is not None:
        site=result.get("campus") or body.get("campus") or (sites[0] if len(sites)==1 else "")
        reason=body.get("reason","")
        require(type(reason) is str and len(reason)<=160)
        c.execute("INSERT INTO admin_events VALUES(?,?,?,?,?,?,?,?,?)",
            (user["uid"],key,fingerprint,short,site,policy.now(),result.get("traceId",key),reason,store.dump(result)))
    return result
