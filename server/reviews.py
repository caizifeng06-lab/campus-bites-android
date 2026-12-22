"""Public branch and offer reviews. Mutations run under BEGIN IMMEDIATE."""
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import re
import uuid

if __package__:
    from . import catalog_store as store, policy, public_api
else:
    import catalog_store as store, policy, public_api

Problem = store.Problem
SCHEMA = """
CREATE TABLE IF NOT EXISTS review_head (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), version INTEGER NOT NULL
);
INSERT OR IGNORE INTO review_head VALUES(1,1);
CREATE TABLE IF NOT EXISTS reviews (
    id TEXT PRIMARY KEY, author TEXT NOT NULL REFERENCES users(uid),
    place_id TEXT REFERENCES menu_places,
    stars INTEGER CHECK(stars BETWEEN 1 AND 5), tags TEXT NOT NULL, comment TEXT NOT NULL,
    self_reported INTEGER NOT NULL, status TEXT NOT NULL
        CHECK(status IN ('visible','pending','withdrawn','hidden','appealed')),
    revision INTEGER NOT NULL, at INTEGER NOT NULL, created INTEGER NOT NULL,
    updated INTEGER NOT NULL, reason TEXT NOT NULL, appeal TEXT NOT NULL DEFAULT '',
    moderator TEXT REFERENCES users(uid), withdrawn INTEGER,
    offer_id TEXT REFERENCES menu_offers,
    CHECK((place_id IS NULL) <> (offer_id IS NULL)),
    UNIQUE(author,place_id), UNIQUE(author,offer_id)
);
CREATE INDEX IF NOT EXISTS reviews_place ON reviews(place_id,status,updated);
CREATE TABLE IF NOT EXISTS review_revisions (
    review_id TEXT REFERENCES reviews, revision INTEGER NOT NULL, state TEXT NOT NULL, at INTEGER NOT NULL,
    PRIMARY KEY(review_id,revision)
);
CREATE TABLE IF NOT EXISTS review_reports (
    review_id TEXT REFERENCES reviews, revision INTEGER NOT NULL, actor TEXT REFERENCES users(uid),
    reason TEXT NOT NULL, at INTEGER NOT NULL, disposition TEXT,
    PRIMARY KEY(review_id,revision,actor)
);
CREATE TABLE IF NOT EXISTS review_decisions (
    review_id TEXT REFERENCES reviews, revision INTEGER NOT NULL, actor TEXT REFERENCES users(uid),
    action TEXT NOT NULL, reason TEXT NOT NULL, at INTEGER NOT NULL,
    PRIMARY KEY(review_id,revision)
);
CREATE TABLE IF NOT EXISTS review_requests (
    actor TEXT REFERENCES users(uid), request_id TEXT NOT NULL, digest BLOB NOT NULL,
    review_id TEXT REFERENCES reviews, revision INTEGER NOT NULL, at INTEGER NOT NULL,
    PRIMARY KEY(actor,request_id)
);
CREATE INDEX IF NOT EXISTS review_rate ON review_requests(actor,at);
"""
PROS = ("出品稳定","环境好","服务好","出餐快","价格实惠","干净整洁")
CONS = ("出品不稳","环境嘈杂","服务待改进","出餐慢","价格偏高","卫生待改进")
TAGS = PROS+CONS
OFFER_PROS = ("味道好","少油","辣度合适","分量足","性价比高","口感好")
OFFER_CONS = ("味道偏淡","偏油","偏辣","偏咸","分量少","性价比低")
LABELS = {"place":TAGS,"offer":OFFER_PROS+OFFER_CONS}
TARGET_COLUMN = {"place":"place_id","offer":"offer_id"}
MAX_REVISION = 2**63-1


