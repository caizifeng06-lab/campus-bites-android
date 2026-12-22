"""#61. Public text pages and detail snippets on the same disposable WSGI service."""
import json

import test_ranking
from test_reviews import ReviewFixture


class ReviewFilter(ReviewFixture):
    def setUp(self):
        super().setUp()
        with self.c:
            offer, self.other, *_ = test_ranking.seed(self.c)
        self.offer_path = self.root+"offer/"+offer

    def test_text_is_filtered_before_paging_and_not_applied_to_summary(self):
        for path in (self.path, self.offer_path):
            with self.subTest(path=path):
                for i, stars in enumerate((5,4,4,5,4,4)):
                    self.put(i, stars, comment=("第"+str(i)+"份" if i<3 else ""), path=path)
                # Include legacy whitespace which the current write path already normalizes.
                with self.c:
                    self.c.execute("UPDATE reviews SET comment=? WHERE author=?",("\u3000 \n\t",self.students[5]))
                full = self.call(path=path,limit=2)
                self.assertFalse(any(r["comment"].strip() for r in full["items"]))
                self.assertFalse(full["hasText"])
                self.assertEqual(full["summary"]["count"],6)
                self.assertEqual(full["summary"]["average"],4.3)
                self.assertEqual(full["summary"]["distribution"],[0,0,0,4,2])
                for sort in ("related","low","recent"):
                    params = dict(path=path,hasText="true",limit=2,sort=sort)
                    first = self.call(**params)
                    self.assertEqual((first["sort"],first["hasText"],first["preview"]),(sort,True,False))
                    second = self.call(**params,cursor=first["next"])
                    self.assertEqual(first["summary"],full["summary"])
                    self.assertEqual(second["summary"],full["summary"])
                    self.assertEqual((len(first["items"]),len(second["items"]),second["next"]),(2,1,""))
                    rows = first["items"]+second["items"]
                    self.assertCountEqual([r["comment"] for r in rows],["第0份","第1份","第2份"])
                    if sort=="low":
                        self.assertEqual([r["stars"] for r in rows],[4,4,5])
                    self.call(path=path,limit=2,sort=sort,hasText="false",cursor=first["next"],expect=409)
                    self.call(**params,cursor=first["next"],actor=self.students[0],expect=409)
                self.call(path=path,limit=2,hasText="true",cursor=full["next"],expect=409)
                self.assertEqual(self.call(path=path,limit=2,hasText="false"),full)

    def test_preview_skips_self_stars_and_private_states_without_leaking_identity(self):
        for path in (self.path,self.offer_path):
            with self.subTest(path=path):
                self.put(0,path=path,comment="他人的短评")
                self.put(1,path=path,comment="自己写的")
                self.put(2,path=path)
                self.put(3,path=path,comment="电话待审核")
                params = dict(path=path,hasText="true",preview="true",limit=1)
                guest = self.call(**params)
                self.assertEqual([r["comment"] for r in guest["items"]],["自己写的"])
                self.assertEqual((guest["preview"],guest["mineVisible"],guest["next"]),(True,False,""))
                personal = self.call(**params,actor=self.students[1])
                self.assertTrue(personal["mineVisible"])
                self.assertEqual(personal["summary"],guest["summary"])
                self.assertEqual([r["comment"] for r in personal["items"]],["他人的短评"])
                self.assertFalse(personal["items"][0]["mine"])
                for actor in (self.students[1],self.students[3]):
                    snippet = self.call(**params,actor=actor)
                    self.assertIsNone(snippet["mine"])
                    for private in ("电话待审核","student","author","reason","appeal","mealId"):
                        self.assertNotIn(private,json.dumps(snippet,ensure_ascii=False))
        for other in ("place/"+self.twin, "offer/"+self.other):
            self.assertEqual(self.call(path=self.root+other,preview="true")["items"],[])

    def test_preview_and_text_refresh_on_edit_hide_restore_and_withdrawal(self):
        first = self.put(0,comment="出餐快")
        self.assertEqual(self.call(actor=self.students[0],preview="true")["items"],[])
        edited = self.put(0,5,first["revision"],comment="出餐快，份量足")
        for query in (dict(preview="true"),dict(hasText="true")):
            self.assertEqual(self.call(**query)["items"][0]["comment"],"出餐快，份量足")
        self.post(edited,"report","student1","隐私")
        hidden = self.post(edited,"decide","editor","需核对个人信息",action="hide")
        for query in (dict(preview="true"),dict(hasText="true")):
            self.assertEqual(self.call(**query)["items"],[])
        appeal = self.post(hidden,"appeal","student0","没有个人资料")
        restored = self.post(appeal,"decide","approver","核实正常意见",action="restore")
        self.assertEqual(self.call(preview="true")["items"][0]["revision"],restored["revision"])
        self.remove(0,restored["revision"])
        for query in (dict(preview="true"),dict(hasText="true")):
            page = self.call(**query)
            self.assertEqual((page["items"],page["summary"]["count"]),([],0))

    def test_bad_query_and_old_session_do_not_fall_back_to_guest_preview(self):
        for query in (dict(hasText="truee"),dict(hasText="0"),dict(preview="yes"),
                      dict(preview="true",hasText="false"),dict(preview="true",limit=3),
                      dict(preview="true",cursor="stale"),dict(author="someone")):
            self.assertEqual(self.call(expect=400,**query)["error"],"bad_query")
        self.auth["expired"]="Bearer invalid"
        self.call(actor="expired",preview="true",expect=401)
