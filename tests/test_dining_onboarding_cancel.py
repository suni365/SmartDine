"""Regression checks for phased dining and transactional pre-kitchen cancellation."""
import os
import io
from PIL import Image
from presentation import encode_image
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest
from dining import DiningStore, ALLERGENS
from store import RuleError, ident, today

APP=Path(__file__).resolve().parents[1]/"app.py"

class Cancellation(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=DiningStore(path=str(Path(self.tmp.name)/"demo.db"))
        self.db.init("r","Cafe",True)
        self.tid=self.db.tables("r")[0]["id"]
        self.db.set_capacity("r",self.tid,6)
        self.m=self.db.menu("r",available=True)[0]
        self.g=self.db.create_group(self.tid,"r",3,ident())
        self.code=self.g["join_code"]

    def order(self,qty=1,allergies=()):
        return self.db.submit_group_order(self.tid,self.code,{self.m["id"]:qty},ident(),allergies)

    def stock(self):
        return next(m["stock"] for m in self.db.menu("r") if m["id"]==self.m["id"])

    def test_cancel_once_and_exclude_from_bill(self):
        o=self.order(2)
        other=self.db.create_group(self.tid,"r",2,ident())
        with self.assertRaises(RuleError):
            self.db.cancel_group_order(self.tid,other["join_code"],o["id"])
        self.assertTrue(self.db.cancel_group_order(self.tid,self.code,o["id"]))
        self.assertFalse(self.db.cancel_group_order(self.tid,self.code,o["id"]))
        self.assertEqual(self.stock(),self.m["stock"])
        g=self.db.group(self.tid,self.code)
        self.assertEqual((g["total_paise"],g["orders"]),(0,[]))
        self.assertEqual(g["cancelled_orders"][0]["status"],"CANCELLED")
        self.assertEqual(self.db.order(o["tracking_token"])["status"],"CANCELLED")
        self.assertEqual(self.db.kitchen_orders("r"),[])
        with self.assertRaises(RuleError): self.db.simulate_payment(o["tracking_token"],True)
        with self.assertRaises(RuleError): self.db.request_bill(self.tid,self.code,"CASH")
        with self.assertRaises(RuleError): self.db.submit_group_order(self.tid,self.code,{self.m["id"]:2},o["id"])
        active=self.order()
        for stage in ("NEW","PREPARING","READY"): self.db.advance("r",active["id"],stage)
        self.db.request_bill(self.tid,self.code,"CASH")
        self.db.confirm_cash("r",self.g["id"])
        self.assertEqual(self.db.stats("r",today())["revenue"],self.m["price_paise"])

    def test_acknowledged_or_preparing_not_cancellable(self):
        o=self.order(allergies=[ALLERGENS[0]])
        self.db.acknowledge_allergy("r",o["id"])
        with self.assertRaises(RuleError): self.db.cancel_group_order(self.tid,self.code,o["id"])
        p=self.order()
        self.db.advance("r",p["id"],"NEW")
        with self.assertRaises(RuleError): self.db.cancel_group_order(self.tid,self.code,p["id"])
        self.assertEqual(self.stock(),self.m["stock"]-2)

    def test_cancel_and_kitchen_race(self):
        o=self.order()
        def attempt(fn):
            try: fn(); return True
            except RuleError: return False
        with ThreadPoolExecutor(max_workers=2) as ex:
            a=ex.submit(attempt,lambda:self.db.cancel_group_order(self.tid,self.code,o["id"]))
            b=ex.submit(attempt,lambda:self.db.advance("r",o["id"],"NEW"))
            cancelled,advanced=a.result(),b.result()
        self.assertNotEqual(cancelled,advanced)
        self.assertEqual(self.stock(),self.m["stock"]-(0 if cancelled else 1))
        self.assertEqual(self.db.order(o["tracking_token"])["status"],"CANCELLED" if cancelled else "PREPARING")

class GuidedDining(unittest.TestCase):
    def test_two_phone_onboarding_and_cancellation(self):
        with tempfile.TemporaryDirectory() as d:
            previous=Path.cwd()
            try:
                os.chdir(d)
                with patch.dict(os.environ,{"SMARTDINE_V2_DEV_DATABASE_URL":"","RESTAURANT_ID":"flow-test","RESTAURANT_NAME":"Flow Test","APP_URL":"https://example.invalid/","PAYMENT_MODE":"simulation"}),patch.object(st,"secrets",{}):
                    st.cache_resource.clear()
                    db=DiningStore(path="smart_dine_v2_demo.db")
                    db.init("flow-test","Flow Test",True)
                    t=db.tables("flow-test")[0]
                    db.set_capacity("flow-test",t["id"],2)
                    prefix="group_"+t["id"]
                    phone=AppTest.from_file(str(APP))
                    phone.query_params["table"]=t["token"]
                    phone.run(timeout=25)
                    self.assertFalse(phone.exception)
                    self.assertNotIn("Start dining",[b.label for b in phone.button])
                    self.assertNotIn("Choose your food",[h.value for h in phone.subheader])
                    phone.button(key=prefix+"_family_path").click().run(timeout=25)
                    phone.selectbox(key=prefix+"_party").set_value(2).run(timeout=25)
                    phone.button(key=prefix+"_start").click().run(timeout=25)
                    self.assertFalse(phone.exception)
                    code=phone.session_state[prefix+"_code"]
                    short=db.family_number(t["id"],code)
                    self.assertRegex(short,r"^[A-Z]{2}[0-9]{2}$")
                    self.assertIn("Your family number",[h.value for h in phone.subheader])
                    self.assertNotIn("Choose your food",[h.value for h in phone.subheader])
                    phone.button(key=prefix+"_continue").click().run(timeout=25)
                    self.assertFalse(phone.exception)
                    self.assertIn("Choose your food",[h.value for h in phone.subheader])
                    other=AppTest.from_file(str(APP))
                    other.query_params["table"]=t["token"]
                    other.run(timeout=25)
                    other.button(key=prefix+"_join_path").click().run(timeout=25)
                    next(x for x in other.text_input if x.label=="Family number").set_value(short.lower())
                    next(b for b in other.button if b.label=="Join family").click().run(timeout=25)
                    self.assertFalse(other.exception)
                    self.assertEqual(other.session_state[prefix+"_code"],code)
                    self.assertEqual(db.seats(t["id"])["occupied"],2)
                    m=db.menu("flow-test",available=True)[0]
                    order=db.submit_group_order(t["id"],code,{m["id"]:1},ident())
                    phone.run(timeout=25)
                    phone.button(key=prefix+"_cancel_"+order["id"]).click().run(timeout=25)
                    phone.button(key=prefix+"_cancel_yes_"+order["id"]).click().run(timeout=25)
                    self.assertFalse(phone.exception)
                    self.assertEqual(db.group(t["id"],code)["total_paise"],0)
                    self.assertEqual(db.kitchen_orders("flow-test"),[])
            finally:
                st.cache_resource.clear()
                os.chdir(previous)

    def test_individual_order_has_separate_bill_and_cancellation(self):
        with tempfile.TemporaryDirectory() as d:
            previous=Path.cwd()
            try:
                os.chdir(d)
                with patch.dict(os.environ,{"SMARTDINE_V2_DEV_DATABASE_URL":"","RESTAURANT_ID":"solo-test","RESTAURANT_NAME":"Solo Test","APP_URL":"https://example.invalid/","PAYMENT_MODE":"simulation"}),patch.object(st,"secrets",{}):
                    st.cache_resource.clear()
                    db=DiningStore(path="smart_dine_v2_demo.db")
                    db.init("solo-test","Solo Test",True)
                    t=db.tables("solo-test")[0]
                    db.set_capacity("solo-test",t["id"],3)
                    buf=io.BytesIO()
                    Image.new("RGB",(50,50),"orange").save(buf,"PNG")
                    uploaded=encode_image(buf.getvalue())
                    db.save_item("solo-test","Photo test dish","Test","Photo test",1000,9,photo_b64=uploaded)
                    prefix="group_"+t["id"]
                    family=db.create_group(t["id"],"solo-test",2,ident())
                    m=db.menu("solo-test",available=True)[0]
                    family_order=db.submit_group_order(t["id"],family["join_code"],{m["id"]:1},ident())
                    phone=AppTest.from_file(str(APP))
                    phone.query_params["table"]=t["token"]
                    phone.run(timeout=25)
                    self.assertFalse(phone.exception)
                    self.assertTrue(phone.button(key=prefix+"_family_path").disabled)
                    self.assertFalse(phone.button(key=prefix+"_individual_start").disabled)
                    phone.button(key=prefix+"_individual_start").click().run(timeout=25)
                    self.assertFalse(phone.exception)
                    self.assertIn("Choose your food",[h.value for h in phone.subheader])
                    self.assertNotIn("Your family number",[h.value for h in phone.subheader])
                    self.assertTrue(any('data:image/jpeg;base64,'+uploaded in x.value for x in phone.markdown))
                    self.assertTrue(any('upload.wikimedia.org' in x.value and 'Illustrative photo' in x.value for x in phone.markdown))
                    self.assertFalse(any(x.label=="Show family number" for x in phone.expander))
                    solo=phone.session_state[prefix+"_code"]
                    self.assertNotEqual(solo,family["join_code"])
                    self.assertEqual(db.seats(t["id"])["occupied"],3)
                    order=db.submit_group_order(t["id"],solo,{m["id"]:1},ident())
                    phone.run(timeout=25)
                    self.assertTrue(any(x.label=="Your bill" for x in phone.metric))
                    phone.button(key=prefix+"_cancel_"+order["id"]).click().run(timeout=25)
                    phone.button(key=prefix+"_cancel_yes_"+order["id"]).click().run(timeout=25)
                    self.assertFalse(phone.exception)
                    self.assertEqual(db.group(t["id"],solo)["total_paise"],0)
                    self.assertEqual(db.group(t["id"],family["join_code"])["total_paise"],m["price_paise"])
                    self.assertEqual([o["id"] for o in db.kitchen_orders("solo-test")],[family_order["id"]])
            finally:
                st.cache_resource.clear()
                os.chdir(previous)
