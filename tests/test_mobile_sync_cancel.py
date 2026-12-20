"""Real app sessions, kitchen clicks, fresh mobile totals and safe cancel feedback."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import streamlit as st
from streamlit.testing.v1 import AppTest
from dining import DiningStore
from store import ident, RuleError

APP=Path(__file__).resolve().parents[1]/"app.py"

class MobileSync(unittest.TestCase):
    def test_kitchen_status_and_cancel_group_order_on_two_phones(self):
        with tempfile.TemporaryDirectory() as d:
            previous=Path.cwd()
            try:
                os.chdir(d)
                with patch.dict(os.environ,{"SMARTDINE_V2_DEV_DATABASE_URL":"","RESTAURANT_ID":"sync-test","RESTAURANT_NAME":"Sync Test","APP_URL":"https://example.invalid/","PAYMENT_MODE":"simulation","OWNER_PASSWORD":"owner-test"}),patch.object(st,"secrets",{}):
                    st.cache_resource.clear()
                    db=DiningStore(path="smart_dine_v2_demo.db")
                    db.init("sync-test","Sync Test",True)
                    t=db.tables("sync-test")[0]
                    tid=t["id"]
                    db.set_capacity("sync-test",tid,4)
                    g=db.create_group(tid,"sync-test",4,ident())
                    code=g["join_code"]
                    short=db.family_number(tid,code)
                    prefix="group_"+tid
                    def join():
                        phone=AppTest.from_file(str(APP))
                        phone.query_params["table"]=t["token"]
                        phone.run(timeout=25)
                        phone.button(key=prefix+"_join_path").click().run(timeout=25)
                        next(x for x in phone.text_input if x.label=="Family number").set_value(short)
                        next(b for b in phone.button if b.label=="Join family").click().run(timeout=25)
                        self.assertFalse(phone.exception)
                        return phone
                    a,b=join(),join()
                    menu=db.menu("sync-test",available=True)
                    first=db.submit_group_order(tid,code,{menu[0]["id"]:1},ident())
                    second=db.submit_group_order(tid,code,{menu[1]["id"]:2},ident())
                    staff=AppTest.from_file(str(APP)).run(timeout=25)
                    staff.text_input[0].set_value("owner-test")
                    staff.button[0].click().run(timeout=25)
                    staff.sidebar.radio[0].set_value("Kitchen").run(timeout=25)
                    self.assertFalse(staff.exception)
                    staff.button(key="advance_"+first["id"]).click().run(timeout=25)
                    self.assertFalse(staff.exception)
                    a.run(timeout=25)
                    b.run(timeout=25)
                    self.assertFalse(a.exception)
                    self.assertTrue(any("Order 1 · Preparing" in m.value for m in a.markdown))
                    self.assertTrue(any("Order 1 · Preparing" in m.value for m in b.markdown))
                    self.assertFalse(any(x.key==prefix+"_cancel_"+first["id"] for x in a.button))
                    b.button(key=prefix+"_cancel_"+second["id"]).click().run(timeout=25)
                    b.button(key=prefix+"_cancel_yes_"+second["id"]).click().run(timeout=25)
                    self.assertFalse(b.exception)
                    self.assertTrue(any("removed from your bill" in v.value for v in b.success))
                    expected=f"₹{menu[0]['price_paise']/100:,.2f}"
                    self.assertEqual(next(x.value for x in b.metric if x.label=="Current group subtotal"),expected)
                    a.button(key=prefix+"_refresh").click().run(timeout=25)
                    self.assertFalse(a.exception)
                    self.assertEqual(next(x.value for x in a.metric if x.label=="Current group subtotal"),expected)
                    self.assertEqual(db.group(tid,code)["total_paise"],menu[0]["price_paise"])
                    self.assertEqual(db.group(tid,code)["cancelled_orders"][0]["id"],second["id"])
                    self.assertEqual([o["id"] for o in db.kitchen_orders("sync-test")],[first["id"]])
                    self.assertEqual(next(m["stock"] for m in db.menu("sync-test") if m["id"]==menu[1]["id"]),menu[1]["stock"])
            finally:
                st.cache_resource.clear()
                os.chdir(previous)

class SnapshotTests(unittest.TestCase):
    def test_concurrent_cancel_never_counts_cancelled_order_twice(self):
        with tempfile.TemporaryDirectory() as d:
            db=DiningStore(path=str(Path(d)/"demo.db"))
            db.init("r","Cafe",True)
            t=db.tables("r")[0]
            tid=t["id"]
            db.set_capacity("r",tid,4)
            g=db.create_group(tid,"r",2,ident())
            code=g["join_code"]
            m=db.menu("r",available=True)[0]
            for _ in range(5):
                o=db.submit_group_order(tid,code,{m["id"]:1},ident())
                with ThreadPoolExecutor(max_workers=2) as pool:
                    f=pool.submit(db.group,tid,code)
                    c=pool.submit(db.cancel_group_order,tid,code,o["id"])
                    snapshot=f.result()
                    self.assertTrue(c.result())
                active={x["id"] for x in snapshot["orders"]}
                cancelled={x["id"] for x in snapshot["cancelled_orders"]}
                self.assertFalse(active & cancelled)
                self.assertEqual(snapshot["total_paise"],m["price_paise"] if o["id"] in active else 0)
            self.assertEqual(db.group(tid,code)["total_paise"],0)