def migrate_targets(conn):
    """Upgrade the US25 parent in-place, preserving every dependent audit and request row."""
    if not conn.in_transaction:
        raise RuntimeError("Review upgrade requires a transaction")
    columns = [r[1] for r in conn.execute("PRAGMA table_info(reviews)")]
    if "offer_id" not in columns:
        if columns!="id author place_id stars tags comment self_reported status revision at created updated reason appeal moderator withdrawn".split():
            raise RuntimeError("Unexpected legacy review schema")
        extra = [row[0] for row in conn.execute("""SELECT sql FROM sqlite_master
                 WHERE tbl_name='reviews' AND type IN ('index','trigger') AND sql IS NOT NULL""")]
        ddl = SCHEMA[SCHEMA.index("CREATE TABLE IF NOT EXISTS reviews ("):].split(";",1)[0]
        conn.execute(ddl.replace("IF NOT EXISTS reviews (","reviews_us26 (",1))
        conn.execute("INSERT INTO reviews_us26 SELECT *,NULL FROM reviews")
        # Keep foreign_keys ON. During the drop/rename pair the FK parent is
        # briefly absent. Check every reference before ending that deferral.
        conn.execute("PRAGMA defer_foreign_keys=ON")
        conn.execute("DROP TABLE reviews")
        conn.execute("ALTER TABLE reviews_us26 RENAME TO reviews")
        for statement in extra:
            conn.execute(statement)
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Inconsistent review upgrade")
        conn.execute("PRAGMA defer_foreign_keys=OFF")
    conn.execute("CREATE INDEX IF NOT EXISTS reviews_offer ON reviews(offer_id,status,updated)")


def version(conn):
    return conn.execute("SELECT version FROM review_head WHERE singleton=1").fetchone()[0]


def _target(conn,kind,key):
    if kind=="offer":
        row = conn.execute("""SELECT o.id,d.name,p.campus,p.id placeId,p.name place,w.stall,
            w.id windowId,o.spec,json_extract(o.seed,'$.kind') origin
            FROM menu_offers o JOIN menu_dishes d ON d.id=o.dish_id
            JOIN menu_windows w ON w.id=o.window_id JOIN menu_places p ON p.id=w.place_id
            WHERE o.id=?""",(key,)).fetchone()
        if not row:
            raise Problem(404,"unknown_target")
        target = dict(row,kind=kind)
        if target.pop("origin")!="校内" or not row["stall"] or store.AMBIGUOUS.search(row["stall"]):
            target["windowId"] = None
        return target
    if kind!="place":
        raise Problem(404,"unknown_target")
    row = conn.execute("SELECT id,campus,name FROM menu_places WHERE id=?",(key,)).fetchone()
    if not row:
        raise Problem(404,"unknown_target")
    return dict(row,kind=kind)


def _average(stars,count):
    return float((Decimal(stars)/count).quantize(Decimal("0.1"),rounding=ROUND_HALF_UP))


def _aggregate(rows,cfg,now):
    count = len(rows)
    minimum = cfg.get("reviewMinCount",5)
    summary = dict(count=count,average=None,distribution=[],sample="样本少" if count else "暂无评分",
                   tags=[],trend=None)
    if count<minimum:
        return summary
    days = cfg.get("reviewTrendDays",30)
    window = days*86400000
    recent,previous = [],[]
    labels,distribution = Counter(),Counter()
    for row in rows:
        stars = row["stars"]
        distribution[stars] += 1
        labels.update(json.loads(row["tags"]))
        age = now-row["at"]
        if 0<=age<window:
            recent.append(stars)
        elif window<=age<2*window:
            previous.append(stars)
    if min(len(recent),len(previous))>=minimum:
        summary["trend"] = dict(days=days,recent=_average(sum(recent),len(recent)),
                                previous=_average(sum(previous),len(previous)),
                                recentCount=len(recent),previousCount=len(previous))
    summary.update(average=_average(sum(r["stars"] for r in rows),count),sample="充足",
                   distribution=[distribution[i] for i in range(1,6)],
                   tags=[dict(name=t,count=labels[t],total=count,kind="优点" if t in PROS+OFFER_PROS else "不足")
                         for t in sorted(labels,key=lambda t:(-labels[t],t))])
    return summary


