"""ENTRY/GUEST acceptance via the real Android UI and the disposable HTTPS database.

No traffic or device setup here. The caller owns the fresh acceptance AVD, server and
active request recorder. Evidence never serializes form values, headers or tokens.
"""
from contextlib import closing
import re
import secrets
import time
from uuid import uuid4

from client_lab import launch, login, find, findtap, PACKAGE, PASSWORD, requests
from lab import adb
from storage_ui import identity
from frame_check import rendered_shot
import catalog_store as store
import server
from test_ranking import FIXTURE, SCOPE, uid

# Independent checklist for #9. Use a valid stable offer in every item link and
# also probe the item links with no identifier to check guard order.
PRIVATE = {
    "write-offer-review":"评这道菜", "write-place-review":"写评价","rating-queue":"评价审核","my-reviews":"我的评价",
    "records": "记录", "me": "我的", "report": "报表", "profile": "口味档案",
    "favorite": "收藏", "block": "避雷", "eat": "确认吃过", "manual": "手填记餐",
    "yesterday": "排除昨天", "history": "推荐历史", "feedback": "反馈",
    "photo": "照片维护", "correction": "纠错", "changes": "纠错进度", "groups": "维护小组", "review": "审核", "marks": "收藏与避雷",
}
ITEM_LINKS = {"write-offer-review","write-place-review","favorite", "block", "eat", "correction", "photo"}
OFFER_IDS = {dish[0]: uid(index) for index, dish in enumerate(FIXTURE, 1)}


def _visible(ui):
    return {n[k] for n in ui.nodes() if n["password"] != "true"
            for k in ("text", "content-desc") if n[k]}


def _wait_call(start, path, status, method="POST"):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        rows = [r for r in requests[start:] if r["method"] == method and r["path"] == path]
        if rows and rows[0]["status"]:
            assert [r["status"] for r in rows] == [status], (path, status, len(rows))
            return rows[0]
        time.sleep(.08)
    raise AssertionError("Missing request " + path)


def _welcome(ui):
    for label in ("登录","注册","游客访问"):
        ui.wait(label, exact=True)
    assert _visible(ui).isdisjoint({"选餐","发现","记录","我的","午餐吃什么？"})


def _check_welcome_reads(rows):
    """Only the public campus preview can run before the user chooses an identity."""
    for row in rows:
        assert not row["auth"], "Unexpected credentials on the welcome screen"
        method, path = row["method"], row["path"]
        assert ((method, path) in {("GET", "/v2/bootstrap"), ("POST", "/v2/selection")} or
                (method == "GET" and re.fullmatch(
                    r"/v2/media/[-_A-Za-z0-9]{1,128}/[1-9][0-9]*/[0-9a-f]{64}", path))), (
            "Unexpected request before choosing an identity")


def _submit(ui, user, register=False, password=PASSWORD):
    ui.wait("注册食间" if register else "登录食间")
    ui.field(0, user)
    ui.field(1, password)
    start = len(requests)
    findtap(ui, "注册" if register else "登录")
    return start


def _logout(ui, user):
    ui.tap("我的", exact=True)
    ui.wait(user, timeout=15)
    start = len(requests)
    findtap(ui, "退出登录")
    _welcome(ui)
    assert _wait_call(start, "/v1/logout", 200)["auth"]


def _restart(ui):
    # launch() force-stops the package before starting the main activity.
    launch(ui)
    _welcome(ui)


def registered_home(ui):
    # Accessibility can report the new home while the previous profile is still on screen.
    return rendered_shot(ui,"entry-registered",("午餐吃什么？","选餐","我的"))


