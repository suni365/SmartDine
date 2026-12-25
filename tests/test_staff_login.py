"""Staff login regression checks using Streamlit's actual widget runtime."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from login_presentation import login_header, login_styles

APP = Path(__file__).resolve().parents[1] / "app.py"


class StaffLogin(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        previous = Path.cwd()
        os.chdir(self.temp.name)
        self.addCleanup(os.chdir, previous)
        # Never connect to a live restaurant database in this test.
        self.env = patch.dict(os.environ, {
            "SMARTDINE_V2_DEV_DATABASE_URL": "",
            "RESTAURANT_ID": "login-test",
            "RESTAURANT_NAME": "Login Test Restaurant",
            "OWNER_PASSWORD": "owner-test",
            "KITCHEN_PASSWORD": "kitchen-test",
            "BILLING_PASSWORD": "billing-test",
            "PAYMENT_MODE": "simulation",
            "APP_URL": "http://localhost:8501",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        secrets = patch.object(st, "secrets", {})
        secrets.start()
        self.addCleanup(secrets.stop)
        st.cache_resource.clear()
        self.addCleanup(st.cache_resource.clear)

    def start(self):
        at = AppTest.from_file(str(APP)).run(timeout=20)
        self.assertFalse(at.exception)
        self.assertEqual(at.text_input[0].label, "Username")
        return at

    @staticmethod
    def sign_in(at, role, password):
        at.text_input[0].set_value(role.lower())
        at.text_input[1].set_value(password)
        return at.button[0].click().run(timeout=20)

    def test_reject_incorrect_password(self):
        at = self.sign_in(self.start(), "Owner", "wrong-password")
        self.assertFalse(at.exception)
        self.assertEqual(at.error[0].value, "Incorrect credentials or too many attempts. Try again later.")
        self.assertNotIn("role", at.session_state)

    def test_roles_and_signout(self):
        expected = {
            "Owner": ["Overview", "Menu & stock", "Tables & QR", "Branding", "Kitchen", "Billing", "Service bell", "User & roles", "Audit log", "AI Copilot"],
            "Kitchen": ["Kitchen", "Service bell"],
            "Billing": ["Billing", "Service bell"],
        }
        for role, pages in expected.items():
            with self.subTest(role=role):
                at = self.sign_in(self.start(), role, role.lower() + "-test")
                self.assertFalse(at.exception)
                self.assertEqual(at.session_state["role"], "Cashier" if role=="Billing" else role)
                self.assertEqual(at.sidebar.radio[0].options, pages)
                self.assertFalse(any("sd-login-header" in m.value for m in at.markdown))
                next(b for b in at.sidebar.button if b.label == "Sign out").click().run(timeout=20)
                self.assertFalse(at.exception)
                self.assertNotIn("role", at.session_state)
                self.assertEqual(at.text_input[0].label, "Username")

    def test_ai_copilot_demo_and_pro_plan(self):
        at=self.sign_in(self.start(),"Owner","owner-test")
        at.sidebar.radio[0].set_value("AI Copilot").run(timeout=20)
        self.assertFalse(at.exception)
        self.assertEqual([t.label for t in at.tabs],["Ask SmartDine","Data explorer"])
        next(b for b in at.button if b.label=="Analyse live data").click().run(timeout=20)
        self.assertFalse(at.exception)
        self.assertTrue(any(m.label=="Overall result" and m.value=="₹0.00" for m in at.metric))
        self.assertFalse(any(b.label=="Ask SmartDine" for b in at.button))
        with patch.dict(os.environ,{"SMARTDINE_PLAN":"PRO"}):
            st.cache_resource.clear()
            at=self.sign_in(self.start(),"Owner","owner-test")
            self.assertFalse(at.exception)
            self.assertNotIn("AI Copilot",at.sidebar.radio[0].options)

    def test_markup_escape_and_bundled_background(self):
        header = login_header({"name": "<script>alert(1)</script>", "tagline": "<b>Test</b>"})
        self.assertNotIn("<script>", header)
        self.assertIn("&lt;script&gt;", header)
        self.assertIn("&lt;b&gt;Test&lt;/b&gt;", header)
        css = login_styles()
        self.assertIn("data:image/jpeg;base64,", css)
        self.assertIn(":has(.st-key-sd_staff_login)", css)
        self.assertIn("@media (max-width: 600px)", css)


if __name__ == "__main__":
    unittest.main()
