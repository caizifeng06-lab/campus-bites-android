"""Read-only, request-scoped meal tools. Only the first return value goes to the model."""
from copy import deepcopy
import re

if __package__:
    from . import catalog_store as store, ledger, policy, public_api as api, ranking
else:
    import catalog_store as store, ledger, policy, public_api as api, ranking

Problem = store.Problem
TAGS = ("清淡", "少油", "家常", "浓味", "甜口", "香辣", "不辣")
AVOID = ("花生", "香菜", "猪肉", "牛肉", "鸡蛋", "海鲜")
CATEGORIES = ("饭类", "面食", "小吃", "轻食", "饮品", "其他")
LIMIT = dict(type="integer", minimum=1, maximum=5)
HANDLE = dict(type="string", description="本次搜索结果中的 handle，如 m1。不能用菜名、序号或猜测。")


def _labels(allowed):
    return dict(type="array", items=dict(type="string", enum=list(allowed)),
                maxItems=len(allowed), uniqueItems=True)


SEARCH = dict(limit=LIMIT, keyword=dict(type="string", minLength=1, maxLength=30,
              description="仅明确提及的菜名、食堂、窗口、规格片段。口味用 softLikes，类别用 category"),
              category=dict(type="string", enum=list(CATEGORIES), description="仅指定类别，如想吃米饭用饭类，想吃面用面食"),
              budgetCents=dict(type="integer", minimum=1, maximum=50000,
                               description="只在用户明确要求更低上限时填写，单位是分"),
              light=dict(type="boolean", enum=[True], description="明确要求清淡"),
              strict=dict(type="boolean", enum=[True], description="明确要求严格不辣"),
              yesterday=dict(type="boolean", enum=[True], description="明确排除昨天吃过的菜"),
              softLikes=dict(_labels(TAGS),description="本次点明的口味优先于长期偏好，如想吃辣用香辣、重口味用浓味"),
              avoidTags=dict(_labels(TAGS),description="明确不喜欢的口味，如不喜欢清淡填清淡。不吃辣请使用 strict。"),
              avoid=_labels(AVOID))


def _spec(name, description, properties, *required):
    schema = dict(type="object", properties=properties, additionalProperties=False, required=list(required))
    return dict(type="function", function=dict(name=name, description=description, parameters=schema))


SPECS = [
    _spec("search_meals", "按本餐限制搜索可吃的菜。不要填未明确提出的条件。", SEARCH),
    _spec("list_places", "按本餐限制查可吃的食堂，每个地点一份代表菜。", SEARCH),
    _spec("check_offer", "复查一份候选是否仍在供应且符合本餐限制。", dict(handle=HANDLE), "handle"),
    _spec("compare_meals", "按顺序比较两个不同候选，规格相同时返回前者减后者的差价（分）。",
          dict(handles=dict(type="array", items=HANDLE, minItems=2, maxItems=2, uniqueItems=True)), "handles"),
    _spec("find_alternatives", "换一道，优先同窗口，保留本餐限制。", dict(handle=HANDLE,limit=LIMIT), "handle"),
    _spec("prepare_favorite", "只预览明确指定的一道菜，须用户另行确认收藏。", dict(handle=HANDLE), "handle"),
    _spec("prepare_meal", "仅用户明确要求记餐时预览指定菜品，须另行确认吃过。", dict(handle=HANDLE), "handle"),
]
_PARAMS = {s["function"]["name"]: s["function"]["parameters"] for s in SPECS}


def _require(condition):
    if not condition:
        raise Problem(400, "bad_tool_arguments")


