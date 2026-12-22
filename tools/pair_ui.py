"""PAIR-01, PAIR-02 and D-PAIR-01 on two concurrent, separately installed Android clients."""
from contextlib import closing, contextmanager
from datetime import date, timedelta
import gzip
import json
import time
from uuid import uuid4

from client_lab import find, findtap, launch, login, requests, server, settled, PACKAGE
from lab import adb
from entry_ui import _logout, _visible
from journal_ui import _fixture, _state
from test_ranking import SCOPE, uid
from test_support import NOON
import catalog_store as store
import media
import policy
import public_api
import reviews

PAIR_VERSIONS=(*public_api.PINS,'rating_version')

TARGET = uid(3)
NAME = "宫保鸡丁饭"
SITE = SCOPE["campus"]
STUDENT = dict(name="studenta",role="student")
REVIEWER = dict(name="reviewer",role="maintainer")
AUTHOR = dict(name="rankauthor",role="maintainer")
NOTE = "隔离双端 · 午餐价格复核"
NOTICE = "午餐新档位已开放"


@contextmanager
def transaction(db):
    with closing(server.connect(db)) as c,c:
        c.execute("BEGIN IMMEDIATE")
        yield c


def rejected(code, fn, *args):
    try:
        fn(*args)
    except store.Problem as err:
        assert err.status == code, (err.status,code)
    else:
        raise AssertionError(f"{fn.__name__} should fail with {code}")


def row(c, key=TARGET):
    return next(store.select_items(c, **SCOPE, uid=key))


def propose(c, actor, action, proof):
    item = dict(row(c),checked=SCOPE["day"],period=SCOPE["period"],
                price=13,tags=["香辣","家常"],knownFree=[])
    body = dict(id=str(uuid4()),operation=action,item=item,proof=proof)
    rec = store.create(c,actor,body)
    assert rec["result"]=="待审核"
    return rec["id"]


def publish(db, action, *, self_check=False):
    with transaction(db) as c:
        prior=store.current(c)
        author=REVIEWER if self_check else STUDENT
        key=propose(c,author,action,"双端核实 · "+action)
        vote=dict(ok=True,reason="隔离核对")
        rejected(403,store.review,c,STUDENT,key,vote)
        if self_check:
            rejected(403,store.review,c,REVIEWER,key,vote)
            mine=next(x for x in store.changes(c,"GET","/v1/changes",REVIEWER,{})["items"] if x["id"]==key)
            assert mine["mine"] and not mine["canReview"]
        assert store.current(c)==prior
        reviewer=AUTHOR if self_check else REVIEWER
        accepted=store.review(c,reviewer,key,vote)
        assert accepted["result"]=="已采纳" and store.current(c)==prior+1
        assert store.review(c,reviewer,key,vote)==accepted and store.current(c)==prior+1
        return key


def picture(db,enable):
    with transaction(db) as c:
        previous=media.lookup(c,TARGET)
        assert bool(previous)!=enable
        # Use only a licensed photo of the matching dish, as a same-dish reference.
        matched=next(x["media"] for campus in policy.get(c)["campuses"]
                     for x in store.select_items(c,campus,SCOPE["day"],SCOPE["period"])
                     if x["name"]=="宫保鸡丁" and x["media"])
        base=media.version(c)
        asset=matched["asset"] if enable else None
        change=media.change(c,"reviewer",TARGET,asset,base,"双端同款图测试")
        assert change["version"]==base+1
        rejected(409,media.change,c,"reviewer",TARGET,asset,base,"旧请求重放")
        now=media.lookup(c,TARGET)
        if enable:
            assert now and now["sha256"]==matched["sha256"]
            assert media.fetch(c,now["url"])[0]=="image/jpeg"
        else:
            assert now is None
            rejected(404,media.fetch,c,previous["url"])
        return now


def change_policy(db,restore):
    with transaction(db) as c:
        cfg=policy.get(c,SITE)
        base=cfg["config_version"]
        if restore:
            version=policy.rollback(c,"reviewer",SITE,base)
        else:
            assert 13 not in cfg["budgets"]
            patch=dict(budgets=sorted(cfg["budgets"]+[13]),announcement=NOTICE)
            draft=policy.draft(c,"rankauthor",SITE,base,patch)
            assert set(policy.preview(c,"reviewer",draft)["diff"])==set(patch)
            version=policy.publish(c,"reviewer",draft)
        assert version>base
        audit=policy.history(c,"reviewer",SITE)[-1]
        assert audit["version"]==version and audit["action"]==("rollback" if restore else "publish")
        assert (13 in policy.get(c,SITE)["budgets"])!=restore
        return dict(action=audit["action"],version=version)


