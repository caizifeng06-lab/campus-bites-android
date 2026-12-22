"""Real ranking, mocked only at the HTTPS boundary. No provider keys or network."""
from uuid import uuid4
from unittest.mock import patch
import json
import unittest
import server
import test_ranking as f
import meal_assistant as ai


def response(name, args):
    fn=dict(name=name,arguments=json.dumps(args,ensure_ascii=False))
    message=dict(role="assistant",content=None,tool_calls=[dict(type="function",id="call_1",function=fn)])
    return json.dumps(dict(choices=[dict(finish_reason="tool_calls",message=message)],usage={"total_tokens":413})).encode()


class Dispatch(unittest.TestCase):
    setUpFixture=f.RankingTest.setUp
    def setUp(self):
        self.setUpFixture()
        self.engine=ai.Assistant("offline")
        p=patch.object(ai,"engine",self.engine)
        p.start()
        self.addCleanup(p.stop)
        c=patch.object(ai.http.client,"HTTPSConnection")
        self.client=c.start()
        self.addCleanup(c.stop)
        self.http=self.client.return_value
        self.res=self.http.getresponse.return_value
        self.res.status=200
        self.res.read.side_effect=[response("search_meals",{"limit":3}),response("compare_meals",{"handles":["m1","m2"]})]
        server.create_user(self.conn,"teststudent","not-a-real-pass33")
        self.token="Bearer "+server.login(self.conn,"teststudent","not-a-real-pass33")["token"]
        self.conn.commit()
        rank=f.ranking.select(self.conn,None,f.SCOPE)
        self.scope=dict(f.SCOPE,**{k:rank[k] for k in f.ranking.api.PINS},moneyVersion=2,action="rank")
        self.body=dict(version=1,requestId=str(uuid4()),consent=True,
                       text="十五元以内，清淡点，不吃花生，别太油腻，帮我比较两道菜",scope=self.scope)

    def ask(self,**delta):
        return server.route(self.conn,"POST","/v2/ai/tools",self.token,self.body|delta)
    def reject(self,status,**delta):
        with self.assertRaises(ai.Problem) as err:self.ask(**delta)
        self.assertEqual(err.exception.status,status)

    def test_compare_meals_at_most_two_paid_steps_no_personal_payload(self):
        result=self.ask()
        self.assertEqual(result["tools"],["search_meals","compare_meals"])
        self.assertEqual(2,len(result["items"]))
        for item in result["items"]:
            self.assertIn(item["id"],[f.uid(1),f.uid(2)])
        self.assertEqual(result["tokens"],826)
        self.assertEqual(self.engine.count,2)
        self.assertEqual(self.http.request.call_count,2)
        second=json.loads(self.http.request.call_args.args[2])
        self.assertEqual(second["messages"][-1]["role"],"tool")
        outgoing=json.dumps(second,ensure_ascii=False)
        for needle in ["teststudent","番茄滑蛋饭",f.uid(1),"profile","一食堂",self.token]:
            self.assertNotIn(needle,outgoing)
        self.reject(409)
        self.assertEqual(self.engine.count,2)

    def test_bad_request_never_contacts_provider(self):
        self.reject(403,consent=False)
        self.reject(400,text="订单号 1234567")
        self.reject(400,scope=self.scope|{"uid":"other"})
        self.reject(400,scope=self.scope|{"action":"confirm"})
        self.reject(409,scope=self.scope|{"catalog_version":9999})
        self.reject(400,text="我对腰果过敏")
        self.client.assert_not_called()

    def test_no_arbitrary_tool_or_direct_action(self):
        for name in ("delete_user","prepare_meal","prepare_favorite","http_request"):
            self.res.read.side_effect=[response(name,{})]
            self.reject(502,requestId=str(uuid4()))

    def test_explicit_preview_cannot_be_replaced_by_comparison_or_other_handle(self):
        sentence="15元以内，推荐两道菜，帮我记下第二道"
        self.reject(502,text=sentence)
        self.res.read.side_effect=[response("search_meals",{"limit":2}),response("prepare_meal",{"handle":"m1"})]
        self.reject(400,text=sentence,requestId=str(uuid4()))
        self.res.read.side_effect=[response("search_meals",{"limit":2}),response("prepare_meal",{"handle":"m2"})]
        before=self.conn.total_changes
        result=self.ask(text=sentence,requestId=str(uuid4()))
        self.assertEqual(result["action"],"meal")
        self.assertEqual(result["items"][0]["handle"],"m2")
        self.assertEqual(before,self.conn.total_changes)
        req=json.loads(self.http.request.call_args.args[2])
        self.assertEqual([t["function"]["name"] for t in req["tools"]],["prepare_meal"])

    def test_show_results_rechecks_and_never_commits(self):
        self.res.read.side_effect=[response("search_meals",{}),response("show_results",{})]
        before=self.conn.total_changes
        result=self.ask(text="随便推荐几道菜")
        self.assertEqual(result["tools"],["search_meals"])
        self.assertTrue(result["items"])
        self.assertEqual(before,self.conn.total_changes)

    def test_provider_cannot_exceed_spending_cap_or_repeat_on_failure(self):
        self.engine.limit=1
        self.reject(429)
        self.assertEqual(self.http.request.call_count,1)
        self.reject(409)
        self.assertEqual(self.engine.count,1)

    def test_interrupted_session_revalidated_before_reading_menu(self):
        def expire(*_):
            self.assertFalse(self.conn.in_transaction)
            self.conn.execute("DELETE FROM sessions")
            self.conn.commit()
            return response("search_meals",{})
        self.res.read.side_effect=expire
        self.reject(401)
        self.assertEqual(self.http.request.call_count,1)
