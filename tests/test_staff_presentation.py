"""Operational staff workspace UI regressions with isolated SQLite demo data."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest
from dining import DiningStore
from store import ident
from staff_presentation import inventory_table, stock_totals, workspace_header, workspace_styles

APP=Path(__file__).resolve().parents[1]/"app.py"


class StaffPresentation(unittest.TestCase):
    def test_inventory_markup(self):
        items=[{"name":"Appam <special>","category":"Main","price_paise":2000,"active":True,"stock":0},
               {"name":"Dosa","category":"Main","price_paise":4000,"active":True,"stock":3}]
        markup=inventory_table(items,lambda n:f"₹{n/100:.2f}")
        for value in ("Appam &lt;special&gt;","0 · Out of stock","3 · Low stock","₹40.00","Hidden","Visible"):
            self.assertIn(value,markup)
        self.assertIn("Low stock (1–5)</span><strong>1",stock_totals(items))
        self.assertIn("data:image/jpeg;base64,",workspace_styles())
        self.assertIn("Test &lt; Cafe",workspace_header("Billing",{"name":"Test < Cafe"}))

    def test_workspaces_and_order_transition(self):
        with tempfile.TemporaryDirectory() as directory:
            previous=Path.cwd()
            try:
                os.chdir(directory)
                with patch.dict(os.environ,{"SMARTDINE_V2_DEV_DATABASE_URL":"","OWNER_PASSWORD":"owner-test",
                    "KITCHEN_PASSWORD":"kitchen-test","BILLING_PASSWORD":"billing-test","RESTAURANT_ID":"staff-test",
                    "RESTAURANT_NAME":"Staff Test","APP_URL":"https://example.invalid/","PAYMENT_MODE":"simulation"}),patch.object(st,"secrets",{}):
                    db=DiningStore(path="smart_dine_v2_demo.db")
                    db.init("staff-test","Staff Test",True)
                    table=db.tables("staff-test")[0]
                    meal=db.menu("staff-test")[0]
                    order=db.checkout(table["token"],{meal["id"]:1},ident(),1,ident())
                    db.simulate_payment(order["tracking_token"],True)
                    st.cache_resource.clear()
                    at=AppTest.from_file(str(APP)).run(timeout=25)
                    at.text_input[0].set_value("owner"); at.text_input[1].set_value("owner-test")
                    at.button[0].click().run(timeout=25)
                    self.assertFalse(at.exception)
                    for page,heading in (("Menu & stock","Quick Stock Editor"),("Tables & QR","Dine-in table QR codes"),("Kitchen","Live preparation workflow"),("Billing","Billing &amp; payment records")):
                        at.sidebar.radio[0].set_value(page).run(timeout=25)
                        self.assertFalse(at.exception)
                        self.assertTrue(any(heading in m.value for m in at.markdown),page)
                        if page=="Menu & stock":
                            at.selectbox(key="stock_edit_item").set_value(meal["id"]).run(timeout=25)
                            at.number_input(key="stock_new_"+meal["id"]).set_value(7)
                            next(b for b in at.button if "Save stock count" in b.label).click().run(timeout=25)
                            self.assertFalse(at.exception)
                            self.assertEqual(next(i["stock"] for i in db.menu("staff-test") if i["id"]==meal["id"]),7)
                        if page=="Kitchen":
                            at.button(key="advance_"+order["id"]+"_NEW").click().run(timeout=25)
                            self.assertFalse(at.exception)
                            self.assertEqual(db.order(order["tracking_token"])["status"],"PREPARING")
                            at.button(key="advance_"+order["id"]+"_PREPARING").click().run(timeout=25)
                            self.assertFalse(at.exception)
                            self.assertEqual(db.order(order["tracking_token"])["status"],"READY")
                        if page=="Billing":
                            self.assertTrue(any(order["id"][:8].upper() in e.label for e in at.expander))
            finally:
                st.cache_resource.clear()
                os.chdir(previous)
