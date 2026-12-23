"""Course-only prices in fen and illustrative tastes, never supply or allergy evidence."""

# Exact dish names, shared by campuses. No dependence on image availability.
# Keep small snacks off the lunch/dinner shortlist.
_MAIN = {
    "清淡 不辣": {
        950: "清汤抄手",
        1050: "番茄鸡蛋粿条",
        1100: "滑蛋瘦肉套餐 白菜猪肉水饺",
        1200: "金针菇抄手 滑蛋饭",
        1300: "云吞大碗面 虾仁滑蛋包饭",
        1400: "白切鸡套餐 滑蛋牛肉饭",
        1500: "虾仁丝瓜盖浇饭 玉米笋虾仁饭",
    },
    "清淡 少油 不辣": {
        1000: "三鲜粉",
        1100: "瘦肉抄手 牛肉粿条",
        1250: "七彩减脂餐 清补凉煲鸡",
        1500: "牛油果虾仁高纤沙拉",
    },
    "家常 不辣": {
        900: "牛肉炒河粉",
        1000: "牛肉炒面 韭菜猪肉水饺",
        1100: "滑蛋包饭 牛肉滑蛋饭",
        1200: "西红柿牛腩面 鸡扒饭 土豆牛腩饭 茄子肉沫盖饭",
        1350: "猪扒饭",
        1400: "滑蛋牛肉套餐 烤鸡套餐",
        1500: "猪手饭 红焖排骨饭",
        1600: "番茄牛腩盖饭",
    },
    "浓味 不辣": {
        1000: "炸酱面",
        1200: "烧腊饭 炸酱热干面",
        1300: "萝卜牛腩煲 红烧排骨煲",
        1400: "卤味牛肉大碗面 铁板牛肉饭",
        1500: "烧鸭套餐 烧鸭饭套餐 红焖猪脚饭",
        1600: "烤鸭腿套餐",
        1800: "五香牛腩饭 港式羊肉煲",
    },
    "浓味": {
        1100: "石锅拌饭 鱼香肉丝套餐 咖喱炒饭",
        1200: "黑椒牛肉炒乌冬面",
        1300: "黑椒牛肉拌面",
        1400: "咖喱牛肉套餐",
        1500: "咖喱鸡盖浇饭 咖喱鸡肉饭",
        1600: "咖喱鸡腿肉盖饭",
    },
    "香辣 浓味": {
        1000: "重庆小面 水煮肉片",
        1100: "红油抄手 螺蛳粉 辣椒炒肉粉",
        1200: "辣子鸡套餐 酸菜鱼 麻辣仔鸡拌面 小炒肉套餐 水煮鱼 水煮鱼片",
        1300: "水煮牛肉 小炒黄牛肉粉",
        1400: "野山椒炒牛肉套餐",
        1800: "水煮黑鱼",
    },
}

_SMALL = {
    "清淡 少油 不辣": {500: "三明治", 650: "生滚肉片粥", 700: "广式肠粉 瘦肉肠粉+蛋"},
    "清淡 不辣": {400: "水饺", 600: "水晶虾饺", 700: "紫米饭团"},
    "家常 不辣": {400: "生煎包子 煎饺", 500: "葱油饼 叉烧包", 600: "手工萝卜糕 糯米鸡"},
    "甜口 不辣": {400: "奶黄包 马拉糕", 500: "手工马蹄糕 糯米红豆粥", 600: "吐司"},
    "浓味": {650: "手工糯米烧卖", 800: "炒米粉"},
}


def _index(groups):
    return {name: (cents, tags) for tags, prices in groups.items()
            for cents, names in prices.items() for name in names.split()}


_MEALS = _index(_MAIN)
_SNACKS = _index(_SMALL)
_PERIODS = {"早餐": _SNACKS, "午餐": _MEALS, "晚餐": _MEALS,
            "夜宵": {**_SNACKS, **_MEALS}}


def sample(item, period):
    """Return an independent course quote for a pending on-campus dish only."""
    if item.get("kind") != "校内" or item.get("status") != "待核实":
        return None
    if item.get("supplyState", "pending") != "pending":
        return None
    entry = _PERIODS.get(period, {}).get(item.get("name"))
    if entry:
        cents, tags = entry
        return cents, tags.split()
    return None