def _rows(conn,kind,ids):
    if kind not in TARGET_COLUMN:
        raise Problem(404,"unknown_target")
    ids = list(dict.fromkeys(ids))
    sites,rows = {},defaultdict(list)
    for offset in range(0,len(ids),400):
        keys = ids[offset:offset+400]
        sql = ("""SELECT p.id,p.campus,r.stars,r.tags,r.at FROM menu_places p
                  LEFT JOIN reviews r ON r.place_id=p.id AND r.status='visible'
                  WHERE p.id IN (""" if kind=="place" else
               """SELECT o.id,p.campus,r.stars,r.tags,r.at FROM menu_offers o
                  JOIN menu_windows w ON w.id=o.window_id JOIN menu_places p ON p.id=w.place_id
                  LEFT JOIN reviews r ON r.offer_id=o.id AND r.status='visible'
                  WHERE o.id IN (""")+",".join("?" for _ in keys)+")"
        for row in conn.execute(sql,keys):
            sites[row["id"]] = row["campus"]
            if row["stars"] is not None:
                rows[row["id"]].append(row)
    return sites,rows


def _branch_codes(conn,sites):
    """Compare all campus siblings, even when only one is on this page."""
    codes = {}
    for campus in set(sites.values()):
        groups = defaultdict(list)
        for key,name in conn.execute("SELECT id,name FROM menu_places WHERE campus=?",(campus,)):
            groups[store.normalized(name)].append(key)
        for siblings in groups.values():
            if len(siblings)<2 or not any(key in sites for key in siblings):
                continue
            raw = {k:k.replace("-","").upper() for k in siblings}
            for width in range(6,33):
                if len({value[-width:] for value in raw.values()})==len(siblings):
                    codes.update({key:value[-width:] for key,value in raw.items() if key in sites})
                    break
    return codes


def _branch_hint(conn,target,code):
    if not code:
        return ""
    label = "分店编号 "+code
    pid,campus = target["id"],target["campus"]
    day,period = policy.today(conn,campus),policy.current_period(conn,campus)
    candidates = conn.execute("""SELECT o.id FROM menu_windows w JOIN menu_offers o ON o.window_id=w.id
             JOIN menu_checks c ON c.offer_id=o.id AND c.epoch=w.epoch
             WHERE w.place_id=? AND w.state='' AND c.status='供应' AND c.day=? AND c.period=?
             ORDER BY w.stall,o.id""",(pid,day,period))
    windows = []
    for offer, in candidates:
        item = next(store.select_items(conn,campus,day,period,offer),None)
        if (item and item["windowId"] and item["status"]=="供应" and
                item["supplyState"]=="verified" and item["stall"] not in windows):
            windows.append(item["stall"])
            if len(windows)==2:
                break
    if windows:
        return "窗口 "+"、".join(windows)+" · "+label
    dishes = [name for name, in conn.execute("""SELECT DISTINCT d.name FROM menu_windows w
               JOIN menu_offers o ON o.window_id=w.id JOIN menu_dishes d ON d.id=o.dish_id
               LEFT JOIN menu_retired r ON r.offer_id=o.id
               WHERE w.place_id=? AND r.offer_id IS NULL ORDER BY d.name LIMIT 2""",(pid,))]
    return "目录菜品 "+"、".join(dishes)+" · "+label if dishes else label


def summaries(conn,kind,ids):
    sites,rows = _rows(conn,kind,ids)
    configs = {site:policy.get(conn,site) for site in set(sites.values())}
    now = policy.now()*1000
    result = {key:_aggregate(rows[key],configs[site],now) for key,site in sites.items()}
    if kind=="place":
        for key,code in _branch_codes(conn,sites).items():
            result[key]["branchCode"] = code
    return result


def summary(conn,kind,target_id):
    result = summaries(conn,kind,[target_id])
    if target_id not in result:
        raise Problem(404,"unknown_target")
    return result[target_id]


def deviations(conn,kind,ids):
    """Internal only. Neutral until the target meets the campus sample threshold."""
    sites,rows = _rows(conn,kind,ids)
    if not sites:
        return {}
    source = ("JOIN menu_places p ON p.id=r.place_id" if kind=="place" else
              """JOIN menu_offers o ON o.id=r.offer_id JOIN menu_windows w ON w.id=o.window_id
                 JOIN menu_places p ON p.id=w.place_id""")
    priors = dict(conn.execute("SELECT p.campus,avg(r.stars) FROM reviews r "+source+
                               " WHERE r.status='visible' GROUP BY p.campus"))
    configs = {site:policy.get(conn,site) for site in set(sites.values())}
    result = {}
    for key,site in sites.items():
        cfg,mu,n = configs[site],priors.get(site),len(rows[key])
        m = cfg.get("reviewPriorWeight",10)
        result[key] = ((sum(r["stars"] for r in rows[key])+m*mu)/(n+m)-mu
                       if mu is not None and n>=cfg.get("reviewMinCount",5) else 0.0)
    return result

