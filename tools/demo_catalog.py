"""Offline fixtures only. Each run creates its own database and test clock.

Run with --catalog demo|fixed|history. No path, remote URL or credential inputs.
"""
import argparse
from contextlib import contextmanager, closing
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import secrets
import tempfile
from unittest.mock import patch
from uuid import uuid4

from import_media import dimensions
import migrate
import catalog_store as store
import media
import policy
import ranking
import server
from test_support import NOON
from test_ranking import seed

MODES = ('demo','fixed','history')
NOON_SCOPE = dict(campus='粤海',period='午餐',day='2026-12-21')
MAIN = '南区二楼餐厅·演示'
NOODLES = '03 面档'
FRY = '06 小炒'
RICE = '08 烧味'
CURRY = '荔天餐厅·演示'
WEST = '小西南餐厅·演示'
NORTH = '伐木餐厅·演示'


@dataclass(frozen=True)
class Dish:
    name: str
    cents: int
    tags: str
    # Explicit synthetic recipe declarations. Empty means unknown, never infer
    # the absence of allergens by reading a dish name or looking at a picture.
    free: str = ''
    asset: str = ''
    stall: str = FRY
    spec: str = '单份'
    category: str = '其他'
    place: str = MAIN
    campus: str = '粤海'
    period: str = '午餐'
    status: str = '供应'
    staple: str = ''  # Explicit recipe declaration; empty means not checked.

    @property
    def uid(self):
        return store.identity('demo-v1',self.campus,self.place,self.stall,self.name,self.spec)


DISHES = [
    Dish('牛肉炒河粉',900,'家常 不辣','花生 香菜 海鲜','ref_2_9',NOODLES,category='面食',staple='面食'),
    Dish('清汤抄手',950,'清淡 少油 不辣','花生 牛肉 海鲜','ref_wontons',NOODLES,category='面食',staple='面食'),
    Dish('西红柿炒蛋',1000,'家常 不辣','花生 香菜 牛肉 猪肉 海鲜','ref_9_0'),
    Dish('烧鸭套餐',1100,'浓味 家常','花生 香菜 牛肉 鸡蛋','ref_79_0',RICE,'套餐'),
    Dish('炸酱面',1150,'家常 浓味','海鲜 牛肉','ref_paste_noodles',NOODLES,category='面食',staple='面食'),
    Dish('宫保鸡丁',1200,'香辣 家常','海鲜 牛肉 猪肉','ref_8_3'),
    Dish('红油抄手',1250,'香辣 浓味','花生 牛肉','ref_chili_wontons',NOODLES,category='面食',staple='面食'),
    Dish('地三鲜',1300,'家常 不辣','花生 香菜 牛肉 猪肉 鸡蛋 海鲜','ref_44_1'),
    Dish('麻婆豆腐',1350,'香辣 浓味','花生 香菜 海鲜','ref_1_0'),
    Dish('辣子鸡',1450,'香辣 浓味','牛肉 海鲜','ref_chili_chicken'),
    Dish('川味回锅肉',1500,'香辣 家常','花生 牛肉','ref_twice_pork'),
    Dish('重庆口水鸡',1600,'香辣','牛肉 猪肉','ref_spicy_chicken'),
    Dish('酸菜鱼',1850,'浓味','花生 牛肉','ref_pickle_fish'),
    Dish('牛肉炒河粉',1250,'家常 不辣',stall=RICE,category='面食',staple='面食'),
    Dish('牛肉炒河粉',1350,'家常 不辣','花生 香菜 海鲜',stall=NOODLES,spec='大份',category='面食',staple='面食'),
    Dish('香菇滑鸡饭',1400,'清淡 不辣','花生 海鲜',stall=RICE,category='饭类',staple='饭类'),
    Dish('三丝汤面',1050,'清淡 少油 不辣','花生 香菜 牛肉',stall=NOODLES,category='面食',staple='面食'),
    Dish('鱼片粥',1100,'少油 不辣',stall=RICE,staple='粥'),
    Dish('豉汁排骨饭',1600,'浓味 家常',stall=RICE,category='饭类',staple='饭类'),
    Dish('清蒸鲈鱼饭',1800,'清淡 少油 不辣','花生 香菜 牛肉 猪肉',stall=RICE,category='饭类',staple='饭类'),
    Dish('菌菇鸡汤面',1200,'清淡 少油',stall=NOODLES,category='面食',staple='面食'),
    Dish('茄汁猪扒饭',1380,'甜口 家常',stall=RICE,category='饭类',staple='饭类'),
    Dish('黑椒牛柳饭',1550,'浓味',stall=RICE,category='饭类',staple='饭类'),
    Dish('手撕包菜',1050,'香辣','花生 鸡蛋'),
    Dish('咖喱鸡盖浇饭',1200,'浓味','花生 牛肉','ref_curry_rice','二楼盖浇饭窗口',place=CURRY,category='饭类',staple='饭类'),
    Dish('萝卜牛腩饭',1450,'浓味',stall='二楼盖浇饭窗口',place=CURRY,category='饭类',staple='饭类'),
    Dish('猪扒饭',1350,'浓味','花生 牛肉','ref_pork_chop','01 铁板',place=WEST,category='饭类',staple='饭类'),
    Dish('宫保鸡丁',1500,'香辣 家常',stall='01 铁板',place=WEST),
    Dish('石锅拌饭',1390,'浓味','花生','ref_40_0','02 石锅',place=NORTH,campus='丽湖',category='饭类',staple='饭类'),
    Dish('菌菇拌饭',1200,'清淡 不辣','花生',stall='02 石锅',place=NORTH,campus='丽湖',category='饭类',staple='饭类'),
    Dish('煲仔饭',1600,'浓味',stall=RICE,status='暂停供应',category='饭类',staple='饭类'),
    Dish('鲜虾云吞',1300,'清淡',stall=NOODLES,status='待核实',category='面食'),
    Dish('水饺',700,'家常','牛肉','ref_38_11',NOODLES,'早餐','面食',period='早餐',staple='面食'),
    Dish('南瓜粥',400,'甜口 少油 不辣',stall=RICE,period='早餐',staple='粥'),
    Dish('生煎包子',800,'家常','牛肉','ref_shengjian',NOODLES,'晚餐','面食',period='晚餐',staple='面食'),
    Dish('煎饺',900,'家常','牛肉','ref_fried_dumplings',NOODLES,'晚餐','面食',period='晚餐',staple='面食'),
]


