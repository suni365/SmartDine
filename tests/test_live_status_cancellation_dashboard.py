"""Cross-workspace cancellation and payment reconciliation regressions."""
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest
from dining import DiningStore
from store import ident,today

APP=Path(__file__).resolve().parents[1]/"app.py"
def money(p): return f"₹{p/100:,.2f}"

class Snapshot(unittest.TestCase):
    def test_cancellation_during_group_poll_is_one_consistent_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            db=DiningStore(path=str(Path(d)/"demo.db"))
            db.init("r","Cafe",True)
            with db.tx(True) as c: pass
            # WAL lets the cancellation commit while the reader still has its snapshot.
            with db.tx() as c: c.execute("PRAGMA journal_mode=WAL")
            t=db.tables("r")[0]
            db.set_capacity("r",t["id"],4)
            g=db.create_group(t["id"],"r",4,ident()); code=g["join_code"]
            m=db.menu("r",available=True)[0]
            o=db.submit_group_order(t["id"],code,{m["id"]:1},ident())
            active_read=threading.Event(); cancelled=threading.Event()
            original=db.rows
            def rows(c,sql,params=()):
                result=original(c,sql,params)
                if "FROM orders o JOIN dining_group_orders l" in sql and "a.acknowledged_at" in sql:
                    active_read.set()
                    if not cancelled.wait(5): raise AssertionError("Cancellation did not finish")
                return result
            result=[]; failures=[]
            def read():
                try: result.append(db.group(t["id"],code))
                except Exception as e: failures.append(e)
            with patch.object(db,"rows",side_effect=rows):
                thread=threading.Thread(target=read)
                thread.start()
                self.assertTrue(active_read.wait(5))
                try: db.cancel_group_order(t["id"],code,o["id"])
                finally: cancelled.set()
                thread.join(5)
            self.assertFalse(failures)
            self.assertEqual(len(result),1)
            self.assertEqual((len(result[0]["orders"]),len(result[0]["cancelled_orders"]),result[0]["total_paise"]),(1,0,m["price_paise"]))
            fresh=db.group(t["id"],code)
            self.assertEqual((len(fresh["orders"]),len(fresh["cancelled_orders"]),fresh["total_paise"]),(0,1,0))

    def test_dashboard_buckets_reconcile_after_cancel_and_cash_payment(self):
        with tempfile.TemporaryDirectory() as d:
            db=DiningStore(path=str(Path(d)/"demo.db")); db.init("r","Cafe",True)
            t=db.tables("r")[0]; db.set_capacity("r",t["id"],4)
            g=db.create_group(t["id"],"r",4,ident()); code=g["join_code"]
            m=db.menu("r",available=True)
            a=db.submit_group_order(t["id"],code,{m[0]["id"]:1},ident())
            b=db.submit_group_order(t["id"],code,{m[1]["id"]:2},ident())
            expected=a["total_paise"]; removed=b["total_paise"]
            s=db.stats("r",today())
            self.assertEqual((s["pending_total"],s["revenue"],s["cancelled_total"]),(expected+removed,0,0))
            db.cancel_group_order(t["id"],code,b["id"])
            s=db.stats("r",today())
            self.assertEqual((s["pending_total"],s["revenue"],s["cancelled_total"]),(expected,0,removed))
            self.assertEqual([x["id"] for x in s["pending_records"]],[a["id"]])
            self.assertEqual([x["id"] for x in s["cancelled_records"]],[b["id"]])
            for stage in ("NEW","PREPARING","READY"): db.advance("r",a["id"],stage)
            db.request_bill(t["id"],code,"CASH")
            self.assertEqual(db.stats("r",today())["pending_records"][0]["bill_status"],"BILL_REQUESTED")
            db.confirm_cash("r",g["id"],db.group(t["id"],code)["bill_request_id"])
            s=db.stats("r",today())
            self.assertEqual((s["pending_total"],s["revenue"],s["cancelled_total"]),(0,expected,removed))
            self.assertEqual(s["orders"],1)
            self.assertEqual(s["customers"],4)
            self.assertEqual(s["dishes"],{m[0]["name"]:1})
            self.assertEqual(db.stats("r","2000-01-01")["cancelled_total"],0)

