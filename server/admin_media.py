"""Scoped P1 management projections. The caller authenticates and wraps writes + replays."""
import hashlib
import re

if __package__:
    from . import catalog_store as store, media, media_changes, policy, public_api, reviews
else:
    import catalog_store as store, media, media_changes, policy, public_api, reviews

Problem = store.Problem
STATES = ("pending","approved","rejected","withdrawn","expired","revoked")
ACTIONS = ("approve","reject","withdraw","revoke")
REVIEW_DECISIONS = ("approve","hide","dismiss","restore","reject")


def install(conn):
    # The source of truth remains the same mobile grants, releases and decisions.
    conn.execute("""CREATE INDEX IF NOT EXISTS media_history_offer
        ON media_releases(offer_id,before,version DESC)""")
    conn.execute("""CREATE INDEX IF NOT EXISTS admin_media_offer ON media_changes(offer,at)""")


def _require(ok, status=400, code="bad_query"):
    if not ok:
        raise Problem(status,code)


def _key(value):
    _require(isinstance(value,str) and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}",value),
             400,"invalid_identifier")
    return value


def _page(c, sql, args, q, salt):
    """Page the scoped SQL results before projecting any details or looking up binding state."""
    limit = q.get("limit","20")
    _require(re.fullmatch("[0-9]{1,3}",limit) and 1 <= int(limit) <= 100)
    total = c.execute("SELECT count(*) FROM ("+sql+")",args).fetchone()[0]
    filters = {k:v for k,v in q.items() if k!="cursor"}
    digest = hashlib.sha256(store.dump([filters,salt,total]).encode()).hexdigest()[:24]
    start = 0
    if "cursor" in q:
        token = re.fullmatch(r"([1-9][0-9]{0,9})-([a-f0-9]{24})",q["cursor"])
        _require(token)
        start = int(token[1])
        _require(token[2]==digest and start<total,409,"stale_cursor")
    rows = c.execute(sql+" LIMIT ? OFFSET ?",(*args,int(limit),start)).fetchall()
    end = start+len(rows)
    return dict(total=total,nextCursor=f"{end}-{digest}" if end<total else None),rows


def _independent(c,user,row,target):
    # The same photo may also be addressed by its original grant or a second report.
    # An interested reviewer must not bypass the check by changing only the request ID.
    return media_changes._can_review(c,user,row,target) and not c.execute("""
        SELECT 1 FROM media_changes WHERE offer=? AND asset=? AND operation='report'
        AND owner=? LIMIT 1""",(row["offer"],row["asset"],user["name"])).fetchone()


def _actions(c,user,row,target,bound,version,now):
    if not _independent(c,user,row,target):
        return []
    if row["state"]=="pending":
        grant = (media.valid_grant_time(row["captured"],row["at"],row["expires"])
                 and row["at"]<=now<row["expires"]) if row["operation"]=="submit" else bound
        fresh = not target["retired"] and row["base"]==version and row["revision"]==target["revision"]
        return ["approve","reject"] if grant and fresh else ["reject"]
    if row["operation"]=="submit" and row["state"]=="approved" and row["asset_status"]=="approved":
        return ["withdraw","revoke"] if bound else ["revoke"]
    return []