def compact(item):
    return dict(id=item["id"],revision=item["revision"],price=item["priceCents"],
                status=item["status"],tags=item["tags"],media=(item.get("media") or {}).get("url"))


class Observe:
    """Read only bounded fields from the service's real responses, never auth headers or form values."""
    def __init__(self):
        self.events=[]

    def __call__(self,app,env,start):
        response=app(env,start)
        path=env["PATH_INFO"]
        if path not in ("/v1/menus","/v2/directory","/v2/selection","/v2/bootstrap","/v2/offers/"+TARGET):
            return response
        payload=b"".join(response)
        reply=json.loads(gzip.decompress(payload) if payload.startswith(b"\x1f\x8b") else payload)
        if "error" not in reply:
            items=reply.get("items",[]) if "item" not in reply else [reply["item"]]
            if path=="/v2/directory" and "store" not in reply:
                items=[offer for card in items for offer in card["hits"]]
            assert all(type(reply.get(k)) is int and reply[k]>=1 for k in PAIR_VERSIONS)
            event=dict(path=path,versions=[reply[k] for k in PAIR_VERSIONS],
                       target=next((compact(x) for x in items if x["id"]==TARGET),None))
            if path=="/v2/selection":
                event.update(ids=[x["id"] for x in items],effective=reply["effective"],failures=reply["failures"])
            if path=="/v2/bootstrap":
                event.update(budgets=reply["budgets"],notice=reply["announcement"])
            self.events.append(event)
        return response

    def last(self,start=0):
        rows=[r for r in self.events[start:] if r["path"]=="/v2/selection"]
        assert rows, "Android did not request a new selection"
        return rows[-1]


def tap(u,*labels):
    for label in labels:
        findtap(u,label)


def browse(u,term=NAME):
    tap(u,"发现")
    u.wait("周边商家",20,True)
    # A prefix avoids matching the editable field itself when opening a row.
    u.field(0,term[:-1])
    u.wait(term,12,True)
    tap(u,term)
    u.wait("菜品详情",15,True)


def refresh_snapshot(u,side,label):
    # The reviewer is still in the moderation queue. Its own refresh only
    # reloads /v1/changes. Go to the meal tab to refresh the catalog itself.
    if side=="b" and label=="price":
        tap(u,"选餐")
        find(u,"本餐条件")
    tap(u,"刷新","选餐")
    find(u,"本餐条件")


