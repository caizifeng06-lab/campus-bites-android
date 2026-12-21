"""Voluntary student groups. No group operation changes review permissions."""
import json
import re
import time
import uuid
from urllib.parse import parse_qsl

if __package__:
    from . import catalog_store as store, policy
else:
    import catalog_store as store, policy

SCHEMA = """
CREATE TABLE IF NOT EXISTS menu_groups (
  id TEXT PRIMARY KEY, campus TEXT NOT NULL, name TEXT NOT NULL,
  founder TEXT NOT NULL REFERENCES users(uid), revision INTEGER NOT NULL CHECK(revision>0),
  UNIQUE(campus,name)
);
CREATE TABLE IF NOT EXISTS menu_members (
  group_id TEXT REFERENCES menu_groups, uid TEXT REFERENCES users(uid),
  PRIMARY KEY(group_id,uid)
);
CREATE INDEX IF NOT EXISTS menu_members_by_uid ON menu_members(uid,group_id);
CREATE TABLE IF NOT EXISTS menu_group_requests (
  uid TEXT REFERENCES users(uid), request_id TEXT NOT NULL, request TEXT NOT NULL,
  group_id TEXT NOT NULL REFERENCES menu_groups, at INTEGER NOT NULL,
  PRIMARY KEY(uid,request_id)
);
CREATE TABLE IF NOT EXISTS menu_change_reads (
  change_id TEXT PRIMARY KEY REFERENCES menu_changes(id), at INTEGER NOT NULL
);
"""
GROUPS = "/v2/groups"
DECIDED = ("已采纳","已驳回","版本冲突")
CONTACT = re.compile(r"微信|薇信|微讯|加微|联系|电话|手机|邮箱|扣扣|企鹅|群号|加群|号码|"
                     r"学号|姓名|身份证|实名|管理员|官方|审核员|[零〇一二三四五六七八九壹贰叁肆伍陆柒捌玖]{3}")


def cards(conn, uid, *, campus=None, key=None):
    condition,param = ("g.id=?",key) if key else ("g.campus=?",campus)
    for row in conn.execute("""SELECT g.id,g.name,g.campus,g.revision,
          (SELECT COUNT(*) FROM menu_members WHERE group_id=g.id) members,
          EXISTS(SELECT 1 FROM menu_members WHERE group_id=g.id AND uid=?) joined,
          g.founder=? founder FROM menu_groups g WHERE """+condition+" ORDER BY g.rowid DESC",(uid,uid,param)):
        yield dict(row,joined=bool(row["joined"]),founder=bool(row["founder"] and row["joined"]))


def card(conn, uid, key):
    row = next(cards(conn,uid,key=key),None)
    if not row:
        raise store.Problem(404,"unknown_group")
    return row


def membership(conn, user, key, campus):
    row = conn.execute("""SELECT g.name FROM menu_groups g JOIN menu_members m ON m.group_id=g.id
            WHERE g.id=? AND m.uid=? AND g.campus=?""",(key,user["uid"],campus)).fetchone()
    if user["role"]!="student" or not row:
        raise store.Problem(403,"group_forbidden")
    return dict(groupId=key,groupName=row["name"])


def flags(item, mine, seen):
    return dict(canWithdraw=mine and item["result"]=="待审核",
                unread=mine and item["result"] in DECIDED and not seen)