def entry(ui, db, apk, old):
    start = len(requests)
    launch(ui)
    _welcome(ui)
    # On the isolated fixture, the campus selector appears only after the anonymous
    # snapshot succeeds. Wait for it so camera and taps see the final layout.
    ui.wait("校区", timeout=15)
    assert any(r["path"] == "/v2/selection" and r["status"] == 200 for r in requests[start:])
    welcome = ui.shot("entry-welcome").name
    _check_welcome_reads(requests[start:])
    ui.tap("登录", exact=True)
    ui.wait("登录食间")
    ui.shot("entry-login")
    _check_welcome_reads(requests[start:])
    welcome_reads = len(requests) - start
    start = len(requests)
    ui.tap("登录", exact=True)
    ui.wait("请输入账号")
    ui.tap("显示密码")
    ui.wait("隐藏密码")
    ui.tap("隐藏密码")
    ui.wait("显示密码")
    assert not requests[start:], "Empty input must be rejected locally"

    bad = _submit(ui, "studenta", password=PASSWORD+"x")
    ui.wait("账号或密码错误", timeout=15)
    bad_status = _wait_call(bad, "/v1/login", 401)["status"]
    ui.wait("studenta", exact=True)
    ui.tap("返回", exact=True)
    _welcome(ui)
    ui.tap("注册", exact=True)
    ui.wait("注册食间")
    ui.shot("entry-register")
    duplicate = _submit(ui, "studenta", register=True)
    ui.wait("账号已被使用", timeout=15)
    duplicate_status = _wait_call(duplicate, "/v1/register", 409)["status"]
    ui.wait("studenta", exact=True)

    # Use a new synthetic identity. Verify the successful response against the isolated DB.
    user = "entry_" + secrets.token_hex(4)
    fresh = _submit(ui, user, register=True)
    ui.wait("先认识一下你的口味", timeout=20)
    rendered_shot(ui,"entry-first-profile",("先认识一下你的口味","平时在哪吃"))
    ui.tap("跳过",exact=True)
    ui.wait("午餐吃什么？", timeout=20)
    registered_status = _wait_call(fresh, "/v1/register", 200)["status"]
    with closing(server.connect(db)) as conn:
        role = conn.execute("SELECT role FROM users WHERE name=?", (user,)).fetchone()[0]
    assert role == "student"
    registered_home(ui)
    _logout(ui, user)
    ui.shot("entry-logout")
    # Back from the root can exit the app, but must never reveal private screens.
    ui.back()
    assert user not in _visible(ui)
    _restart(ui)
    signed_in = len(requests)
    login(ui, "studenta")
    _wait_call(signed_in, "/v1/login", 200)
    ui.tap("我的", exact=True)
    ui.wait("studenta")
    before_resume = len(requests)
    adb(ui.serial, "shell", "input", "keyevent", "KEYCODE_HOME")
    time.sleep(.45)
    adb(ui.serial, "shell", "am", "start", "-W", "-n", PACKAGE+"/.MainActivity")
    ui.wait("studenta", timeout=15)
    assert not any(r["path"] == "/v1/login" for r in requests[before_resume:])
    rendered_shot(ui,"entry-resume",("口味档案","推荐历史"))
    _restart(ui)
    assert "studenta" not in _visible(ui)
    ui.shot("entry-restart")
    return dict(welcome=welcome, entries=["登录","注册","游客访问"], anonymousPreviewReads=welcome_reads,
                invalidInputRequests=0,
                wrongPassword=bad_status, duplicate=duplicate_status,
                registeredRole=role, success=registered_status, logout="回到三入口",
                resume="短暂切后台无需重登", restart="结束进程后不展示上一人的页面")


def _wait_dish(ui, previous=None):
    deadline = time.monotonic() + 18
    while time.monotonic() < deadline:
        for node in ui.nodes():
            if node["text"] in OFFER_IDS:
                if node["text"] == previous:
                    break
                return node["text"]
        time.sleep(.1)
    raise AssertionError("No verified fixture name visible in the guest list")


def _guard(ui, title, start, cancel_to=None):
    ui.wait("登录食间")
    ui.wait("登录后继续"+title, exact=True)
    assert _visible(ui).isdisjoint({"studenta", "studentb", "退出登录", "午餐吃什么？"})
    time.sleep(.16)
    assert len(requests) == start, "Request during guest guard: "+title
    if cancel_to:
        ui.tap("返回", exact=True)
        ui.wait(cancel_to, exact=True)


def _guest_home(ui):
    ui.tap("游客访问", exact=True)
    ui.wait("午餐吃什么？", timeout=20)
    return _wait_dish(ui)


def _links(ui):
    checked = []
    for link, title in PRIVATE.items():
        for suffix in (("", "/"+uid(1)) if link in ITEM_LINKS else ("",)):
            start = len(requests)
            target = "campusbites://open/"+link+suffix
            adb(ui.serial, "shell", "am", "start", "-W", "-a", "android.intent.action.VIEW",
                "-d", target, "-p", PACKAGE)
            _guard(ui, title, start, cancel_to="午餐吃什么？")
            checked.append(dict(target=target, title=title, requestsBeforeLogin=0))
    return checked


