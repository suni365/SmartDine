"""Regression checks for targeted audit, retry, login throttle and staff cancel."""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from store import RuleError, ident
from v3_store import V3Store

PASSWORD = "OwnerPassword123"
RECOVERY = "r" * 40

class Conflict(Exception):
    sqlstate = "40001"

class Fixes(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = V3Store(path=str(Path(temp.name) / "demo.db"))
        self.db.init_v3("one", "Restaurant", True, PASSWORD)
        self.staff = self.db.staff("one", self.db.login("one", "owner", PASSWORD))
        self.table = self.db.tables("one")[0]
        self.staff.set_capacity("one", self.table["id"], 8)
        self.group = self.db.create_group(self.table["id"], "one", 2, ident())
        self.dish = self.db.menu("one")[0]

    def order(self, instructions=None, oid=None):
        return self.db.submit_group_order(self.table["id"], self.group["join_code"], {self.dish["id"]: 2},
                                          oid or ident(), instructions=instructions)

    def stock(self):
        return next(m for m in self.db.menu("one") if m["id"] == self.dish["id"])["stock"]

    def test_audit_records_only_the_changed_order(self):
        first, second = self.order(), self.order()
        self.staff.advance("one", first["id"], "NEW")
        entry = next(e for e in self.staff.audit_entries("one") if e["action"] == "advance")
        self.assertEqual(entry["entity_id"], "orders:" + first["id"])
        self.assertNotIn(second["id"], entry["old_value"] + entry["new_value"])

    def test_conflict_is_retried_then_reported(self):
        calls = []
        def flaky():
            calls.append(1)
            if len(calls) < 3: raise Conflict()
            return "done"
        self.assertEqual(self.db.run_with_retry(flaky), "done")
        def always():
            raise Conflict()
        with self.assertRaises(RuleError): self.db.run_with_retry(always)

    def test_other_source_and_recovery_are_not_locked_out(self):
        for _ in range(5): self.db.login("one", "owner", "wrong", source="attacker")
        self.assertIsNone(self.db.login("one", "owner", PASSWORD, source="attacker"))
        self.assertTrue(self.db.login("one", "owner", PASSWORD, source="restaurant"))
        for n in range(50): self.db.login("one", "owner", "wrong", source=str(n))
        self.assertIsNone(self.db.login("one", "owner", PASSWORD, source="restaurant"))
        self.assertIsNone(self.db.login("one", "owner", "wrong", "x", RECOVERY, RECOVERY))
        self.assertTrue(self.db.login("one", "owner", PASSWORD, "x", RECOVERY, RECOVERY))

    def test_staff_cancel_restock_choice_and_bill_reset(self):
        start = self.stock()
        first, second = self.order(), self.order()
        self.staff.cancel_order_by_staff("one", first["id"], "Wrong table", True)
        self.assertEqual(self.stock(), start - 2)
        for status in ("NEW", "PREPARING", "READY"):
            self.staff.advance("one", second["id"], status)
        self.db.request_bill(self.table["id"], self.group["join_code"], "CASH")
        self.staff.cancel_order_by_staff("one", second["id"], "Not received", False)
        self.assertEqual(self.stock(), start - 2)
        group = self.db.group(self.table["id"], self.group["join_code"])
        self.assertEqual((group["status"], group["total_paise"]), ("OPEN", 0))
        reasons = [json.loads(e["new_value"]) for e in self.staff.audit_entries("one") if e["action"] == "cancel_reason"]
        self.assertIn("Wrong table", [r["reason"] for r in reasons])

    def test_cancel_needs_permission(self):
        o = self.order()
        self.staff.save_user("one", "waiter1", "Waiter", "Waiter", True, "WaiterPassword123")
        waiter = self.db.staff("one", self.db.login("one", "waiter1", "WaiterPassword123"))
        with self.assertRaises(RuleError): waiter.cancel_order_by_staff("one", o["id"], "Mistake")

    def test_dish_instructions_saved_and_compared(self):
        oid, notes = ident(), {self.dish["id"]: ["Mild", "Mild"]}
        self.order(notes, oid)
        self.order(notes, oid)
        group = self.db.group(self.table["id"], self.group["join_code"])
        self.assertEqual(group["orders"][0]["items"][0]["instructions"], ["Mild", "Mild"])
        with self.assertRaises(RuleError): self.order({}, oid)

@unittest.skipUnless(os.environ.get("SMARTDINE_TEST_PG_URL"), "set SMARTDINE_TEST_PG_URL to a disposable database")
class PostgresConcurrency(unittest.TestCase):
    def test_simultaneous_staff_updates(self):
        url, rid = os.environ["SMARTDINE_TEST_PG_URL"], "test-" + ident()
        db = V3Store(url)
        db.init_v3(rid, "Concurrency test", True, PASSWORD)
        session = db.login(rid, "owner", PASSWORD)
        table = db.tables(rid)[0]
        db.staff(rid, session).set_capacity(rid, table["id"], 8)
        group = db.create_group(table["id"], rid, 2, ident())
        dish = db.menu(rid)[0]
        orders = [db.submit_group_order(table["id"], group["join_code"], {dish["id"]: 1}, ident()) for _ in range(6)]
        errors, gate = [], threading.Barrier(len(orders))
        def advance(oid):
            try:
                gate.wait()
                db.staff(rid, session).advance(rid, oid, "NEW")
            except Exception as exc:
                errors.append(repr(exc))
        threads = [threading.Thread(target=advance, args=(o["id"],)) for o in orders]
        for t in threads: t.start()
        for t in threads: t.join(60)
        self.assertEqual(errors, [])
        self.assertEqual({o["status"] for o in db.kitchen_orders(rid)}, {"PREPARING"})

if __name__ == "__main__":
    unittest.main()