def reference(source,campus,place,name,spec,asset):
    """Require the exact historical offering and an independently selected asset.

    A demo window is fictitious. No binding follows a dish to another window
    automatically. Only the individually reviewed rows above opt in.
    """
    matches = []
    legacy_stall = '二楼盖浇饭窗口' if place==CURRY else ''
    for row in store.select_items(source,campus,NOON_SCOPE['day'],'午餐'):
        if (row['place']+'·演示',row['stall'],row['name'],row['spec'] or '单份') != (place,legacy_stall,name,spec):
            continue
        photo = row['media']
        if photo and photo['asset']==asset and photo['kind']=='同款参考' and media.licensed(photo):
            matches.append(row)
    if len(matches)!=1:
        raise ValueError('ambiguous or invalid historical photo binding: '+asset)
    return matches[0]


# Exact Commons renditions of the same three approved images. These are
# transport sizes of existing assets, not new bindings or first-party photos.
WIDE = {
    'ref_2_9': ('牛肉炒河粉','c9b5e4321d737708dae1dd1aa61271d8c994f660ba20d3c2264083ed3ae25b02'),
    'ref_wontons': ('清汤抄手','7d884f04fee4d3cf35d83d6b74544cbeec2a6cd3add68ff37c18be4298f9b6a1'),
    'ref_9_0': ('西红柿炒蛋','46602b174e2db67fb7fc06cd03d40e83d1046653b60df55391afb0345f214e32'),
}


def wide_photo(asset,name):
    expected,digest=WIDE[asset]
    data=(Path(__file__).with_name("demo-media")/(asset+"-1920.jpg")).read_bytes()
    if name!=expected or hashlib.sha256(data).hexdigest()!=digest:
        raise ValueError("wrong reference photo")
    mime,w,h=dimensions(data)
    if mime!="image/jpeg" or w!=1920 or h not in (1439,1440):
        raise ValueError("wrong reference size")
    return digest,mime,w,h,data


