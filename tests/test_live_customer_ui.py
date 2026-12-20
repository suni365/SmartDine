"""Exercise the actual app functions with a small UI recorder and SQLite.

The recorder invokes interval callbacks explicitly. It is not a Streamlit/browser
runtime test; that still requires the staging deployment.
"""
import ast
import html
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from urllib.parse import urlencode

from store import Store, RuleError, STAGES, SERVICE_REASONS, ident
from presentation import chime, receipt_pdf


class Session(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class Rerun(Exception):
    pass


class Recorder:
    def __init__(self):
        self.session_state = Session()
        self.query_params = {}
        self.intervals = {}
        self.events = []
        self.clicks = set()

    def __getattr__(self, name):
        def record(*args, **kwargs):
            self.events.append((name, args, kwargs))
        return record

    def button(self, label, **kwargs):
        self.events.append(("button", (label,), kwargs))
        key = kwargs.get("key", label)
        if key in self.clicks:
            self.clicks.remove(key)
            return True
        return False

    def fragment(self, func=None, *, run_every=None):
        def decorate(fn):
            def render(*args, **kwargs):
                self.intervals[fn.__name__] = (run_every, lambda: fn(*args, **kwargs))
                return fn(*args, **kwargs)
            return render
        return decorate(func) if func is not None else decorate

    def dialog(self, *args, **kwargs):
        raise AssertionError("Paid customer must not enter a non-refreshing payment dialog")

    def container(self, **kwargs):
        return nullcontext()

    def expander(self, *args, **kwargs):
        return nullcontext()

    def toggle(self, label, *, key, **kwargs):
        return self.session_state[key]

    def selectbox(self, label, options, **kwargs):
        return options[0]

    def rerun(self):
        raise Rerun()

    def has(self, name, text):
        return any(event == name and (text in str(args) or text in str(kw)) for event, args, kw in self.events)


class LiveUI(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Store(path=str(Path(self.temp.name)/"test.db"))
        self.db.init("cafe", "Cafe", True)
        self.table = self.db.table(self.db.tables("cafe")[0]["token"])
        self.st = Recorder()
        self.ctx = {
            "st": self.st, "db": self.db, "rid": "cafe", "html": html,
            "RuleError": RuleError, "ident": ident, "STAGES": STAGES,
            "SERVICE_REASONS": SERVICE_REASONS, "chime": chime, "receipt_pdf": receipt_pdf,
            "urlencode": urlencode, "base": "https://example.invalid/",
            "hero": lambda *args: None, "notice": lambda: None,
            "install_checkout_guard": lambda: None, "details": lambda o, *args: None,
            "order_badge": lambda o: None, "fail": lambda e: self.st.error(str(e)),
            "money": lambda p: str(p/100),
            "status_badge": lambda status: None,
        }
        source = Path(__file__).resolve().parents[1]/"app.py"
        tree = ast.parse(source.read_text())
        wanted = {"track", "customer", "status_text", "service_bell_ui", "previous_orders_live", "staff_service_panel"}
        functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
        self.assertEqual({n.name for n in functions}, wanted)
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(source), "exec"), self.ctx)

    def tearDown(self):
        self.temp.cleanup()

    def paid(self, table):
        item = self.db.menu("cafe")[0]
        order = self.db.checkout(table["token"], {item["id"]: 1}, ident(), 1 if table["order_type"]=="TAKEAWAY" else 3, ident())
        self.db.simulate_payment(order["tracking_token"], True)
        return self.db.order(order["tracking_token"])

    def open_paid(self, table, order):
        k = order["tracking_token"]
        self.st.session_state.update(table_token=table["token"], active_checkout=k, cart={order["items"][0]["item_id"]: 1},
                                     instructions={}, party=order["party_size"], orders=[k],
                                     checkout_request=order["id"], visit=order["visit_id"])
        self.st.query_params.update(table=table["token"], order=k)
        self.ctx["customer"](table)
        self.assertEqual(self.st.intervals["panel"][0], "5s")
        self.assertEqual(self.st.session_state.cart, {})
        return self.st.intervals["panel"][1]

    def test_dine_in_updates_without_customer_clicks(self):
        o = self.paid(self.table)
        # Legacy paid dine-in tickets are now viewed by their private tracking
        # link, not the table URL (which correctly enters group onboarding).
        self.ctx["track"](o["tracking_token"])
        interval,tick=self.st.intervals["panel"]
        self.assertEqual(interval,"5s")
        self.assertTrue(self.st.has("progress", "Current status: New"))
        for previous, expected in (("NEW","Preparing"), ("PREPARING","Ready"), ("READY","Served")):
            self.db.advance("cafe", o["id"], previous)
            self.st.events.clear()
            tick()
            self.assertTrue(self.st.has("progress", "Current status: "+expected))
            if expected=="Ready":
                self.assertTrue(self.st.has("markdown","Ready to be served!"))
        self.assertTrue(self.st.has("button", "Call restaurant staff"))

    def test_takeaway_updates_and_keeps_token(self):
        t = self.db.table(self.db.takeaway_point("cafe")["token"])
        o = self.paid(t)
        tick = self.open_paid(t,o)
        for previous, expected in (("NEW","Preparing"),("PREPARING","Ready for collection"),("READY","Collected")):
            self.db.advance("cafe", o["id"], previous)
            self.st.events.clear()
            tick()
            self.assertTrue(self.st.has("progress", "Current status: "+expected))
            self.assertTrue(self.st.has("info",o["collection_token"]))
            if expected=="Ready for collection":
                self.assertTrue(self.st.has("markdown","Ready for collection!"))
        self.assertFalse(self.st.has("button","Call restaurant staff"))

    def test_start_another_takeaway_order_clears_tracking_and_starts_new_visit(self):
        t=self.db.table(self.db.takeaway_point("cafe")["token"])
        o=self.paid(t)
        self.open_paid(t,o)
        self.st.clicks.add("return_from_paid_"+o["tracking_token"])
        with self.assertRaises(Rerun):
            self.ctx["customer"](t)
        self.assertNotIn("active_checkout",self.st.session_state)
        self.assertNotIn("order",self.st.query_params)
        self.assertEqual(self.st.session_state.party,1)
        self.assertNotEqual(self.st.session_state.visit,o["visit_id"])
        self.assertNotEqual(self.st.session_state.checkout_request,o["id"])

    def test_unpaid_group_tracking_polls_and_never_offers_separate_payment(self):
        from dining import DiningStore
        db=DiningStore(path=self.db.path)
        self.ctx["db"]=db
        tid=self.table["id"]
        db.set_capacity("cafe",tid,4)
        g=db.create_group(tid,"cafe",4,ident())
        m=db.menu("cafe")[0]
        o=db.submit_group_order(tid,g["join_code"],{m["id"]:1},ident())
        self.ctx["track"](o["tracking_token"])
        interval,tick=self.st.intervals["panel"]
        self.assertEqual(interval,"5s")
        self.assertTrue(self.st.has("progress","Current status: New"))
        self.assertFalse(self.st.has("button","Simulate payment success"))
        db.advance("cafe",o["id"],"NEW")
        self.st.events.clear()
        tick()
        self.assertTrue(self.st.has("progress","Current status: Preparing"))
        o2=db.submit_group_order(tid,g["join_code"],{m["id"]:1},ident())
        self.ctx["track"](o2["tracking_token"])
        tick=self.st.intervals["panel"][1]
        db.cancel_group_order(tid,g["join_code"],o2["id"])
        self.st.events.clear()
        tick()
        self.assertTrue(self.st.has("info","No payment is due"))
        self.assertFalse(self.st.has("button","Simulate payment success"))

    def test_order_history_refresh_and_no_cart_mutation(self):
        o=self.paid(self.table)
        self.st.session_state.update(orders=[o["tracking_token"]],cart={"other":2},instructions={"other":["dry","mild"]})
        self.ctx["previous_orders_live"]()
        interval,tick=self.st.intervals["previous_orders_live"]
        self.assertEqual(interval,"5s")
        self.db.advance("cafe",o["id"],"NEW")
        self.db.advance("cafe",o["id"],"PREPARING")
        self.st.events.clear()
        tick()
        self.assertTrue(self.st.has("button","Ready"))
        self.assertEqual(self.st.session_state.cart,{"other":2})
        self.assertEqual(self.st.session_state.instructions,{"other":["dry","mild"]})

    def test_buzzer_and_highlight_until_acknowledged(self):
        request=self.db.service_request(self.table["token"],SERVICE_REASONS[0])
        render=self.ctx["staff_service_panel"]
        render()
        self.assertTrue(self.st.has("audio","autoplay"))
        self.assertTrue(self.st.has("markdown","sd-service-light"))
        self.assertTrue(self.st.has("markdown",self.table["label"]))
        self.st.events.clear()
        render()
        self.assertTrue(self.st.has("audio","loop")) # repeats while unacknowledged
        self.assertTrue(self.st.has("markdown","ASSISTANCE REQUESTED"))
        self.db.advance_service("cafe",request["id"],"PENDING")
        self.st.events.clear()
        render()
        self.assertTrue(self.st.has("markdown","ACKNOWLEDGED"))
        self.assertFalse(self.st.has("markdown","sd-service-light"))
        self.assertFalse(self.st.has("audio","loop"))
        self.db.advance_service("cafe",request["id"],"ACKNOWLEDGED")
        self.st.events.clear()
        render()
        self.assertTrue(self.st.has("caption","No open assistance requests."))


if __name__=="__main__":
    unittest.main()
