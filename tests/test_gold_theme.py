"""Warm theme, restaurant branding and customer assistance regressions."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest
from dining import DiningStore
from store import SERVICE_REASONS
from gold_theme import gold_theme_styles
from staff_presentation import WORKSPACES, workspace_styles, workspace_header

APP=Path(__file__).resolve().parents[1]/"app.py"


class GoldTheme(unittest.TestCase):
    def test_theme_assets_and_header(self):
        self.assertIn("#f9e7ac",gold_theme_styles())
        self.assertIn(":not(:has(.st-key-sd_staff_login))",gold_theme_styles())
        self.assertIn("sd-art-branding",workspace_header("Branding",{"name":"Cafe"}))
        self.assertIn("sd-art-service",workspace_header("Service bell",{"name":"Cafe"}))
        self.assertEqual(workspace_styles().count("data:image/jpeg;base64,"),2)

    def test_service_bell_gradient_shared_by_all_module_headings(self):
        css=gold_theme_styles()
        self.assertIn("--sd-service-heading:linear-gradient(110deg,#314b29,#17604b)",css)
        for selector in (".hero",".sd-workspace-hero",".sd-workspace-section",".sd-performance-header",".sd-analytics-heading",".sd-order-header"):
            self.assertIn("body "+selector,css)
        self.assertIn("background:var(--sd-service-heading)",css)
        for page in WORKSPACES:
            self.assertIn('class="sd-workspace-hero"',workspace_header(page,{"name":"Cafe"}))

    def test_branding_and_service_actions(self):
        with tempfile.TemporaryDirectory() as directory:
            previous=Path.cwd()
            try:
                os.chdir(directory)
                with patch.dict(os.environ,{"SMARTDINE_V2_DEV_DATABASE_URL":"","OWNER_PASSWORD":"owner-test",
                    "KITCHEN_PASSWORD":"kitchen-test","BILLING_PASSWORD":"billing-test","RESTAURANT_ID":"gold-test",
                    "RESTAURANT_NAME":"Gold Test","APP_URL":"https://example.invalid/","PAYMENT_MODE":"simulation"}),patch.object(st,"secrets",{}):
                    db=DiningStore(path="smart_dine_v2_demo.db")
                    db.init("gold-test","Gold Test",True)
                    table=db.tables("gold-test")[0]
                    request=db.service_request(table["token"],SERVICE_REASONS[0])
                    st.cache_resource.clear()
                    at=AppTest.from_file(str(APP)).run(timeout=25)
                    at.text_input[0].set_value("owner"); at.text_input[1].set_value("owner-test")
                    at.button[0].click().run(timeout=25)
                    self.assertFalse(at.exception)
                    at.sidebar.radio[0].set_value("Branding").run(timeout=25)
                    self.assertFalse(at.exception)
                    next(i for i in at.text_input if i.label=="Restaurant display name").set_value("Golden Kitchen")
                    next(i for i in at.text_input if i.label=="Tagline").set_value("Fresh flavours")
                    next(b for b in at.button if b.label=="Save branding").click().run(timeout=25)
                    self.assertFalse(at.exception)
                    self.assertEqual(db.branding("gold-test")["name"],"Golden Kitchen")
                    at.sidebar.radio[0].set_value("Service bell").run(timeout=25)
                    self.assertFalse(at.exception)
                    self.assertTrue(any("Awaiting assistance</span><strong>1" in m.value for m in at.markdown))
                    at.button(key="service_"+request["id"]).click().run(timeout=25)
                    self.assertFalse(at.exception)
                    self.assertEqual(db.service_status(table["token"],request["id"])["status"],"ACKNOWLEDGED")
                    at.button(key="service_"+request["id"]).click().run(timeout=25)
                    self.assertFalse(at.exception)
                    self.assertEqual(db.service_status(table["token"],request["id"])["status"],"RESOLVED")
            finally:
                st.cache_resource.clear()
                os.chdir(previous)