# Native application state is immutable under an administrative unbind or a rights revocation.
# Derive effective status separately, including the instant a grant expires without any write.
_MEDIA = """
    SELECT m.id,m.operation,m.owner,m.at,m.base,m.revision,m.offer,m.state,m.captured,m.expires,
           m.asset,m.reviewed,m.withdrawn,a.status asset_status,
           coalesce(b.revision,0) asset_revision,coalesce(b.asset=m.asset,0) bound,
           CASE WHEN m.operation='submit' AND m.state IN ('pending','approved') THEN
             CASE WHEN a.status='revoked' THEN 'revoked'
                  WHEN b.asset IS NOT m.asset AND m.state='approved' AND
                     (SELECT action FROM media_releases r WHERE r.offer_id=m.offer AND r.before=m.asset
                      ORDER BY version DESC LIMIT 1)='withdraw' THEN 'withdrawn'
                  WHEN m.expires<=? THEN 'expired' ELSE m.state END
           ELSE m.state END effective
    FROM media_changes m
    JOIN menu_offers o ON o.id=m.offer JOIN menu_windows w ON w.id=o.window_id
    JOIN menu_places p ON p.id=w.place_id
    LEFT JOIN media_assets a ON a.asset=m.asset
    LEFT JOIN offer_media b ON b.offer_id=m.offer AND b.position=0
    WHERE p.campus=?
"""


def _media(c,user,q):
    _require(not q.keys()-{"campus","status","offerId","cursor","limit"})
    now,version = policy.now(),media.version(c)
    sql,args = _MEDIA,[now,q["campus"]]
    if "offerId" in q:
        sql += " AND m.offer=?"
        args.append(_key(q["offerId"]))
    if "status" in q:
        _require(q["status"] in STATES)
        sql += " AND effective=?"
        args.append(q["status"])
    sql += " ORDER BY m.rowid DESC"
    # Rejects, author cancellations and submissions need not increase media_version.
    changes = tuple(c.execute("""SELECT count(*),count(reviewed),count(withdrawn)
        FROM media_changes m JOIN menu_offers o ON o.id=m.offer JOIN menu_windows w ON w.id=o.window_id
        JOIN menu_places p ON p.id=w.place_id WHERE p.campus=?""",(q["campus"],)).fetchone())
    result,rows = _page(c,sql,args,q,["media",version,changes])
    items = []
    for row in rows:
        target = media_changes._target(c,row["offer"])
        bound = bool(row["bound"])
        actions = _actions(c,user,row,target,bound,version,now)
        public = media.lookup(c,row["offer"]) if bound else None
        items.append(dict(id=row["id"],offerId=row["offer"],operation=row["operation"],
            campus=target["campus"],name=target["name"],place=target["place"],placeId=target["placeId"],
            windowId=target["windowId"],stall=target["stall"],spec=target["spec"],
            state=row["effective"],status=row["effective"],applicationState=row["state"],
            at=row["at"],reviewedAt=row["reviewed"],withdrawnAt=row["withdrawn"],validUntil=row["expires"],
            base=version,offerRevision=target["revision"],assetRevision=row["asset_revision"],
            submittedBase=row["base"],submittedRevision=row["revision"],bound=bound,
            licensed=bool(public),actions=actions))
    return dict(result,items=items,media_version=version)


def _action(c,user,key,data):
    _require(type(data) is dict and set(data)=={"requestId","action","base","assetRevision","offerId","reason"}
             and data["action"] in ACTIONS and all(type(data[k]) is int and 0<=data[k]<2**63
             for k in ("base","assetRevision")),400,"bad_media")
    trace,offer = _key(data["requestId"]),_key(data["offerId"])
    reason = store.field(data["reason"],160)
    row = c.execute("SELECT * FROM media_changes WHERE id=?",(_key(key),)).fetchone()
    _require(row,404,"unknown_request")
    target = media_changes._target(c,row["offer"])
    store._scope(c,user["name"],target["campus"])
    _require(_independent(c,user,row,target),403,"forbidden")
    _require(row["offer"]==offer,409,"changed")
    base = data["base"]
    binding = media.inventory(c,offer)
    _require(base==media.version(c) and binding["revision"]==data["assetRevision"],409,"stale_media")
    action = data["action"]
    if action in ("approve","reject"):
        _require(row["state"]=="pending",409,"already_reviewed")
        media_changes._review(c,user,row,dict(ok=action=="approve",reason=reason))
        state = "approved" if action=="approve" else "rejected"
    else:
        _require(row["operation"]=="submit" and row["state"]=="approved",409,"invalid_state")
        asset = row["asset"]
        if action=="withdraw":
            _require(binding["asset"]==asset and binding["status"]=="approved",409,"changed")
            media.change(c,user["name"],offer,None,base,reason)
            state = "withdrawn"
        else:
            # Revoking an older, replaced grant must never remove the replacement.
            media.revoke_asset(c,user["name"],asset,base,reason)
            state = "revoked"
    return dict(id=key,traceId=trace,campus=target["campus"],offerId=offer,state=state,
                media_version=media.version(c),assetRevision=media.inventory(c,offer)["revision"])


