"""Independent, restrictive guard for read-only meal lookups, never a tool router.

Input scope has already passed ranking._request. Return only the original request
plus constraints from this utterance. Run ranking.select afterwards to apply
profile restrictions, availability and current known-free ingredient evidence.
"""
from copy import deepcopy
import re
import unicodedata

if __package__:
    from .catalog_store import Problem
else:
    from catalog_store import Problem


def _ask():
    raise Problem(400, "need_clarification")


_DIGITS = "零一二三四五六七八九"
_DIGIT = r"[0-9零〇一二两三四五六七八九]"
_NUM = r"[0-9零〇一二两三四五六七八九十百千]+"
_PREFIX = r"最多|上限|控制在|不超过|不要超过|别超过|不超|少于|小于|低于|不到"
_SUFFIX = r"以内|以下|之内|内"
_AMOUNT = re.compile(
    rf"(?P<budget>预算(?:上限)?(?:为|是)?)?(?P<prefix>{_PREFIX})?(?P<symbol>¥)?(?P<whole>{_NUM})"
    rf"(?:(?:[.点](?P<fraction>{_DIGIT}{{1,2}}))(?P<unit>块钱|块|元)?"
    rf"|(?P<currency>块钱|元|块)(?:(?P<jiao>{_DIGIT})(?!份|道|种|碗|盘|个)(?:角|毛)?)?)?"
    rf"(?P<suffix>{_SUFFIX})?"
)


def _number(word):
    word = word.replace("两","二").replace("〇","零")
    if word.isascii():
        return int(word)
    if len(word) == 1 and word in _DIGITS:
        return _DIGITS.index(word)
    m = re.fullmatch(r"([一二三四五六七八九]?)十([一二三四五六七八九]?)", word)
    if m:
        return _number(m[1] or "一") * 10 + _number(m[2] or "零")
    m = re.fullmatch(r"([一二三四五])百(零[一二三四五六七八九]|[一二三四五六七八九]十[一二三四五六七八九]?)?", word)
    if m:
        return 100 * _number(m[1]) + _number((m[2] or "零").removeprefix("零") or "零")
    _ask()


def _budget(line, out, spoken=None):
    found = set()

    def consume(m):
        before, after = line[:m.start()], line[m.end():]
        unit = m["unit"] or m["currency"]
        marked = m["budget"] or m["prefix"] or m["symbol"] or m["suffix"]
        if not marked and not unit and not m["fraction"]:
            return m[0]  # 第2道 / 两份 / 3号窗口
        if not m["symbol"] and not m["budget"]:
            if not unit and re.match(r"份|道|种|碗|盘|个|分|星|折|点|小时|公里|米|斤|克|号", after):
                return ","
            if unit == "块" and not m["jiao"] and re.match(r"鸡|肉|鱼|排骨|饼|蛋糕|豆腐", after):
                return ","
        if (re.search(r"[-+~至到.第]$", before) or
                re.match(r"[.点0-9~至到分-]|起|以上|左右|上下|多元|多块|大约|或", after)):
            _ask()
        fraction = (m["fraction"] or m["jiao"] or "").ljust(2, "0")
        value = 100 * _number(m["whole"]) + 10 * _number(fraction[0]) + _number(fraction[1])
        if m["prefix"] in {"小于", "不到", "少于", "低于"}:
            value -= 1
        if not 1 <= value <= 50000:
            _ask()
        found.add(value)
        return ","

    rest = _AMOUNT.sub(consume,line)
    if len(found) > 1 or re.search(r"预算|上限|[¥元]|不超|最多|至少|最低|不低于|高于|超过|大于|几块|人均|每人|总价",rest):
        _ask()
    if found:
        cap = found.pop()
        if spoken is not None:
            spoken["budgetCents"] = cap
        if "budget" in out:
            cap = min(cap,100*out.pop("budget"))
        out.update(budgetCents=min(cap,out.get("budgetCents",cap)),moneyVersion=2)
    return rest


