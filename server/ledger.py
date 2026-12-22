"""Cloud ledger. All mutations run in the caller's BEGIN IMMEDIATE transaction."""
from collections import Counter
from datetime import date, timedelta
import hashlib
import json
import re
from urllib.parse import parse_qsl
import uuid

if __package__:
    from . import catalog_store as store, policy
else:
    import catalog_store as store, policy

Problem = store.Problem
dump = store.dump

SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger_heads(
  uid TEXT PRIMARY KEY REFERENCES users(uid), revision INTEGER NOT NULL CHECK(revision>=0)
);
CREATE TABLE IF NOT EXISTS profiles(
  uid TEXT REFERENCES ledger_heads, field TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(uid,field)
);
CREATE TABLE IF NOT EXISTS marks(
  uid TEXT REFERENCES ledger_heads, kind TEXT NOT NULL CHECK(kind IN ('favorite','blocked')),
  offer TEXT NOT NULL REFERENCES menu_offers, PRIMARY KEY(uid,kind,offer)
);
CREATE TABLE IF NOT EXISTS meals(
  uid TEXT REFERENCES ledger_heads, id TEXT NOT NULL, offer TEXT REFERENCES menu_offers,
  name TEXT NOT NULL, price_cents INTEGER, spec TEXT NOT NULL, category TEXT NOT NULL, location TEXT NOT NULL,
  day TEXT NOT NULL, period TEXT NOT NULL, at INTEGER NOT NULL, source TEXT NOT NULL, PRIMARY KEY(uid,id)
);
CREATE TABLE IF NOT EXISTS feedback(
  uid TEXT NOT NULL, meal_id TEXT NOT NULL, rating TEXT NOT NULL, note TEXT NOT NULL,
  action TEXT NOT NULL, comment TEXT NOT NULL, PRIMARY KEY(uid,meal_id),
  FOREIGN KEY(uid,meal_id) REFERENCES meals(uid,id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS selection_history(
  uid TEXT REFERENCES ledger_heads, id TEXT NOT NULL, day TEXT NOT NULL, period TEXT NOT NULL,
  ids TEXT NOT NULL, chosen TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(uid,id)
);
CREATE TABLE IF NOT EXISTS reported_orders(
 uid TEXT REFERENCES ledger_heads, id TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(uid,id)
);
CREATE TABLE IF NOT EXISTS exploration_choices(
 uid TEXT NOT NULL, id TEXT NOT NULL, outcome TEXT NOT NULL, PRIMARY KEY(uid,id),
 FOREIGN KEY(uid,id) REFERENCES selection_history(uid,id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS ledger_requests(
  uid TEXT REFERENCES ledger_heads, request_id TEXT NOT NULL, digest BLOB NOT NULL,
  resource TEXT NOT NULL, revision INTEGER NOT NULL, at INTEGER NOT NULL, result TEXT,
  PRIMARY KEY(uid,request_id), UNIQUE(uid,revision)
);
CREATE TABLE IF NOT EXISTS ledger_changes(
  uid TEXT NOT NULL, revision INTEGER NOT NULL, area TEXT NOT NULL, field TEXT NOT NULL,
  previous TEXT, PRIMARY KEY(uid,revision,area,field),
  FOREIGN KEY(uid,revision) REFERENCES ledger_requests(uid,revision)
);
CREATE INDEX IF NOT EXISTS ledger_versions ON ledger_changes(uid,area,field,revision);
"""
PROFILE = ("campus","place","budget","likes","avoids","spice")
# Explicit v2 choices only. v1 imports keep their exact six-field readback.
PROFILE_DEFAULTS = dict(onboardingState="", strictNoSpice=False, budgetCents=None)
FEEDBACK = ("rating","note","action","comment")
RESOURCES = ("profile","marks","meals","feedback","history","orders")
REQUEST = re.compile(r"[A-Za-z0-9_-]{16,64}")
MAX_REVISION = 2**63 - 1


def need(ok, code="bad_fields"):
    if not ok:
        raise Problem(400,code)


def revision(conn, uid):
    row = conn.execute("SELECT revision FROM ledger_heads WHERE uid=?", (uid,)).fetchone()
    return row[0] if row else 0


def check_profile_shape(profile):
    # A snapshot can predate today's catalog. Check the stored types without
    # invalidating older campus names or tags due to a later policy update.
    budget = profile.get("budget")
    cents = profile.get("budgetCents")
    if (not set(PROFILE) <= profile.keys() or profile.keys()-set(PROFILE)-PROFILE_DEFAULTS.keys()
            or any(type(profile[k]) is not str for k in ("campus","place","spice"))
            or (budget is not None and (type(budget) is not int or not 1 <= budget <= 500))
            or (cents is not None and (budget is not None or type(cents) is not int or not 1 <= cents <= 50000))
            or type(profile.get("strictNoSpice",False)) is not bool
            or profile.get("onboardingState","") not in ("","skipped","completed")):
        raise Problem(503,"ledger_inconsistent")
    for key in ("likes","avoids"):
        labels = profile[key]
        if (type(labels) is not list or any(type(x) is not str for x in labels)
                or len(labels) != len(set(labels))):
            raise Problem(503,"ledger_inconsistent")


def projected_profile(profile):
    # Null is needed inside the sparse undo ledger but is not a new public
    # field on a legacy profile. Read, write and receipt must agree exactly.
    result = PROFILE_DEFAULTS | profile
    if result["budgetCents"] is None:
        del result["budgetCents"]
    return result


def profile_snapshot(conn, uid):
    profile = dict(campus="", place="", budget=None, likes=[], avoids=[], spice="")
    try:
        for key,val in conn.execute("SELECT field,value FROM profiles WHERE uid=?", (uid,)):
            profile[key] = json.loads(val)
    except (TypeError,ValueError,RecursionError):
        raise Problem(503,"ledger_inconsistent") from None
    check_profile_shape(profile)
    if profile.get("budgetCents") is None:
        profile.pop("budgetCents",None)
    return profile


def request_digest(area, base, data):
    return hashlib.sha256(dump([area,base,data]).encode()).digest()


def check_deleted_rows(conn, uid):
    # Each accepted mutation has base = revision - 1. Later writes clear the
    # receipt body, but the digest still identifies an explicit delete. The
    # previous value is nulled on undo or replacement, so those are excluded.
    rows = conn.execute("""SELECT c.area,c.field,c.revision,r.digest FROM ledger_changes c
            JOIN ledger_requests r USING(uid,revision)
            WHERE c.uid=? AND c.area=r.resource AND c.previous IS NOT NULL AND c.previous<>'null'
            AND ((c.area='meals' AND EXISTS(
                SELECT 1 FROM meals WHERE uid=c.uid AND id=c.field))
              OR (c.area='feedback' AND EXISTS(
                SELECT 1 FROM feedback WHERE uid=c.uid AND meal_id=c.field))
              OR (c.area='history' AND EXISTS(
                SELECT 1 FROM selection_history WHERE uid=c.uid AND id=c.field)))""", (uid,))
    for area,field,rev,digest in rows:
        delete = {"delete":True}
        if area == "meals":
            delete["id"] = field
        elif area == "feedback":
            delete["mealId"] = field
        if type(rev) is not int or rev <= 0 or digest == request_digest(area,rev-1,delete):
            raise Problem(503,"ledger_inconsistent")


def check_snapshot(conn, uid):
    """Reject a torn private restore before login or any authenticated read/write."""
    head = revision(conn, uid)
    if type(head) is not int or not 0 <= head <= MAX_REVISION:
        raise Problem(503,"ledger_inconsistent")
    profile = profile_snapshot(conn, uid)
    last = conn.execute("""SELECT revision,resource,result FROM ledger_requests
                           WHERE uid=? ORDER BY revision DESC LIMIT 1""", (uid,)).fetchone()
    if not last:
        # A migrated v1 ledger can have a nonzero head without any v2 receipts.
        if head == 0 and conn.execute("""SELECT 1 FROM profiles WHERE uid=?1
                UNION ALL SELECT 1 FROM marks WHERE uid=?1
                UNION ALL SELECT 1 FROM meals WHERE uid=?1
                UNION ALL SELECT 1 FROM feedback WHERE uid=?1
                UNION ALL SELECT 1 FROM reported_orders WHERE uid=?1
                  UNION ALL SELECT 1 FROM selection_history WHERE uid=?1
                UNION ALL SELECT 1 FROM ledger_changes WHERE uid=?1 LIMIT 1""", (uid,)).fetchone():
            raise Problem(503,"ledger_inconsistent")
        return
    if type(last["revision"]) is not int or not head or last["revision"] != head:
        raise Problem(503,"ledger_inconsistent")
    try:
        result = json.loads(last["result"])
    except (TypeError,ValueError,RecursionError):
        raise Problem(503,"ledger_inconsistent") from None
    if not isinstance(result,dict) or not result:
        raise Problem(503,"ledger_inconsistent")
    if last["resource"] == "profile":
        check_profile_shape(result)
        if (PROFILE_DEFAULTS | result) != (PROFILE_DEFAULTS | profile):
            raise Problem(503,"ledger_inconsistent")
    if last["resource"] == "meals":
        # A current delete receipt must never expose a meal from an earlier copy.
        key = result.get("id")
        if not isinstance(key,str) or not key:
            raise Problem(503,"ledger_inconsistent")
        present = conn.execute("SELECT 1 FROM meals WHERE uid=? AND id=?", (uid,key)).fetchone()
        if bool(present) == (result.get("deleted") is True):
            raise Problem(503,"ledger_inconsistent")
    check_deleted_rows(conn,uid)


def profile_campus(conn, uid):
    row = conn.execute("SELECT value FROM profiles WHERE uid=? AND field='campus'", (uid,)).fetchone()
    return (json.loads(row[0]) or None) if row else None


def state(conn, uid):
    profile = profile_snapshot(conn, uid)
    result = dict(revision=revision(conn, uid), profile=profile, favorites=[], blocked=[], meals=[], history=[])
    for kind,offer in conn.execute("SELECT kind,offer FROM marks WHERE uid=? ORDER BY offer", (uid,)):
        result["favorites" if kind=="favorite" else "blocked"].append(offer)
    for row in conn.execute("""SELECT m.id,COALESCE(m.offer,'') offer,m.name,m.price_cents AS priceCents,
            m.spec,m.category,m.location,m.day,m.period,m.at,m.source,
            COALESCE(f.rating,'') rating, COALESCE(f.note,'') note,
            COALESCE(f.action,'') action, COALESCE(f.comment,'') comment
            FROM meals m LEFT JOIN feedback f ON m.uid=f.uid AND m.id=f.meal_id
            WHERE m.uid=? ORDER BY m.at DESC,m.rowid""", (uid,)):
        result["meals"].append(dict(row))
    outcomes = dict(conn.execute("SELECT id,outcome FROM exploration_choices WHERE uid=?",(uid,)))
    for row in conn.execute("""SELECT id,day,period,ids,chosen,at FROM selection_history
                            WHERE uid=? ORDER BY at DESC,rowid""", (uid,)):
        result["history"].append(dict(row, ids=json.loads(row["ids"])))
        if row["id"] in outcomes:
            result["history"][-1]["exploration"]=outcomes[row["id"]]
    return result


def personal_state(conn, uid):
    """Project missing fields without writing preferences on login or cancel."""
    personal = state(conn, uid)
    personal["profile"] = projected_profile(personal["profile"])
    return personal


def project_places(conn, uid, meals):
    """Attach only the current public place identity for an owner's confirmed offer."""
    locations = dict(conn.execute("""SELECT m.id,p.id FROM meals m
        JOIN menu_offers o ON o.id=m.offer JOIN menu_windows w ON w.id=o.window_id
        JOIN menu_places p ON p.id=w.place_id WHERE m.uid=? AND m.source NOT IN ('手填','手动录入','粘贴')""",
        (uid,)))
    for meal in meals:
        if meal["id"] in locations:
            meal["placeId"] = locations[meal["id"]]


def feedback_of(m):
    return {key:m.get(key,"") for key in FEEDBACK}


def write(conn, uid, area, field, value):
    if area == "profile":
        conn.execute("INSERT OR REPLACE INTO profiles VALUES(?,?,?)", (uid,field,dump(value)))
    elif area in ("favorite","blocked"):
        if value:
            conn.execute("INSERT OR IGNORE INTO marks VALUES(?,?,?)",(uid,area,field))
        else:
            conn.execute("DELETE FROM marks WHERE uid=? AND kind=? AND offer=?", (uid,area,field))
    elif area == "orders":
        if value is None:
            conn.execute("DELETE FROM reported_orders WHERE uid=? AND id=?",(uid,field))
        else:
            conn.execute("INSERT OR REPLACE INTO reported_orders VALUES(?,?,?)",(uid,field,dump(value)))
    elif area == "meals":
        if value is None:
            conn.execute("DELETE FROM meals WHERE uid=? AND id=?", (uid,field))
        else:
            m = value
            conn.execute("""INSERT INTO meals VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                         ON CONFLICT(uid,id) DO UPDATE SET name=excluded.name,price_cents=excluded.price_cents,
                         spec=excluded.spec,category=excluded.category,location=excluded.location,
                         day=excluded.day,period=excluded.period""",
                         (uid,field,m["offer"] or None,m["name"],m["priceCents"],m["spec"],m["category"],
                          m["location"],m["day"],m["period"],m["at"],m["source"]))
            write(conn,uid,"feedback",field,feedback_of(m))
    elif area == "feedback":
        conn.execute("DELETE FROM feedback WHERE uid=? AND meal_id=?", (uid,field))
        if value and any(value.values()):
            conn.execute("INSERT INTO feedback VALUES(?,?,?,?,?,?)",
                         (uid,field,*(value[k] for k in FEEDBACK)))
    elif area == "history":
        if value is None:
            conn.execute("DELETE FROM selection_history WHERE uid=? AND id=?", (uid,field))
        else:
            conn.execute("INSERT INTO selection_history VALUES(?,?,?,?,?,?,?)",
                         (uid,field,value["day"],value["period"],dump(value["ids"]),value["chosen"],value["at"]))
            if "exploration" in value:
                conn.execute("INSERT INTO exploration_choices VALUES(?,?,?)",(uid,field,value["exploration"]))
    else:
        raise ValueError("unrecognized ledger resource")


def import_legacy(conn, uid, normalized_state):
    """Private migration entry. Called only after full validation and quarantine."""
    if conn.execute("SELECT 1 FROM ledger_heads WHERE uid=?", (uid,)).fetchone():
        return False
    data = normalized_state
    need(type(data) is dict and data.get("version",1)==1 and not data.keys()-{"version","revision","profile","favorites","blocked","meals","history"})
    need(type(data["revision"]) is int and data["revision"] >= 0)
    conn.execute("INSERT INTO ledger_heads VALUES(?,?)", (uid,max(1,data["revision"])))
    for key,val in data.get("profile",{}).items():
        need(key in PROFILE)
        write(conn,uid,"profile",key,val)
    for kind,field in [("favorite","favorites"),("blocked","blocked")]:
        for offer in data.get(field,[]):
            write(conn,uid,kind,offer,True)
    for area in ["meals","history"]:
        values = data.get(area,[])
        need(len({v["id"] for v in values}) == len(values))
        for item in values:
            if area == "meals":
                need(item["source"] in ("公开目录","手动录入","手填","推荐"),"invalid_source")
            write(conn,uid,area,item["id"],item)
    return True


def known_day(value, today):
    try:
        need(isinstance(value,str) and date.fromisoformat(value).isoformat()==value and value<=today, "bad_day")
    except ValueError:
        raise Problem(400,"bad_day") from None
    return value


def selected(conn, personal, data, purpose):
    if __package__:
        from . import ranking
    else:
        import ranking
    need(type(data.get("context")) is dict and isinstance(data.get("offer"), str))
    return ranking.validate(conn,personal,data["offer"],data["context"],purpose)


def check_feedback(cfg, meal):
    for k, field in [("rating","ratings"),("note","notes"),("action","actions")]:
        need(meal[k] == "" or meal[k] in cfg[field],"bad_feedback")
    need(meal["action"] != "只避开这道菜" or meal["offer"],"missing_offer")
    meal["comment"] = store.field(meal["comment"],120,True)


def confirm_suggestion(conn, personal, data, cfg):
    """Recompute the account's suggestion in the same write transaction as the action."""
    if __package__:
        from . import ranking
    else:
        import ranking
    need(set(data)=={"mealId","action","confirmSuggestion"} and data["action"]=="以后少油",
         "bad_suggestion")
    consent = data["confirmSuggestion"]
    need(type(consent) is dict and set(consent) in ({"sources","config_version"},
                                                    {"sources","config_version","campus"}), "bad_suggestion")
    site = consent.get("campus", cfg["campus"])
    sources = consent["sources"]
    version = consent["config_version"]
    need(site in cfg["campuses"] and type(version) is int and version >= 0 and
         type(sources) is list and all(type(s) is str and 0 < len(s) <= 128 for s in sources) and
         len(set(sources)) == len(sources), "bad_suggestion")
    current = policy.get(conn, site)
    suggestion = ranking.feedback_suggestion(personal, current)
    if (not suggestion or suggestion["mealId"] != data["mealId"] or version != current["config_version"]
            or set(suggestion["sources"]) != set(sources)):
        raise Problem(409,"suggestion_changed",revision=personal["revision"])
    return current


def profile_patch(conn, old, data, *, undo=False):
    need(not data.keys()-set(PROFILE)-PROFILE_DEFAULTS.keys())
    profile = old | data
    if "onboardingState" in data:
        choices = ("skipped", "completed", "") if undo else ("skipped", "completed")
        need(data["onboardingState"] in choices, "bad_onboarding_state")
    need(type(profile["strictNoSpice"]) is bool, "bad_restriction")
    site = profile["campus"]
    need(site=="" or site in policy.get(conn)["campuses"],"bad_campus")
    cfg = policy.get(conn,site or None)
    place = store.field(profile["place"],80,True)
    if place and not conn.execute("SELECT 1 FROM menu_places WHERE campus=? AND name=?", (site,place)).fetchone():
        raise Problem(400,"bad_place")
    profile["place"] = place
    if "budget" in data or "budgetCents" in data:
        if __package__:
            from . import ranking
        else:
            import ranking
        cents = ranking.limit_cents(data,nullable=True)
        # One logical limit. Whole yuan stay readable by legacy clients.
        whole = cents is not None and cents%100 == 0
        profile.update(budget=cents//100 if whole else None, budgetCents=None if whole else cents)
    store.labels(profile["likes"],cfg["tags"])
    store.labels(profile["avoids"],cfg["allergens"])
    need(profile["spice"]=="" or profile["spice"] in cfg["spice"],"bad_spice")
    return profile


def meal_patch(conn, personal, data, cfg, today, now):
    editing = "id" in data
    key = store.field(data["id"],128) if editing else str(uuid.uuid4())
    prior = next((x for x in personal["meals"] if x["id"]==key),None)
    if editing and prior is None:
        raise Problem(404,"unknown_meal")
    if editing and data.get("delete") is True:
        need(set(data)=={"id","delete"})
        return key,None
    fields = set(FEEDBACK)
    if not editing and "offer" in data:
        need(not data.keys()-fields-{"offer","context","source"} and data.get("source","推荐")=="推荐")
        item = selected(conn, personal, data, "meals")
        meal = dict(id=key,offer=item["id"],name=item["name"],priceCents=item["priceCents"],
                    spec=item["spec"],category=item["category"],location=" · ".join(
                        v for v in (item["place"],item["stall"]) if v),
                    day=item["checked"],period=item["period"],at=now,source="推荐")
    elif editing and prior["offer"]:
        # The confirmed offer's price/name snapshot belongs to that purchase.
        need(not data.keys()-fields-{"id"} and data.keys() & fields)
        meal = prior.copy()
    else:
        manual = {"name","day","period","priceCents","spec","category","location"}
        if editing:
            need(not data.keys()-fields-manual-{"id"} and len(data)>1)
        else:
            need(not data.keys()-fields-manual-{"source"} and data.get("source") in ("手填","手动录入","粘贴"))
            need({"name","day","period"} <= data.keys())
        source = "粘贴" if data.get("source") == "粘贴" else "手填"
        meal = prior.copy() if editing else dict(id=key,offer="",spec="",category="",location="",source=source,at=now,priceCents=None)
        meal.update({k:data[k] for k in manual & data.keys()})
        meal["name"] = store.field(meal["name"],100)
        for k in ("spec","location"):
            meal[k] = store.field(meal[k],256 if k=="location" else 120,True)
        if meal["day"]!="":
            known_day(meal["day"],today)
        need(meal["period"] in cfg["periods"] and
             (meal["category"]=="" or meal["category"] in cfg["categories"]),"bad_meal")
        price = meal["priceCents"]
        need(price is None or type(price) is int and 0<=price<=1_000_000,"bad_price")
    meal.update(feedback_of(prior or {}))
    meal.update({k:data[k] for k in fields & data.keys()})
    check_feedback(cfg,meal)
    return key,meal


def patch(conn, personal, area, data, now):
    """Build a list of (scope, field, replacement) before touching any personal rows."""
    if area=="profile":
        profile = profile_patch(conn,personal["profile"],data)
        changed = {k for k,v in profile.items() if v!=personal["profile"].get(k)}
        # Undo is sparse by field. Always version both encodings, even when one
        # stays null, so a stale undo can never resurrect an overlapping amount.
        if changed & {"budget","budgetCents"}:
            changed.update(("budget","budgetCents"))
        return [("profile",k,profile[k]) for k in sorted(changed)], projected_profile(profile)
    if area=="marks":
        need(data.get("kind") in ("favorite","blocked") and type(data.get("enabled")) is bool)
        need({"offer","kind","enabled"}<=data.keys() and not data.keys()-{"offer","kind","enabled","context"})
        kind,offer,enabled = data["kind"], store.identifier(data["offer"]),data["enabled"]
        if enabled:
            selected(conn,personal,data,"marks")
        elif offer not in personal["favorites" if kind=="favorite" else "blocked"]:
            raise Problem(404,"unknown_mark")
        return [(kind,offer,enabled)],dict(kind=kind,offer=offer,enabled=enabled)
    campus = personal["profile"]["campus"] or None
    cfg,today = policy.get(conn,campus),policy.today(conn,campus)
    if area=="orders":
        if data.get("kind")=="order_import":
            if __package__:
                from . import order_import
            else:
                import order_import
            return order_import.batch(data,personal["orders"],cfg,today,now)
        allowed={"id","delete","source","day","name","period","category","location","priceCents","spec"}
        need(not data.keys()-allowed and data.get("source","手录订单")=="手录订单")
        current=next((r for r in personal["orders"] if data.get("id")==r["id"]),None)
        if current and current.get("sourceKey") and not data.get("delete"):
            need(len(data)>1 and not data.keys()-{"id","day","name","period","location","priceCents"})
            revised=current|data
            for k in ("name","location"):
                revised[k]=store.field(revised[k],100,True)
            need(bool(revised["name"] or revised["location"]))
            if revised["day"]!="":
                known_day(revised["day"],today)
            need(revised["period"]=="" or revised["period"] in cfg["periods"])
            price=revised["priceCents"]
            need(price is None or type(price) is int and 0<=price<=1_000_000)
            return [("orders",current["id"],revised)],revised
        fields=dict(data)
        if "id" not in fields:
            fields["source"]="手填"
        else:
            fields.pop("source",None)
        key,order=meal_patch(conn,dict(personal,meals=personal["orders"]),fields,cfg,today,now)
        if order:
            order["source"]="手录订单"
        return [("orders",key,order)],order or dict(id=key,deleted=True)
    if area=="meals":
        if "merge" in data:
            need(set(data)=={"id","merge"} and data["id"]!=data["merge"])
            first,other=(next((m for m in personal["meals"] if m["id"]==data[k]),None) for k in ("id","merge"))
            if not first or not other:
                raise Problem(404,"unknown_meal")
            # Never discard a different feedback, price, or offer association.
            need(all(first[k]==other[k] for k in first if k not in ("id","at")),"different_receipts")
            return [("meals",other["id"],None)],dict(id=other["id"],deleted=True,kept=first["id"])
        key,meal = meal_patch(conn, personal, data, cfg, today, now)
        return [("meals",key,meal)],meal or dict(id=key,deleted=True)
    if area=="feedback":
        key = store.field(data.get("mealId"),128)
        meal = next((m for m in personal["meals"] if m["id"]==key),None)
        if not meal:
            raise Problem(404,"unknown_meal")
        if "confirmSuggestion" in data:
            cfg = confirm_suggestion(conn,personal,data,cfg)
            changed = dict(meal,action=data["action"])
            check_feedback(cfg,changed)
            values = feedback_of(changed)
        elif data.get("delete") is True:
            need(set(data)=={"delete","mealId"})
            need(any(feedback_of(meal).values()),"no_feedback")
            values = feedback_of({})
        else:
            need(not data.keys()-set(FEEDBACK)-{"mealId"} and len(data)>1)
            changed = meal | data
            check_feedback(cfg,changed)
            values = feedback_of(changed)
        return [("feedback",key,values)],dict(mealId=key,**values)
    if area=="history":
        if data.get("delete") is True:
            need(set(data) == {"delete"})
            rows = [("history",h["id"],None) for h in personal["history"]]
            return rows,dict(removed=len(rows))
        need(set(data)-{"context"}=={"day","period","ids","chosen"})
        if "context" in data:
            context=data["context"]
            need(type(context) is dict and all(context.get(k)==data[k] for k in ("day","period")))
            offer = selected(conn,personal,dict(offer=data["chosen"],context=context),"meals")
            data={k:v for k,v in data.items() if k!="context"}
            if context.get("explore"):
                if __package__:
                    from . import explore
                else:
                    import explore
                data["exploration"]=explore.outcome(explore.recent(conn,personal,data["day"]),offer)
        ids = data["ids"]
        need(type(ids) is list and 1<=len(ids)<=cfg["topN"] and all(isinstance(x,str) for x in ids))
        need(len(set(ids))==len(ids) and data["chosen"] in ["",*ids] and data["period"] in cfg["periods"])
        known_day(data["day"],today)
        for offer in ids:
            if not conn.execute("""SELECT 1 FROM menu_offers o LEFT JOIN menu_retired r ON r.offer_id=o.id
                               WHERE o.id=? AND r.offer_id IS NULL""",(offer,)).fetchone():
                raise Problem(404,"unknown_offer")
        row = dict(data,id=str(uuid.uuid4()),at=now)
        return [("history",row["id"],row)],row
    raise Problem(404,"unknown_resource")


def previous(personal, area, field):
    if area=="profile":
        if field=="budgetCents":
            return personal["profile"].get(field)
        return personal["profile"][field]
    if area in ("favorite","blocked"):
        return field in personal["favorites" if area=="favorite" else "blocked"]
    source = personal["meals" if area=="feedback" else area]
    entry = next((r for r in source if r["id"]==field),None)
    return feedback_of(entry) if area=="feedback" else entry


def request_key(key):
    need(isinstance(key,str) and REQUEST.fullmatch(key),"bad_request_id")
    return key


def undo_patch(conn, uid, data, personal):
    need(set(data)=={"target"})
    record = conn.execute("SELECT * FROM ledger_requests WHERE uid=? AND request_id=?",
                          (uid,request_key(data["target"]))).fetchone()
    if not record:
        raise Problem(404,"unknown_request")
    rev = record["revision"]
    changes = []
    if record["resource"]!="undo":
        for area,field,value in conn.execute("""SELECT area,field,previous FROM ledger_changes
                WHERE uid=? AND revision=?""",(uid,rev)):
            if value is None:
                raise Problem(409,"undo_conflict",revision=personal["revision"])
            old = json.loads(value)
            if area in ("favorite","blocked") and old and conn.execute(
                    "SELECT 1 FROM menu_retired WHERE offer_id=?", (field,)).fetchone():
                raise Problem(409,"offer_gone",revision=personal["revision"])
            changes.append((area,field,old))
    if not changes:
        raise Problem(409,"undo_conflict",revision=personal["revision"])
    if record["resource"]=="profile":
        profile_patch(conn, personal["profile"], {k:v for _,k,v in changes}, undo=True)
    return changes,dict(target=data["target"],resource=record["resource"])


def receipt(row, head):
    result = dict(revision=row["revision"],requestId=row["request_id"],resource=row["resource"],
                  at=row["at"],replay=True,currentRevision=head)
    if row["revision"] == head:
        result["result"] = json.loads(row["result"])
        if row["resource"] == "profile":
            result["result"] = projected_profile(result["result"])
    return result


def mutate(conn, uid, area, body):
    need(type(body) is dict and set(body)=={"requestId","base","data"})
    key = request_key(body["requestId"])
    base,data = body["base"],body["data"]
    need(type(base) is int and 0 <= base <= MAX_REVISION and type(data) is dict and data)
    head = revision(conn,uid)
    digest = request_digest(area,base,data)
    done = conn.execute("SELECT * FROM ledger_requests WHERE uid=? AND request_id=?",(uid,key)).fetchone()
    if done:
        if done["digest"]!=digest:
            raise Problem(409,"request_id_reused",revision=head)
        if done["revision"]!=head:
            raise Problem(409,"changed",revision=head)
        return receipt(done,head)
    if base!=head:
        raise Problem(409,"changed",revision=head)
    if head == MAX_REVISION:
        raise Problem(503,"ledger_revision_exhausted")
    now = policy.now()*1000
    personal = personal_state(conn,uid)
    if area in ("orders","undo"):
        personal["orders"]=orders(conn,uid)
    if area=="undo":
        changes,result = undo_patch(conn,uid,data,personal)
    else:
        changes,result = patch(conn,personal,area,data,now)

    # Ledger head and receipts advance inside the same transaction. Clearing
    # superseded payloads keeps receipt queries from disclosing removed data.
    next_rev = head+1
    conn.execute("INSERT OR IGNORE INTO ledger_heads VALUES(?,0)", (uid,))
    if conn.execute("UPDATE ledger_heads SET revision=? WHERE uid=? AND revision=?",
                    (next_rev,uid,head)).rowcount!=1:
        raise Problem(409,"changed",revision=revision(conn,uid))
    conn.execute("UPDATE ledger_requests SET result=NULL WHERE uid=? AND revision=?", (uid,head))
    conn.execute("INSERT INTO ledger_requests VALUES(?,?,?,?,?,?,?)",
                 (uid,key,digest,area,next_rev,now,dump(result)))
    for scope,field,replacement in changes:
        # Feedback depends on a specific meal. Concurrent removal or editing
        # invalidates either undo, even for A -> B -> A content.
        related = ("meals","feedback") if scope in ("meals","feedback") else (scope,scope)
        conn.execute("""UPDATE ledger_changes SET previous=NULL WHERE uid=? AND field=?
                     AND area IN (?,?) AND previous IS NOT NULL""",(uid,field,*related))
        before = None if area=="undo" else dump(previous(personal,scope,field))
        conn.execute("INSERT INTO ledger_changes VALUES(?,?,?,?,?)", (uid,next_rev,scope,field,before))
        write(conn,uid,scope,field,replacement)
    return dict(revision=next_rev,requestId=key,resource=area,at=now,replay=False,result=result)


def orders(conn,uid):
    return [json.loads(row[0]) for row in conn.execute(
        "SELECT payload FROM reported_orders WHERE uid=? ORDER BY rowid DESC",(uid,))]


def report(personal, query, today):
    try:
        pairs = parse_qsl(query,strict_parsing=True,keep_blank_values=True,max_num_fields=12,errors="strict")
    except ValueError:
        raise Problem(400,"bad_query") from None
    params = dict(pairs)
    filter_keys = {"day","period","name","category","rating","source","note","action","location","offer"}
    need(len(params)==len(pairs) and not params.keys()-filter_keys-{"range"} and
         all(0<len(v)<=120 for v in params.values()),"bad_query")
    scope = params.pop("range","all")
    need(scope in ("all","week","month","unknown","last7","last30"),"bad_query")
    end = date.fromisoformat(today)
    offsets = {"week":end.weekday(),"month":end.day-1,"last7":6,"last30":29}
    start = (end-timedelta(days=offsets.get(scope,0))).isoformat()
    missing = {"day":"日期不明","category":"未分类","source":"来源不明","note":"未填原因"}
    def bucket(m,k):
        return m[k] or missing.get(k,"")
    items,placed = [],[]
    for pos,m in enumerate(personal["meals"]+personal.get("orders",[])):
        day = m["day"]
        if scope in offsets and not start<=day<=today:
            continue
        if scope=="unknown" and day:
            continue
        if any((v not in m[k] if k in ("name","location") else v!=bucket(m,k)) for k,v in params.items()):
            continue
        (items if pos<len(personal["meals"]) else placed).append(m)
    items.sort(key=lambda m:(m["day"],m["at"]),reverse=True)
    return dict(ordered=len(placed),orders=placed,count=len(items),meals=items,priceCents=sum(m["priceCents"] or 0 for m in items),
                unpriced=sum(m["priceCents"] is None for m in items),
                feedback=sum(bool(m["note"] or m["comment"] or m["action"] not in ("","仅记录")) for m in items),
                liked=sum(m["rating"]=="喜欢" for m in items),undated=sum(not m["day"] for m in items),
                groups={k:dict(Counter(bucket(m,k) for m in items if bucket(m,k)))
                        for k in ["category","period","source","day","name","rating","note","action"]})


def handle(conn,user,method,path,body,query=""):
    uid = user["uid"]
    if not uid:
        raise Problem(403,"missing_uid")
    area = path.removeprefix("/v2/me/") if path!="/v2/me" else ""
    if method=="POST" and area in (*RESOURCES,"undo"):
        need(not query,"bad_query")
        return mutate(conn,uid,area,body)
    if method!="GET" or area not in (*RESOURCES,"","report") and not area.startswith("requests/"):
        raise Problem(404,"unknown_resource")
    need((area=="report" or not query) and (body is None or body=={}),"bad_query")
    if area.startswith("requests/"):
        key = request_key(area.removeprefix("requests/"))
        row = conn.execute("SELECT * FROM ledger_requests WHERE uid=? AND request_id=?", (uid,key)).fetchone()
        if not row:
            raise Problem(404,"unknown_request")
        reply = receipt(row,revision(conn,uid))
        if row["resource"] == "meals" and "result" not in reply:
            # A later write cleared the original payload. Never infer the meal from
            # its name or timestamp, or read a tombstone or another user's record.
            live = conn.execute("""SELECT m.id FROM ledger_changes c
                                   JOIN meals m ON m.uid=c.uid AND m.id=c.field
                                   WHERE c.uid=? AND c.revision=? AND c.area='meals'""",
                                (uid,row["revision"])).fetchone()
            if live:
                reply["liveMealId"] = live["id"]
        return reply
    personal = personal_state(conn,uid)
    if not area:
        return personal
    result = dict(revision=personal["revision"])
    if area in ("report","orders"):
        personal["orders"]=orders(conn,uid)
    if area=="marks":
        result.update(favorites=personal["favorites"],blocked=personal["blocked"])
    elif area=="feedback":
        result[area] = [dict(mealId=m["id"],**feedback_of(m)) for m in personal["meals"]
                        if any(feedback_of(m).values())]
    elif area=="report":
        result[area] = report(personal,query,policy.today(conn,personal["profile"]["campus"] or None))
    else:
        result[area] = personal[area]
    return result
