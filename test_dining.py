import unittest, tempfile
from pathlib import Path
from dining import DiningStore, ALLERGENS
from store import RuleError, ident, today

class GroupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s=DiningStore(path=str(Path(self.tmp.name)/"demo.db"))
        self.s.init("r","Restaurant",True)
        self.t=self.s.tables("r")[0];self.tid=self.t["id"]
        self.s.set_capacity("r",self.tid,6)
        self.m=self.s.menu("r",available=True)[0]
    def group(self,n=2):
        return self.s.create_group(self.tid,"r",n,ident())
    def order(self,g,qty=1,allergies=(),comment="",req=None):
        return self.s.submit_group_order(self.tid,g["join_code"],{self.m["id"]:qty},req or ident(),allergies,comment)
    def serve(self,o):
        for stage in ("NEW","PREPARING","READY"): self.s.advance("r",o["id"],stage)
    def test_shared_table_cash_and_online(self):
        a,b=self.group(4),self.group(2)
        self.assertEqual(self.s.seats(self.tid)["occupied"],6)
        with self.assertRaises(RuleError): self.group(1)
        p=self.order(a,2);q=self.order(a);z=self.order(b)
        self.assertEqual(len(self.s.kitchen_orders("r")),3)
        self.assertEqual(self.s.stats("r",today())["revenue"],0)
        self.assertEqual(self.s.group(self.tid,a["join_code"])["total_paise"],3*self.m["price_paise"])
        self.assertEqual(self.s.group(self.tid,b["join_code"])["total_paise"],self.m["price_paise"])
        with self.assertRaises(RuleError): self.s.request_bill(self.tid,a["join_code"],"CASH")
        for o in (p,q,z): self.serve(o)
        self.s.request_bill(self.tid,a["join_code"],"CASH")
        with self.assertRaises(RuleError): self.order(a)
        with self.assertRaises(RuleError): self.s.confirm_cash("other",a["id"])
        self.s.confirm_cash("r",a["id"]);self.s.confirm_cash("r",a["id"])
        self.assertEqual(self.s.stats("r",today())["revenue"],3*self.m["price_paise"])
        self.assertEqual(self.s.seats(self.tid)["occupied"],6)
        self.s.close_group("r",a["id"])
        self.assertEqual(self.s.seats(self.tid)["occupied"],2)
        self.s.request_bill(self.tid,b["join_code"],"ONLINE_TEST")
        self.s.simulate_group_payment(self.tid,b["join_code"])
        self.assertEqual(self.s.stats("r",today())["revenue"],4*self.m["price_paise"])
    def test_allergies_and_idempotency(self):
        g=self.group();req=ident()
        o=self.order(g,1,[ALLERGENS[0]],"No nuts",req)
        self.order(g,1,[ALLERGENS[0]],"No nuts",req)
        self.assertEqual(self.s.menu("r",available=True)[0]["stock"],self.m["stock"]-1)
        with self.assertRaises(RuleError): self.s.advance("r",o["id"],"NEW")
        self.s.acknowledge_allergy("r",o["id"]);self.serve(o)
        self.assertEqual(self.s.group(self.tid,g["join_code"])["orders"][0]["status"],"SERVED")
        with self.assertRaises(RuleError): self.s.simulate_payment(o["tracking_token"],True)
    def test_takeaway_legacy(self):
        p=self.s.takeaway_point("r")
        o=self.s.checkout(p["token"],{self.m["id"]:1},ident(),1,ident())
        self.s.simulate_payment(o["tracking_token"],True)
        self.assertEqual(len(self.s.kitchen_orders("r")),1)
        self.serve(o)
        self.assertEqual(self.s.stats("r",today())["revenue"],self.m["price_paise"])
    def test_wrong_table_and_stock_rollback(self):
        g=self.group()
        with self.assertRaises(RuleError): self.s.group(self.s.tables("r")[1]["id"],g["join_code"])
        with self.assertRaises(RuleError): self.order(g,self.m["stock"]+1)
        self.assertEqual(self.s.group(self.tid,g["join_code"])["orders"],[])
        self.assertEqual(self.s.menu("r",available=True)[0]["stock"],self.m["stock"])

if __name__=="__main__": unittest.main()