def progress(item, mine, seen):
    # Only approved public text may appear in peer progress. Never return
    # proposed free text, evidence, profile fields or reviewer notes to peers.
    old = item["old"]
    if not old and item["result"]=="已采纳":
        old = item["item"]
    if mine:
        old = item["item"]
    public = old or dict(name="新增菜品",place="",stall="")
    source = item["item"]
    return dict(id=item["id"],campus=source["campus"],period=source["period"],
                checked=(source["checked"] if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",source["checked"]) else ""),
                name=public["name"],place=public["place"],stall=public["stall"],
                groupId=item.get("groupId",""),groupName=item.get("groupName",""),
                operation=item["operation"],result=item["result"],at=item["at"],reviewed=item["reviewed"],
                mine=mine,**flags(item,mine,seen))


def browse(conn, user, query):
    try:
        pairs = parse_qsl(query,strict_parsing=True,keep_blank_values=True,max_num_fields=1,errors="strict")
    except ValueError:
        raise store.Problem(400,"bad_query") from None
    if not pairs or pairs[0][0]!="campus" or pairs[0][1] not in policy.get(conn)["campuses"]:
        raise store.Problem(400,"bad_query")
    campus = pairs[0][1]
    uid = user["uid"]
    if user["role"]=="maintainer":
        store._scope(conn,user["name"],campus)
    groups = list(cards(conn,uid,campus=campus))
    # The original author can always track a submission even after leaving.
    changes = [progress(json.loads(record),owner==user["name"],seen) for owner,record,seen in conn.execute("""
        SELECT owner,record,r.change_id FROM menu_changes c LEFT JOIN menu_change_reads r ON r.change_id=c.id
        WHERE campus=? AND json_type(record,'$.groupId')='text' AND
        (owner=? OR json_extract(record,'$.groupId') IN
          (SELECT group_id FROM menu_members WHERE uid=?))
        ORDER BY c.rowid DESC""",(campus,user["name"],uid))]
    return dict(campus=campus,items=groups,changes=changes,unread=sum(c["unread"] for c in changes))


def handle(conn, user, method, path, body, query):
    if method=="GET" and path==GROUPS:
        return browse(conn,user,query)
    match = re.fullmatch(r"/v2/groups/([0-9a-f-]{36})/(join|leave)",path)
    if method!="POST" or (path!=GROUPS and not match):
        raise store.Problem(404,"unknown_endpoint")
    if user["role"]!="student":
        raise store.Problem(403,"group_forbidden")
    fields = {"requestId","baseRevision"} if match else {"requestId","campus","name"}
    if query or set(body)!=fields:
        raise store.Problem(400,"bad_group")
    uid = user["uid"]
    request_id = store.identifier(body["requestId"])
    if match:
        key,action = store.identifier(match[1]),match[2]
        base = body["baseRevision"]
        if type(base) is not int or not 1 <= base <= 2**63-1:
            raise store.Problem(400,"bad_group")
    else:
        campus,name = body["campus"],body["name"]
        if (campus not in policy.get(conn)["campuses"] or not isinstance(name,str)
                or not re.fullmatch(r"[\u4e00-\u9fff]{2,12}",name) or CONTACT.search(name)):
            raise store.Problem(400,"bad_group")
    request = store.dump([path,body])
    prior = conn.execute("SELECT request,group_id FROM menu_group_requests WHERE uid=? AND request_id=?",
                         (uid,request_id)).fetchone()
    if prior:
        if prior["request"]!=request:
            raise store.Problem(409,"request_id_reused")
        return dict(group=card(conn,uid,prior["group_id"]),replay=True)
    if not match:
        if conn.execute("SELECT 1 FROM menu_groups WHERE campus=? AND name=?",(campus,name)).fetchone():
            raise store.Problem(409,"group_exists")
        key = str(uuid.uuid4())
        conn.execute("INSERT INTO menu_groups VALUES(?,?,?,?,1)",(key,campus,name,uid))
        conn.execute("INSERT INTO menu_members VALUES(?,?)",(key,uid))
    else:
        current = card(conn,uid,key)
        if current["campus"] not in policy.get(conn)["campuses"]:
            raise store.Problem(403,"group_forbidden")
        if current["revision"]!=base or current["joined"]==(action=="join") or base==2**63-1:
            raise store.Problem(409,"changed",revision=current["revision"])
        if action=="join":
            conn.execute("INSERT INTO menu_members VALUES(?,?)",(key,uid))
        else:
            conn.execute("DELETE FROM menu_members WHERE group_id=? AND uid=?",(key,uid))
        conn.execute("UPDATE menu_groups SET revision=revision+1 WHERE id=?",(key,))
    conn.execute("INSERT INTO menu_group_requests VALUES(?,?,?,?,?)",
                 (uid,request_id,request,key,time.time_ns()//1_000_000))
    return dict(group=card(conn,uid,key),replay=False)


def acknowledge(conn, user, key, action, body):
    if body:
        raise store.Problem(400,"bad_change")
    row = conn.execute("SELECT record FROM menu_changes WHERE id=? AND owner=?",
                       (key,user["name"])).fetchone()
    if not row:
        raise store.Problem(404,"unknown_change")
    item = json.loads(row["record"])
    now = time.time_ns()//1_000_000
    if action=="withdraw":
        if item["result"]=="待审核":
            item.update(result="已撤回",withdrawnAt=now)
            conn.execute("UPDATE menu_changes SET record=? WHERE id=?",(store.dump(item),key))
        elif item["result"]!="已撤回":
            raise store.Problem(409,"already_reviewed")
    else:
        if item["result"] not in DECIDED:
            raise store.Problem(409,"not_reviewed")
        conn.execute("INSERT OR IGNORE INTO menu_change_reads VALUES(?,?)",(key,now))
    return dict(id=key,result=item["result"],**flags(item,True,True))
