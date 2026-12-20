"""Regression: fresh carts, distinct kitchen tickets and one final family bill."""
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest
from dining import DiningStore
from store import ident, RuleError, today

APP=Path(__file__).resolve().parents[1]/"app.py"

class TicketNumbers(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=DiningStore(path=str(Path(self.tmp.name)/"demo.db"))
        self.db.init("r","Cafe",True)
        self.t=self.db.tables("r")[0]
        self.db.set_capacity("r",self.t["id"],6)
        self.g=self.db.create_group(self.t["id"],"r",3,ident())
        self.code=self.g["join_code"]
        self.menu=self.db.menu("r",available=True)

    def test_stable_numbers_with_legacy_cancelled_and_concurrent_orders(self):
        t=self.t["id"]
        a=self.db.submit_group_order(t,self.code,{self.menu[0]["id"]:1},ident())
        # Emulate a ticket created prior to adding persisted numbering.
        with self.db.tx(True) as c:
            self.db.q(c,"DELETE FROM dining_order_numbers WHERE order_id=?",(a["id"],))
        self.assertEqual(self.db.group(t,self.code)["orders"][0]["order_number"],1)
        self.db.cancel_group_order(t,self.code,a["id"])
        def send(m): return self.db.submit_group_order(t,self.code,{m["id"]:1},ident())
        with ThreadPoolExecutor(max_workers=2) as ex:
            b,c=list(ex.map(send,self.menu[1:3]))
        g=self.db.group(t,self.code)
        self.assertEqual(g["cancelled_orders"][0]["order_number"],1)
        self.assertEqual([o["order_number"] for o in g["orders"]],[2,3])
        self.assertEqual(g["total_paise"],sum(m["price_paise"] for m in self.menu[1:3]))
        self.assertEqual({o["id"]:o["order_number"] for o in self.db.kitchen_orders("r")},{o["id"]:o["order_number"] for o in g["orders"]})
        self.assertEqual(self.db.kitchen_group_totals("r")[0]["total_paise"],g["total_paise"])
        for o in (b,c):
            for stage in ("NEW","PREPARING","READY"): self.db.advance("r",o["id"],stage)
        self.assertEqual(self.db.kitchen_orders("r"),[])
        self.assertEqual(self.db.kitchen_group_totals("r")[0]["total_paise"],g["total_paise"])
        self.db.request_bill(t,self.code,"CASH")
        self.assertEqual(self.db.kitchen_group_totals("r")[0]["status"],"BILL_REQUESTED")
        self.db.confirm_cash("r",self.g["id"])
        self.db.confirm_cash("r",self.g["id"])
        self.assertEqual(self.db.stats("r",today())["revenue"],g["total_paise"])

class PhoneTickets(unittest.TestCase):
    def test_three_tickets_on_two_phones_no_carryover_then_final_bill(self):
        with tempfile.TemporaryDirectory() as d:
            previous=Path.cwd()
            try:
                os.chdir(d)
                with patch.dict(os.environ,{"SMARTDINE_V2_DEV_DATABASE_URL":"","RESTAURANT_ID":"tickets","RESTAURANT_NAME":"Tickets","APP_URL":"https://example.invalid/","PAYMENT_MODE":"simulation"}),patch.object(st,"secrets",{}):
                    st.cache_resource.clear()
                    db=DiningStore(path="smart_dine_v2_demo.db")
                    db.init("tickets","Tickets",True)
                    t=db.tables("tickets")[0]
                    tid=t["id"]
                    db.set_capacity("tickets",tid,3)
                    g=db.create_group(tid,"tickets",3,ident())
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
                    menu=db.menu("tickets",available=True)
                    def send(phone,m,qty):
                        self.assertFalse(phone.exception)
                        qty_widgets=[x for x in phone.number_input if x.key and "_qty_" in x.key]
                        self.assertTrue(qty_widgets)
                        self.assertTrue(all(x.value==0 for x in qty_widgets))
                        next(x for x in qty_widgets if x.key.endswith(m["id"])).set_value(qty)
                        next(x for x in phone.button if x.label=="Send order directly to kitchen").click().run(timeout=25)
                        self.assertFalse(phone.exception)
                        self.assertNotIn("Choose your food",[x.value for x in phone.subheader])
                    send(a,menu[0],1)
                    send(b,menu[1],2)
                    a.button(key=prefix+"_again_"+g["id"]).click().run(timeout=25)
                    send(a,menu[2],1)
                    tickets=db.group(tid,code)["orders"]
                    self.assertEqual([o["order_number"] for o in tickets],[1,2,3])
                    self.assertEqual([{i["item_id"]:i["qty"] for i in o["items"]} for o in tickets],[{menu[0]["id"]:1},{menu[1]["id"]:2},{menu[2]["id"]:1}])
                    sums=[menu[0]["price_paise"],2*menu[1]["price_paise"],menu[2]["price_paise"]]
                    self.assertEqual([o["total_paise"] for o in tickets],sums)
                    self.assertEqual(db.kitchen_group_totals("tickets")[0]["total_paise"],sum(sums))
                    a.run(timeout=25)
                    self.assertTrue(any("Order 1 total:" in m.value for m in a.markdown))
                    self.assertTrue(any("Order 2 total:" in m.value for m in a.markdown))
                    self.assertTrue(any("Order 3 total:" in m.value for m in a.markdown))
                    self.assertTrue(a.button(key=prefix+"_bill").disabled)
                    for o in tickets:
                        for stage in ("NEW","PREPARING","READY"): db.advance("tickets",o["id"],stage)
                    a.run(timeout=25)
                    self.assertFalse(a.button(key=prefix+"_bill").disabled)
                    a.button(key=prefix+"_bill").click().run(timeout=25)
                    self.assertFalse(a.exception)
                    self.assertEqual(db.group(tid,code)["status"],"BILL_REQUESTED")
                    self.assertTrue(any(x.label=="Final group bill" for x in a.metric))
                    self.assertFalse(any(x.label=="Order again" for x in a.button))
                    db.confirm_cash("tickets",g["id"])
                    self.assertEqual(db.stats("tickets",today())["revenue"],sum(sums))
            finally:
                st.cache_resource.clear()
                os.chdir(previous)