def _need(valid,code="bad_review"):
    if not valid:
        raise Problem(400,code)


def _text(value,code,required=False):
    _need(type(value) is str and len(value)<=120 and value.replace("\n"," ").isprintable() and
          not re.search(r"[<>]|https?://",value,re.I) and (not required or value.strip()),code)
    return value.strip()


def _id(value):
    _need(type(value) is str and re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}",value))
    return value


def _owner(row,user):
    return bool(user and row["author"]==user["uid"])


def _entry(row,user,*,private=False):
    mine = _owner(row,user)
    item = dict(id=row["id"],revision=row["revision"],stars=row["stars"],tags=json.loads(row["tags"]),
                comment=row["comment"],selfReported=bool(row["self_reported"]),at=row["at"],
                status=row["status"],mine=mine,canReport=False)
    if private:
        item.update(canEdit=row["status"]!="appealed",reason=row["reason"],
                    canAppeal=row["status"]=="hidden" and not row["appeal"])
    return item


def _page(params,salt):
    limit = params.get("limit","20")
    _need(re.fullmatch(r"[1-9][0-9]?",limit) and int(limit)<=50,"bad_query")
    stamp = hashlib.sha256(store.dump([salt,limit]).encode()).hexdigest()[:24]
    offset = 0
    if "cursor" in params:
        prefix,_,value = params["cursor"].partition(".")
        if prefix!=stamp or not re.fullmatch(r"[1-9][0-9]{0,9}",value):
            raise Problem(409,"stale_cursor")
        offset = int(value)
    return offset,int(limit),stamp


def _offer_hint(conn,target):
    place = dict(id=target["placeId"],campus=target["campus"])
    code = _branch_codes(conn,{place["id"]:place["campus"]}).get(place["id"])
    return _branch_hint(conn,place,code)


# SQLite's one-argument trim only removes ASCII spaces. Earlier imports may
# contain additional whitespace even though writes now use str.strip().
_WHITESPACE = " \t\n\r\v\f\x1c\x1d\x1e\x1f\x85\xa0\u1680\u2028\u2029\u202f\u205f\u3000" + \
              "".join(chr(n) for n in range(0x2000,0x200b))


def _read(conn,user,target,params):
    _need(not params.keys()-{"sort","cursor","limit","hasText","preview"},"bad_query")
    _need(all(params.get(k,"false") in ("true","false") for k in ("hasText","preview")),"bad_query")
    preview = params.get("preview")=="true"
    has_text = params.get("hasText","true" if preview else "false")=="true"
    if preview:
        _need(has_text and params.get("limit","1")=="1" and "cursor" not in params,"bad_query")
        params = dict(params,limit="1")
    sort = params.get("sort","recent")
    orders = {"low":"stars ASC,","recent":"","related":"(comment<>'') DESC,self_reported DESC,length(tags) DESC,"}
    _need(sort in orders,"bad_query")
    key = target["id"]
    _,meta = public_api.context(conn,target["campus"])
    epoch = version(conn)
    totals = summary(conn,target["kind"],key)
    column = TARGET_COLUMN[target["kind"]]
    target["branchHint"] = (_offer_hint(conn,target) if target["kind"]=="offer"
                            else _branch_hint(conn,target,totals.get("branchCode")))
    uid = user["uid"] if user else None
    offset,limit,stamp = _page(params,[target,sort,has_text,preview,uid,epoch,meta["config_version"],totals["trend"]])
    # Keep the aggregate for all visible ratings. Apply list constraints in
    # the query, before LIMIT, so a page of star-only entries cannot hide text.
    conditions = [f"r.{column}=?", "r.status='visible'"]
    args = [uid,key]
    if has_text:
        conditions.append("trim(r.comment,?)<>''")
        args.append(_WHITESPACE)
    if preview and uid is not None:
        conditions.append("r.author<>?")
        args.append(uid)
    rows = conn.execute(f"""SELECT r.*, EXISTS(SELECT 1 FROM review_reports p
        WHERE p.review_id=r.id AND p.actor=? AND p.revision=r.revision) reported
        FROM reviews r WHERE {' AND '.join(conditions)} ORDER BY """+orders[sort]+
        "at DESC,updated DESC,id LIMIT ? OFFSET ?",(*args,limit if preview else limit+1,offset)).fetchall()
    items = []
    for row in rows[:limit]:
        item = _entry(row,user)
        item["canReport"] = bool(user and user["role"]=="student" and not item["mine"] and not row["reported"])
        items.append(item)
    mine = conn.execute(f"SELECT * FROM reviews WHERE {column}=? AND author=?",(key,uid)).fetchone() if uid else None
    return dict(meta,target=target,summary=totals,items=items,sort=sort,hasText=has_text,preview=preview,
                mineVisible=bool(mine and mine["status"]=="visible"),
                mine=_entry(mine,user,private=True) if mine and not preview else None,tags=list(LABELS[target["kind"]]),
                next=f"{stamp}.{offset+limit}" if len(rows)>limit else "",rating_version=epoch)


