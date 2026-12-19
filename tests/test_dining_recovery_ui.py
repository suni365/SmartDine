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
        draft_root=prefix+"_draft_"+self.group["id"]+"_"
        draft=draft_root+app.session_state[draft_root+"generation"]+"_"
        qty_key=draft+"qty_"+self.item["id"]
        app.number_input(key=qty_key).set_value(2).run()
        self.assert_clean(app)
        self.assertTrue(any(m.label=="Current cart total" and m.value==f"₹{2*self.item['price_paise']/100:,.2f}" for m in app.metric))
        old_button=app.button(key=draft+"submit")
        old_button.click().run()
        self.assert_clean(app)
        g=self.db.group(self.table["id"],self.group["join_code"])
        order=g["orders"][0]
        self.assertEqual(g["total_paise"],2*self.item["price_paise"])
        self.assertEqual(len(g["orders"]),1)
        self.assertEqual(order["id"],draft[len(draft_root):-1])
        next_draft=draft_root+app.session_state[draft_root+"generation"]+"_"
        self.assertNotEqual(next_draft,draft)
        qty_key=next_draft+"qty_"+self.item["id"]
        self.assertEqual(app.number_input(key=qty_key).value,0)
        self.assertNotIn(draft+"submit",[b.key for b in app.button])
        # Replaying the original request ID is idempotent, including stock.
        self.db.submit_group_order(self.table["id"],self.group["join_code"],{self.item["id"]:2},order["id"])
        self.assertEqual(len(self.db.group(self.table["id"],self.group["join_code"])["orders"]),1)
        app.run()
        self.assertTrue(any(m.label=="Group bill · submitted orders" and m.value==f"₹{2*self.item['price_paise']/100:,.2f}" for m in app.metric))
        self.assertTrue(any("class=\"dish-photo\"" in m.value for m in app.markdown))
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


    def test_dashboard_and_billing_show_pending_then_collected_exactly_once(self):
        order=self.order()
        second=self.order()
        total=4*self.item["price_paise"]
        report=self.db.report_activity(self.r,today())
        self.assertEqual(report["pending_paise"],total)
        self.assertEqual(report["collected_paise"],0)
        self.assertEqual(len(report["pending"]),2)
        owner=self.staff("Owner")
        billing=self.staff("Billing")
        for app in (owner,billing):
            page=" ".join(x.value for x in app.markdown)
            self.assertIn("Pending collection",page)
            self.assertIn(f"₹{total/100:,.2f}",page)
            self.assertIn(self.item["name"],page)
            self.assertIn(order["id"][:8].upper(),page)
            self.assertIn(second["id"][:8].upper(),page)
        for o in (order,second):
            for status in STAGES[:-1]:
                self.db.advance(self.r,o["id"],status)
        self.db.request_bill(self.table["id"],self.group["join_code"],"CASH")
        billing.run()
        self.assert_clean(billing)
        billing.button(key="cash_"+self.group["id"]).click().run()
        self.assert_clean(billing)
        report=self.db.report_activity(self.r,today())
        self.assertEqual(report["pending_paise"],0)
        self.assertEqual(report["collected_paise"],total)
        self.assertEqual(len(report["paid"]),2)
        self.assertEqual(len({o["id"] for o in report["paid"]}),2)
        owner.run()
        self.assert_clean(owner)
        self.assertIn(f"₹{total/100:,.2f}"," ".join(x.value for x in owner.markdown))

    def test_kitchen_distinguishes_three_orders(self):
        a,b,c=self.order(),self.order(),self.order()
        app=self.staff()
        app.button(key="advance_"+b["id"]+"_NEW").click().run()
        self.assert_clean(app)
        self.assertEqual(self.db.order(b["tracking_token"])["status"],"PREPARING")
        self.assertEqual(self.db.order(a["tracking_token"])["status"],"NEW")
        self.assertEqual(self.db.order(c["tracking_token"])["status"],"NEW")
        self.assertIn(b["id"][:8].upper(),app.button(key="advance_"+b["id"]+"_PREPARING").label)
        self.assertIn(a["id"][:8].upper(),app.button(key="advance_"+a["id"]+"_NEW").label)
        self.assertTrue(any("Preparing — in progress (1)" in x.value for x in app.subheader))

    def test_short_code_cross_table_approval_on_two_customer_sessions(self):
        other_table=self.db.tables(self.r)[1]
        self.db.set_capacity(self.r,other_table["id"],4)
        owner=self.customer()
        short=self.db.invite_code(self.table["id"],self.group["join_code"])
        self.assertTrue(any(x.value==short for x in owner.code))
        friend=self.app()
        friend.query_params["table"]=other_table["token"]
        friend.run()
        self.assert_clean(friend)
        code_input=next(i for i in friend.text_input if i.label.startswith("Family code"))
        code_input.set_value(short)
        next(b for b in friend.button if b.label=="Request to join my family").click().run()
        self.assert_clean(friend)
        prefix="group_"+other_table["id"]
        request_id=friend.session_state[prefix+"_join_request"]
        self.assertTrue(any("Waiting for a family member" in x.value for x in friend.info))
        owner.run()
        self.assert_clean(owner)
        owner.button(key="group_"+self.table["id"]+"_approve_"+request_id).click().run()
        self.assert_clean(owner)
        friend.run()
        self.assert_clean(friend)
        self.assertEqual(friend.session_state[prefix+"_code"],self.group["join_code"])
        root=prefix+"_draft_"+self.group["id"]+"_"
        draft=root+friend.session_state[root+"generation"]+"_"
        friend.number_input(key=draft+"qty_"+self.item["id"]).set_value(1).run()
        friend.button(key=draft+"submit").click().run()
        self.assert_clean(friend)
        g=self.db.group(self.table["id"],self.group["join_code"])
        self.assertEqual(g["orders"][0]["table_id"],other_table["id"])
        self.assertEqual(g["total_paise"],self.item["price_paise"])
        owner.run()
        self.assert_clean(owner)
        self.assertIn(other_table["label"]," ".join(x.value for x in owner.markdown))


if __name__=="__main__":
    unittest.main()