def _photo(conn,source,dish):
    row = reference(source,dish.campus,dish.place,dish.name,dish.spec,dish.asset)
    photo = row['media']
    mime,data = media.fetch(source,photo['url'])
    conn.execute('INSERT INTO media_blobs VALUES (?,?,?,?,?)',
                 (photo['sha256'],mime,photo['width'],photo['height'],data))
    asset = source.execute('SELECT * FROM media_assets WHERE asset=?',(dish.asset,)).fetchone()
    record=tuple(asset)
    if dish.asset in WIDE:
        large=wide_photo(dish.asset,dish.name)
        conn.execute('INSERT INTO media_blobs VALUES (?,?,?,?,?)',large)
        record=(dish.asset,large[0],*record[2:])
    conn.execute('INSERT INTO media_assets VALUES (?,?,?,?,?,?,?,?,?,?)',record)
    if dish.asset in WIDE:
        conn.execute('INSERT INTO media_variants VALUES (?,?)',(dish.asset,photo['sha256']))
    media.change(conn,'demoaudit',dish.uid,dish.asset,media.version(conn),
                 '合成演示 · 同款参考 · 旧供给 '+row['id'])


def _check(conn,dish,at,status,price):
    with patch.object(policy,'now',return_value=at):
        day = policy.today(conn,dish.campus)
        period = policy.current_period(conn,dish.campus)
        item = next(store.select_items(conn,dish.campus,day,period,dish.uid))
        item.update(checked=day,period=period,tags=dish.tags.split(),
                    knownFree=dish.free.split(),price=price/100)
        if dish.staple and status=='供应':
            item.update(ingredientMode='verify',ingredientProof='本餐配方声明',stapleDeclaration=dish.staple)
        op = '核实供应' if status=='供应' else '暂停供应'
        author = dict(name='democook',role='maintainer')
        reviewer = dict(name='demoaudit',role='maintainer')
        change = store.create(conn,author,dict(id=str(uuid4()),operation=op,
                                              proof='隔离演示 · 虚构价格与配料',item=item))
        decision = store.review(conn,reviewer,change['id'],dict(ok=True,reason='合成演练'))
        if decision['result']!='已采纳':
            raise ValueError('demo menu check rejected')


def _nearby(conn,source):
    """Include historical discovery leads only. Never copy supply checks or private state."""
    if not conn.in_transaction:
        raise RuntimeError('demo import requires a transaction')
    records=[json.loads(row[0]) for row in source.execute(
        "SELECT raw FROM menu_sources WHERE kind='周边' ORDER BY legacy")]
    if len(records)!=220 or any(r['kind']!='周边' or r['status']!='待核实' for r in records):
        raise ValueError('unexpected nearby reference data')
    migrate.load(conn,records)
    for record in records:
        uid=record['id']
        if conn.execute('SELECT 1 FROM offer_media WHERE offer_id=?',(uid,)).fetchone():
            continue  # Never restore a withdrawn binding.
        photo=media.display(source,uid)
        if not photo or photo['kind']!='同款参考':
            continue
        asset=media.inventory(source,uid)['asset']
        info=source.execute('SELECT * FROM media_assets WHERE asset=?',(asset,)).fetchone()
        if not media.licensed(info) or info['sha256']!=photo['sha256']:
            raise ValueError('unverified nearby media')
        blob=source.execute('SELECT * FROM media_blobs WHERE sha256=?',(info['sha256'],)).fetchone()
        conn.execute('INSERT INTO media_blobs VALUES(?,?,?,?,?) ON CONFLICT(sha256) DO NOTHING',tuple(blob))
        conn.execute('INSERT INTO media_assets VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(asset) DO NOTHING',
                     tuple(info))
        # Do not replace a disabled or changed local asset, even if the old source still displays it.
        local=conn.execute('SELECT * FROM media_assets WHERE asset=?',(asset,)).fetchone()
        if local['sha256']==info['sha256'] and local['status']=='approved' and media.licensed(local):
            media.change(conn,'demoaudit',uid,asset,media.version(conn),'周边历史资料 · 原菜品同款参考')