def _interested(conn,row,user):
    # A reporter who becomes a maintainer must not decide their own case or
    # its appeal, even when the original report is already closed.
    return (_owner(row,user) or (row["status"]=="appealed" and row["moderator"]==user["uid"])
            or conn.execute("SELECT 1 FROM review_reports WHERE review_id=? AND actor=? LIMIT 1",
                            (row["id"],user["uid"])).fetchone() is not None)


def _actions(conn,row,user):
    if _interested(conn,row,user):
        return [],""
    if row["status"]=="appealed":
        return ["restore","reject"],row["reason"]
    if row["status"]=="pending":
        return ["approve","hide"],row["reason"]
    if row["status"]=="visible":
        reasons = [r[0] for r in conn.execute("""SELECT DISTINCT reason FROM review_reports
            WHERE review_id=? AND revision=? AND disposition IS NULL ORDER BY reason""",
            (row["id"],row["revision"]))]
        if reasons:
            return (["dismiss","hide"] if row["comment"] else ["dismiss"]),"、".join(reasons)
    return [],""


def _queue(conn,user,params):
    _need(not params.keys()-{"campus","limit","cursor"} and "campus" in params,"bad_query")
    campus = params["campus"]
    store._scope(conn,user["name"],campus)
    epoch = version(conn)
    offset,limit,stamp = _page(params,["queue",campus,user["uid"],epoch])
    rows = conn.execute("""SELECT r.*,p.name target_name FROM reviews r
           LEFT JOIN menu_offers o ON o.id=r.offer_id LEFT JOIN menu_windows w ON w.id=o.window_id
           JOIN menu_places p ON p.id=coalesce(r.place_id,w.place_id)
           WHERE p.campus=? AND (r.status IN ('pending','appealed') OR EXISTS (SELECT 1 FROM review_reports b
           WHERE b.review_id=r.id AND b.disposition IS NULL)) ORDER BY r.updated,r.id""",(campus,))
    items = []
    skip = offset
    for row in rows:
        actions,reason = _actions(conn,row,user)
        if not actions:
            continue
        if skip:
            skip -= 1
            continue
        if row["offer_id"]:
            target = _target(conn,"offer",row["offer_id"])
        else:
            target = dict(kind="place",id=row["place_id"],name=row["target_name"],campus=campus)
        items.append(dict(_entry(row,user),target=target,actions=actions,reason=reason,appeal=row["appeal"]))
        if len(items)>limit:
            break
    # Match the phone's public branch hint even if the sibling is on another
    # page. Calculate it once per branch for this authorized page only.
    page = items[:limit]
    targets = [item["target"] for item in page]
    places = {t.get("placeId", t["id"]): campus for t in targets}
    hints = {pid: _branch_hint(conn, dict(id=pid, campus=campus), code)
             for pid, code in _branch_codes(conn, places).items()}
    for target in targets:
        target["branchHint"] = hints.get(target.get("placeId", target["id"]), "")
    return dict(campus=campus,items=page,rating_version=epoch,
                next=f"{stamp}.{offset+limit}" if len(items)>limit else "")


