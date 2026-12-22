"""US11. Pure, owner-scoped additions to the existing eligibility and scoring pipeline."""
from datetime import date, timedelta
if __package__:
    from . import catalog_store as store
else:
    import catalog_store as store


def recent(conn,state,day):
    end = date.fromisoformat(day)
    start = (end-timedelta(days=29)).isoformat()
    yesterday = (end-timedelta(days=1)).isoformat()
    meals = [m for m in (state or {}).get("meals",[]) if start<=m["day"]<=day]
    ids = sorted({m["offer"] for m in meals if m.get("offer")})
    places, windows = {}, set()
    for offset in range(0,len(ids),400):
        chunk = ids[offset:offset+400]
        for key,window,place in conn.execute("""SELECT o.id,w.id,w.place_id FROM menu_offers o
                  JOIN menu_windows w ON w.id=o.window_id WHERE o.id IN ("""+",".join("?"*len(chunk))+")",chunk):
            places[key]=place
            windows.add(window)
    prior = [places.get(m.get("offer")) for m in meals if m["day"]==yesterday]
    names = {store.normalized(m["name"]) for m in meals if m.get("name")}
    return dict(ids=set(ids),windows=windows,names=names,samples=len(meals),
                places=sorted(set(prior)-{None}),unknown=prior.count(None))


def outcome(history,row):
    if not history["samples"]:
        return "无近期记录"
    known = row["id"] in history["ids"] or store.normalized(row["name"]) in history["names"]
    return "近30日已记录" if known else "近30日未记录"


def bonuses(row,signals,f,tags,omit=None):
    for tag in [t for t in sorted(tags.intersection(f.get("softLikes",[]))) if "meal:"+t!=omit][:2]:
        yield "meal:"+tag,"这餐想吃"+tag,1,"meal"
    h = signals.get("activity")
    if not h:
        return
    if outcome(h,row)=="近30日未记录":
        yield "newDish","近30日未记录的菜",2,"meals"
    if h["windows"] and row["windowId"] and row["windowId"] not in h["windows"]:
        yield "newWindow","近30日未记录的窗口",1,"meals"
    ref = signals.get("anchor")
    if (ref and ref.get("hasStaple") is True and row.get("hasStaple") is True
            and row["stapleKind"]!=ref["stapleKind"]):
        yield "staple","从"+ref["stapleKind"]+"换成"+row["stapleKind"],1,"meal"


def diversify(ordered):
    for i in range(1,min(len(ordered),3)):
        seen = {r["windowId"] for r in ordered[:i]}
        cats = {r["category"] for r in ordered[:i]}
        options = [j for j in range(i,len(ordered))
                   if ordered[j]["score"]>=ordered[i]["score"]-2
                   and ordered[j]["windowId"] and ordered[j]["windowId"] not in seen]
        if options:
            j = min(options,key=lambda n:(ordered[n]["category"] in cats,n))
            ordered.insert(i,ordered.pop(j))
    return ordered
