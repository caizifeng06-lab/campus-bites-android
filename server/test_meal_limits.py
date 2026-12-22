"""Offline checks for the tool's hard-limit envelope."""
from copy import deepcopy
import unittest

if __package__:
    from . import catalog_store, meal_limits
else:
    import catalog_store, meal_limits

CFG = dict(tags=["不辣", "清淡", "少油", "香辣"],
           allergens=["花生", "香菜", "鸡蛋", "牛肉", "猪肉", "海鲜"],
           categories=["饭类", "面食"], synonyms={"芫荽": "香菜", "落花生": "花生"})
BASE = dict(campus="粤海", day="2026-12-21", period="午餐", action="rank",
            moneyVersion=2, exclude=[], skipped=["id1"], strict=False, light=False)


class MealLimits(unittest.TestCase):
    def protect(self, text, **extra):
        scope = BASE | extra
        original = deepcopy(scope)
        result = meal_limits.protect(text, scope, CFG)
        self.assertIsNot(scope, result)
        self.assertEqual(scope, original)
        self.assertEqual(result["skipped"], ["id1"])
        return result

    def test_example(self):
        r = self.protect("十五元以内，清淡点，不吃花生，别太油腻，帮我比较两道菜")
        self.assertEqual(r["budgetCents"], 1500)
        self.assertTrue(r["light"])
        self.assertEqual(r["exclude"], ["花生"])

    def test_fen_boundaries(self):
        for text, expected in [("预算9.49", 949), ("9.50元", 950), ("不超过９．５１元", 951),
                               ("九块五以内，清淡", 950), ("九点五零", 950),
                               ("9.49", 949), ("9.50", 950), ("9.51", 951),
                               ("九元五角", 950), ("低于9.50元", 949), ("预算十五", 1500),
                               ("￥15", 1500), ("一百零五元", 10500), ("九块钱", 900),
                               ("预算不超过九块五",950), ("预算最多十五块",1500),
                               ("预算上限为9.50元",950), ("预算小于10元",999),
                               ("15元一份",1500), ("推荐15元两道菜",1500)]:
            with self.subTest(text=text):
                r = self.protect(text, budget=120)
                self.assertEqual(r.get("budgetCents"), expected)
                self.assertNotIn("budget", r)
                self.assertEqual(r["moneyVersion"], 2)

    def test_scope_kept(self):
        r = self.protect("15元，不吃芫荽和花生，避开面条",
                         budgetCents=949, exclude=["海鲜"], strict=True, yesterday=True,
                         place="听山餐厅", avoidCategories=["饭类"])
        self.assertEqual(r["budgetCents"], 949)
        self.assertCountEqual(r["exclude"], ["香菜", "花生", "海鲜"])
        self.assertCountEqual(r["avoidCategories"], ["饭类", "面食"])
        self.assertTrue(r["strict"] and r["yesterday"])
        self.assertEqual(r["place"], "听山餐厅")

    def test_not_amounts(self):
        for text in ("帮我比较两道菜", "南区二楼03号窗口", "推荐第2道", "两块鸡排",
                     "推荐1道清淡一点的菜", "我给4.5分", "十分钟内吃完", "清淡一点",
                     "最多两道菜", "不超过3份", "最多两块鸡排", "第2道菜，比较前两份"):
            with self.subTest(text=text):
                self.assertNotIn("budgetCents", self.protect(text))

    def test_hard_flags(self):
        r = self.protect("今天想吃清淡一点，预算20元，不要昨天吃过的。不吃辣。对落花生、鸡蛋过敏")
        self.assertTrue(r["strict"] and r["light"] and r["yesterday"])
        self.assertCountEqual(r["exclude"], ["花生", "鸡蛋"])
        self.assertTrue(self.protect("排除昨天去过的店")["yesterdayPlace"])
        self.assertEqual(self.protect("花生过敏，别放芫荽")["exclude"], ["花生", "香菜"])
        self.assertTrue(self.protect("一点辣都不要")["strict"])

    def test_ambiguous_refused(self):
        for text in ("对核桃过敏", "不要花生和芝麻", "花生和芝麻过敏", "不要花生、核桃",
                     "不是不吃辣", "不要不辣", "不吃牛肉或者猪肉", "不吃辣又想吃香辣",
                     "清淡还是不清淡", "不要牛奶", "昨天吃过的可以吗", "预算十几元",
                     "9.499元", "预算9到15元", "最多-3元", "15元左右", "预算0元", "501元",
                     "9元或15元", "预算20元，最多10元", "我对花生不过敏", "不吃花生和鸡蛋以外的",
                     "不吃花生核桃", "不吃牛肉，鸡蛋", "我吃不了芝麻", "不放香菜和洋葱", "不吃辣和核桃",
                     "花生、芝麻都不能吃", "10-15块", "预算九块五分", "不吃辣但喜欢辣"):
            with self.subTest(text=text):
                with self.assertRaises(catalog_store.Problem) as c:
                    self.protect(text)
                self.assertEqual((c.exception.status,c.exception.body["error"]), (400,"need_clarification"))