def _validate(name, args):
    _require(type(name) is str and name in _PARAMS and type(args) is dict)
    schema = _PARAMS[name]
    _require(set(schema["required"]) <= args.keys() <= schema["properties"].keys())
    for key, value in args.items():
        if key in ("light", "strict", "yesterday"):
            _require(value is True)
        elif key in ("limit", "budgetCents"):
            spec = schema["properties"][key]
            _require(type(value) is int and spec["minimum"] <= value <= spec["maximum"])
        elif key == "keyword":
            _require(type(value) is str and 1 <= len(value) <= 30 and value.strip() and value.isprintable())
        elif key == "category":
            _require(type(value) is str and value in CATEGORIES)
        elif key == "handle":
            _require(type(value) is str)
        else:
            spec = schema["properties"][key]
            _require(type(value) is list and spec.get("minItems", 0) <= len(value) <= spec["maxItems"])
            _require(all(type(v) is str for v in value) and len(set(value)) == len(value))
            if key != "handles":
                _require(set(value) <= set(spec["items"]["enum"]))


def _scope(conn, state, initial, args):
    _require(initial.get("action","rank") == "rank" and not {"offer","revision","previous"} & initial.keys())
    cfg, meta, effective = ranking._request(conn, state, initial)
    if "category" in args:
        _require(args["category"] in cfg["categories"])
    if initial["day"] != policy.today(conn, initial["campus"]):
        raise Problem(409, "changed")
    cents = args.get("budgetCents", effective["budgetCents"])
    _require(cents <= effective["budgetCents"])
    scope = dict(initial, action="rank", budgetCents=cents, moneyVersion=2)
    scope.pop("budget",None)
    scope.update({k: meta[k] for k in (*api.PINS, "rating_version")})
    for k in ("light", "strict", "yesterday"):
        scope[k] = initial.get(k,False) or args.get(k,False)
    for key, field, vocabulary in (("avoid","exclude","allergens"),("softLikes","softLikes","tags")):
        if args.get(key):
            _require(set(args[key]) <= set(cfg[vocabulary]))
            scope[field] = list(dict.fromkeys(initial.get(field,[]) + args[key]))
    likes = scope.get("softLikes",[])
    if "香辣" in likes and (scope["strict"] or effective["strict"] or "不辣" in likes):
        raise Problem(400,"need_clarification")
    return scope


def _search(conn, state, scope, limit, *, keyword="", category="", priority=(), avoided=(), distinct=False, previous=None):
    # Filter by stable ids, then use the normal ranking rules. A name match never
    # implies that the offer is in stock, within budget or safe for this account.
    skip = set(scope.get("skipped", []))
    places = {}
    if keyword or category or distinct or avoided:
        word = store.normalized(keyword)
        for row in store.select_items(conn, scope["campus"],scope["day"],scope["period"]):
            if not set(avoided).isdisjoint(row["tags"]):
                skip.add(row["id"])
            if category and row["category"] != category:
                skip.add(row["id"])
            if word and not any(word in store.normalized(row[k]) for k in ("name","place","stall","spec")):
                skip.add(row["id"])
            places.setdefault(row["placeId"],set()).add(row["id"])
    query = dict(scope, action="replace", previous=previous) if previous else scope
    items = []
    unique = False
    # ranking.select returns up to three cards. Bound the number of extra pages.
    for _ in range(limit):
        result = ranking.select(conn,state,dict(query,skipped=sorted(skip)),meal_priority=priority)
        if not items:
            unique = result["total"] == 1
        page = result["items"]
        if not page:
            break
        for row in page:
            if row["id"] in skip:
                continue
            items.append(row)
            if len(items) == limit:
                return items,unique
            if distinct:
                skip.update(places[row["placeId"]])
            else:
                skip.add(row["id"])
    return items,unique


def _lookup(conn, state, scope, offers, handle):
    if handle not in offers:
        raise Problem(409,"unknown_candidate")
    ref = offers[handle]
    request = dict(scope,action="confirm",offer=ref["id"],revision=ref["revision"])
    row = ranking.select(conn,state,request)["items"][0]
    if row["priceCents"] != ref["priceCents"]:
        raise Problem(409,"changed")
    return row


PREVIEW_VERBS = {"favorite": r"(?:加入收藏|收藏)", "meal": r"(?:记下|记录|记餐|记一餐|记一下)"}
_REQUEST = r"(?:请)?(?:帮我|给我|替我|麻烦)?"


