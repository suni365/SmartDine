import io
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from store import Store, RuleError, SERVICE_REASONS, ident, today
from presentation import instruction_groups, receipt_pdf, chime

class ServiceFeatures(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=Store(path=str(Path(self.temp.name)/"test.db"))
        self.db.init("a","Cafe A",True)
        self.db.init("b","Cafe B",True)
        self.table=self.db.tables("a")[0]
        self.dish=self.db.menu("a")[0]
        self.item=self.dish["id"]
    def tearDown(self):
        self.temp.cleanup()
    def checkout(self,table=None,qty=2,notes=None,request=None,visit=None):
        return self.db.checkout((table or self.table)["token"],{self.item:qty},visit or ident(),1,request or ident(),notes)
    def pay(self,o):
        self.db.simulate_payment(o["tracking_token"],True)
        return self.db.order(o["tracking_token"])

    def test_preferences_per_portion_and_duplicate_payment(self):
        visit,request=ident(),ident()
        notes={self.item:["Extra spicy, dry","No sugar <&>"]}
        o=self.checkout(notes=notes,request=request,visit=visit)
        duplicate=self.checkout(notes=notes,request=request,visit=visit)
        self.assertEqual(o["id"],duplicate["id"])
        with self.assertRaises(RuleError):
            self.checkout(notes={self.item:["Mild","No sugar <&>"]},request=request,visit=visit)
        self.db.simulate_payment(o["tracking_token"],False)
        self.assertEqual(self.db.paid_orders("a"),[])
        paid=self.pay(o)
        self.pay(o)
        self.assertEqual(paid["items"][0]["instructions"],notes[self.item])
        self.assertEqual(self.db.paid_orders("a")[0]["items"][0]["instructions"],notes[self.item])
        self.assertEqual(self.db.menu("a")[0]["stock"],self.dish["stock"]-2)
        self.assertEqual(instruction_groups(paid["items"][0]),[(1,"Extra spicy, dry"),(1,"No sugar <&>")])
        self.assertTrue(receipt_pdf(paid,"Cafe A").startswith(b"%PDF"))
    def test_preferences_validation_and_legacy_default(self):
        for notes in ({self.item:["only one"]},{self.item:["x"*161,""]},{self.item:["x\n",""]},{"bad":["a","b"]},{self.item:"text"}):
            with self.subTest(notes=notes):
                with self.assertRaises(RuleError): self.checkout(notes=notes)
        o=self.pay(self.checkout())
        self.assertEqual(o["items"][0]["instructions"],["",""])
        self.assertEqual(instruction_groups(o["items"][0]),[])
    def test_closed_order_replacement_preserves_original_snapshot(self):
        o=self.checkout(notes={self.item:["Dry","Gravy"]})
        self.db.abandon_checkout(o["tracking_token"])
        self.assertEqual(self.db.order(o["tracking_token"])["items"][0]["instructions"],["Dry","Gravy"])
        with self.assertRaises(RuleError): self.pay(o)
        replacement=self.pay(self.checkout(notes={self.item:["No sugar","No sugar"]}))
        self.assertEqual(instruction_groups(replacement["items"][0]),[(2,"No sugar")])

    def test_takeaway_qr_scope_and_stability(self):
        real_tables=self.db.tables("a")
        self.db.add_table("a","Takeaway")
        with ThreadPoolExecutor(5) as pool:
            points=list(pool.map(lambda _:self.db.takeaway_point("a"),range(8)))
        self.assertEqual(len({p["token"] for p in points}),1)
        point=points[0]
        self.assertEqual(len(self.db.tables("a")),len(real_tables)+1)
        self.assertNotIn(point["id"],{t["id"] for t in self.db.tables("a")})
        self.assertEqual(self.db.table(point["token"])["order_type"],"TAKEAWAY")
        self.assertEqual(self.db.table(self.table["token"])["order_type"],"DINE_IN")
        self.assertNotEqual(point["token"],self.db.takeaway_point("b")["token"])
        self.db.init("a","Cafe A",True)
        self.assertEqual(self.db.takeaway_point("a")["token"],point["token"])
    def test_mixed_orders_and_revenue_stock_lifecycle(self):
        point=self.db.takeaway_point("a")
        dine=self.pay(self.checkout(qty=1))
        with ThreadPoolExecutor(4) as pool:
            pickups=list(pool.map(lambda _:self.pay(self.checkout(point,qty=1)),range(4)))
        self.assertEqual(len({p["collection_token"] for p in pickups}),4)
        self.assertTrue(all(p["order_type"]=="TAKEAWAY" and p["collection_token"].startswith("TA-") and p["collection_token"] in p["label"] for p in pickups))
        self.assertEqual(dine["order_type"],"DINE_IN")
        for order in pickups:
            self.pay(order)
        pending=self.checkout(point,qty=1)
        self.db.simulate_payment(pending["tracking_token"],False)
        orders=self.db.paid_orders("a",today())
        self.assertEqual(len(orders),5)
        self.assertEqual(self.db.paid_orders("b"),[])
        stats=self.db.stats("a",today())
        self.assertEqual(stats["revenue"],5*self.dish["price_paise"])
        self.assertEqual(stats["channels"]["DINE_IN"],{"orders":1,"revenue":self.dish["price_paise"]})
        self.assertEqual(stats["channels"]["TAKEAWAY"],{"orders":4,"revenue":4*self.dish["price_paise"]})
        self.assertEqual(self.db.revenue_trend("a",today())[-1]["Test revenue (INR)"],stats["revenue"]/100)
        summary=self.db.table_totals("a",today())
        self.assertEqual({r["order_type"]:r["orders"] for r in summary},{"DINE_IN":1,"TAKEAWAY":4})
        self.assertEqual(self.db.menu("a")[0]["stock"],self.dish["stock"]-5)
        self.assertIsNone(self.db.order(pickups[0]["collection_token"]))
        self.assertTrue(receipt_pdf(pickups[0],"Cafe A").startswith(b"%PDF"))
        for stage in ("NEW","PREPARING","READY"):
            self.db.advance("a",pickups[0]["id"],stage)
        self.assertEqual(self.db.order(pickups[0]["tracking_token"])["status"],"SERVED")
        self.assertNotIn(pickups[0]["id"],{o["id"] for o in self.db.paid_orders("a",active=True)})
    def test_service_bell_concurrency_scope_and_lifecycle(self):
        def request(_):
            return self.db.service_request(self.table["token"],SERVICE_REASONS[0])
        with ThreadPoolExecutor(6) as pool:
            requests=list(pool.map(request,range(12)))
        self.assertEqual(len({x["id"] for x in requests}),1)
        req=requests[0]
        self.assertEqual(req["status"],"PENDING")
        self.assertEqual(self.db.service_queue("b"),[])
        self.assertEqual(self.db.service_queue("a")[0]["label"],self.table["label"])
        with self.assertRaises(RuleError): self.db.advance_service("b",req["id"],"PENDING")
        with self.assertRaises(RuleError): self.db.advance_service("a",req["id"],"ACKNOWLEDGED")
        self.db.advance_service("a",req["id"],"PENDING")
        self.assertEqual(self.db.service_status(self.table["token"])["status"],"ACKNOWLEDGED")
        self.assertEqual(request(0)["id"],req["id"])
        self.db.advance_service("a",req["id"],"ACKNOWLEDGED")
        self.assertEqual(self.db.service_queue("a"),[])
        self.assertEqual(self.db.service_status(self.table["token"],req["id"])["status"],"RESOLVED")
        self.assertNotEqual(request(0)["id"],req["id"])
        with self.assertRaises(RuleError): self.db.service_request(self.db.takeaway_point("a")["token"],SERVICE_REASONS[0])
        with self.assertRaises(RuleError): self.db.service_request(self.table["token"],"invalid")
        self.assertNotEqual(chime(),chime(service=True))
    def test_additive_upgrade_preserves_existing_data(self):
        existing=self.pay(self.checkout())
        with self.db.tx(True) as c:
            for table in ("service_requests","order_item_instructions","takeaway_order_tokens","takeaway_points"):
                self.db.q(c,"DROP TABLE "+table)
        self.db.init("a","Cafe A",True)
        self.assertEqual(self.db.order(existing["tracking_token"])["items"][0]["instructions"],["",""])
        self.assertEqual(self.db.order(existing["tracking_token"])["status"],"NEW")
        self.assertEqual(self.db.table(self.table["token"])["id"],self.table["id"])
        self.assertEqual(self.db.stats("a",today())["revenue"],existing["total_paise"])
        self.assertEqual(self.db.service_queue("a"),[])

if __name__=="__main__": unittest.main()