_YDAY = r"(?:昨天|昨日|昨晚)"
_NO = r"(?:不要再吃|别再吃|不想再吃|不能加|不能吃|不想吃|不想要|不能有|不能碰|不要加|不要放|别推荐|别放|别加|别吃|不加|不放|不要|不吃|不含|避开|去掉|排除|忌口|忌|无)"
_SPICE = r"(?:只看已确认不辣|一点辣(?:都|也)不要|完全不吃辣|严格不辣|不要放辣|不要加辣|不想吃辣|不能吃辣|不要辣|别放辣|不吃辣|不加辣|不放辣|不辣)(?:椒|的)?"
_NO_PLACE = rf"(?:不要去|不要|不想去|别去|不去|避开|排除){_YDAY}(?:吃过|吃饭|去过|吃|去)?的?(?:那家店|那一家|那家|那间|店铺|食堂|商家|店)"
_NO_DISH = rf"(?:{_NO}{_YDAY}(?:吃过的|吃的|的|那)(?:那道菜|那道|道菜|菜品|菜)?|{_YDAY}(?:吃过的|吃的|的)(?:菜)?(?:不要|别推荐|不吃)了?|排除昨天)"


def protect(text, scope, cfg, *, spoken=None):
    if not isinstance(text,str) or not 1 <= len(text.strip()) <= 200:
        _ask()
    line = "".join(unicodedata.normalize("NFKC",text).split())
    if re.search(r"以外|除了|不是不|不要不|并非|不一定|并不|或者|还是吃|或|不过敏|不清淡|不要清淡|不想清淡|[两二三四五六七八九0-9]+个?人",line):
        _ask()
    out = deepcopy(scope)
    line = _budget(line,out,spoken)
    if spoken is not None:
        # Record explicit negative tastes before matching the positive word 清淡.
        # Leave ambiguous lists intact for the ordinary restriction checks.
        def dislike(match):
            tag = match[1]
            if tag in ("辣","香辣"):
                out["strict"] = True
            else:
                spoken.setdefault("avoidTags",set()).add(tag)
            return ","
        line = re.sub(r"(?:不喜欢吃?|不爱吃?|不想吃|不要吃?)(香辣|辣|清淡|甜口|浓味|家常)(?![、和跟及])",dislike,line)
    if re.search(rf"{_SPICE}[、和跟及]",line):
        _ask()
    for key,pattern in (("yesterdayPlace",_NO_PLACE),("yesterday",_NO_DISH),
                        ("strict",_SPICE),("light",r"清淡(?:一点儿|一点|一些|点儿|点|的)?")):
        line,count = re.subn(pattern,",",line)
        if count:
            out[key] = True
    if out.get("strict") and ("辣" in line or "香辣" in out.get("softLikes",[])):
        _ask()
    if spoken is not None and out.get("light") and "清淡" in spoken.get("avoidTags",()):
        _ask()
    allergens = set(cfg.get("allergens",[]))
    categories = set(cfg.get("categories",[]))
    food = {x:x for x in categories|allergens if x}
    for key,value in {**{"面条":"面食","面":"面食"},**cfg.get("synonyms",{})}.items():
        if key and value in categories|allergens:
            food.setdefault(key,value)
    if food:
        token = "(?:"+"|".join(map(re.escape,sorted(food,key=len,reverse=True)))+")"
        foods = rf"{token}(?:[、和跟及]{token})*"
        restriction = re.compile(
            rf"(?:{_NO}({foods})|(?:对)?({foods})(?:都不能吃|也不吃|过敏|也不要|不要|不吃|不能吃))"
        )

        def restrict(m):
            before, after = line[:m.start()], line[m.end():]
            if re.search(r"[、和跟及]$",before) or re.match(r"[、和跟及]",after):
                _ask()
            # 一串食材中只识别出首项时，不得忽略后面的未知食材。
            if after and not re.match(r"[,。;!?的吧啊哦]|请|想|帮|再|也|还|别|不|避免|避开|排除|比较|推荐|换",after):
                _ask()
            if re.match(rf",{token}(?:[,。;!?]|$)",after):
                _ask()
            for word in re.findall(token,m[1] or m[2]):
                value = food[word]
                values = out.setdefault("exclude" if value in allergens else "avoidCategories",[])
                if value not in values:
                    values.append(value)
            return ","

        line = restriction.sub(restrict,line)
    # Do not treat a soft preference for less oil as an unknown allergy.
    line = re.sub(r"(?:不要|不想吃|别|不爱吃)(?:特别|那么|这么|太)?油(?:腻|汪汪)?","",line)
    if re.search(rf"{_YDAY}|{_NO}|过敏|不耐受|禁食|拒绝|不能|不允许|不碰|不可以|不接受|避免|吃不了|吃不得|不可以吃",line):
        _ask()
    return out