def _mine(conn,user,params):
    if user["role"]!="student":
        raise Problem(403,"forbidden")
    campus,kind = params.get("campus"),params.get("kind")
    _need(not params.keys()-{"campus","kind","limit","cursor"} and
          campus in policy.get(conn)["campuses"] and (kind is None or kind in TARGET_COLUMN),"bad_query")
    epoch = version(conn)
    offset,limit,stamp = _page(params,["mine",user["uid"],campus,kind,epoch,store.current(conn)])
    only_kind = " AND r."+TARGET_COLUMN[kind]+" IS NOT NULL" if kind else ""
    rows = conn.execute("""SELECT r.*,p.id pid,p.name place FROM reviews r
         LEFT JOIN menu_offers o ON o.id=r.offer_id LEFT JOIN menu_windows w ON w.id=o.window_id
         JOIN menu_places p ON p.id=coalesce(r.place_id,w.place_id)
         WHERE r.author=? AND p.campus=? AND r.status<>'withdrawn'"""+only_kind+
         " ORDER BY r.updated DESC,r.id LIMIT ? OFFSET ?",(user["uid"],campus,limit+1,offset)).fetchall()
    codes = _branch_codes(conn,{r["pid"]:campus for r in rows[:limit]})
    hints,items = {},[]
    for row in rows[:limit]:
        pid = row["pid"]
        place = dict(kind="place",id=pid,name=row["place"],campus=campus)
        if pid not in hints:
            hints[pid] = _branch_hint(conn,place,codes.get(pid))
        target = _target(conn,"offer",row["offer_id"]) if row["offer_id"] else place
        target["branchHint"] = hints[pid]
        items.append(dict(_entry(row,user,private=True),target=target))
    return dict(campus=campus,items=items,rating_version=epoch,
                next=f"{stamp}.{offset+limit}" if len(rows)>limit else "")


