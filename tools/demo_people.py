"""Generated students and activity, for the empty ephemeral demo catalog only."""
from datetime import date,timedelta
import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
from unittest.mock import patch
from uuid import uuid4

import companions
import ledger
import policy
import public_api
import reviews
import server

# No orders, credentials, comments or identifiers are copied from a real account.
TASTES=("清淡","家常","浓味")
SHOP_COMMENTS=(
    ("服务好","能把调料分开，和同学分着吃很方便。"),
    ("出餐快","午休时间短，点好以后很快就拿到了。"),
    ("出品稳定","第二次选这家，味道和上次差不多。"),
    ("价格实惠","选小份就够了，还能给下午留点预算。"),
    ("服务好","第一次来，问份量的时候讲得很清楚。"),
    ("出品稳定","这周已经选了两次，还是喜欢熟悉的口味。"),
    ("价格实惠","想简单吃一餐的时候经常选这里。"),
    ("出餐快","下午第一节有课，这次时间刚好。"),
)
DISH_COMMENTS=(
    ("味道好","第一口就很合口味，下次还想点。"),
    ("分量足","一个人吃正好，不用再加别的。"),
    ("性价比高","这个价位能吃饱，适合平常午餐。"),
    ("口感好","口感不错，趁热吃更合适。"),
    ("味道好","这次选对了，和我平常吃的很搭。"),
    ("分量足","比想象中份量多，适合刚下课的时候。"),
    ("口感好","我喜欢这个口感，搭杯茶挺好。"),
    ("性价比高","预算有限时也愿意再选。"),
)


def _passwords():
    source=os.environ.get("CB_DEMO_ACCOUNTS")
    if not source:
        return [secrets.token_hex(20) for _ in TASTES]
    path=Path(source).resolve()
    if not path.is_absolute() or path.is_relative_to(Path(__file__).resolve().parents[1]) or path.stat().st_size>4096:
        raise ValueError("use a private account file outside this checkout")
    try:
        rows=json.loads(path.read_text("utf-8-sig"))
        if type(rows) is not list or len(rows)!=len(TASTES):
            raise ValueError
        for i,row in enumerate(rows):
            if row["user"]!=f"diner{i+1}" or not 8<=len(row["password"])<=128:
                raise ValueError
        return [r["password"] for r in rows]
    except (ValueError,TypeError,KeyError):
        raise ValueError("invalid isolated account file") from None


def _students(conn):
    for i,password in enumerate(_passwords()):
        server.create_user(conn,f"diner{i+1}",password)
    # Additional fixture participants have no usable login secret. Random opaque
    # verifier values are not associated with any password, even in this sandbox.
    for n in range(4,65):
        conn.execute("INSERT INTO users(name,uid,salt,password_hash,role) VALUES(?,?,?,?,'student')",
                     (f"diner{n}",secrets.token_hex(16),secrets.token_bytes(16),secrets.token_bytes(32)))
    return list(conn.execute("SELECT * FROM users WHERE role='student' ORDER BY length(name),name"))


def _public(conn,people,now):
    # Interleave fictional dates. All comments pass through ordinary rating
    # validation, rate checks, revision tracking and aggregation.
    targets=list(conn.execute("""SELECT 'place',id,'shop' FROM menu_places
        UNION ALL SELECT 'offer',id,json_extract(seed,'$.kind') FROM menu_offers ORDER BY 1,2"""))
    clock=now-(len(targets)+1)*4*3600
    with patch.object(policy,"now",return_value=clock) as point:
        for n,(kind,key,origin) in enumerate(targets):
            items=SHOP_COMMENTS if kind=="place" else DISH_COMMENTS
            # Comparable public rating signals across the fixed campus lunch set
            # preserve the established price/taste regression on the same menu.
            stars=(5,4,4,5,4,4) if origin=="校内" else (
                (4,5,4,4,5),(5,4,5,4,4,4),(5,4,4,5,5,4,5),(4,4,5,4,4,4,5,4))[n%4]
            for pos,value in enumerate(stars):
                point.return_value=clock+n*4*3600+pos*1500
                actor=people[(n*13+pos*9)%len(people)]
                tag,text=items[(n*3+pos)%len(items)]
                reviews.handle(conn,actor,"PUT",f"/v2/reviews/{kind}/{key}",
                    dict(requestId=str(uuid4()),baseRevision=0,stars=value,tags=[tag],comment=text),"")