def open_tomato(ui):
    """From the campus directory, check the exact hit, window and fresh offer read."""
    ui.wait("周边商家", timeout=20, exact=True)
    ui.field(0,"番茄滑蛋")
    name = FIXTURE[0][0]
    start = len(requests)
    findtap(ui, name)
    ui.wait("菜品详情", timeout=20, exact=True)
    find(ui, name)
    find(ui, "一食堂 · 03 号窗口")
    calls = [(r["method"], r["path"], r["status"]) for r in requests[start:]]
    assert ("GET", "/v2/offers/"+OFFER_IDS[name], 200) in calls
    assert ("POST", "/v2/selection/inspect", 200) in calls
    return name


def _detail(ui):
    ui.tap("发现", exact=True)
    return open_tomato(ui)


def _check_guest_reads(rows):
    # These three endpoints use POST bodies for read-only filters and offer matching.
    queries = {"/v2/selection", "/v2/directory", "/v2/selection/inspect"}
    reads = {"/v2/bootstrap", "/v1/menus", "/v2/offers/"+uid(1)}
    for row in rows:
        path = row["path"]
        assert not row["auth"] and row["status"] == 200
        if row["method"] == "POST":
            assert path in queries
        else:
            preview = path == "/v2/reviews/offer/"+uid(1) and row.get("exactPreview") is True
            assert row["method"] == "GET" and (path in reads or preview or
                re.fullmatch(r"/v2/media/[-_A-Za-z0-9]{1,128}/[1-9][0-9]*/[0-9a-f]{64}", path))
    assert {r["path"] for r in rows if r["method"] == "POST"} == queries


def _reprice(db, name):
    """A second session publishes an actual correction during the user's authentication."""
    key = OFFER_IDS[name]
    with closing(server.connect(db)) as c, c:
        c.execute("BEGIN IMMEDIATE")
        row = next(store.select_items(c, SCOPE["campus"], SCOPE["day"], SCOPE["period"], key))
        assert row["name"] == name and row["status"] == "供应"
        data = dict(row, price=row["price"]+1)
        proposal = store.create(c, dict(name="rankauthor", role="maintainer"),
                                dict(operation="价格变更", id=str(uuid4()), proof="隔离联调", item=data))
        review = store.review(c, dict(name="rankreviewer", role="maintainer"),
                              proposal["id"], dict(ok=True, reason="复核涨价"))
        updated = review["item"]
        assert review["result"] == "已采纳" and updated["id"] == key
        assert updated["revision"] > row["revision"] and updated["priceCents"] == row["priceCents"]+100
        return dict(offer=key, before=row["revision"], after=updated["revision"],
                    oldCents=row["priceCents"], newCents=updated["priceCents"])


def _favorites(db, user):
    with closing(server.connect(db)) as c:
        return [r[0] for r in c.execute("""SELECT m.offer FROM marks m JOIN users u ON m.uid=u.uid
                    WHERE u.name=? AND m.kind='favorite' ORDER BY m.offer""", (user,))]


def reselect(ui,db,name,difference,sign):
    """Stay signed in after a changed offer. Reopen at the new price and cancel."""
    key=OFFER_IDS[name]
    assert (difference['offer'],difference['oldCents'],difference['newCents'])==(key,1000,1100)
    ui.wait(name,exact=True,timeout=20)
    start=len(requests)
    findtap(ui,name)
    ui.wait('菜品详情',exact=True,timeout=20)
    expected=(name,'一食堂 · 03 号窗口')
    assert {*expected,'¥11','份'}<=_visible(ui)
    # Public offer data never carries a user token. Only the following
    # preference check can prove that the signed-in session was restored.
    reads=[(r['method'],r['path'],r['auth'],r['status']) for r in requests[start:]
           if r['path'].startswith('/v2/offers/') or r['path']=='/v2/selection/inspect']
    assert reads==[('GET','/v2/offers/'+key,False,200),
                   ('POST','/v2/selection/inspect',True,200)]
    rendered_shot(ui,'guest-updated-detail',expected)
    findtap(ui,'收藏')
    ui.wait('确认收藏',exact=True,timeout=20)
    assert {*expected,'¥11 · 份 · 供应'}<=_visible(ui)
    findtap(ui,'取消')
    ui.wait('菜品详情',exact=True,timeout=20)
    rendered_shot(ui,'guest-recheck-cancelled',expected)
    assert not _favorites(db,'studenta')
    assert not any(r['path']=='/v2/me/marks' and r['method']=='POST' for r in requests[sign:])


