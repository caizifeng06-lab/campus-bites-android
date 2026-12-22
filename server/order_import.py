"""US17. Convert authorized order list crops to temporary private suggestions only."""
import base64
from datetime import date
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import threading
import uuid

if __package__:
    from . import catalog_store as store, ledger
else:
    import catalog_store as store, ledger

Problem=store.Problem
need=ledger.need
_SLOT=threading.BoundedSemaphore(1)
MAX_BYTES=1_400_000
MONEY=re.compile(r"[¥￥]\s*([0-9]{1,5})(?:[.．]([0-9]{1,2}))?")
PRIVATE=re.compile(r"电话|手机|地址|收件|收货|订单号|尾号|联系|隐私|备注|配送员|[0-9]{6,}|[@*]")
DATE=re.compile(r"(20\d\d)[年./-](\d{1,2})[月./-](\d{1,2})(?:日)?(?:\s+([0-2]?\d):[0-5]\d)?")
NON_FOOD=re.compile(r"餐具|发票|配送|打包费|骑手|再来一单|订单|退款|优惠|红包|折扣|[￥¥]|^共.{1,2}件|^已完成|评价")


def run_ocr(jpeg):
    executable=os.environ.get("CB_ORDER_PYTHON","")
    if not executable or not Path(executable).is_absolute() or not Path(executable).is_file():
        raise Problem(503,"recognition_disabled")
    if not _SLOT.acquire(blocking=False):
        raise Problem(429,"recognition_busy",retryAfter=5)
    try:
        # Only pass OS runtime variables to the isolated interpreter, never other integration keys.
        env={k:v for k,v in os.environ.items()
             if k.upper() in ("SYSTEMROOT","WINDIR","TEMP","TMP","LANG","LC_ALL")}
        proc=subprocess.run([executable,"-I","-B",str(Path(__file__).with_name("order_ocr_worker.py"))],
                            input=jpeg,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                            env=env,timeout=20,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if proc.returncode==2:
            raise Problem(400,"unreadable_order")
        if proc.returncode or len(proc.stdout)>256_000:
            raise ValueError
        lines,width=json.loads(proc.stdout)
        if type(width) is not int or not 160<=width<=1920 or type(lines) is not list or len(lines)>600:
            raise ValueError
        for x,y,text,score in lines:
            if (type(x) is not int or type(y) is not int or type(text) is not str or len(text)>512 or
                    type(score) not in (float,int) or not math.isfinite(score) or not 0<=score<=1):
                raise ValueError
        return lines,width
    except subprocess.TimeoutExpired:
        raise Problem(504,"recognition_timeout") from None
    except (ValueError,TypeError,RecursionError,OSError):
        raise Problem(502,"recognition_failed") from None
    finally:
        _SLOT.release()


def safe(text):
    return text.isprintable() and not PRIVATE.search(text)


def calendar(lines):
    values=set()
    for _,_,text,score in lines:
        hit=DATE.fullmatch(text.removeprefix("下单时间").strip(":： "))
        if hit and score>=.75:
            try:
                d=date(*(int(v) for v in hit.groups()[:3])).isoformat()
            except ValueError:
                continue
            h=int(hit[4]) if hit[4] else -1
            period=("早餐" if 5<=h<10 else "午餐" if 10<=h<15 else "晚餐" if 17<=h<21
                    else "夜宵" if 21<=h<24 or 0<=h<3 else "")
            values.add((d,period))
    return values.pop() if len(values)==1 else ("","")


def cards(lines,width):
    """Meituan history cards. Use status row + right-hand price/quantity, not discounts."""
    words=sorted(((x*960/width,y*960/width,s.strip(),score) for x,y,s,score in lines),
                 key=lambda w:(w[1],w[0]))
    headers=[(y,s) for x,y,s,q in words if x>730 and q>=.51 and
             s in ("已完成","订单完成","已送达","已取消","退款成功","已退款","待付款","已关闭")]
    result=[]
    for i,(top,status) in enumerate(headers):
        if status not in ("已完成","订单完成","已送达"):
            continue
        bottom=min(top+470,headers[i+1][0]-30 if i+1<len(headers) else top+470)
        group=[w for w in words if top-26<=w[1]<bottom]
        sellers=sorted((x,t,q) for x,y,t,q in group if 125<x<735 and abs(y-top)<24 and safe(t))
        seller="".join(t for x,t,q in sellers) if sellers and min(w[2] for w in sellers)>=.63 else ""
        if not 2<=len(seller)<=100 or NON_FOOD.search(seller):
            seller=""
        quantity=next((y for x,y,t,q in group if x>=746 and re.fullmatch(r"共.{1,3}件",t)),None)
        amounts=[(y,MONEY.fullmatch(t),q) for x,y,t,q in group if x>=735 and 85<y-top<285 and
                 (quantity is None or 10<quantity-y<70) and MONEY.fullmatch(t)]
        price=None
        price_y=top+185
        if len(amounts)==1:
            price_y,match,score=amounts[0]
            if score>=.59:
                price=int(match[1])*100+int((match[2] or "").ljust(2,"0"))
                if price>1_000_000:
                    price=None
        rows=[(y,t,q) for x,y,t,q in group if 225<x<745 and -51<=y-price_y<=53 and
              safe(t) and not NON_FOOD.search(t) and not DATE.search(t) and len(t)>=2]
        captions=[t for x,y,t,q in group if 22<x<710 and 69<y-price_y<141 and
                  safe(t) and not NON_FOOD.search(t) and q>=.67 and len(t)>=2]
        title="".join(t for y,t,q in rows) if rows and min(w[2] for w in rows)>=.75 else ""
        hint=" · ".join(captions)[:90] if not title else ""
        if re.search(r"[.…．]{2,}|…",title) or len(title)>100:
            hint,title=title[:90],""
        if not seller and not title and not hint:
            continue
        day,period=calendar(group)
        result.append(dict(name=title,location=seller,priceCents=price,day=day,period=period,hint=hint,
                           confidence=dict(name="review" if title else "unknown",
                                           location="review" if seller else "unknown",
                                           price="review" if price is not None else "unknown",
                                           day="review" if day else "unknown",period="estimated" if period else "unknown")))
    return result[:12]


# Explicit adapter registry. Other providers require layout fixtures before enabling.
ADAPTERS={"meituan":cards,"eleme":None,"jd":None}


def similar(a,b):
    # OCR may change spacing and character width when the same screenshot is
    # cropped differently. A normalized match prompts review, never a merge.
    if a.get("priceCents") is None or a["priceCents"]!=b.get("priceCents"):
        return False
    if a["day"] and b["day"] and a["day"]!=b["day"]:
        return False
    shop=store.normalized(a.get("location") or "")
    return bool(shop and shop==store.normalized(b.get("location") or ""))


def route(conn,user,method,body,query):
    if method!="POST":
        raise Problem(405,"method")
    if not user or not user["uid"]:
        raise Problem(401,"session_expired")
    need(not query and type(body) is dict and set(body)=={"version","kind","consent","platform","jpeg"})
    need(type(body["version"]) is int and body["version"]==1 and body["kind"]=="order_import")
    if body["consent"] is not True:
        raise Problem(403,"consent_required")
    provider=body["platform"]
    need(type(provider) is str and provider in ADAPTERS)
    parse=ADAPTERS[provider]
    if not parse:
        raise Problem(503,"recognition_disabled")
    encoded=body["jpeg"]
    need(type(encoded) is str and len(encoded)<=1_870_000)
    try:
        jpeg=base64.b64decode(encoded,validate=True)
    except ValueError:
        raise Problem(400,"unreadable_order") from None
    need(len(jpeg)<=MAX_BYTES and jpeg.startswith(b"\xff\xd8\xff") and jpeg.endswith(b"\xff\xd9"))
    rows=parse(*run_ocr(jpeg))
    if not rows:
        raise Problem(422,"no_orders")
    prior=ledger.orders(conn,user["uid"])
    for pos,row in enumerate(rows):
        key=hashlib.sha256(jpeg+b"/"+str(pos).encode()).hexdigest()
        row.update(sourceKey=key,duplicate=any(m.get("sourceKey")==key for m in prior),
                   similar=any(similar(row,m) for m in prior+rows[:pos]))
    return dict(version=1,kind="order_import",platform=provider,items=rows)


def batch(data,existing,cfg,today,now):
    need(set(data)=={"version","kind","platform","confirmed","items"} and
         type(data["version"]) is int and data["version"]==1 and data["confirmed"] is True and
         data["kind"]=="order_import" and data["platform"]=="meituan")
    rows=data["items"]
    need(type(rows) is list and 1<=len(rows)<=12)
    changes=[]
    seen=set()
    saved={m.get("sourceKey") for m in existing}
    for raw in rows:
        need(type(raw) is dict and set(raw)=={"name","location","day","period","priceCents","sourceKey","allowSimilar"})
        key=raw["sourceKey"]
        need(type(key) is str and re.fullmatch("[0-9a-f]{64}",key) and key not in seen)
        seen.add(key)
        if key in saved:
            raise Problem(409,"duplicate_order")
        need(type(raw["allowSimilar"]) is bool)
        name=store.field(raw["name"],100,True)
        shop=store.field(raw["location"],100,True)
        need(bool(name or shop))
        price=raw["priceCents"]
        need(price is None or type(price) is int and 0<=price<=1_000_000)
        need(raw["period"]=="" or raw["period"] in cfg["periods"])
        day=ledger.known_day(raw["day"],today) if raw["day"]!="" else ""
        row=dict(name=name,location=shop,day=day,period=raw["period"],priceCents=price,
                 sourceKey=key,source="美团订单",id=str(uuid.uuid4()),at=now,
                 category="",offer="",spec="",rating="",comment="",note="",action="")
        if not raw["allowSimilar"] and any(similar(row,m) for m in existing+[c[2] for c in changes]):
            raise Problem(409,"similar_order")
        changes.append(("orders",row["id"],row))
    return changes,dict(imported=len(changes))
