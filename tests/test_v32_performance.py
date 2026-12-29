"""Regression tests for scoped, bounded reads and smaller display images."""
import base64
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from presentation import encode_image, menu_thumbnail
from store import RuleError, ident, today
from v3_store import V3Store

PASSWORD="LocalTestingPassword123"

class V32Performance(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=V3Store(path=str(Path(tmp.name)/"test.db"))
        for restaurant in ("alpha","beta"):
            self.db.init_v3(restaurant,restaurant,True,PASSWORD)
        self.staff=self.db.staff("alpha",self.db.login("alpha","owner",PASSWORD))
        self.other=self.db.staff("beta",self.db.login("beta","owner",PASSWORD))

    def test_scoped_image_read_and_permission(self):
        raw=io.BytesIO()
        Image.new("RGB",(60,45),"red").save(raw,"PNG")
        photo=encode_image(raw.getvalue())
        a=self.staff.save_item("alpha","Photo A","Starters","",1000,5,photo_b64=photo)
        b=self.other.save_item("beta","Photo B","Starters","",1000,5,photo_b64=photo)
        self.assertNotIn("image_b64",self.db.menu("alpha")[0])
        self.assertEqual(self.db.menu_photos("alpha",[a,b]),{a:photo})
        self.assertEqual(self.staff.menu_photos("alpha",[a]),{a:photo})
        self.assertEqual(self.db.menu_photos("alpha",[]),{})
        with self.assertRaises(RuleError): self.db.menu_photos("alpha",[str(i) for i in range(25)])
        with self.assertRaises(RuleError): self.staff.menu_photos("beta",[b])
        self.staff.save_user("alpha","waiter1","Waiter","Waiter",True,PASSWORD)
        waiter=self.db.staff("alpha",self.db.login("alpha","waiter1",PASSWORD))
        with self.assertRaises(RuleError): waiter.menu_photos("alpha",[a])
        with self.assertRaises(RuleError): waiter.audit_filters("alpha")

    def test_audit_page_and_filters(self):
        a=self.db.menu("alpha")[0]
        b=self.db.menu("beta")[0]
        for n in range(3): self.staff.set_stock("alpha",a["id"],15+n)
        self.other.set_stock("beta",b["id"],7)
        filtered=self.staff.audit_entries("alpha",100,0,"Restaurant Owner","set_stock")
        first=self.staff.audit_entries("alpha",2,0,"Restaurant Owner","set_stock")
        second=self.staff.audit_entries("alpha",2,2,"Restaurant Owner","set_stock")
        self.assertEqual(len(filtered),3)
        self.assertEqual(first+second,filtered)
        self.assertTrue(all(x["restaurant_id"]=="alpha" and x["entity_id"]=="menu:"+a["id"] for x in filtered))
        self.assertIn("set_stock",self.staff.audit_filters("alpha")[1])
        self.assertEqual(self.staff.audit_entries("alpha",action="missing"),[])
        with self.assertRaises(RuleError): self.staff.audit_entries("beta",2)

    def test_batch_details_and_totals_with_many_orders(self):
        t=self.db.tables("alpha")[0]
        self.staff.set_capacity("alpha",t["id"],8)
        g=self.db.create_group(t["id"],"alpha",2,ident())
        dish=self.db.menu("alpha")[0]
        self.staff.set_stock("alpha",dish["id"],100)
        expected=[]
        for n in range(20):
            o=self.db.submit_group_order(t["id"],g["join_code"],{dish["id"]:2},ident(),
                instructions={dish["id"]:[f"Note {n}",""]})
            expected.append(o["id"])
        with patch.object(self.db,"q",wraps=self.db.q) as q:
            kitchen=self.staff.kitchen_orders("alpha")
            detail_reads=[x for x in q.call_args_list if "FROM order_items WHERE" in x.args[1] or "FROM order_item_instructions WHERE" in x.args[1]]
        self.assertEqual(len(kitchen),20)
        self.assertEqual(len(detail_reads),2)
        self.assertEqual({o["id"] for o in kitchen},set(expected))
        by_id={o["id"]:o for o in kitchen}
        for n,oid in enumerate(expected):
            self.assertEqual(by_id[oid]["items"][0]["instructions"],[f"Note {n}",""])
        snapshot=self.staff.stats("alpha",today())
        self.assertEqual(snapshot["pending_total"],20*2*dish["price_paise"])
        self.assertEqual(snapshot["pending_groups"],1)
        self.assertEqual(self.db.group(t["id"],g["join_code"])["total_paise"],snapshot["pending_total"])
        self.assertEqual(self.other.kitchen_orders("beta"),[])

    def test_thumbnail_keeps_small_photo_and_bounds_large_photo(self):
        buf=io.BytesIO()
        Image.new("RGB",(50,50),"orange").save(buf,"PNG")
        small=encode_image(buf.getvalue())
        self.assertEqual(menu_thumbnail(small),small)
        buf=io.BytesIO()
        Image.effect_noise((960,720),80).convert("RGB").save(buf,"JPEG",quality=95)
        large=encode_image(buf.getvalue())
        thumb=menu_thumbnail(large)
        self.assertLess(len(thumb),len(large))
        with Image.open(io.BytesIO(base64.b64decode(thumb))) as img:
            self.assertLessEqual(img.width,480)
            self.assertLessEqual(img.height,360)
        self.assertIsNone(menu_thumbnail("invalid@@"))
        self.assertIsNone(menu_thumbnail(None))

if __name__=="__main__":
    unittest.main()