def _seed_demo(conn,source):
    policy.install(conn)
    for name in ('democook','demoaudit'):
        server.create_user(conn,name,secrets.token_hex(24),'maintainer','粤海')
        conn.execute('INSERT INTO menu_scopes VALUES (?,?)',(name,'丽湖'))
    for dish in DISHES:
        item = dict(id=dish.uid,kind='校内',name=dish.name,place=dish.place,stall=dish.stall,
                    campus=dish.campus,spec=dish.spec,category=dish.category,
                    source='隔离演示 · 非实际在售',date=NOON_SCOPE['day'],url='',price=None,status='待核实')
        store.insert_offer(conn,item,0)
        if dish.asset:
            _photo(conn,source,dish)
        if dish.status=='待核实':
            continue
        if dish.stall==NOODLES and dish.period=='午餐':
            _check(conn,dish,NOON-86400,'供应',dish.cents-50)
        hours = {'早餐':-4,'午餐':0,'晚餐':6}[dish.period]
        _check(conn,dish,NOON+hours*3600,dish.status,dish.cents)
    _nearby(conn,source)
    import demo_people
    demo_people.seed(conn,DISHES)
    if conn.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('invalid demo dependencies')


@contextmanager
def database(catalog):
    """No reuse or writes to caller-supplied databases, even on an error."""
    if catalog not in MODES:
        raise ValueError('unknown sandbox catalog')
    with tempfile.TemporaryDirectory() as temp,patch.object(policy,'now',return_value=NOON) as clock:
        db = Path(temp)/'isolated.sqlite'
        if catalog=='demo':
            reference_db = Path(temp)/'reference.sqlite'
            migrate.run(reference_db)
            server.initialize(db)
            with closing(server.connect(reference_db)) as source,closing(server.connect(db)) as conn,conn:
                source.execute('PRAGMA query_only=ON')
                conn.execute('BEGIN IMMEDIATE')
                _seed_demo(conn,source)
        else:
            migrate.run(db)
            if catalog=='fixed':
                with closing(server.connect(db)) as conn,conn:
                    seed(conn)
        yield db,clock


def coverage(conn,*,details=False):
    """Separate approved bindings from actual decoding and from real supply."""
    day,period = policy.today(conn),policy.current_period(conn)
    rows = list(store.select_items(conn,None,day,period,include_nearby=True))
    serving = [r for r in rows if r['status']=='供应' and r['priceCents'] is not None]
    photos = [r['media'] for r in rows if r['media']]
    pictured = sum(bool(r['media']) for r in serving)
    scope = NOON_SCOPE|dict(day=day,period=period)
    first = ranking.select(conn,None,scope)
    # Use exactly the same eligibility rules as a guest paging through the app.
    eligible = {r['id']:r for r in first['items']}
    while len(eligible)<first['total']:
        batch = ranking.select(conn,None,scope|dict(action='batch',seen=list(eligible)))
        if not batch['items'] or any(r['id'] in eligible for r in batch['items']):
            raise ValueError('guest ranking failed to advance')
        eligible.update({r['id']:r for r in batch['items']})
    hidden = [media.inventory(conn,r['id'])['status'] for r in rows if not r['media']]
    nearby=[r for r in rows if r['kind']=='周边']
    report = dict(day=day,period=period,offers=len(rows),bindings=len(photos),
                campusOffers=sum(r['kind']=='校内' for r in rows),
                nearby=dict(offers=len(nearby),places=len({r['placeId'] for r in nearby}),
                            pending=sum(r['supplyState']=='pending' for r in nearby),
                            withImage=sum(bool(r['media']) for r in nearby),
                            deliveryHints=sum(bool(r.get('delivery')) for r in nearby)),
                distinctPhotos=len({p['sha256'] for p in photos}),withoutPublicImage=len(rows)-len(photos),
                quarantined=hidden.count('quarantine'),missing=hidden.count('missing'),
                serving=len(serving),servingWithImage=pictured,
                servingCoverage=pictured/len(serving) if serving else None,
                guestYuehai=dict(eligible=len(eligible),eligibleWithImage=sum(bool(r['media']) for r in eligible.values()),
                    top=[dict(name=r['name'],place=r['place'],
                    priceCents=r['priceCents'],binding=bool(r['media'])) for r in first['items']]),
                rendered=None,fieldStatus='FIELD_PENDING')
    if details:
        fields = ('id','campus','place','stall','name','spec','source','status','priceCents',
                  'checked','period','verifiedAt','expiresAt','tags','knownFree','media')
        report['offersById'] = [{key:r[key] for key in fields} for r in rows]
    return report


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog',choices=MODES,default='demo')
    parser.add_argument('--details',action='store_true',help='include public provenance and dish fields')
    args = parser.parse_args()
    with database(args.catalog) as (path,_),closing(server.connect(path)) as connection:
        print(json.dumps(dict(catalog=args.catalog,**coverage(connection,details=args.details)),ensure_ascii=False,indent=2))
