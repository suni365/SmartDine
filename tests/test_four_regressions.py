"""Regression coverage for repeat submissions, offline photos, kitchen tickets and billing."""
import base64
import io
import tempfile
import unittest
from pathlib import Path
from PIL import Image
from dining import DiningStore, ALLERGENS
from presentation import DEMO_MENU_PHOTOS, menu_photo, encode_image
from store import ident, today, STAGES, RuleError

class RegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=DiningStore(path=str(Path(self.tmp.name)/"test.db"))
        self.db.init("r","Test",True)
        self.table=self.db.tables("r")[0]
        self.tid=self.table["id"]
        self.db.set_capacity("r",self.tid,8)
        self.a=self.db.create_group(self.tid,"r",3,ident())
        self.b=self.db.create_group(self.tid,"r",2,ident())
        self.item=self.db.save_item("r","Idli","Breakfast","",15000,40)
        self.second=self.db.save_item("r","Tea","Drink","",5000,40)
    def submit(self,g,cart,req=None,**kwargs):
        return self.db.submit_group_order(self.tid,g["join_code"],cart,req or ident(),**kwargs)
    def serve(self,o):
        for stage in STAGES[:-1]:
            self.db.advance("r",o["id"],stage)
    def test_three_family_orders_once_including_retries_and_isolated_group(self):
        req=ident()
        a=self.submit(self.a,{self.item:1},req, instructions={self.item:["Mild"]})
        self.submit(self.a,{self.item:1},req,instructions={self.item:["Mild"]})
        with self.assertRaises(RuleError):
            self.submit(self.a,{self.item:1},req,instructions={self.item:["Spicy"]})
        b=self.submit(self.a,{self.item:1,self.second:1})
        c=self.submit(self.a,{self.second:2})
        other=self.submit(self.b,{self.item:1})
        g=self.db.group(self.tid,self.a["join_code"])
        self.assertEqual(g["total_paise"],45000)
        self.assertEqual(g["pending_paise"],45000)
        self.assertEqual(g["collected_paise"],0)
        self.assertEqual({o["id"] for o in g["orders"]},{a["id"],b["id"],c["id"]})
        self.assertNotIn(other["id"],{o["id"] for o in g["orders"]})
        self.assertEqual(next(m["stock"] for m in self.db.menu("r") if m["id"]==self.item),37)
        self.assertEqual(g["orders"][0]["items"][0]["instructions"],["Mild"])
        report=self.db.report_activity("r",today())
        self.assertEqual(report["pending_paise"],60000)
        for o in (a,b,c): self.serve(o)
        self.db.request_bill(self.tid,self.a["join_code"],"CASH")
        self.db.confirm_cash("r",self.a["id"])
        self.db.confirm_cash("r",self.a["id"])
        report=self.db.report_activity("r",today())
        self.assertEqual((report["collected_paise"],report["pending_paise"]),(45000,15000))
        self.assertEqual(sum(o["total_paise"] for o in report["paid"]),45000)
        self.assertEqual(sum(t["total_paise"] for t in self.db.table_totals("r",today(),orders=report["paid"])),45000)
        groups={g["id"]:g for g in report["groups"]}
        self.assertEqual((groups[self.a["id"]]["collected_paise"],groups[self.a["id"]]["pending_paise"]),(45000,0))
        self.assertEqual(groups[self.b["id"]]["pending_paise"],15000)
        self.assertEqual(self.db.stats("r",today())["revenue"],45000)
    def test_all_seed_photos_decode_offline_and_upload_takes_precedence(self):
        for dish in DEMO_MENU_PHOTOS:
            image,illustrative=menu_photo({"name":dish})
            self.assertTrue(illustrative,dish)
            with Image.open(io.BytesIO(base64.b64decode(image,validate=True))) as img:
                self.assertEqual(img.format,"JPEG")
                img.verify()
        buf=io.BytesIO()
        Image.new("RGB",(16,16),"red").save(buf,format="JPEG")
        own=encode_image(buf.getvalue())
        self.db.save_item("r","Appam","Sides","",100,3,photo_b64=own)
        saved=next(m for m in self.db.menu("r",photos=True) if m.get("image_b64")==own)
        self.assertEqual(menu_photo(saved),(own,False))
        self.assertEqual(menu_photo({"name":"Unknown dish"}),("",False))
        self.assertTrue(menu_photo({"name":"Appam","image_b64":"broken"})[1])
    def test_ticket_reference_survives_other_tickets_being_served(self):
        a=self.submit(self.a,{self.item:1})
        b=self.submit(self.a,{self.second:1},allergies=[ALLERGENS[0]])
        c=self.submit(self.a,{self.second:1})
        other=self.submit(self.b,{self.item:1})
        tickets=lambda: {o["id"]:o for o in self.db.kitchen_orders("r")}
        q=tickets()
        self.assertEqual([q[o["id"]]["ticket_number"] for o in (a,b,c,other)],[1,2,3,1])
        with self.assertRaises(RuleError): self.db.advance("r",b["id"],"NEW")
        self.db.acknowledge_allergy("r",b["id"])
        self.db.advance("r",b["id"],"NEW")
        self.assertEqual(tickets()[a["id"]]["status"],"NEW")
        self.assertEqual(tickets()[b["id"]]["status"],"PREPARING")
        self.serve(a)
        self.assertEqual(tickets()[c["id"]]["ticket_number"],3)
        self.assertEqual(tickets()[other["id"]]["ticket_number"],1)
    def test_historical_group_bills_and_open_paid_seat_clearance(self):
        o=self.submit(self.a,{self.item:1})
        self.serve(o)
        self.db.request_bill(self.tid,self.a["join_code"],"ONLINE_TEST")
        self.db.simulate_group_payment(self.tid,self.a["join_code"])
        with self.db.tx(True) as c:
            self.db.q(c,"UPDATE orders SET business_date=? WHERE id=?",("2020-01-01",o["id"]))
        current=self.db.report_activity("r",today())
        self.assertEqual(current["collected_paise"],0)
        g=next(g for g in current["groups"] if g["id"]==self.a["id"])
        self.assertFalse(g["on_selected_date"])
        self.db.close_group("r",self.a["id"])
        current=self.db.report_activity("r",today())
        self.assertNotIn(self.a["id"],{g["id"] for g in current["groups"]})
        old=self.db.report_activity("r","2020-01-01")
        self.assertEqual(old["collected_paise"],15000)
        self.assertEqual(next(g for g in old["groups"] if g["id"]==self.a["id"])["total_paise"],15000)
        self.assertEqual(self.db.revenue_trend("r","2020-01-01",1)[0]["Test revenue (INR)"],150)
if __name__=="__main__":
    unittest.main()
