"""Regression tests for real-valued sales charts and current stock alerts."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest
from analytics_presentation import analytics_styles, sales_summary, sales_chart, stock_summary, stock_row

APP=Path(__file__).resolve().parents[1]/"app.py"


class AnalyticsPresentation(unittest.TestCase):
    def test_sales_and_stock_values(self):
        trend=[{"Date":f"2026-12-{n:02d}","Test revenue (INR)":amount} for n,amount in zip(range(14,21),[0,100,50,350,0,250,0])]
        summary=sales_summary(trend)
        for value in ("₹750.00","₹107.14","17 Dec"):
            self.assertIn(value,summary)
        spec=sales_chart(trend).to_dict()
        rows=spec["data"]["values"]
        self.assertEqual([r["Revenue"] for r in rows],[0,100,50,350,0,250,0])
        self.assertEqual(sum(r["latest"] for r in rows),1)
        self.assertGreater(sales_chart([{"Date":"2026-12-20","Test revenue (INR)":0}]).to_dict()["encoding"]["y"]["scale"]["domain"][1],0)
        low=[{"name":"Appam <special>","stock":0},{"name":"Dosa","stock":3}]
        self.assertIn("OUT OF STOCK",stock_row(low[0]))
        self.assertIn("Appam &lt;special&gt;",stock_row(low[0]))
        self.assertIn("LOW STOCK",stock_row(low[1]))
        self.assertIn("<strong>3</strong>",stock_row(low[1]))
        self.assertIn("Items needing attention</span><strong>2",stock_summary(low))
        self.assertIn("data:image/jpeg;base64,",analytics_styles())

    def test_owner_stock_shortcut(self):
        with tempfile.TemporaryDirectory() as directory:
            previous=Path.cwd()
            try:
                os.chdir(directory)
                with patch.dict(os.environ,{"SMARTDINE_V2_DEV_DATABASE_URL":"","OWNER_PASSWORD":"owner-test",
                    "KITCHEN_PASSWORD":"kitchen-test","BILLING_PASSWORD":"billing-test",
                    "RESTAURANT_ID":"analytics-test","RESTAURANT_NAME":"Analytics Test",
                    "APP_URL":"http://localhost:8501","PAYMENT_MODE":"simulation"}),patch.object(st,"secrets",{}):
                    st.cache_resource.clear()
                    at=AppTest.from_file(str(APP)).run(timeout=25)
                    at.text_input[0].set_value("owner"); at.text_input[1].set_value("owner-test")
                    at.button[0].click().run(timeout=25)
                    self.assertFalse(at.exception)
                    self.assertTrue(any("Seven-day sales trend" in m.value for m in at.markdown))
                    self.assertTrue(any("Low-stock alerts" in m.value for m in at.markdown))
                    at.button(key="analytics_open_stock").click().run(timeout=25)
                    self.assertFalse(at.exception)
                    self.assertEqual(at.sidebar.radio[0].value,"Menu & stock")
            finally:
                st.cache_resource.clear()
                os.chdir(previous)
