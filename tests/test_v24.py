import base64
import io
import tempfile
import unittest
import wave
from pathlib import Path
from PIL import Image
from store import Store, RuleError, ident, today
from presentation import encode_image, receipt_pdf, chime

class Enhancements(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=Store(path=str(Path(self.temp.name)/"test.db"))
        self.db.init("a","Cafe A",True)
        self.db.init("b","Cafe B",True)
        self.image=io.BytesIO()
        Image.new("RGB",(1500,1000),"red").save(self.image,"PNG")
        self.photo=encode_image(self.image.getvalue())
    def tearDown(self): self.temp.cleanup()
    def test_photo_lifecycle(self):
        item=self.db.save_item("a","Dosa","Breakfast","Crispy",12000,20,photo_b64=self.photo)
        get=lambda: next(x for x in self.db.menu("a",True,photos=True) if x["id"]==item)
        self.assertEqual(get()["image_b64"],self.photo)
        self.db.save_item("a","Dosa","Breakfast","Crispy",12000,5,item)
        self.assertEqual(get()["image_b64"],self.photo)
        self.assertNotIn(item,[x["id"] for x in self.db.menu("b",photos=True)])
        with self.assertRaises(RuleError):
            self.db.save_item("b","Other","Breakfast","Not allowed",1,0,item,photo_b64="")
        self.assertEqual(get()["image_b64"],self.photo)
        self.db.save_item("a","Dosa","Breakfast","Crispy",12000,0,item,photo_b64="")
        self.assertIsNone(get()["image_b64"])
    def test_branding_persists_and_isolated(self):
        self.db.save_branding("a","New Cafe","Fresh food",self.photo)
        self.db.save_branding("a","New Cafe","New tagline")
        self.db.init("a","Original name",True)
        self.assertEqual(self.db.branding("a")["logo_b64"],self.photo)
        self.assertEqual(self.db.branding("a")["name"],"New Cafe")
        self.assertEqual(self.db.table(self.db.tables("a")[0]["token"])["restaurant_name"],"New Cafe")
        self.assertEqual(self.db.branding("b")["name"],"Cafe B")
        self.db.save_branding("a","New Cafe","Fresh food","")
        self.assertEqual(self.db.branding("a")["logo_b64"],"")
    def test_bounded_uploads(self):
        image=Image.open(io.BytesIO(base64.b64decode(self.photo)))
        self.assertEqual(image.format,"JPEG")
        self.assertLessEqual(image.width,960)
        self.assertLessEqual(image.height,720)
        with self.assertRaises(RuleError): encode_image(b"not an image")
        with self.assertRaises(RuleError): encode_image(b"x"*(5*1024*1024+1))
    def test_three_tables_and_pdf(self):
        menu=self.db.menu("a")[0]
        tables=self.db.tables("a")[1:4]
        self.assertEqual(len({t["token"] for t in tables}),3)
        orders=[]
        for t in tables:
            o=self.db.checkout(t["token"],{menu["id"]:1},ident(),1,ident())
            self.db.simulate_payment(o["tracking_token"],True)
            order=self.db.order(o["tracking_token"])
            self.assertEqual(order["label"],t["label"])
            self.assertTrue(receipt_pdf(order,"Cafe A").startswith(b"%PDF"))
            orders.append(order)
        queue=self.db.paid_orders("a",active=True)
        self.assertEqual({o["label"] for o in queue},{t["label"] for t in tables})
        self.db.advance("a",orders[0]["id"],"NEW")
        self.assertEqual(self.db.order(orders[1]["tracking_token"])["status"],"NEW")
        self.assertEqual(len(self.db.table_totals("a",today())),3)
        trend=self.db.revenue_trend("a",today())
        self.assertEqual(len(trend),7)
        self.assertEqual(trend[-1]["Test revenue (INR)"],3*menu["price_paise"]/100)
        self.assertEqual(self.db.revenue_trend("b",today())[-1]["Test revenue (INR)"],0)
    def test_additive_upgrade(self):
        # Simulate the previous schema without the new tables.
        with self.db.tx(True) as c:
            self.db.q(c,"DROP TABLE menu_photos")
            self.db.q(c,"DROP TABLE restaurant_branding")
        t=self.db.tables("a")[0]
        m=self.db.menu("a")[0]
        o=self.db.checkout(t["token"],{m["id"]:1},ident(),1,ident())
        self.db.simulate_payment(o["tracking_token"],True)
        with self.db.tx(True) as c:
            self.db.q(c,"DROP TABLE closed_checkouts")
        self.db.init("a","Cafe A",True)
        self.assertEqual(self.db.order(o["tracking_token"])["status"],"NEW")
        self.assertFalse(self.db.order(o["tracking_token"])["checkout_closed"])
        self.assertEqual(self.db.table(t["token"])["id"],t["id"])
        self.assertIsNone(self.db.menu("a",photos=True)[0]["image_b64"])
    def test_sound(self):
        with wave.open(io.BytesIO(chime()),"rb") as f:
            self.assertEqual(f.getnchannels(),1)
            self.assertGreater(f.getnframes(),0)

if __name__=="__main__": unittest.main()
