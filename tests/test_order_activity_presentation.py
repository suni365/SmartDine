"""Order activity display and filter with actual paid test orders."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest
from dining import DiningStore
from store import ident
from order_activity_presentation import activity_filter, activity_summary, order_cards, activity_styles

APP=Path(__file__).resolve().parents[1]/"app.py"


class OrderActivityPresentation(unittest.TestCase):
    def test_card_values_and_escaping(self):
        record={"id":"abcdef123456","label":"Table <1>","status":"NEW","order_type":"DINE_IN",
                "items":[{"qty":2,"name":"Appam <special>"}],"total_paise":142300}
        result=order_cards([record],lambda n:f"₹{n/100:,.2f}",lambda o:o["status"],lambda kind:"Dine-in")
        for value in ("Table &lt;1&gt;","2 × Appam &lt;special&gt;","ABCDEF12","₹1,423.00","sd-order-new"):
            self.assertIn(value,result)
        self.assertEqual(activity_filter([record],"New"),[record])
        self.assertEqual(activity_filter([record],"Ready"),[])
        self.assertIn("New</span><strong>1",activity_summary([record]))
        self.assertIn("data:image/jpeg;base64,",activity_styles())

    def test_live_order_cards_and_status_filter(self):
        with tempfile.TemporaryDirectory() as directory:
            previous=Path.cwd()
            try:
                os.chdir(directory)
                with patch.dict(os.environ,{"SMARTDINE_V2_DEV_DATABASE_URL":"","OWNER_PASSWORD":"owner-test",
                    "KITCHEN_PASSWORD":"kitchen-test","BILLING_PASSWORD":"billing-test",
                    "RESTAURANT_ID":"activity-test","RESTAURANT_NAME":"Activity Test",
                    "APP_URL":"http://localhost:8501","PAYMENT_MODE":"simulation"}),patch.object(st,"secrets",{}):
                    db=DiningStore(path="smart_dine_v2_demo.db")
                    db.init("activity-test","Activity Test",True)
                    table=db.tables("activity-test")[0]
                    meal=db.menu("activity-test")[0]
                    order=db.checkout(table["token"],{meal["id"]:1},ident(),1,ident())
                    db.simulate_payment(order["tracking_token"],True)
                    st.cache_resource.clear()
                    at=AppTest.from_file(str(APP)).run(timeout=25)
                    at.text_input[0].set_value("owner"); at.text_input[1].set_value("owner-test")
                    at.button[0].click().run(timeout=25)
                    self.assertFalse(at.exception)
                    ref=order["id"][:8].upper()
                    self.assertTrue(any(ref in m.value for m in at.markdown))
                    at.selectbox(key="activity_status").set_value("Ready").run(timeout=25)
                    self.assertFalse(at.exception)
                    self.assertTrue(any("No paid orders match this status" in i.value for i in at.info))
                    at.selectbox(key="activity_status").set_value("New").run(timeout=25)
                    self.assertFalse(at.exception)
                    self.assertTrue(any(ref in m.value for m in at.markdown))
            finally:
                st.cache_resource.clear()
                os.chdir(previous)
