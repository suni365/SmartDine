"""Live-stat presentation and role-safe feature navigation regressions."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest
from dashboard_presentation import dashboard_styles, performance_cards, performance_header

APP = Path(__file__).resolve().parents[1] / "app.py"


class DashboardPresentation(unittest.TestCase):
    def test_calculated_cards_and_escaping(self):
        def money(paise):
            return f"₹{paise/100:,.2f}"
        stats = dict(
            revenue=142300, orders=7, customers=10, visits=5, items=12,
            dishes={"Appam <special>": 6, "Dosa": 4},
            records=[{"order_type":"DINE_IN","total_paise":127300},
                     {"order_type":"TAKEAWAY","total_paise":15000}],
        )
        result = performance_cards(stats, money)
        for value in ("₹1,423.00", "₹1,273.00", "₹150.00", "₹203.29", "Appam &lt;special&gt;"):
            self.assertIn(value,result)
        self.assertEqual(result.count("sd-performance-tile sd-perf-"),6)
        empty = dict(revenue=0, orders=0, customers=0, visits=0, items=0, dishes={}, records=[])
        self.assertEqual(performance_cards(empty,money).count("—"),2)
        self.assertIn("A &lt; B",performance_header({"name":"A < B"}))
        self.assertIn("data:image/jpeg;base64,",dashboard_styles())

    def test_owner_overview_and_feature_navigation(self):
        with tempfile.TemporaryDirectory() as directory:
            previous = Path.cwd()
            try:
                os.chdir(directory)
                with patch.dict(os.environ,{
                    "SMARTDINE_V2_DEV_DATABASE_URL":"",
                    "OWNER_PASSWORD":"owner-test","KITCHEN_PASSWORD":"kitchen-test",
                    "BILLING_PASSWORD":"billing-test","RESTAURANT_ID":"dashboard-test",
                    "RESTAURANT_NAME":"Dashboard Test","APP_URL":"http://localhost:8501",
                    "PAYMENT_MODE":"simulation",
                }), patch.object(st,"secrets",{}):
                    st.cache_resource.clear()
                    at=AppTest.from_file(str(APP)).run(timeout=25)
                    at.text_input[0].set_value("owner"); at.text_input[1].set_value("owner-test")
                    at.button[0].click().run(timeout=25)
                    self.assertFalse(at.exception)
                    self.assertEqual(at.sidebar.radio[0].value,"Overview")
                    self.assertTrue(any("Restaurant Performance" in m.value for m in at.markdown))
                    self.assertTrue(any("Total test revenue" in m.value for m in at.markdown))
                    for key,target in (("feature_receipt","Billing"),("feature_takeaway","Tables & QR"),("feature_bell","Service bell")):
                        at.button(key=key).click().run(timeout=25)
                        self.assertFalse(at.exception)
                        self.assertEqual(at.sidebar.radio[0].value,target)
                        self.assertFalse(any('<div class="sd-performance-header">' in m.value for m in at.markdown))
                        at.sidebar.radio[0].set_value("Overview").run(timeout=25)
                        self.assertFalse(at.exception)
                    next(b for b in at.sidebar.button if b.label=="Sign out").click().run(timeout=25)
                    self.assertNotIn("role",at.session_state)
                    self.assertFalse(at.exception)
            finally:
                st.cache_resource.clear()
                os.chdir(previous)


if __name__ == "__main__":
    unittest.main()
