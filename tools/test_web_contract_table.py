"""Only challenge the evidence index. This never starts a server, app or browser."""
from copy import deepcopy
import json
import unittest

import web_contract_table as table


class TableTests(unittest.TestCase):
    def setUp(self):
        self.rows=deepcopy(table.read())

    def test_source_and_scope(self):
        table.validate(self.rows)
        self.assertEqual({r["级别"] for r in self.rows},{"P0","P1","P2"})
        self.assertGreaterEqual(len(self.rows),40)

    def test_no_missing_row(self):
        with self.assertRaises(ValueError):
            table.validate(self.rows[:-1])
        with self.assertRaises(ValueError):
            table.validate(self.rows+self.rows[:1])

    def test_missing_contract_or_unsafe_content(self):
        for key,value in (("返回样例","非 JSON"),("参数类型与单位",""),("拒绝",""),("实测证据","C:\\private\\raw"),
                          ("Issue","https://example.org/41"),("提交号","已发布"),("测试命令","")):
            rows=deepcopy(self.rows)
            rows[0][key]=value
            with self.subTest(key),self.assertRaises(ValueError):
                table.validate(rows)

    def test_mock_cannot_count_as_live(self):
        self.rows[0].update(Web模拟="PASS",接口状态="已验证",实测证据="docs/console/testing.md")
        with self.assertRaises(ValueError):
            table.validate(self.rows)

    def test_pending_http_never_counts_as_contract_test(self):
        target=next(row for row in self.rows if row["接口状态"]=="待实现")
        target["服务实测"]="PASS"
        with self.assertRaises(ValueError):
            table.validate(self.rows)

    def test_proposed_write_safeguards(self):
        target=next(row for row in self.rows if row["接口状态"]=="待实现" and row["方法"]=="POST")
        target["参数类型与单位"]="role:str"
        with self.assertRaises(ValueError):
            table.validate(self.rows)

    def test_selection_and_inspection_are_distinct_contracts(self):
        rows={r["编号"]:r for r in self.rows}
        self.assertIn("TRIAL",rows)
        self.assertIn("INSPECT",rows)
        for name,field,value in [
                ("TRIAL","路径","/v2/preview"),
                ("INSPECT","路径","/v2/selection"),
                ("INSPECT","方法","GET"),
                ("SELECT","返回样例",'{"items":[]}'),
                ("TRIAL","返回样例",'{"suggestion":{"deltaCents":100}}'),
                ("INSPECT","返回样例",'{"items":[{"matches":false}]}'),
                ("WITHDRAW","返回样例",'{"state":"withdrawn","explanation":"曾采纳"}')]:
            revised=deepcopy(self.rows)
            next(r for r in revised if r["编号"]==name)[field]=value
            with self.subTest(name=name,field=field),self.assertRaises(ValueError):
                table.validate(revised)

    def test_no_private_proxy_or_superseded_body(self):
        receipt=next(r for r in self.rows if r["编号"]=="RECEIPT")
        sample=json.loads(receipt["返回样例"])
        self.assertIn("liveMealId",sample)
        self.assertNotIn("result",sample)
        receipt["返回样例"]=json.dumps(dict(sample,result={"source":"粘贴"}))
        with self.assertRaises(ValueError):
            table.validate(self.rows)
        for path in ("/v2/me","/v2/me/meals"):
            revised=table.read()
            revised[0].update(路径=path,Web接入="lab 已放行")
            with self.subTest(path=path),self.assertRaises(ValueError):
                table.validate(revised)

    def test_pending_conditions_are_not_a_verified_contract(self):
        row=next(r for r in self.rows if r["编号"]=="PRICE")
        row.update(接口状态="已验证",超时="待测，先查原申请",服务实测="PASS")
        with self.assertRaises(ValueError):
            table.validate(self.rows)

    def test_us04_contracts_require_private_boundaries_and_independent_evidence(self):
        rows={r["编号"]:r for r in self.rows}
        for key in ("SELECT","PREVIEW","FEEDBACK"):
            self.assertIn(key,rows)
            self.assertIn("US04",rows[key]["故事"].split())
            self.assertIn("test_feedback_scope.py",rows[key]["测试命令"])
            issue55="https://github.com/caizifeng06-lab/campus-bites-android/issues/55"
            for field,value in [("Web接入","lab 已放行"),("故事","US02"),("Issue",issue55),
                                ("测试命令","python -m unittest -v"),("实测证据","服务实测=其他专项")]:
                revised=deepcopy(self.rows)
                next(r for r in revised if r["编号"]==key)[field]=value
                with self.subTest(key=key,field=field),self.assertRaises(ValueError):
                    table.validate(revised)
        for key in ("PREVIEW","FEEDBACK"):
            with self.assertRaises(ValueError):
                table.validate([r for r in self.rows if r["编号"]!=key])
        for status in ("待联调","未覆盖","需复验","未执行","稍后确认","仅定义预期"):
            revised=deepcopy(self.rows)
            target=next(r for r in revised if r["编号"]=="FEEDBACK")
            target.update({k:"已测，符合预期" for k in table.SCENARIOS})
            target.update(接口状态="已验证",限流=status)
            with self.subTest(status=status),self.assertRaises(ValueError):
                table.validate(revised)

    def test_recovery_and_maintenance_are_not_management_proxies(self):
        mandatory=("REGISTER","ME","LEGACY-GET","LEGACY-PUT","LEGACY-DELETE","GROUPS",
                   "GROUP-CREATE","GROUP-JOIN","GROUP-LEAVE","GROUP-SUBMIT","CHANGE-READ","CHANGE-WITHDRAW")
        for key in mandatory:
            self.assertTrue(any(row["编号"]==key for row in self.rows),key)
            with self.subTest(key=key),self.assertRaises(ValueError):
                table.validate([row for row in self.rows if row["编号"]!=key])
            for field,value in (("Web接入","lab 已放行"),("测试命令","python tools/run.py"),
                                ("故事","US02"),("实测证据","服务实测=其他专项")):
                rows=deepcopy(self.rows)
                next(r for r in rows if r["编号"]==key)[field]=value
                with self.subTest(key=key,field=field),self.assertRaises(ValueError):
                    table.validate(rows)

    def test_recovery_membership_and_conflict_examples_match_live_schema(self):
        for key,field,value in (
            ("LOGIN","expires",1.5),("REGISTER","role","maintainer"),("ME","revision",True),
            ("LEGACY-PUT","error","ok"),("GROUP-CREATE","group.members",0),
            ("GROUP-JOIN","group.joined",False),("GROUP-LEAVE","group.joined",True),
            ("GROUPS","changes.proof","私有证据"),("GROUPS","changes.canWithdraw",True),
            ("GROUPS","changes.unread",True),("GROUPS","changes.current",{}),
            ("GROUPS","items.owner","身份"),("GROUP-SUBMIT","groupId","错误"),
            ("CHANGE-WITHDRAW","result","已采纳"),("CHANGE-READ","unread",True),
            ("DECIDE","conflictReason",""),("DECIDE","current.priceCents",1100),
            ("DECIDE","current.revision",True),("DECIDE","current.status","待核实"),
            ("CHANGES","items.canReview",True),("DETAIL","traceId","另一笔"),
        ):
            rows=deepcopy(self.rows)
            target=next(r for r in rows if r["编号"]==key)
            sample=json.loads(target["返回样例"])
            node=sample
            parts=field.split(".")
            for part in parts[:-1]:
                node=node[part]
                if isinstance(node,list):
                    node=node[0]
            node[parts[-1]]=value
            target["返回样例"]=json.dumps(sample,ensure_ascii=False)
            with self.subTest(key=key,field=field),self.assertRaises(ValueError):
                table.validate(rows)

    def test_p1_requires_real_routes_evidence_and_no_privacy_leak(self):
        for key,field,value in (
            ("ADMIN-ACTION","方法","PUT"),("EFFECTIVE","路径","/v2/bootstrap"),
            ("CONFIG-REVIEW","参数类型与单位","ok 布尔"),
            ("VENUE-PREVIEW","测试命令","python -m unittest discover -s server"),
            ("ADMIN-MEDIA","Web接入","lab 已放行"),("SESSION","版本与兼容性","仅提案"),
            ("USERS","实测证据","服务实测=其他"),("HEAT","返回样例",'{"views24h":null,"consentedToday":null}'),
            ("REVIEW-REPORTS","返回样例",'{"items":[{"comment":"私密原评"}],"nextCursor":null,"total":1,"rating_version":2}'),
            ("CONFIG-REVIEW","返回样例",'{"state":"approved","config_version":1,"effectiveVersion":1,"traceId":"bad"}'),
            ("ACCESS","限流","429 已实测通过"),("SESSION","限流","429 已测"),("LINK","跨端实测","PASS")):
            rows=deepcopy(self.rows)
            entry=next(r for r in rows if r["编号"]==key)
            entry[field]=value
            if key=="LINK":
                entry["实测证据"]="服务实测=P1-api.md test_admin_api.py"
            with self.subTest(key=key,field=field),self.assertRaises(ValueError):
                table.validate(rows)

    def test_p1_heat_every_sample_including_later_windows(self):
        for invalid in (None, {}, {"views24h": 0, "consentedToday": 8}, "5"):
            rows=deepcopy(self.rows)
            entry=next(r for r in rows if r["编号"]=="HEAT")
            data=json.loads(entry["返回样例"])
            data["heat"]["items"].append(invalid)
            entry["返回样例"]=json.dumps(data)
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                table.validate(rows)

    def test_p1_heat_minimum_and_draft_revision(self):
        for key in ("HEAT","DRAFT-ONE"):
            for invalid in (False,-1,0,1.1,"7"):
                rows=deepcopy(self.rows)
                entry=next(r for r in rows if r["编号"]==key)
                data=json.loads(entry["返回样例"])
                if key=="HEAT":
                    data["heat"]["items"][0]["views24h"]=invalid
                else:
                    data["revision"]=invalid
                entry["返回样例"]=json.dumps(data,ensure_ascii=False)
                with self.subTest(key=key,invalid=invalid),self.assertRaises(ValueError):
                    table.validate(rows)

    def test_review_endpoints_stay_separate_from_admin_proposal(self):
        rows = {r["编号"]:r for r in self.rows}
        names = ["PLACE-REVIEWS","PLACE-RATE","PLACE-WITHDRAW","OFFER-REVIEWS","OFFER-RATE","OFFER-WITHDRAW",
                 "REVIEW-REPORT","REVIEW-APPEAL","REVIEW-QUEUE","REVIEW-DECIDE","REVIEW-MINE"]
        for key in names:
            self.assertTrue(key in rows,key)
            self.assertEqual(rows[key]["级别"],"P0")
            with self.subTest(key=key),self.assertRaises(ValueError):
                table.validate([r for r in self.rows if r["编号"]!=key])
        self.assertEqual(rows["REVIEW-REPORTS"]["级别"],"P1")
        for key,field,value in (
            ("REVIEW-REPORTS","路径","/v2/reviews/queue"),("REVIEW-REPORT","路径","/v2/admin/review-reports"),
            ("PLACE-RATE","方法","POST"),("OFFER-WITHDRAW","方法","PUT"),
            ("REVIEW-MINE","Web接入","lab 未放行"),("PLACE-WITHDRAW","Web接入","lab 未放行"),
            ("REVIEW-APPEAL","Web接入","lab 未放行"),("REVIEW-DECIDE","参数类型与单位","reason"),
            ("OFFER-REVIEWS","故事","US25"),("PLACE-REVIEWS","Issue",rows["HEALTH"]["Issue"]),
            ("OFFER-RATE","测试命令","python tools/web_contract_table.py --id OFFER-RATE"),
            ("REVIEW-QUEUE","参数类型与单位","page:int"),("REVIEW-MINE","故事","US31")):
            case = deepcopy(rows)
            case[key][field] = value
            with self.subTest(key=key,field=field),self.assertRaises(ValueError):
                table.validate(list(case.values()))

    def test_review_examples_guard_against_mixed_targets_and_private_fields(self):
        for key,path,value in (
            ("PLACE-REVIEWS","target.kind","offer"),("OFFER-REVIEWS","target.placeId","not-an-id"),
            ("OFFER-REVIEWS","summary.distribution",[0,2,0,2,2]),("PLACE-REVIEWS","summary.average",4.1),
            ("PLACE-REVIEWS","rating_version",True),("OFFER-RATE","revision",0),
            ("REVIEW-REPORT","status","hidden"),("REVIEW-APPEAL","status","visible"),
            ("REVIEW-MINE","items.mine",False),("REVIEW-QUEUE","items.actor","private"),
            ("REVIEW-QUEUE","items.actions",["bad_action"]),("PLACE-WITHDRAW","status","visible"),
            ("OFFER-REVIEWS","target.mealId","private"),("REVIEW-DECIDE","replay",1)):
            rows = deepcopy(self.rows)
            entry = next(r for r in rows if r["编号"]==key)
            sample = json.loads(entry["返回样例"])
            target = sample
            parts = path.split(".")
            for part in parts[:-1]:
                target = target[part]
                if isinstance(target,list):
                    target = target[0]
            target[parts[-1]] = value
            entry["返回样例"] = json.dumps(sample,ensure_ascii=False)
            with self.subTest(key=key,path=path),self.assertRaises(ValueError):
                table.validate(rows)

    def test_us04_samples_cannot_mix_versions_or_apply_an_unconfirmed_action(self):
        for key,field,value in [
            ("FEEDBACK","result.mealId",""),("FEEDBACK","resource","meals"),
            ("FEEDBACK","replay",1),("FEEDBACK","result.action","未确认"),
            ("PREVIEW","base",True),("PREVIEW","before.day","2027-06-01"),
            ("PREVIEW","after.media_version",9999),("PREVIEW","next",{}),
            ("SELECT","feedbackSuggestion.sources",["same","same"]),
            ("SELECT","feedbackSuggestion.mealId","not-a-source"),
            ("SELECT","feedbackSuggestion.threshold",True),
            ("SELECT","feedbackSuggestion.config_version",False),
            ("SELECT","effective.lessOilSources",["premature"]),
            ("SELECT","effective.avoidedMealSources",["wrong-format"]),
        ]:
            rows=deepcopy(self.rows)
            row=next(r for r in rows if r["编号"]==key)
            sample=json.loads(row["返回样例"])
            target=sample
            parts=field.split(".")
            for part in parts[:-1]:
                target=target[part]
            target[parts[-1]]=value
            row["返回样例"]=json.dumps(sample,ensure_ascii=False)
            with self.subTest(key=key,field=field),self.assertRaises(ValueError):
                table.validate(rows)


if __name__=="__main__":
    unittest.main()