def _write(conn,user,resource,**fields):
    uid=user["uid"]
    body=dict(requestId=str(uuid4()),base=ledger.revision(conn,uid),data=fields)
    result=ledger.mutate(conn,uid,resource,body)
    if resource=="meals":
        companions.on_meal(conn,user,body,result)
    return result["result"]


def _personal(conn,user,dishes,index,now):
    taste=TASTES[index]
    _write(conn,user,"profile",campus="粤海",likes=[taste],onboardingState="completed",budget=15+index)
    past=[]
    for days in (6,4,2,1):
        dish=dishes[(index*3+days)%10]
        with patch.object(policy,"now",return_value=now-days*86400):
            day=policy.today(conn,"粤海")
            _write(conn,user,"meals",name=dish.name,location=dish.place+" · "+dish.stall,source="手填",
                   priceCents=dish.cents,day=day,period="午餐",rating="喜欢" if days in (2,4) else "一般",
                   note="太油" if index==0 and days==1 else "")
            _write(conn,user,"orders",name=dish.name,priceCents=dish.cents,day=day,
                   location=dish.place,period="午餐",source="手录订单")
            past.append(dict(name=("菌菇拌面","鱼片粥","三鲜水饺","鸡肉饭")[days%4],
                location=("梧桐小馆","海风粥铺","春禾食屋")[index],day=day,period="晚餐",
                priceCents=1080+days*70+index*50,sourceKey=hashlib.sha256(
                    f"generated/{index}/{days}".encode()).hexdigest(),allowSimilar=False))
    _write(conn,user,"orders",kind="order_import",version=1,confirmed=True,platform="meituan",items=past)


def _activity(conn,people,dishes,now):
    windows={}
    for d in dishes:
        if d.period=="午餐" and d.status=="供应":
            windows.setdefault((d.campus,d.place,d.stall),d)
    for actor in people:
        companions.heat(conn,actor["uid"],"consent",dict(views=True,meals=True,version=0),now)
    for index,d in enumerate(windows.values()):
        scope=dict(campus=d.campus,day=policy.today(conn,d.campus),period=d.period)
        _,meta=public_api.context(conn,d.campus)
        revision=conn.execute("SELECT revision FROM menu_offers WHERE id=?",(d.uid,)).fetchone()[0]
        context=scope|{k:meta[k] for k in public_api.PINS}|dict(revision=revision)
        alternatives=[item.uid for item in dishes if item.campus==d.campus and item.place==d.place and
                      item.period==d.period and item.uid!=d.uid and item.status=="供应" and item.cents<=1500][:2]
        for offset in range(12+index*3):
            actor=people[(index*10+offset)%len(people)]
            companions.heat(conn,actor["uid"],"visit",dict(campus=d.campus,offer=d.uid,version=1),now-offset*30)
            if offset<5+index%4:
                _write(conn,actor,"history",day=scope["day"],period=d.period,ids=[d.uid,*alternatives],
                       chosen=d.uid,context=context)
                _write(conn,actor,"meals",offer=d.uid,context=context,rating="喜欢" if offset%2 else "一般")
                if index==0 and offset<3:
                    _write(conn,actor,"marks",offer=d.uid,kind="favorite",enabled=True,context=context)


def seed(conn,dishes):
    db=Path(conn.execute("PRAGMA database_list").fetchone()[2]).resolve()
    if (not conn.in_transaction or db.name!="isolated.sqlite" or
            not db.is_relative_to(Path(tempfile.gettempdir()).resolve()) or
            not (db.parent/"reference.sqlite").exists() or
            conn.execute("SELECT count(*) FROM users").fetchone()[0]!=2 or
            conn.execute("SELECT count(*) FROM reviews").fetchone()[0]):
        raise RuntimeError("student fixtures require a new temporary demo catalog")
    now=policy.now()
    people=_students(conn)
    _public(conn,people,now)
    for index,actor in enumerate(people[:3]):
        _personal(conn,actor,dishes,index,now)
    _activity(conn,people,dishes,now)
