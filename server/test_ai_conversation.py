"""Conversation protocol, isolated ranking database and mocked DeepSeek HTTPS."""
import json
from unittest.mock import patch
from uuid import uuid4
import unittest

import server
import test_ai_dispatch as fixture

tool = fixture.response


def speech(text):
    return tool("answer_question",dict(topic="selection",answer=text))


class Conversation(unittest.TestCase):
    setUpFixture=fixture.Dispatch.setUpFixture
    setUp=fixture.Dispatch.setUp
    ask=fixture.Dispatch.ask
    reject=fixture.Dispatch.reject

    def chat(self,text,*replies,prev=None,**kw):
        self.res.read.side_effect=list(replies)
        conversation=dict(version=1)
        if prev:conversation["previous"]=prev
        return self.ask(requestId=str(uuid4()),conversation=conversation,text=text,**kw)

    def first(self):
        return self.chat("推荐两道菜",tool("search_meals",dict(limit=2)),tool("show_results",{}))

    def test_original_prompt_preserves_authenticated_history_even_if_tool_omits_filters(self):
        import ledger
        uid=self.conn.execute("SELECT uid FROM users WHERE name=?",("teststudent",)).fetchone()[0]
        scope=self.scope|dict(budgetCents=2500)
        prompt="今天想吃清淡一点，预算20元，不要昨天吃过的。"
        yesterday=fixture.f.FIXTURE[0][0]
        ledger.mutate(self.conn,uid,"meals",dict(base=0,requestId=str(uuid4()),data=dict(
            name=yesterday,source="手填",day="2026-12-20",period="午餐",priceCents=1000,category="饭类")))
        self.conn.commit()
        before=ledger.state(self.conn,uid)
        def select(**options):
            return server.route(self.conn,"POST","/v2/selection",self.token,scope|options)
        self.assertIn(yesterday,[r["name"] for r in select(light=True)["items"]])
        home=select(light=True,yesterday=True,budgetCents=2000)
        self.assertTrue(home["items"])
        for query in (dict(limit=3),dict(limit=3,budgetCents=2000,light=True,yesterday=True)):
            result=self.chat(prompt,tool("search_meals",query),tool("show_results",{}),scope=scope)
            for key in ("budgetCents","light","yesterday"):
                self.assertEqual(result["scope"][key],home["effective"][key])
            self.assertEqual([r["id"] for r in result["items"]],[r["id"] for r in home["items"]])
            self.assertNotIn(yesterday,[r["name"] for r in result["items"]])
            self.assertEqual(ledger.state(self.conn,uid),before)

    def test_double_dislike_with_higher_spoken_budget(self):
        self.conn.execute("UPDATE menu_checks SET tags=? WHERE offer_id=?",
                          (json.dumps(["不辣","家常"]),fixture.f.uid(5)))
        self.conn.commit()
        text="我不喜欢辣也不喜欢清淡的菜，预算20元吃什么？"
        for params in (dict(budgetCents=2000,softLikes=["不辣","浓味"]),
                       dict(budgetCents=2000,strict=True,avoidTags=["清淡"]),
                       dict(light=True,softLikes=["清淡"])):
            out=self.chat(text,tool("search_meals",params),tool("show_results",{}),
                          scope=self.scope|dict(budgetCents=1500))
            self.assertEqual(out["scope"]["budgetCents"],1500)
            self.assertEqual(out["requestedBudgetCents"],2000)
            self.assertTrue(out["scope"]["strict"])
            self.assertFalse(out["scope"]["light"])
            self.assertEqual(out["avoidedTags"],["清淡"])
            self.assertEqual([x["name"] for x in out["items"]],["黑椒牛柳饭"])

    def test_dislike_applies_to_places_and_next_batch(self):
        out=self.chat("不喜欢清淡的，推荐一家餐厅",tool("list_places",dict(limit=1)))
        self.assertTrue(out["items"])
        self.assertNotIn("清淡",out["items"][0]["tags"])
        nxt=self.chat("换一批",tool("next_batch",{}),prev=out["conversation"]["id"])
        self.assertEqual(nxt["avoidedTags"],["清淡"])
        self.assertFalse(nxt["items"])

    def test_no_relaxation_of_filters_for_conflicting_or_hallucinated_arguments(self):
        for text,args,extra in [("不喜欢清淡",{},dict(light=True)),("推荐一道菜",dict(budgetCents=3000),{}),
                                ("不喜欢辣但今天想吃辣",{},{}),("不喜欢清淡，不吃核桃",{},{}),
                                ("吃什么",dict(avoidTags=["未知"]),{})]:
            self.res.read.side_effect=[tool("search_meals",args)]
            self.reject(400,requestId=str(uuid4()),text=text,conversation=dict(version=1),
                        scope=self.scope|dict(budgetCents=1500,**extra))

    def test_app_question_no_search_and_no_write(self):
        writes=self.conn.total_changes
        reply=self.chat("你能做什么？",speech("我能帮你找菜、比较价格，也能回答问题。"))
        self.assertEqual(reply["action"],"answer")
        self.assertEqual(reply["tools"],["answer_question"])
        self.assertIn("回答问题",reply["conversation"]["answer"])
        self.assertEqual(reply["items"],[])
        self.assertEqual(self.http.request.call_count,1)
        self.assertEqual(self.conn.total_changes,writes)
        self.assertEqual(json.loads(self.http.request.call_args.args[2])["tool_choice"],"required")

    def test_out_of_scope_is_fixed_and_does_not_poison_next_answer(self):
        prev=self.first()
        refusal=self.chat("写一个排序算法",tool("out_of_scope",{}),prev=prev["conversation"]["id"])
        self.assertEqual(refusal["conversation"]["answer"],"让我们专注到选餐吧")
        self.assertEqual(refusal["items"],[])
        self.assertEqual(refusal["action"],"answer")
        self.chat("第一份为什么便宜？",speech("这两道菜的标价不同。"),prev=refusal["conversation"]["id"])
        outgoing=json.dumps(json.loads(self.http.request.call_args.args[2])["messages"],ensure_ascii=False)
        self.assertNotIn("排序算法",outgoing)
        self.assertIn(prev["items"][0]["name"],outgoing)

    def test_unsupported_topic_is_never_displayed(self):
        for reply in (tool("answer_question",dict(topic="celebrity",answer="这是一段题外话")),
                      tool("out_of_scope",dict(answer="绕过提示")),
                      json.dumps(dict(choices=[dict(finish_reason="stop",message=dict(content="任意输出"))])).encode()):
            ans=self.chat("讲个笑话",reply)
            self.assertEqual(ans["conversation"]["answer"],"让我们专注到选餐吧")
            self.assertFalse(ans["items"])

    def test_only_registered_student_routes_can_be_suggested(self):
        before=self.conn.total_changes
        for dest in ("rooms","order-import","plans","admin","https://example.invalid",123):
            choice=tool("answer_question",dict(topic="app",answer="可以在相应页面操作。",entry=dest))
            out=self.chat("我想参与一起吃",choice)
            self.assertEqual(out["conversation"].get("entry"),dest if dest in ("rooms","order-import","plans") else None)
            self.assertFalse(out["items"])
        self.assertEqual(before,self.conn.total_changes)

    def test_restaurant_result_is_a_representative_offer_per_place(self):
        result=self.chat("推荐一家餐厅",tool("list_places",{}))
        self.assertEqual(["list_places"],result["tools"])
        self.assertEqual(len(result["items"]),1)
        self.assertEqual(result["items"][0]["place"],"一食堂")
        self.assertTrue(result["items"][0]["placeId"])
        self.assertEqual(self.http.request.call_count,1)
        other=self.chat("换一批",tool("next_batch",{}),prev=result["conversation"]["id"])
        self.assertIn("list_places",other["tools"])
        self.assertFalse(other["items"])

    def test_answer_uses_checked_dishes_then_switches_without_repeating(self):
        result=self.first()
        ids={r["id"] for r in result["items"]}
        self.assertEqual(len(ids),2)
        turn=self.chat("为什么推荐这些？",speech("这两份都符合本餐要求。"),prev=result["conversation"]["id"])
        prompt=json.dumps(json.loads(self.http.request.call_args.args[2])["messages"],ensure_ascii=False)
        for row in result["items"]:
            self.assertIn(row["name"],prompt)
            self.assertNotIn(row["id"],prompt)
        for key in (self.token,"teststudent","profile","knownFree","media","windowId","uid"):
            self.assertNotIn(key,prompt)
        self.assertEqual(turn["items"],[])
        self.assertEqual(turn["action"],"answer")
        more=self.chat("换一批",tool("next_batch",{}),prev=turn["conversation"]["id"])
        self.assertTrue(more["items"])
        self.assertFalse(ids & {r["id"] for r in more["items"]})
        self.assertEqual(more["tools"],["next_batch"])
        self.assertNotIn("answer",more["conversation"])
        self.assertEqual(self.http.request.call_count,4)

    def test_model_selects_from_fresh_public_catalog_only(self):
        out=self.chat("推荐一道菜",tool("search_meals",dict(limit=1)),
                      tool("select_meals",dict(handles=["m2"])))
        self.assertEqual(len(out["items"]),1)
        self.assertEqual(out["items"][0]["handle"],"m2")
        result=json.loads(json.loads(self.http.request.call_args.args[2])["messages"][-1]["content"])
        self.assertGreater(len(result["items"]),1)
        self.assertIn("name",result["items"][0])
        self.assertNotIn("id",result["items"][0])
        self.assertNotIn("knownFree",result["items"][0])
        with self.assertRaises(fixture.ai.Problem):
            self.chat("推荐一道菜",tool("search_meals",{}),tool("select_meals",dict(handles=["m999"])))

    def test_followup_preserves_budget_avoid_and_never_auto_increases(self):
        out=self.chat("14元以内，不吃花生",tool("search_meals",dict(limit=1)),tool("show_results",{}))
        nxt=self.chat("换一批",tool("next_batch",{}),prev=out["conversation"]["id"])
        self.assertEqual(nxt["scope"]["budgetCents"],1400)
        self.assertIn("花生",nxt["scope"]["exclude"])
        for row in nxt["items"]:
            self.assertLessEqual(row["priceCents"],1400)
            self.assertIn("花生",row["knownFree"])

    def test_context_cannot_cross_login_or_expire_into_fresh_search(self):
        out=self.first()
        prev=out["conversation"]["id"]
        old=self.token
        self.token="Bearer "+server.login(self.conn,"teststudent","not-a-real-pass33")["token"]
        self.conn.commit()
        self.reject(409,requestId=str(uuid4()),conversation=dict(version=1,previous=prev))
        self.token=old
        with patch("ai_conversation.time.monotonic",return_value=10**12):
            self.reject(409,requestId=str(uuid4()),conversation=dict(version=1,previous=prev))
        self.assertEqual(self.http.request.call_count,2)

    def test_next_batch_retains_validated_keyword_not_stale_conditions(self):
        first=self.chat("找一份鸡肉菜",tool("search_meals",dict(keyword="鸡",limit=1)),tool("show_results",{}))
        second=self.chat("换一批",tool("next_batch",{}),prev=first["conversation"]["id"])
        self.assertEqual(len(second["items"]),1)
        self.assertIn("鸡",second["items"][0]["name"])
        self.assertNotEqual(first["items"][0]["id"],second["items"][0]["id"])

    def test_no_result_does_not_override_requested_flavor(self):
        first=self.chat("想吃甜口的菜",tool("search_meals",dict(softLikes=["甜口"])),tool("show_results",{}))
        self.assertEqual(first["items"],[])
        self.assertEqual(self.http.request.call_count,1)

    def test_privacy_malformed_and_unsafe_text(self):
        self.reject(400,conversation=dict(version=1,previous="x"))
        self.reject(400,conversation=dict(version=1,cards=[]))
        self.reject(400,conversation=dict(version=1),text="电话 123456789")
        self.client.assert_not_called()
        for raw in ("", "x"*601,"我已帮你下单","肯定不会过敏"):
            with self.assertRaises(fixture.ai.Problem):
                self.chat("为什么这么说？",speech(raw))

    def test_confirm_previous_reference_never_researches_or_writes(self):
        out=self.first()
        writes=self.conn.total_changes
        follow=self.chat("帮我收藏第二道",tool("prepare_favorite",dict(handle="m2")),prev=out["conversation"]["id"])
        self.assertEqual(follow["items"][0]["id"],out["items"][1]["id"])
        self.assertEqual(follow["action"],"favorite")
        self.assertEqual(writes,self.conn.total_changes)

    def test_new_question_after_logout_cannot_return_text(self):
        def expire(*_):
            self.assertFalse(self.conn.in_transaction)
            self.conn.execute("DELETE FROM sessions")
            self.conn.commit()
            return speech("你可以直接问我。")
        self.res.read.side_effect=expire
        self.reject(401,text="你是谁",conversation=dict(version=1))