class Workspaces(unittest.TestCase):
    def test_customer_kitchen_billing_and_owner_agree(self):
        with tempfile.TemporaryDirectory() as d:
            previous=Path.cwd()
            try:
                os.chdir(d)
                with patch.dict(os.environ,{"SMARTDINE_V2_DEV_DATABASE_URL":"","RESTAURANT_ID":"ops-test","RESTAURANT_NAME":"Ops Test","PAYMENT_MODE":"simulation","OWNER_PASSWORD":"owner-test","APP_URL":"http://localhost:8501"}),patch.object(st,"secrets",{}):
                    st.cache_resource.clear()
                    db=DiningStore(path="smart_dine_v2_demo.db")
                    db.init("ops-test","Ops Test",True)
                    t=db.tables("ops-test")[0]; tid=t["id"]; db.set_capacity("ops-test",tid,4)
                    g=db.create_group(tid,"ops-test",4,ident()); code=g["join_code"]
                    m=db.menu("ops-test",available=True)
                    a=db.submit_group_order(tid,code,{m[0]["id"]:1},ident())
                    b=db.submit_group_order(tid,code,{m[1]["id"]:2},ident())
                    expected=a["total_paise"]; removed=b["total_paise"]
                    prefix="group_"+tid
                    phone=AppTest.from_file(str(APP)); phone.query_params["table"]=t["token"]
                    phone.session_state[prefix+"_code"]=code
                    phone.session_state[prefix+"_onboarding"]="menu"
                    phone.run(timeout=25)
                    self.assertFalse(phone.exception)
                    def metric(at,label):
                        return next(x.value for x in at.metric if x.label==label)
                    self.assertEqual(metric(phone,"Current group subtotal"),money(expected+removed))
                    staff=AppTest.from_file(str(APP)).run(timeout=25)
                    staff.text_input[0].set_value("owner"); staff.text_input[1].set_value("owner-test")
                    staff.button[0].click().run(timeout=25)
                    self.assertFalse(staff.exception)
                    self.assertEqual(metric(staff,"Outstanding group bills (live)"),money(expected+removed))
                    self.assertTrue(any(m[0]["name"] in x.value and m[1]["name"] in x.value and "Outstanding" in x.value for x in staff.markdown))
                    staff.sidebar.radio[0].set_value("Kitchen").run(timeout=25)
                    staff.button(key="advance_"+a["id"]+"_NEW").click().run(timeout=25)
                    self.assertFalse(staff.exception)
                    self.assertFalse(staff.error)
                    phone.run(timeout=25)
                    self.assertTrue(any("Current status: Preparing" in x.proto.text for x in phone.get("progress")))
                    self.assertFalse(any(x.key==prefix+"_cancel_"+a["id"] for x in phone.button))
                    phone.button(key=prefix+"_cancel_"+b["id"]).click().run(timeout=25)
                    phone.button(key=prefix+"_cancel_yes_"+b["id"]).click().run(timeout=25)
                    self.assertFalse(phone.exception)
                    self.assertEqual(metric(phone,"Current group subtotal"),money(expected))
                    self.assertTrue(any("cancelled" in x.value.lower() for x in phone.success))
                    self.assertEqual(db.order(b["tracking_token"])["status"],"CANCELLED")
                    staff.run(timeout=25)
                    self.assertFalse(any(b["id"][:8].upper() in x.value for x in staff.markdown))
                    for stage in ("PREPARING","READY"):
                        staff.button(key="advance_"+a["id"]+"_"+stage).click().run(timeout=25)
                    phone.run(timeout=25)
                    phone.button(key=prefix+"_bill").click().run(timeout=25)
                    self.assertFalse(phone.exception)
                    self.assertEqual(metric(phone,"Final group bill"),money(expected))
                    staff.sidebar.radio[0].set_value("Billing").run(timeout=25)
                    self.assertFalse(staff.exception)
                    self.assertEqual(metric(staff,"Outstanding group bills (live)"),money(expected))
                    self.assertEqual(metric(staff,"Cancelled (not charged)"),money(removed))
                    next(x for x in staff.button if x.label=="Confirm cash received (demo)").click().run(timeout=25)
                    self.assertFalse(staff.exception)
                    self.assertEqual(metric(staff,"Total simulated collections"),money(expected))
                    self.assertEqual(metric(staff,"Outstanding group bills (live)"),money(0))
                    staff.sidebar.radio[0].set_value("Overview").run(timeout=25)
                    self.assertEqual(metric(staff,"Collected (selected date)"),money(expected))
                    self.assertEqual(metric(staff,"Outstanding group bills (live)"),money(0))
                    self.assertEqual(metric(staff,"Cancelled (not charged)"),money(removed))
                    self.assertTrue(any(a["id"][:8].upper() in x.value for x in staff.markdown))
            finally:
                st.cache_resource.clear()
                os.chdir(previous)
