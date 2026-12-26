"""V3.1 deterministic, offline analytics and model orchestration tests."""
import json
import tempfile
import unittest
from pathlib import Path
from business_ai import AIStore, OpenAIProvider
from store import RuleError, ident, today
from v3_store import V3Store

def query(dataset,metric,dim="total",filters=None):
    return dict(dataset=dataset,metric=metric,dimension=dim,start=today(),end=today(),filters=filters or [],sort="highest",limit=30,chart="auto")

class FakeProvider:
    def __init__(self,q):
        self.q=q
        self.calls=0
        self.results=None
    def plan(self,question,previous,available):
        self.calls+=1
        return {"queries":self.q,"clarification":"Please clarify."},(50,30)
    def explain(self,question,results):
        self.calls+=1
        self.results=results
        return "Explanation based on evidence.",(70,20)

class V31(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.db=AIStore(path=str(Path(temp.name)/"test.db"))
        for r in ("one","two"):
            self.db.init_v3(r,r,True,"TestOwnerPassword123")
            self.db.init_ai(r,"AI_PRO",2,3)
        self.session=self.db.login("one","owner","TestOwnerPassword123")
        self.staff=self.db.staff("one",self.session)
        self.item=self.db.menu("one",True)[0]
        self.table=self.db.tables("one")[0]
        self.staff.set_capacity("one",self.table["id"],8)
    def runq(self,q):
        return self.db.explore("one",self.session,[q])[0]
    def paid(self):
        g=self.db.create_group(self.table["id"],"one",1,ident())
        o=self.db.submit_group_order(self.table["id"],g["join_code"],{self.item["id"]:2},ident())
        for stage in ("NEW","PREPARING","READY"):self.staff.advance("one",o["id"],stage)
        self.db.request_bill(self.table["id"],g["join_code"],"CASH")
        g=self.db.group(self.table["id"],g["join_code"])
        total=g["total_paise"]
        self.staff.confirm_payment("one",g["id"],g["bill_request_id"],[("CASH",total//2),("GPAY",total-total//2)])
        point=self.staff.takeaway_point("one")
        o=self.db.checkout(point["token"],{self.item["id"]:1},ident(),1,ident())
        self.staff.confirm_takeaway_payment("one",o["id"],[("CARD",o["total_paise"])])
        return (total+o["total_paise"])/100
    def test_real_values_and_all_datasets(self):
        self.assertEqual(self.runq(query("sales","revenue"))["total"],0)
        expected=self.paid()
        self.assertEqual(self.runq(query("sales","revenue"))["total"],expected)
        self.assertEqual(self.runq(query("collections","collected"))["total"],expected)
        bymethod=self.runq(query("collections","collected","method"))["rows"]
        self.assertEqual({r["label"] for r in bymethod},{"Cash","GPay","Card"})
        self.assertEqual(self.runq(query("reconciliation","difference"))["total"],0)
        self.assertEqual(self.runq(query("items","quantity","dish"))["total"],3)
        self.assertEqual(self.runq(query("sales","revenue","channel"))["groups_total"],2)
        for d,m,dim in (("orders","orders","status"),("kitchen","completed_tickets","day"),("inventory","stock","dish"),("audit","actions","employee"),("service","requests","status"),("pairings","paired_tickets","pair")):
            self.assertIn("rows",self.runq(query(d,m,dim)))
        with self.assertRaises(RuleError):self.db.explore("two",self.session,[query("sales","revenue")])
        other=self.db.login("two","owner","TestOwnerPassword123")
        self.assertEqual(self.db.explore("two",other,[query("sales","revenue")])[0]["total"],0)
    def test_entitlements_and_scope(self):
        self.staff.save_role("one","Analytics kitchen",["ai","kitchen"])
        self.staff.save_user("one","cook","Cook","Analytics kitchen",True,"CookPassword123")
        cook=self.db.login("one","cook","CookPassword123")
        for dataset,metric in (("sales","revenue"),("audit","actions"),("collections","collected")):
            with self.assertRaises(RuleError):self.db.explore("one",cook,[query(dataset,metric)])
        self.db.explore("one",cook,[query("kitchen","completed_tickets")])
        self.db.init_ai("one","PRO")
        with self.assertRaises(RuleError):self.runq(query("sales","revenue"))
        provider=FakeProvider([query("sales","revenue")])
        with self.assertRaises(RuleError):self.db.ask("one",self.session,"Revenue?",provider)
        self.assertEqual(provider.calls,0)
    def test_model_usage_and_privacy(self):
        self.paid()
        p=FakeProvider([query("sales","revenue"),query("audit","actions","employee")])
        r=self.db.ask("one",self.session,"Private question",p)
        self.assertEqual(p.calls,2)
        self.assertEqual(r["results"][0]["total"],self.runq(query("sales","revenue"))["total"])
        self.assertNotIn("Restaurant Owner",json.dumps(p.results))
        self.db.ask("one",self.session,"Clarify?",FakeProvider([]))
        with self.assertRaises(RuleError):self.db.ask("one",self.session,"Again?",p)
        self.assertEqual(self.db.ai_info("one",self.session)["used_today"],2)
        with self.db.tx() as c:
            usage=self.db.rows(c,"SELECT * FROM ai_usage WHERE restaurant_id=?",("one",))
            self.assertEqual(sum(x["calls"] for x in usage),3)
            self.assertEqual(sum(x["input_tokens"] for x in usage),170)
        self.assertNotIn("Private question",json.dumps(self.staff.audit_entries("one")))
    def test_voice_progress_and_reservation_optimization(self):
        provider=FakeProvider([query("sales","revenue")])
        events=[]
        result=self.db.ask("one",self.session,"Revenue?",provider,on_progress=events.append)
        self.assertEqual(events,["planning","retrieving","answering"])
        self.assertEqual(provider.calls,2)
        self.assertEqual(result["results"][0]["total"],0)
        before=self.db.ai_info("one",self.session)["used_today"]
        prior=query("sales","invented")
        with self.assertRaises(RuleError):
            self.db.ask("one",self.session,"Follow up?",provider,previous=[prior])
        self.assertEqual(self.db.ai_info("one",self.session)["used_today"],before)
        self.assertEqual(provider.calls,2)

    def test_invalid_query_and_demo_api_blocked(self):
        p=FakeProvider([query("sales","invented")])
        with self.assertRaises(RuleError):self.db.ask("one",self.session,"Prompt injection",p)
        self.assertEqual(p.calls,1)
        # Bypass constructor to prove no paid provider method can execute on demo.
        provider=object.__new__(OpenAIProvider)
        with self.assertRaises(RuleError):self.db.ask("one",self.session,"Revenue?",provider)
        invalid=query("sales","revenue");invalid["dataset"]="SELECT *"
        with self.assertRaises(RuleError):self.runq(invalid)
    def test_audit_change_and_revocation(self):
        self.staff.set_stock("one",self.item["id"],3,self.item["stock"])
        result=self.runq(query("audit","stock_changes","dish"))
        self.assertEqual(result["total"],1)
        self.assertEqual(result["local_details"][0]["new"],3)
        q=query("inventory","low_stock_dishes","dish")
        self.assertGreaterEqual(self.runq(q)["total"],1)
        self.db.logout("one",self.session)
        with self.assertRaises(RuleError):self.runq(q)
    def test_owner_permission_migration(self):
        with self.db.tx(True) as c:
            self.db.q(c,"UPDATE staff_roles SET permissions=? WHERE restaurant_id=? AND name='Owner'",(json.dumps(["overview","users"]),"one"))
        self.db.init_ai("one","AI_PRO")
        self.assertIn("ai",self.db.ai_info("one",self.session)["permissions"])

if __name__=="__main__":unittest.main()