_REPORTS = """
    SELECT rr.review_id,rr.revision,rr.reason,rr.disposition,count(*) reports,max(rr.at) submitted,
           v.status,v.revision current_revision,v.offer_id,v.place_id
    FROM review_reports rr JOIN reviews v ON v.id=rr.review_id
    LEFT JOIN menu_offers o ON o.id=v.offer_id LEFT JOIN menu_windows w ON w.id=o.window_id
    JOIN menu_places p ON p.id=coalesce(v.place_id,w.place_id)
    WHERE p.campus=?
"""


def _reports(c,q):
    _require(not q.keys()-{"campus","targetType","targetId","cursor","limit"})
    sql,args = _REPORTS,[q["campus"]]
    if "targetType" in q:
        _require(q["targetType"] in ("place","offer"))
        sql += " AND v.place_id IS NOT NULL" if q["targetType"]=="place" else " AND v.offer_id IS NOT NULL"
    if "targetId" in q:
        sql += " AND coalesce(v.place_id,v.offer_id)=?"
        args.append(_key(q["targetId"]))
    sql += """ GROUP BY rr.review_id,rr.revision,rr.reason,rr.disposition
               ORDER BY submitted DESC,rr.review_id,rr.revision DESC,rr.reason"""
    version = reviews.version(c)
    result,rows = _page(c,sql,args,q,["reports",version])
    items = []
    for row in rows:
        key,rev = row["review_id"],row["revision"]
        disposition = row["disposition"]
        if disposition is not None and disposition not in (*REVIEW_DECISIONS,"PUT","DELETE","appeal"):
            disposition = "unknown"
        category = row["reason"] if row["reason"] in ("隐私","辱骂") else "unknown"
        # Only the decision on this revision, plus a possible appeal against that decision.
        # Never serialize a review, its report author, the free-text decision or the appeal.
        decisions = [dict(revision=r[0],action=r[1] if r[1] in REVIEW_DECISIONS else "unknown",at=r[2])
                     for r in c.execute("""
            SELECT revision,action,at FROM review_decisions WHERE review_id=? AND
                (revision=? OR (revision=? AND action IN ('restore','reject') AND ?='hide'))
                ORDER BY revision""",(key,rev,rev+2,row["disposition"]))]
        items.append(dict(reviewId=key,traceId=f"{key}:{rev}",revision=rev,campus=q["campus"],
            targetType="place" if row["place_id"] else "offer",targetId=row["place_id"] or row["offer_id"],
            category=category,count=row["reports"],at=row["submitted"],status=disposition or "pending",
            reviewState=row["status"],currentRevision=row["current_revision"],decisions=decisions))
    return dict(result,items=items,rating_version=version)


def route(conn,user,method,path,body,query):
    _require(user and user["role"]=="maintainer",403,"forbidden")
    short = path.removeprefix("/v2/admin/")
    if method=="GET" and short in ("media","review-reports"):
        q = public_api.params(query)
        _require("campus" in q and not body)
        store._scope(conn,user["name"],q["campus"])
        return _media(conn,user,q) if short=="media" else _reports(conn,q)
    action = re.fullmatch(r"media/([^/]+)/actions",short)
    if method=="POST" and action:
        _require(not query)
        return _action(conn,user,action[1],body)
    raise Problem(404,"unknown_endpoint")
