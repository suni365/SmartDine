"""Regression checks for V3 staff security, audit, menu and payment accounting."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from dining import DiningStore
from store import RuleError, ident, today
from v3_store import V3Store

class V3Management(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=str(Path(self.temp.name)/"demo.db")
        self.db=V3Store(path=self.path)
        self.db.init_v3("one","First restaurant",True,"OwnerPassword123")
        self.db.init_v3("two","Second restaurant",True,"SecondPassword123")
        self.session=self.db.login("one","owner","OwnerPassword123")
        self.staff=self.db.staff("one",self.session)
        self.table=self.db.tables("one")[0]
        self.staff.set_capacity("one",self.table["id"],8)

    def test_roles_and_revocation(self):
        staff=self.staff
        staff.save_role("one","Counter assistant",["service"])
        uid=staff.save_user("one","counter1","Counter Person","Counter assistant",True,"CounterPassword123")
        session=self.db.login("one","counter1","CounterPassword123")
        counter=self.db.staff("one",session)
        self.assertEqual(counter.service_queue("one"),[])
        for f in (lambda:counter.stats("one",today()),lambda:counter.save_category("one","A",10),lambda:counter.service_queue("two")):
            with self.assertRaises(RuleError): f()
        self.assertIsNone(self.db.login("two","counter1","CounterPassword123"))
        staff.save_user("one","stock1","Stock employee","Stock Manager",True,"StockPassword123")
        stock=self.db.staff("one",self.db.login("one","stock1","StockPassword123"))
        m=stock.menu("one")[0]
        stock.set_stock("one",m["id"],m["stock"]+1,m["stock"])
        with self.assertRaises(RuleError): stock.save_item("one","Unauthorized price","Mains","",1,1)
        with self.assertRaises(RuleError): stock.save_category("one","Unauthorized category",1)
        staff.save_role("one","Counter assistant",["billing"])
        with self.assertRaises(RuleError): counter.service_queue("one")
        self.assertEqual(counter.payment_summary("one",today())["total"],0)
        staff.save_user("one","counter1","Counter Person","Counter assistant",False,None,uid)
        with self.assertRaises(RuleError): counter.payment_summary("one",today())
        owner=next(x for x in staff.staff_users("one") if x["role_name"]=="Owner")
        with self.assertRaises(RuleError): staff.save_user("one","owner","Restaurant Owner","Owner",False,None,owner["id"])
        with self.assertRaises(RuleError): staff.save_role("one","Owner",["service"])

    def test_audit_commits_old_new_and_resets_without_secrets(self):
        m=self.db.menu("one")[0]
        self.staff.set_stock("one",m["id"],99,m["stock"])
        with self.assertRaises(RuleError): self.staff.set_stock("one",m["id"],100,m["stock"])
        uid=self.staff.save_user("one","person1","Employee One","Kitchen",True,"VerySecretPassword123")
        self.staff.save_user("one","person1","Employee One","Kitchen",True,"AnotherSecretPassword123",uid)
        records=self.staff.audit_entries("one")
        stock=[r for r in records if r["action"]=="set_stock"]
        self.assertEqual(len(stock),1)
        self.assertEqual(json.loads(stock[0]["old_value"])["menu:"+m["id"]]["stock"],m["stock"])
        self.assertEqual(json.loads(stock[0]["new_value"])["menu:"+m["id"]]["stock"],99)
        self.assertTrue(any(r["action"]=="reset_password" for r in records))
        self.assertNotIn("VerySecretPassword123",str(records))
        self.assertNotIn("AnotherSecretPassword123",str(records))
        self.assertNotIn("password_hash",str(records))
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.tx(True) as c: self.db.q(c,"DELETE FROM audit_log WHERE restaurant_id=?",("one",))
        self.assertEqual(len(self.staff.audit_entries("one")),len(records))
        self.assertEqual(self.db.audit_entries("two"),[])

    def test_old_catalog_migration_and_visible_category(self):
        # Existing legacy items persist; category config is additive.
        old=DiningStore(path=self.path)
        old.init("old","Legacy",False)
        mid=old.save_item("old","Old dish","Old category","Legacy data",1000,8)
        self.db.init_v3("old","Legacy",False,"LegacyPassword123")
        assert self.db.menu("old")[0]["id"]==mid
        self.assertEqual(self.db.categories("old")[0]["name"],"Old category")
        self.staff.save_category("one","Fish Specials",1)
        m=self.staff.save_item("one","Fresh Fish","Fish Specials","Fresh",3000,3,diet="NON_VEG",featured=True)
        self.assertEqual(next(x for x in self.db.menu("one",True) if x["id"]==m)["diet"],"NON_VEG")
        self.staff.save_category("one","Seafood",1,False,"Fish Specials")
        self.assertFalse(any(x["id"]==m for x in self.db.menu("one",True)))
        self.assertEqual(next(x for x in self.db.menu("one") if x["id"]==m)["category"],"Seafood")
        g=self.db.create_group(self.table["id"],"one",2,ident())
        with self.assertRaises(RuleError):
            self.db.submit_group_order(self.table["id"],g["join_code"],{m:1},ident())
        other=self.db.menu("two")[0]["id"]
        with self.assertRaises(RuleError): self.staff.set_stock("one",other,1)

    def _bill(self):
        g=self.db.create_group(self.table["id"],"one",2,ident())
        item=self.db.menu("one",True)[0]
        first=self.db.submit_group_order(self.table["id"],g["join_code"],{item["id"]:1},ident())
        second=self.db.submit_group_order(self.table["id"],g["join_code"],{item["id"]:1},ident())
        self.db.cancel_group_order(self.table["id"],g["join_code"],second["id"])
        for stage in ("NEW","PREPARING","READY"): self.staff.advance("one",first["id"],stage)
        self.db.request_bill(self.table["id"],g["join_code"],"CASH")
        return self.db.group(self.table["id"],g["join_code"])

    def test_split_and_takeaway_ledger_reconcile(self):
        g=self._bill()
        total=g["total_paise"]
        with self.assertRaises(RuleError): self.staff.confirm_payment("one",g["id"],g["bill_request_id"],[("CASH",total-1)])
        cash=total//2;gpay=total-cash
        self.staff.confirm_payment("one",g["id"],g["bill_request_id"],[("CASH",cash),("GPAY",gpay)])
        with self.assertRaises(RuleError): self.staff.confirm_payment("one",g["id"],g["bill_request_id"],[("CASH",total)])
        point=self.staff.takeaway_point("one")
        item=self.db.menu("one",True)[0]
        a=self.db.checkout(point["token"],{item["id"]:1},ident(),1,ident())
        b=self.db.checkout(point["token"],{item["id"]:1},ident(),1,ident())
        self.staff.confirm_takeaway_payment("one",a["id"],[("CARD",a["total_paise"])])
        self.db.simulate_payment(b["tracking_token"],True)
        self.db.simulate_payment(b["tracking_token"],True)
        s=self.staff.payment_summary("one",today())
        self.assertEqual(s["methods"]["CASH"],cash)
        self.assertEqual(s["methods"]["GPAY"],gpay)
        self.assertEqual(s["methods"]["CARD"],a["total_paise"])
        self.assertEqual(s["methods"]["ONLINE_TEST"],b["total_paise"])
        self.assertEqual(s["online"],gpay+a["total_paise"]+b["total_paise"])
        self.assertEqual(s["total"],total+a["total_paise"]+b["total_paise"])
        self.assertEqual(s["dine_in"],total)
        self.assertEqual(s["takeaway"],a["total_paise"]+b["total_paise"])
        self.assertEqual(s["difference"],0)
        self.assertEqual(s["total"],self.staff.stats("one",today())["revenue"])
        self.assertEqual(self.db.payment_summary("two",today())["total"],0)
        self.assertTrue(any(x["action"]=="confirm_payment" for x in self.staff.audit_entries("one")))

    def test_legacy_payment_without_ledger_not_counted_twice(self):
        legacy=DiningStore(path=self.path)
        point=legacy.takeaway_point("one")
        m=legacy.menu("one",True)[0]
        o=legacy.checkout(point["token"],{m["id"]:1},ident(),1,ident())
        legacy.simulate_payment(o["tracking_token"],True)
        s=self.staff.payment_summary("one",today())
        self.assertEqual(s["total"],o["total_paise"])
        self.assertEqual(s["methods"]["ONLINE_TEST"],o["total_paise"])
        self.assertEqual(s["sources"]["LEGACY"],o["total_paise"])
        self.assertEqual(s["difference"],0)

if __name__=="__main__":
    unittest.main()
