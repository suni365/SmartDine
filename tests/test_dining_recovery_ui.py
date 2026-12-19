"""Exercise staff/customer Streamlit widgets against isolated SQLite data."""
import ast
import html
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from dining import DiningStore, ALLERGENS
from store import ident, RuleError, today, STAGES
from test_live_customer_ui import Recorder

APP = Path(__file__).resolve().parents[1] / "app.py"


class DiningRecoveryUI(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        cwd = os.getcwd()
        os.chdir(self.temp.name)
        self.addCleanup(os.chdir, cwd)
        env = patch.dict(os.environ, {
            "SMARTDINE_V2_DEV_DATABASE_URL": "",
            "RESTAURANT_ID": "demo-restaurant",
            "RESTAURANT_NAME": "Test cafe",
            "PAYMENT_MODE": "simulation",
            "OWNER_PASSWORD": "owner-demo",
            "KITCHEN_PASSWORD": "kitchen-demo",
            "BILLING_PASSWORD": "billing-demo",
        })
        env.start()
        self.addCleanup(env.stop)
        secrets = patch.object(st, "secrets", {})
        secrets.start()
        self.addCleanup(secrets.stop)
        st.cache_resource.clear()
        self.addCleanup(st.cache_resource.clear)
        self.r = "demo-restaurant"
        self.db = DiningStore(path="smart_dine_v2_demo.db")
        self.db.init(self.r, "Test cafe", True)
        self.table = self.db.tables(self.r)[0]
        self.db.set_capacity(self.r, self.table["id"], 6)
        self.item = self.db.menu(self.r, available=True)[0]
        self.group = self.db.create_group(self.table["id"], self.r, 2, ident())

    def order(self, allergies=(), comment=""):
        return self.db.submit_group_order(self.table["id"], self.group["join_code"],
                                          {self.item["id"]: 2}, ident(), allergies, comment)

    def app(self):
        return AppTest.from_file(str(APP), default_timeout=20)

    def assert_clean(self, app):
        self.assertFalse(app.exception, str(app.exception))

    def staff(self, role="Kitchen"):
        app = self.app()
        app.session_state["role"] = role
        app.run()
        self.assert_clean(app)
        return app

    def customer(self):
        app = self.app()
        app.query_params["table"] = self.table["token"]
        app.session_state["group_"+self.table["id"]+"_code"] = self.group["join_code"]
        app.run()
        self.assert_clean(app)
        return app

    def test_kitchen_buttons_details_and_allergy_gate(self):
        order = self.order([ALLERGENS[0]], "Check nuts")
        oid = order["id"]
        app = self.staff()
        page = " ".join(x.value for x in app.markdown)
        self.assertIn(self.item["name"], page)
        self.assertIn(self.group["id"][:8].upper(), page)
        self.assertTrue(app.button(key="advance_"+oid+"_NEW").disabled)
        self.assertEqual(self.db.order(order["tracking_token"])["status"], "NEW")
        app.button(key="allergy_"+oid).click().run()
        self.assert_clean(app)
        self.assertFalse(app.button(key="advance_"+oid+"_NEW").disabled)
        for old, new in (("NEW","PREPARING"),("PREPARING","READY"),("READY","SERVED")):
            app.button(key="advance_"+oid+"_"+old).click().run()
            self.assert_clean(app)
            self.assertEqual(self.db.order(order["tracking_token"])["status"], new)
            self.assertTrue(any(new.title() in x.value for x in app.success))
        self.assertFalse(self.db.kitchen_orders(self.r))
        # A second click from a stale screen cannot skip a stage.
        with self.assertRaises(RuleError):
            self.db.advance(self.r, oid, "READY")

    def test_customer_cart_bottom_order_status_and_cash_bill(self):
        other = self.db.create_group(self.table["id"],self.r,2,ident())
        other_order = self.db.submit_group_order(self.table["id"],other["join_code"],
                                                {self.item["id"]:1},ident())
        app=self.customer()
        prefix="group_"+self.table["id"]
        draft=prefix+"_draft_"+self.group["id"]+"_"
        qty_key=draft+"qty_"+self.item["id"]
        app.number_input(key=qty_key).set_value(2).run()
        self.assert_clean(app)
        self.assertTrue(any(m.label=="Current cart total" and m.value==f"₹{2*self.item['price_paise']/100:,.2f}" for m in app.metric))
        app.button(key=draft+"submit").click().run()
        self.assert_clean(app)
        order=self.db.group(self.table["id"],self.group["join_code"])["orders"][0]
        self.assertEqual(app.number_input(key=qty_key).value,0)
        self.assertIn("New order · received"," ".join(x.value for x in app.markdown))
        self.assertNotIn(other_order["id"][:8].upper()," ".join(x.value for x in app.markdown))
        headings=[x.value for x in app.subheader]
        self.assertLess(headings.index("Choose your food"),headings.index("Your live orders & group bill"))
        # AppTest explicitly reruns; the separate recorder test exercises interval callbacks.
        app.number_input(key=qty_key).set_value(1).run()
        for old,new in (("NEW","Preparing"),("PREPARING","Ready to serve"),("READY","Served")):
            self.db.advance(self.r,order["id"],old)
            app.run()
            self.assert_clean(app)
            self.assertIn(new," ".join(x.value for x in app.markdown))
            self.assertEqual(app.number_input(key=qty_key).value,1)
        self.assertFalse(app.button(key=prefix+"_bill").disabled)
        self.assertEqual(self.db.stats(self.r,today())["revenue"],0)
        app.button(key=prefix+"_bill").click().run()
        self.assert_clean(app)
        self.assertTrue(any("Cash collection requested" in i.value for i in app.info))
        self.db.confirm_cash(self.r,self.group["id"])
        app.run()
        self.assert_clean(app)
        self.assertTrue(any("Group bill marked paid" in i.value for i in app.success))
        self.assertEqual(self.db.stats(self.r,today())["revenue"],2*self.item["price_paise"])
        self.assertEqual(self.db.group(self.table["id"],other["join_code"])["orders"][0]["status"],"NEW")


    def test_interval_refresh_reads_latest_order_and_does_not_touch_draft(self):
        order=self.order()
        other=self.db.create_group(self.table["id"], self.r, 2, ident())
        other_order=self.db.submit_group_order(self.table["id"],other["join_code"],
                                               {self.item["id"]:1},ident())
        recorder=Recorder()
        recorder.columns=lambda n: [recorder]*n
        recorder.radio=lambda label, options, **kwargs: options[0]
        prefix="group_"+self.table["id"]
        draft=prefix+"_draft_"+self.group["id"]+"_qty_"+self.item["id"]
        recorder.session_state[draft]=3
        source=APP.with_name("dining_ui.py").read_text()
        tree=ast.parse(source)
        wanted={"amount","receipt","group_live_panel"}
        functions=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in wanted]
        ctx={"st":recorder,"html":html,"STAGES":STAGES,"RuleError":RuleError}
        exec(compile(ast.Module(body=functions,type_ignores=[]),"dining_ui.py","exec"),ctx)
        ctx["group_live_panel"](self.db,self.table["id"],self.group["join_code"],prefix,"OPEN")
        interval,tick=recorder.intervals["group_live_panel"]
        self.assertEqual(interval,"5s")
        self.assertTrue(recorder.has("progress","New order · received"))
        for before,after in (("NEW","Preparing"),("PREPARING","Ready to serve"),("READY","Served")):
            self.db.advance(self.r,order["id"],before)
            recorder.events.clear()
            tick()
            self.assertTrue(recorder.has("progress",after))
            self.assertFalse(recorder.has("markdown",other_order["id"][:8].upper()))
            self.assertEqual(recorder.session_state[draft],3)
        # Pending bill is enabled immediately after the last order is served.
        self.assertTrue(any(n=="button" and a[0]=="Request final group bill" and not k["disabled"]
                            for n,a,k in recorder.events))


if __name__=="__main__":
    unittest.main()
