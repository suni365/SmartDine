"""Reopen unpaid bills, poll group statuses without touching draft, repeat alarm."""
import ast
from datetime import datetime
from zoneinfo import ZoneInfo
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest
from dining import DiningStore
from store import RuleError, ident, today, SERVICE_REASONS
from test_live_customer_ui import Recorder

ROOT=Path(__file__).resolve().parents[1]

class BillingRevision(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=DiningStore(path=str(Path(self.tmp.name)/"demo.db"))
        self.db.init("r","Cafe",True)
        self.t=self.db.tables("r")[0]
        self.tid=self.t["id"]
        self.db.set_capacity("r",self.tid,4)
        self.g=self.db.create_group(self.tid,"r",4,ident())
        self.code=self.g["join_code"]
        self.menu=self.db.menu("r",available=True)

    def order(self,idx=0):
        o=self.db.submit_group_order(self.tid,self.code,{self.menu[idx]["id"]:1},ident())
        for stage in ("NEW","PREPARING","READY"): self.db.advance("r",o["id"],stage)
        return o

    def test_four_people_three_orders_reopen_and_stale_payment(self):
        for idx in range(3): self.order(idx)
        self.db.request_bill(self.tid,self.code,"CASH")
        g=self.db.group(self.tid,self.code)
        expected=sum(m["price_paise"] for m in self.menu[:3])
        self.assertEqual((g["party_size"],len(g["orders"]),g["total_paise"]),(4,3,expected))
        old=g["bill_request_id"]
        self.db.reopen_bill(self.tid,self.code,old)
        self.assertEqual(self.db.seats(self.tid)["occupied"],4)
        with self.assertRaises(RuleError): self.db.confirm_cash("r",g["id"],old)
        self.order(3)
        self.db.request_bill(self.tid,self.code,"CASH")
        g=self.db.group(self.tid,self.code)
        new=g["bill_request_id"]
        self.assertNotEqual(old,new)
        with self.assertRaises(RuleError): self.db.confirm_cash("r",g["id"],old)
        with self.assertRaises(RuleError): self.db.reopen_bill(self.tid,self.code,old)
        self.db.confirm_cash("r",g["id"],new)
        self.assertEqual(self.db.stats("r",today())["revenue"],expected+self.menu[3]["price_paise"])
        with self.assertRaises(RuleError): self.db.reopen_bill(self.tid,self.code,new)

    def test_race_between_reopening_and_payment(self):
        self.order()
        self.db.request_bill(self.tid,self.code,"CASH")
        req=self.db.group(self.tid,self.code)["bill_request_id"]
        def run(fn):
            try: fn();return True
            except RuleError: return False
        with ThreadPoolExecutor(max_workers=2) as ex:
            a=ex.submit(run,lambda:self.db.reopen_bill(self.tid,self.code,req))
            b=ex.submit(run,lambda:self.db.confirm_cash("r",self.g["id"],req))
            self.assertNotEqual(a.result(),b.result())

    def test_fragment_ticks_read_fresh_status_without_changing_draft(self):
        class PollRecorder(Recorder):
            def columns(self,*args,**kwargs): return (self,self)
            def radio(self,label,options,**kwargs): return options[0]
        ui=PollRecorder()
        ui.session_state["draft_qty"]=2
        ctx={"st":ui,"RuleError":RuleError,"datetime":datetime,"ZoneInfo":ZoneInfo,"amount":lambda n:f"₹{n/100:,.2f}"}
        tree=ast.parse((ROOT/"dining_ui.py").read_text())
        nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in {"live_group_panel","kitchen_status","last_sync","set_cancel_confirmation","confirm_group_cancellation"}]
        exec(compile(ast.Module(body=nodes,type_ignores=[]),str(ROOT/"dining_ui.py"),"exec"),ctx)
        o=self.db.submit_group_order(self.tid,self.code,{self.menu[0]["id"]:1},ident())
        ctx["live_group_panel"](self.db,self.tid,self.code,"group_test",False,"OPEN")
        self.assertEqual(ui.intervals["live_group_panel"][0],"5s")
        self.assertTrue(ui.has("write","New"))
        for stage,next_status in (("NEW","Preparing"),("PREPARING","Ready"),("READY","Served")):
            self.db.advance("r",o["id"],stage)
            ui.events.clear()
            ui.intervals["live_group_panel"][1]()
            self.assertTrue(ui.has("write",next_status))
            self.assertEqual(ui.session_state["draft_qty"],2)

class LiveApp(unittest.TestCase):
    def test_reopen_button_and_staff_bell_on_non_kitchen_workspace(self):
        with tempfile.TemporaryDirectory() as d:
            previous=Path.cwd()
            try:
                os.chdir(d)
                with patch.dict(os.environ,{"SMARTDINE_V2_DEV_DATABASE_URL":"","RESTAURANT_ID":"live-test","RESTAURANT_NAME":"Live Test","APP_URL":"https://example.invalid/","PAYMENT_MODE":"simulation","OWNER_PASSWORD":"owner-test"}),patch.object(st,"secrets",{}):
                    st.cache_resource.clear()
                    db=DiningStore(path="smart_dine_v2_demo.db")
                    db.init("live-test","Live Test",True)
                    t=db.tables("live-test")[0]
                    tid=t["id"]
                    db.set_capacity("live-test",tid,4)
                    prefix="group_"+tid
                    g=db.create_group(tid,"live-test",4,ident())
                    short=db.family_number(tid,g["join_code"])
                    phone=AppTest.from_file(str(ROOT/"app.py"))
                    phone.query_params["table"]=t["token"]
                    phone.run(timeout=25)
                    phone.button(key=prefix+"_join_path").click().run(timeout=25)
                    next(x for x in phone.text_input if x.label=="Family number").set_value(short)
                    next(x for x in phone.button if x.label=="Join family").click().run(timeout=25)
                    self.assertFalse(phone.exception)
                    m=db.menu("live-test",available=True)[0]
                    o=db.submit_group_order(tid,g["join_code"],{m["id"]:1},ident())
                    for stage in ("NEW","PREPARING","READY"): db.advance("live-test",o["id"],stage)
                    phone.run(timeout=25)
                    phone.button(key=prefix+"_bill").click().run(timeout=25)
                    self.assertFalse(phone.exception)
                    self.assertTrue(any(x.label=="Final group bill" for x in phone.metric))
                    next(x for x in phone.button if x.label.startswith("Order again — reopen")).click().run(timeout=25)
                    self.assertFalse(phone.exception)
                    self.assertIn("Choose your food",[x.value for x in phone.subheader])
                    self.assertEqual(db.group(tid,g["join_code"])["status"],"OPEN")
                    request=db.service_request(t["token"],SERVICE_REASONS[0])
                    staff=AppTest.from_file(str(ROOT/"app.py")).run(timeout=25)
                    staff.text_input[0].set_value("owner-test")
                    staff.button[0].click().run(timeout=25)
                    staff.sidebar.radio[0].set_value("Menu & stock").run(timeout=25)
                    self.assertFalse(staff.exception)
                    self.assertTrue(any("ASSISTANCE REQUESTED" in x.value for x in staff.markdown))
                    self.assertTrue(any("alarm repeats" in x.value for x in staff.caption))
                    staff.button(key="service_"+request["id"]).click().run(timeout=25)
                    self.assertFalse(staff.exception)
                    self.assertEqual(db.service_status(t["token"],request["id"])["status"],"ACKNOWLEDGED")
                    self.assertFalse(any("alarm repeats" in x.value for x in staff.caption))
            finally:
                st.cache_resource.clear()
                os.chdir(previous)