def snapshot(u,side,watch,label,expected,pins,photo,cfg):
    """Serialize active actions, leaving the peer signed in and online throughout."""
    start=len(watch.events)
    http=len(requests)
    # Refresh the current surface first. Navigating through a stale home page
    # before refresh can legitimately attempt the just-withdrawn URL (404).
    refresh_snapshot(u,side,label)
    selection=watch.last(start)
    active=expected["status"]=="供应"
    assert (TARGET in selection["ids"])==active,(label,side,selection)
    if active:
        assert selection["target"]==expected,(label,selection["target"],expected)
        find(u,NAME)
    if label in ("policy","rollback"):
        if label=="policy":
            find(u,NOTICE)
            u.shot(side+"-notice")
        else:
            assert NOTICE not in _visible(u)
        tap(u,"调整条件")
        find(u,"12 元")
        if label=="policy":
            find(u,"13 元")
        else:
            assert "13 元" not in _visible(u)
        u.shot(side+"-"+label+"-budget")
        tap(u,"取消")
    browse(u)
    find(u,NAME)
    price="待核价" if expected["price"] is None else "¥"+str(expected["price"]//100)
    find(u,price)
    find(u,"份")
    for tag in expected["tags"] or ["口味待核实"]:
        find(u,tag)
    if active:
        find(u,"午餐 12:00 核实",False)
    else:
        find(u,expected["status"]+" · 参考资料",False)
        find(u,"尚未核实为本餐供应")
        assert "就吃这个" not in _visible(u)
    events=watch.events[start:]
    assert all(row["versions"]==pins for row in events), (side,events)
    for path in ("/v1/menus","/v2/directory","/v2/offers/"+TARGET):
        matches=[r["target"] for r in events if r["path"]==path and r["target"]]
        assert matches and all(r==expected for r in matches),(label,path,matches)
    boot=next(r for r in events if r["path"]=="/v2/bootstrap")
    assert boot["budgets"]==cfg["budgets"] and boot["notice"]==cfg["announcement"]
    if photo:
        credit=" · ".join(photo[k] for k in ("kind","author","license"))
        deadline=time.monotonic()+12
        while not any(n["content-desc"]==credit for n in u.nodes()):
            if time.monotonic()>deadline:
                raise AssertionError("Matched JPEG was not decoded on device "+side)
            time.sleep(.1)
        assert any(r["path"]==photo["url"] and r["status"]==200 for r in requests[http:])
    else:
        assert not any("同款参考" in s for s in _visible(u))
        assert not any(r["path"].startswith("/v2/media/"+TARGET+"/") for r in requests[http:])
    auth=any(r["auth"] and r["path"]=="/v2/selection" for r in requests[http:])
    assert auth==(side!="a" or label!="initial")
    u.shot(side+"-"+label)
    return dict(serial=u.serial,selection=selection["ids"],versions=pins,
                menuAndDetail=expected,authenticated=auth,decoded=bool(photo))


def both(clients,db,watch,label,status="供应",cents=1300,tags=("香辣","家常"),photo=None):
    with closing(server.connect(db)) as c:
        cfg,meta=public_api.context(c,SITE)
        meta["rating_version"]=reviews.version(c)
        pins=[meta[k] for k in PAIR_VERSIONS]
        expected=compact(row(c))
        assert expected["status"]==status and expected["price"]==cents and expected["tags"]==list(tags),expected
        assert expected["media"]==(photo or {}).get("url")
        assert row(c)["windowId"]==row(c,uid(5))["windowId"]
        if label in ("closed","reopened","verified","policy","rollback"):
            assert row(c,uid(5))["status"]==("窗口关闭" if label=="closed" else "待核实")
    result={side:snapshot(u,side,watch,label,expected,pins,photo,cfg) for side,u in zip("ab",clients)}
    if label!="initial":
        receipt=_state(db,"studentb")["meals"]
        assert len(receipt)==1 and receipt[0]["offer"]==TARGET and receipt[0]["priceCents"]==1200
        result["historicalCents"]=receipt[0]["priceCents"]
    return result


def confirm_stale(a,db,why):
    before=_state(db,"studenta")
    index=len(requests)
    tap(a,"记餐并反馈")
    a.wait("菜品已变更",20)
    assert before==_state(db,"studenta")
    assert not any(e["path"]=="/v2/me/meals" for e in requests[index:])
    a.shot("a-stale-"+why)


def choose(u):
    tap(u,"就吃这个")
    find(u,"本餐已选")
    find(u,"吃过了，记一餐")
    find(u,NAME)


def check_student(a):
    tap(a,"我的")
    a.wait("studenta",exact=True)
    assert "审核" not in _visible(a)
    index=len(requests)
    adb(a.serial,"shell","am","start","-W","-a","android.intent.action.VIEW",
        "-d","campusbites://open/review","-p",PACKAGE)
    a.wait("无权审核当前校区")
    assert not any(r["path"]=="/v1/changes" for r in requests[index:])
    a.shot("a-denied")


def student_and_reviewer(a,b,db,watch):
    # B compares on the public menu first, then records a real pre-update price.
    tap(b,"加入对比")
    b.wait("周边商家",15)
    b.field(0,"番茄滑蛋")
    tap(b,"番茄滑蛋饭","查看对比")
    b.wait("差价 ¥2",15)
    b.shot("b-compare")
    assert not _state(db,"studentb")["meals"]
    tap(b,"结束对比")
    browse(b)
    choose(b)
    tap(b,"记餐并反馈","预览就餐记录","确认保存")
    b.wait("已记入就餐记录",20)
    receipt=_state(db,"studentb")["meals"][0]
    assert receipt["priceCents"]==1200 and receipt["offer"]==TARGET
    _logout(b,"studentb")
    login(b,"reviewer")
    # Login before correction. Do not submit any guest preferences or receipt.
    launch(a)
    login(a,"studenta")
    check_student(a)
    browse(a)
    tap(a,"纠错")
    a.wait("价格变更",15,True)
    a.field(0,"13")
    a.field(1,NOTE)
    tap(a,"清空配料")
    tap(a,"提交审核")
    a.wait("待审核",15,True)
    a.shot("a-pending")
    with transaction(db) as c:
        key,raw=c.execute("SELECT id,record FROM menu_changes WHERE owner='studenta' ORDER BY rowid DESC LIMIT 1").fetchone()
        pending=json.loads(raw)
        assert pending["proof"]==NOTE and pending["item"]["price"]==13 and pending["result"]=="待审核"
        assert row(c)["priceCents"]==1200
        old=store.current(c)
        rejected(403,store.review,c,STUDENT,key,dict(ok=True,reason="禁止自审"))
        assert store.current(c)==old
    # The owner and the reviewer still see the old version, including comparison and candidate data.
    for u in (a,b):
        start=len(watch.events)
        tap(u,"选餐","刷新")
        find(u,"本餐条件")
        rank=watch.last(start)
        assert rank["versions"][0]==old and rank["target"]["price"]==1200
        browse(u)
        find(u,"¥12")
        find(u,"份")
    choose(a)
    tap(b,"我的","审核")
    b.wait("仅可审核他人提交的申请",15)
    find(b,NOTE)
    find(b,"¥12 → ¥13")
    b.shot("b-review")
    b.field(0,"双端价格已核实")
    tap(b,"采纳","确认采纳")
    b.wait("已采纳",20,True)
    with transaction(db) as c:
        raw,version,reviewer=c.execute("SELECT record,version,reviewer FROM menu_changes WHERE id=?",(key,)).fetchone()
        published=json.loads(raw)
        assert published["result"]=="已采纳" and reviewer=="reviewer" and version==old+1
        assert published["old"]["priceCents"]==1200 and published["item"]["priceCents"]==1300
        assert published["item"]["id"]==published["old"]["id"]==TARGET
        assert published["reviewer"]=="维护者"
    confirm_stale(a,db,"price")
    return dict(id=key,versionBefore=old,versionAfter=version,offer=TARGET,
                submittedBy="studenta",reviewedBy=reviewer,compareCents=200,
                pendingCents=1200,publishedCents=1300)


def replay(db,key):
    with transaction(db) as c:
        op,proof,item=json.loads(c.execute("SELECT request FROM menu_changes WHERE id=?",(key,)).fetchone()[0])
        before=(store.current(c),compact(row(c)))
        body=dict(id=key,operation=op,proof=proof,item=item)
        assert store.create(c,STUDENT,body)["result"]=="已采纳"
        rejected(409,store.create,c,STUDENT,dict(body,proof="不同证据"))
        rejected(409,store.create,c,STUDENT,dict(body,id=str(uuid4())))
        assert before==(store.current(c),compact(row(c)))
        return dict(duplicate="已采纳",altered=409,stale=409,version=before[0])


def filters(a,db,watch):
    tap(a,"选餐","刷新")
    find(a,"本餐条件")
    start=len(watch.events)
    tap(a,"调整条件","12 元","应用条件")
    find(a,"12 元 · 仅本餐")
    r=watch.last(start)
    assert TARGET not in r["ids"] and r["effective"]["budget"]==12 and r["failures"]["超预算"]>0
    tap(a,"重置本餐","保留本餐忌口并重置")
    find(a,NAME)
    prior=(date.fromisoformat(SCOPE["day"])-timedelta(days=1)).isoformat()
    _fixture(db,"studenta","meals",source="手填",day=prior,period="午餐",name=NAME)
    start=len(watch.events)
    tap(a,"刷新","排除昨天")
    find(a,"取消排除昨天")
    y=watch.last(start)
    assert y["effective"]["yesterday"] and TARGET not in y["ids"] and y["failures"]["昨天已吃过"]==1
    tap(a,"取消排除昨天")
    find(a,NAME)
    assert watch.last()["target"]["id"]==TARGET
    browse(a)
    start=len(watch.events)
    tap(a,"避雷","确认避雷")
    a.wait("已避雷",20)
    hidden=watch.last(start)
    assert TARGET not in hidden["ids"] and hidden["failures"]["已避雷"]==1
    tap(a,"撤销修改")
    a.wait("已撤销",20)
    assert watch.last()["target"]["id"]==TARGET
    _fixture(db,"studenta","meals",id=_state(db,"studenta")["meals"][0]["id"],delete=True)
    return dict(budget12=r["ids"],yesterday=y["ids"],blocked=hidden["ids"],restored=TARGET)


def shared(a,b,db,watch):
    _logout(b,"reviewer")
    login(b,"studenta")
    tap(a,"选餐","刷新")
    find(a,"本餐条件")
    assert not _state(db,"studenta")["meals"]
    initial=_state(db,"studenta")["revision"]
    tap(a,"收藏","确认收藏")
    a.wait("已收藏",20)
    assert _state(db,"studenta")["favorites"]==[uid(1)]
    tap(b,"刷新")
    find(b,"已收藏")
    b.shot("b-favorite")
    tap(a,"就吃这个","记餐并反馈","喜欢","太油","以后少油","试算推荐变化","确认保存")
    a.wait("已记入就餐记录",20)
    a.shot("a-meal")
    state=_state(db,"studenta")
    meal=state["meals"][0]
    assert meal["offer"]==uid(1) and meal["action"]=="以后少油"
    start=len(watch.events)
    tap(b,"刷新")
    find(b,"按反馈优先少油",False)
    after_feedback=watch.last(start)["ids"]
    assert after_feedback[0]==uid(4)
    b.shot("b-oil-ranking")
    tap(b,"记录","番茄滑蛋饭")
    find(b,"喜欢 · 太油 · 以后少油")
    b.shot("b-meal")
    tap(a,"记录","番茄滑蛋饭","撤回反馈","确认撤回")
    a.wait("已撤回反馈",20)
    start=len(watch.events)
    tap(b,"刷新")
    find(b,"记录详情")
    assert "喜欢 · 太油 · 以后少油" not in _visible(b)
    assert "撤回反馈" not in _visible(b)
    tap(b,"返回列表")
    find(b,"用餐记录")
    after_retraction=watch.last(start)["ids"]
    assert after_retraction[0]==uid(1)
    tap(b,"番茄滑蛋饭")
    find(b,"记录详情")
    assert "喜欢 · 太油 · 以后少油" not in _visible(b)
    assert "撤回反馈" not in _visible(b)
    updated=_state(db,"studenta")["meals"][0]
    assert updated["id"]==meal["id"] and not any(updated[k] for k in ("action","note","rating"))
    b.shot("b-retracted")
    tap(a,"返回列表","番茄滑蛋饭","删除记录","确认删除")
    a.wait("已删除记录",20)
    tap(b,"刷新")
    find(b,"还没有符合条件的就餐记录。")
    assert "番茄滑蛋饭" not in _visible(b)
    end=_state(db,"studenta")
    assert not end["meals"] and end["revision"]==initial+5
    b.shot("b-deleted")
    _logout(b,"studenta")
    login(b,"studentb")
    tap(b,"我的")
    find(b,"studentb")
    find(b,"收藏 0 · 避雷 0")
    b.back()
    find(b,"本餐条件")
    tap(b,"记录",NAME)
    find(b,"一食堂 · 06 号窗口 · 份 · ¥12")
    assert "番茄滑蛋饭" not in _visible(b)
    b.shot("b-historical-12")
    assert _state(db,"studenta")["favorites"]==[uid(1)]
    assert not _state(db,"studentb")["favorites"]
    return dict(revisions=[initial,end["revision"]],favorite=uid(1),mealId=meal["id"],retracted=True,
                afterFeedback=after_feedback,afterRetraction=after_retraction,
                deleted=True,afterSwitch="studentb",otherAccountFavorites=0,originalReceiptCents=1200)


def pair(clients,db,proxy,clock):
    assert len(clients)==2 and clients[0].serial!=clients[1].serial
    a,b=clients
    watch=Observe()
    assert proxy.inject is None
    proxy.inject=watch
    try:
        launch(a)
        tap(a,"游客访问")
        a.wait("本餐条件",20)
        launch(b)
        login(b,"studentb")
        snapshots=dict(initial=both(clients,db,watch,"initial",cents=1200,tags=["香辣","浓味"]))
        review=student_and_reviewer(a,b,db,watch)
        snapshots["price"]=both(clients,db,watch,"price",tags=[])
        publish(db,"核实供应",self_check=True)
        snapshots["tags"]=both(clients,db,watch,"tags")
        photo=picture(db,True)
        snapshots["photo"]=both(clients,db,watch,"photo",photo=photo)
        picture(db,False)
        snapshots["withdrawn"]=both(clients,db,watch,"withdrawn")
        choose(a)
        publish(db,"窗口关闭")
        confirm_stale(a,db,"closed")
        snapshots["closed"]=both(clients,db,watch,"closed","窗口关闭",None,[])
        publish(db,"窗口复业")
        snapshots["reopened"]=both(clients,db,watch,"reopened","待核实",None,[])
        publish(db,"核实供应")
        snapshots["verified"]=both(clients,db,watch,"verified")
        audit=[change_policy(db,False)]
        snapshots["policy"]=both(clients,db,watch,"policy")
        audit.append(change_policy(db,True))
        snapshots["rollback"]=both(clients,db,watch,"rollback")
        repeat=replay(db,review["id"])
        choose(a)
        clock.return_value=NOON+6*3600
        confirm_stale(a,db,"expired")
        clock.return_value=NOON
        excluded=filters(a,db,watch)
        sync=shared(a,b,db,watch)
        return {"PAIR-01":review,"PAIR-02":dict(filters=excluded,replay=repeat,account=sync),
                "D-PAIR-01":snapshots,"policyAudit":audit,"selfReview":403,
                "staleSelection":["price","closed","expired"],"devices":[a.serial,b.serial]}
    finally:
        clock.return_value=NOON
        proxy.inject=None