def guest(ui, db, apk, old):
    launch(ui)
    _welcome(ui)
    before = {user: identity(db, user) for user in ("studenta", "studentb")}
    start = len(requests)
    first = _guest_home(ui)
    ui.shot("guest-home")
    for title in ("记录", "我的"):
        at = len(requests)
        ui.tap(title, exact=True)
        _guard(ui, title, at, cancel_to="午餐吃什么？")
    links = _links(ui)
    batch = len(requests)
    findtap(ui, "换一批")
    assert not _wait_call(batch, "/v2/selection", 200)["auth"]
    changed = _wait_dish(ui, previous=first)
    assert first != changed, "Fresh batch must advance"
    ui.shot("guest-batch")

    name = _detail(ui)
    # Wait for the matching anonymous preview before asserting that authentication makes no calls.
    preview = _wait_call(start, "/v2/reviews/offer/"+OFFER_IDS[name], 200, "GET")
    assert preview.get("exactPreview") is True and not preview["auth"]
    ui.shot("guest-detail")
    at = len(requests)
    findtap(ui, "收藏")
    _guard(ui, "收藏", at)
    ui.shot("guest-guard")
    findtap(ui, "没有账号，去注册")
    ui.wait("注册食间")
    ui.wait("登录后继续收藏", exact=True)
    findtap(ui, "已有账号，去登录")
    _guard(ui, "收藏", at)
    before_return = len(requests)
    ui.tap("返回", exact=True)
    find(ui, "菜品详情")
    _wait_call(before_return, "/v2/reviews/offer/"+OFFER_IDS[name], 200, "GET")
    find(ui, name)
    ui.shot("guest-return")
    public = requests[start:]
    _check_guest_reads(public)
    assert all(identity(db, user) == initial for user, initial in before.items())
    assert not _favorites(db,"studenta") and not _favorites(db,"studentb")

    at = len(requests)
    findtap(ui, "收藏")
    _guard(ui, "收藏", at)
    difference = _reprice(db, name)
    sign = _submit(ui,"studenta")
    ui.wait("菜品已变更", timeout=20)
    ui.shot("guest-changed")
    _wait_call(sign, "/v1/login", 200)
    assert not _favorites(db,"studenta")
    assert not any(r["path"] == "/v2/me/marks" and r["method"] == "POST" for r in requests[sign:])

    reselect(ui,db,name,difference,sign)
    _restart(ui)
    _guest_home(ui)
    before_detail = len(requests)
    name2 = _detail(ui)
    preview = _wait_call(before_detail, "/v2/reviews/offer/"+OFFER_IDS[name2], 200, "GET")
    assert preview.get("exactPreview") is True and not preview["auth"]
    at = len(requests)
    findtap(ui, "收藏")
    _guard(ui, "收藏", at)
    sign = _submit(ui, "studentb")
    ui.wait("确认收藏", exact=True, timeout=20)
    _wait_call(sign, "/v1/login", 200)
    ui.wait(name2, exact=True)
    assert not _favorites(db, "studentb")
    assert not any(r["path"] == "/v2/me/marks" and r["method"] == "POST" for r in requests[sign:])
    ui.shot("guest-confirm")
    save = len(requests)
    findtap(ui, "确认收藏")
    ui.wait("已收藏", timeout=15)
    assert _wait_call(save, "/v2/me/marks", 200)["auth"]
    assert _favorites(db,"studentb") == [OFFER_IDS[name2]] and not _favorites(db,"studenta")
    ui.shot("guest-saved")
    # A read-only destination should resume directly after registration.
    _restart(ui)
    _guest_home(ui)
    at = len(requests)
    ui.tap("我的", exact=True)
    _guard(ui, "我的", at)
    findtap(ui, "没有账号，去注册")
    ui.wait("注册食间")
    ui.wait("登录后继续我的", exact=True)
    account = "return_" + secrets.token_hex(4)
    sign = _submit(ui, account, register=True)
    ui.wait("先认识一下你的口味", timeout=20)
    assert account not in _visible(ui)
    ui.tap("跳过",exact=True)
    ui.wait(account, timeout=20)
    _wait_call(sign, "/v1/register", 200)
    assert not _favorites(db, account)
    assert not any(r["path"] == "/v2/me/marks" and r["method"] == "POST" for r in requests[sign:])
    ui.shot("guest-register-return")
    return dict(publicRequests=len(public), publicWrites=0, first=first, next=changed,
                registeredReadTarget="我的",
                restrictedLinks=links, protectedTabs=["记录","我的"], cancelledDetail=name,
                changedDuringLogin=difference, reselectedThenCancelled=True, staleWrites=0, confirmedOffer=OFFER_IDS[name2],
                favoritesBefore=0, favoritesAfter=1, otherAccountFavorites=0)