def _require_intent(context, action, handle, row):
    """An LLM-selected handle alone is not evidence that the student chose it."""
    raw = context.get("text")
    text = store.normalized(raw).rstrip("。.!") if type(raw) is str else ""
    refs = context.get("_choices",[])
    if (handle not in refs or re.search(r"如果|要是|假如|取消|算了|等一下|没吃|未吃|要不要|是否|还是|\?",text)
            or len(re.findall("|".join(PREVIEW_VERBS.values()),text)) != 1 or text.count("第") > 1):
        raise Problem(400,"need_clarification")
    # The rank belongs to this exact displayed search, not a persistent offer id.
    index = refs.index(handle)
    target = "第[" + str(index+1) + "一二三四五"[index] + "](?:道菜?|份|个|款|名|项)?"
    if context.get("_unique") and row["name"]:
        target = "(?:" + target + "|" + re.escape(store.normalized(row["name"])) + ")"
    verb = PREVIEW_VERBS[action]
    command = (rf"(?:{_REQUEST}{verb}{target}|{_REQUEST}(?:把|将)?{target}{_REQUEST}{verb})"
               r"(?:起来|吧)?$")
    # Only a final unambiguous affirmative clause can create a preview. Prior
    # dietary clauses such as “不要花生” remain independent of the command.
    match = re.search(r"(?:^|[,。;!]|然后|并且|并|顺便)" + command,text)
    if not match:
        raise Problem(400,"need_clarification")
    prefix = text[:match.start()]
    if (re.search(r"(?:不[要用能想必行]|别|勿|禁止|不是(?:说)?(?:想|要)?)$",prefix)
            or (text[match.start():].startswith(("并","然后","顺便"))
                and re.search(r"(?:不要|别|禁止|勿)[^,。;!]*$",prefix))):
        raise Problem(400,"need_clarification")


def execute(conn, user, name, args, context):
    """Caller authenticates user and supplies one private context per tool chain."""
    if user is None or "uid" not in user.keys() or not user["uid"]:
        raise Problem(401,"session_expired")
    uid = user["uid"]
    if context.get("_owner",uid) != uid:
        raise Problem(403,"forbidden")
    _validate(name,args)
    state = ledger.state(conn,uid)
    scope = _scope(conn,state,context["scope"],args)
    offers = context["offers"]
    limit = args.get("limit",3)
    extra = {}
    if name in ("search_meals","list_places"):
        filters = dict(priority=tuple(args.get("softLikes",[])),category=args.get("category",""),
                       avoided=tuple(args.get("avoidTags",[])))
        items,unique = _search(conn,state,scope,limit,keyword=args.get("keyword",""),
                               distinct=name=="list_places",**filters)
        context["_filters"] = filters
    elif name == "compare_meals":
        items = [_lookup(conn,state,scope,offers,h) for h in args["handles"]]
        extra["differenceCents"] = api.compare(items)["differenceCents"]
    else:
        row = _lookup(conn,state,scope,offers,args["handle"])
        items = [row]
        if name == "find_alternatives":
            items,unique = _search(conn,state,scope,limit,previous=row["id"],**context.get("_filters",{}))
        elif name in ("prepare_favorite","prepare_meal"):
            extra["action"] = name.removeprefix("prepare_")
            _require_intent(context,extra["action"],args["handle"],row)

    # Never return the ranking response, meal scope, personal reasons, menu
    # descriptions, free text or database identifiers to the language model.
    model_items = []
    for row in items:
        ref = {k:row[k] for k in ("id","revision","priceCents")}
        handle = next((k for k,v in offers.items() if v == ref), None)
        if handle is None:
            handle = "m"+str(len(offers)+1)
            offers[handle] = ref
        row["handle"] = handle
        model_items.append(dict(handle=handle,priceCents=row["priceCents"],
                                tags=[tag for tag in TAGS if tag in row["tags"]]))
    if name in ("search_meals","list_places","find_alternatives"):
        context.update(_choices=[row["handle"] for row in items],_unique=unique)
    context.update(_owner=uid,scope=deepcopy(scope))
    return dict(items=model_items,count=len(items),**extra), dict(items=items,scope=scope,**extra)
