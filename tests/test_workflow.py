import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from store import Store, RuleError, ident, today

class Workflow(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=Store(path=str(Path(self.temp.name)/"test.db"))
        self.db.init("a","Restaurant A",True)
        self.db.init("b","Restaurant B",True)
        self.t=self.db.tables("a")[0]
        self.m=self.db.menu("a")[0]
        self.visit=ident()
    def tearDown(self):
        self.temp.cleanup()
    def order(self,qty=1,visit=None,req=None):
        return self.db.checkout(self.t["token"],{self.m["id"]:qty},visit or self.visit,2,req or ident())
    def stock(self):
        return next(x["stock"] for x in self.db.menu("a") if x["id"]==self.m["id"])
    def test_full_lifecycle(self):
        stock=self.stock()
        o=self.order(2); k=o["tracking_token"]
        self.assertEqual(self.db.paid_orders("a"),[])
        self.assertEqual(self.stock(),stock)
        self.db.simulate_payment(k,False)
        self.assertEqual(self.db.order(k)["payment_status"],"FAILED")
        self.assertEqual(self.db.paid_orders("a"),[])
        self.db.simulate_payment(k,True)
        self.db.simulate_payment(k,True)
        self.assertEqual(self.stock(),stock-2)
        self.assertEqual(self.db.order(k)["status"],"NEW")
        for prev,expected in zip(("NEW","PREPARING","READY"),("PREPARING","READY","SERVED")):
            self.db.advance("a",o["id"],prev)
            self.assertEqual(self.db.order(k)["status"],expected)
        self.assertEqual(self.db.paid_orders("a",active=True),[])
        s=self.db.stats("a",today())
        self.assertEqual((s["orders"],s["customers"],s["items"],s["revenue"]),(1,2,2,2*self.m["price_paise"]))
    def test_stock_sold_out_and_payment_rollback(self):
        n=self.stock(); first=self.order(n); second=self.order(1)
        self.db.simulate_payment(first["tracking_token"],True)
        with self.assertRaises(RuleError):self.db.simulate_payment(second["tracking_token"],True)
        self.assertNotIn(self.m["id"],[x["id"] for x in self.db.menu("a",True)])
        self.assertEqual(self.db.order(second["tracking_token"])["payment_status"],"PENDING")
        self.assertEqual(self.stock(),0)
    def test_order_idempotency_and_scope(self):
        req=ident();o=self.order(req=req);p=self.order(req=req)
        self.assertEqual(o["tracking_token"],p["tracking_token"])
        self.db.simulate_payment(o["tracking_token"],True)
        with self.assertRaises(RuleError):self.db.advance("b",o["id"],"NEW")
        with self.assertRaises(RuleError):self.db.advance("a",o["id"],"READY")
        self.assertEqual(self.db.paid_orders("b"),[])
        foreign=self.db.menu("b")[0]
        with self.assertRaises(RuleError):self.db.checkout(self.t["token"],{foreign["id"]:1},ident(),1,ident())
    def test_parallel_checkout_and_payment_retries(self):
        request=ident()
        stock=self.stock()
        with ThreadPoolExecutor(4) as pool:
            orders=list(pool.map(lambda _: self.order(req=request),range(8)))
            self.assertEqual(len({o["tracking_token"] for o in orders}),1)
            k=orders[0]["tracking_token"]
            list(pool.map(lambda _: self.db.simulate_payment(k,True),range(8)))
        self.assertEqual(self.stock(),stock-1)
        self.assertEqual(len(self.db.order(k)["events"]),1)
        self.assertEqual(len(self.db.paid_orders("a",active=True)),1)
        with self.assertRaises(RuleError):
            self.order(qty=2,req=request)

    def test_closed_checkout_cannot_be_paid_after_editing(self):
        o=self.order()
        k=o["tracking_token"]
        self.db.simulate_payment(k,False)
        self.assertEqual(self.db.order(k)["total_paise"],o["total_paise"])
        self.db.abandon_checkout(k)
        self.db.abandon_checkout(k)
        with self.assertRaises(RuleError):
            self.db.simulate_payment(k,True)
        replacement=self.order(qty=2)
        self.db.simulate_payment(replacement["tracking_token"],True)
        self.assertEqual([row["id"] for row in self.db.paid_orders("a")],[replacement["id"]])

    def test_parallel_orders_from_separate_tables(self):
        other=self.db.tables("a")[1]
        stock=self.stock()
        def place(table):
            o=self.db.checkout(table["token"],{self.m["id"]:1},ident(),1,ident())
            self.db.simulate_payment(o["tracking_token"],True)
            return o
        with ThreadPoolExecutor(2) as pool:
            orders=list(pool.map(place,[self.t,other]))
        followup=place(self.t)
        self.assertEqual({o["id"] for o in self.db.paid_orders("a")},
                         {o["id"] for o in [*orders,followup]})
        self.assertEqual(self.db.paid_orders("b"),[])
        self.assertEqual(self.stock(),stock-3)

    def test_concurrent_last_portion(self):
        n=self.stock()
        self.db.save_item("a",self.m["name"],self.m["category"],self.m["description"],self.m["price_paise"],1-n,self.m["id"])
        orders=[self.order(visit=ident()),self.order(visit=ident())]
        def attempt(o):
            try:self.db.simulate_payment(o["tracking_token"],True);return True
            except RuleError:return False
        with ThreadPoolExecutor(2) as pool: results=list(pool.map(attempt,orders))
        self.assertEqual(sum(results),1); self.assertEqual(self.stock(),0)
    def test_visit_count_and_price_snapshot(self):
        a=self.order()
        self.db.save_item("a",self.m["name"],self.m["category"],self.m["description"],self.m["price_paise"]+100,0,self.m["id"])
        b=self.order()
        for o in (a,b):self.db.simulate_payment(o["tracking_token"],True)
        s=self.db.stats("a",today())
        self.assertEqual((s["orders"],s["customers"],s["revenue"]),(2,2,2*self.m["price_paise"]+100))
        self.assertEqual(self.db.stats("a","2000-01-01")["orders"],0)
    def test_persistence_and_restock(self):
        o=self.order(self.stock());self.db.simulate_payment(o["tracking_token"],True)
        db2=Store(path=self.db.path);db2.init("a","Restaurant A",True)
        self.assertEqual(db2.order(o["tracking_token"])["status"],"NEW")
        self.assertNotIn(self.m["id"],[x["id"] for x in db2.menu("a",True)])
        db2.save_item("a",self.m["name"],self.m["category"],self.m["description"],self.m["price_paise"],5,self.m["id"])
        self.assertIn(self.m["id"],[x["id"] for x in db2.menu("a",True)])
        self.assertEqual(self.stock(),5)
    def test_table_summary(self):
        for qty in (1,2):
            o=self.order(qty);self.db.simulate_payment(o["tracking_token"],True)
        rows=self.db.table_totals("a",today())
        self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]["orders"],rows[0]["items"],rows[0]["total_paise"]),(2,3,3*self.m["price_paise"]))
        self.assertEqual(self.db.table_totals("b",today()),[])
    def test_multi_item_atomicity(self):
        other=self.db.menu("a")[1]
        o=self.db.checkout(self.t["token"],{self.m["id"]:1,other["id"]:1},ident(),1,ident())
        self.db.save_item("a",other["name"],other["category"],other["description"],other["price_paise"],-other["stock"],other["id"])
        before=self.stock()
        with self.assertRaises(RuleError):self.db.simulate_payment(o["tracking_token"],True)
        self.assertEqual(self.stock(),before)

if __name__=="__main__": unittest.main()