def _rate(conn,uid,now,cfg):
    count,first = conn.execute("SELECT count(*),min(at) FROM review_requests WHERE actor=? AND at>?",
                               (uid,now-60000)).fetchone()
    if count>=cfg.get("reviewRateLimit",10):
        raise Problem(429,"try_later",retryAfter=max(1,(first+60000-now+999)//1000))


def _self_reported(conn,uid,target,meal_id):
    column = "o.id" if target["kind"]=="offer" else "w.place_id"
    if not isinstance(meal_id,str) or not conn.execute(f"""SELECT 1 FROM meals m
            JOIN menu_offers o ON o.id=m.offer JOIN menu_windows w ON w.id=o.window_id
            WHERE m.uid=? AND m.id=? AND {column}=? AND m.source NOT IN ('手填','手动录入','粘贴')""",
            (uid,meal_id,target["id"])).fetchone():
        raise Problem(404,"unknown_meal")
    return True


def _burst(conn,target,row,now,cfg):
    # An anomaly remains held across edits, withdrawals, restarts and the
    # passage of time until a scoped reviewer has actually processed it.
    if row and conn.execute("""SELECT 1 FROM review_revisions v WHERE v.review_id=?
           AND json_extract(v.state,'$.status')='pending' AND json_extract(v.state,'$.reason')='异常增量'
           AND NOT EXISTS(SELECT 1 FROM review_decisions d
                          WHERE d.review_id=v.review_id AND d.revision>=v.revision) LIMIT 1""",
           (row["id"],)).fetchone():
        return True
    if row and row["status"]!="withdrawn":
        return False
    column = TARGET_COLUMN[target["kind"]]
    return conn.execute(f"SELECT count(*) FROM reviews WHERE {column}=? AND created>?",
                        (target["id"],now-60000)).fetchone()[0]>=cfg.get("reviewBurstLimit",20)


def _edit(conn,uid,target,row,method,data,cfg,now,epoch):
    column = TARGET_COLUMN[target["kind"]]
    if method=="DELETE":
        _need(not data)
        if not row or row["status"]=="withdrawn":
            raise Problem(409,"invalid_state")
        conn.execute("""UPDATE reviews SET status='withdrawn',stars=NULL,tags='[]',comment='',
             self_reported=0,withdrawn=?,reason='',appeal='',revision=revision+1,updated=?
             WHERE id=?""",(now,epoch,row["id"]))
        return row["id"]
    _need(not data.keys()-{"stars","tags","comment","mealId"})
    stars,tags = data.get("stars"),data.get("tags",[])
    _need(type(stars) is int and 1<=stars<=5,"bad_stars")
    _need(type(tags) is list and len(tags)<=3 and all(t in LABELS[target["kind"]] for t in tags) and
          len(tags)==len(set(tags)),"bad_tags")
    comment = _text(data.get("comment",""),"bad_comment")
    linked = "mealId" in data and _self_reported(conn,uid,target,data["mealId"])
    if row and row["status"]=="appealed":
        raise Problem(409,"invalid_state")
    reason = ""
    if _burst(conn,target,row,now,cfg):
        reason = "异常增量"
    elif re.search(r"笨蛋|傻[逼比]|蠢货|白痴|废物|辱骂",comment):
        reason = "辱骂"
    elif re.search(r"电话|微信|学号|联系方式|地址|@|(?:[0-9０-９][\s-]*){7}",comment):
        reason = "隐私"
    elif row and row["moderator"]:
        reason = "隐藏后重新提交"
    elif row and conn.execute("SELECT 1 FROM review_reports WHERE review_id=? AND disposition IS NULL",
                              (row["id"],)).fetchone():
        reason = "被举报后编辑"
    status = "pending" if reason else "visible"
    key = row["id"] if row else str(uuid.uuid4())
    conn.execute(f"""INSERT INTO reviews(id,author,{column},stars,tags,comment,self_reported,status,revision,
         at,created,updated,reason) VALUES(?,?,?,?,?,?,?,?,1,?,?,?,?)
         ON CONFLICT(author,{column}) DO UPDATE SET stars=excluded.stars,tags=excluded.tags,
         comment=excluded.comment,self_reported=excluded.self_reported,status=excluded.status,
         revision=reviews.revision+1,at=excluded.at,updated=excluded.updated,reason=excluded.reason,
         appeal='',withdrawn=NULL""",(key,uid,target["id"],stars,store.dump(tags),comment,linked,status,now,now,epoch,reason))
    return key


def _moderate(conn,user,row,action,data,now,epoch):
    key = row["id"]
    uid = user["uid"]
    if action=="report":
        _need(set(data)=={"reason"} and data["reason"] in ("隐私","辱骂"),"bad_report")
        if _owner(row,user):
            raise Problem(403,"forbidden")
        if row["status"]!="visible":
            raise Problem(409,"invalid_state")
        if not conn.execute("INSERT OR IGNORE INTO review_reports VALUES(?,?,?,?,?,NULL)",
                            (key,row["revision"],uid,data["reason"],now)).rowcount:
            raise Problem(409,"already_reported")
        return key
    if action=="appeal":
        _need(set(data)=={"reason"})
        text = _text(data["reason"],"bad_review",True)
        if row["status"]!="hidden" or row["appeal"]:
            raise Problem(409,"invalid_state")
        conn.execute("UPDATE reviews SET status='appealed',appeal=?,revision=revision+1,updated=? WHERE id=?",
                     (text,epoch,key))
        return key
    _need(set(data)=={"action","reason"})
    allowed,_ = _actions(conn,row,user)
    if data["action"] not in allowed:
        raise Problem(409,"invalid_state")
    decision = data["action"]
    reason = _text(data["reason"],"bad_review",True)
    hidden = decision in ("hide","reject")
    if hidden:
        _need(not re.search(r"低分|差评|评分低|打分低|[一二12]星",reason))
    conn.execute("INSERT INTO review_decisions VALUES(?,?,?,?,?,?)",
                 (key,row["revision"],uid,decision,reason,now))
    conn.execute("""UPDATE reviews SET status=?,reason=?,moderator=?,revision=revision+1,updated=? WHERE id=?""",
                 ("hidden" if hidden else "visible",reason if hidden else "",uid if hidden else None,epoch,key))
    return key

def _reply(row,epoch,replay):
    return dict(id=row["id"],revision=row["revision"],status=row["status"],replay=replay,rating_version=epoch)


def handle(conn,user,method,path,body,query):
    """Caller resolves the session and opens a transaction before this entry point."""
    params = public_api.params(query)
    location = re.fullmatch(r"/v2/reviews/(place|offer)/([0-9a-f-]{36})",path)
    operation = re.fullmatch(r"/v2/reviews/([0-9a-f-]{36})/(report|appeal|decide)",path)
    if not user and not (location and method=="GET"):
        raise Problem(401,"session_expired")
    if path=="/v2/reviews/queue" and method=="GET":
        return _queue(conn,user,params)
    if path=="/v2/reviews/mine" and method=="GET":
        return _mine(conn,user,params)
    if location and method in ("GET","PUT","DELETE"):
        target = _target(conn,location[1],_id(location[2]))
        if method=="GET":
            return _read(conn,user,target,params)
        action = method
        column = TARGET_COLUMN[target["kind"]]
        row = conn.execute(f"SELECT * FROM reviews WHERE author=? AND {column}=?",
                           (user["uid"],target["id"])).fetchone()
    elif operation and method=="POST":
        row = conn.execute("SELECT * FROM reviews WHERE id=?",(_id(operation[1]),)).fetchone()
        if not row:
            raise Problem(404,"unknown_review")
        target = (_target(conn,"place",row["place_id"]) if row["place_id"]
                  else _target(conn,"offer",row["offer_id"]))
        action = operation[2]
    else:
        raise Problem(404,"unknown_endpoint")
    uid = user["uid"]
    if action=="decide":
        store._scope(conn,user["name"],target["campus"])
        if _interested(conn,row,user):
            raise Problem(403,"forbidden")
    elif user["role"]!="student" or (action=="appeal" and not _owner(row,user)):
        raise Problem(403,"forbidden")
    _need(not params and type(body) is dict)
    key = _id(body.get("requestId"))
    base = body.get("baseRevision")
    _need(type(base) is int and 0<=base<MAX_REVISION)
    data = {k:v for k,v in body.items() if k not in ("requestId","baseRevision")}
    digest = hashlib.sha256(store.dump([method,path,body]).encode()).digest()
    prior = conn.execute("SELECT * FROM review_requests WHERE actor=? AND request_id=?",(uid,key)).fetchone()
    revision = row["revision"] if row else 0
    if prior:
        if prior["digest"]!=digest:
            raise Problem(409,"request_id_reused")
        if not row or prior["review_id"]!=row["id"] or prior["revision"]!=revision:
            raise Problem(409,"changed")
        return _reply(row,version(conn),True)
    if base!=revision:
        raise Problem(409,"changed")
    now,epoch = policy.now()*1000,version(conn)+1
    cfg = policy.get(conn,target["campus"])
    _rate(conn,uid,now,cfg)
    if location:
        rid = _edit(conn,uid,target,row,method,data,cfg,now,epoch)
    else:
        rid = _moderate(conn,user,row,action,data,now,epoch)
    saved = conn.execute("SELECT * FROM reviews WHERE id=?",(rid,)).fetchone()
    if action!="report":
        conn.execute("""UPDATE review_reports SET disposition=? WHERE review_id=? AND disposition IS NULL""",
                     (data.get("action",action),rid))
        state = {k:saved[k] for k in ("stars","tags","comment","status","reason","appeal","self_reported")}
        conn.execute("INSERT INTO review_revisions VALUES(?,?,?,?)",(rid,saved["revision"],store.dump(state),now))
    conn.execute("UPDATE review_head SET version=? WHERE singleton=1",(epoch,))
    conn.execute("INSERT INTO review_requests VALUES(?,?,?,?,?,?)",(uid,key,digest,rid,saved["revision"],now))
    return _reply(saved,epoch,False)
