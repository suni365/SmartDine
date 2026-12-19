"""Short code, explicit join approval and cross-table dining regression tests."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dining import DiningStore
from store import ident, RuleError, STAGES, today

class FamilyInvites(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=DiningStore(path=str(Path(self.tmp.name)/"invite.db"))
        self.db.init("a","Restaurant A",True)
        self.db.init("b","Restaurant B",True)
        self.home,self.friend,*_=self.db.tables("a")
        self.foreign=self.db.tables("b")[0]
        for t in (self.home,self.friend,self.foreign):
            self.db.set_capacity(t["restaurant_id"],t["id"],6)
        self.group=self.db.create_group(self.home["id"],"a",3,ident())
        self.secret=self.group["join_code"]
        self.short=self.db.invite_code(self.home["id"],self.secret)
        self.item=self.db.menu("a",available=True)[0]
    def join(self,t=None,party=1):
        t=t or self.friend
        return self.db.request_join(t["id"],t["restaurant_id"],self.short.lower(),party)
    def approve(self,request):
        self.db.resolve_join(self.home["id"],self.secret,request,True)
    def submit(self,t,qty,req=None):
        return self.db.submit_group_order(t["id"],self.secret,{self.item["id"]:qty},req or ident())
    def serve(self,order):
        for status in STAGES[:-1]:
            self.db.advance("a",order["id"],status)

    def test_short_code_is_not_group_secret_and_requires_approval(self):
        self.assertRegex(self.short,r"^[A-Z]{2}[0-9]{3}$")
        self.assertEqual(self.db.invite_code(self.home["id"],self.secret),self.short)
        self.assertNotEqual(self.short,self.secret)
        with self.assertRaises(RuleError): self.db.group(self.home["id"],self.short)
        with self.assertRaises(RuleError): self.db.group(self.friend["id"],self.secret)
        request=self.join()
        self.assertEqual(self.db.join_status(self.friend["id"],request),{"status":"PENDING"})
        self.assertEqual(self.db.join_status(self.home["id"],request),{"status":"EXPIRED"})
        self.assertEqual(self.db.seats(self.friend["id"])["occupied"],0)
        self.approve(request)
        self.assertEqual(self.db.join_status(self.friend["id"],request)["join_code"],self.secret)
        self.assertEqual(self.db.group(self.friend["id"],self.secret)["id"],self.group["id"])

    def test_multiple_tables_consolidated_exactly_once_and_seats_released(self):
        first=self.submit(self.home,2)
        # An unrelated customer at the secondary table remains separate.
        other=self.db.create_group(self.friend["id"],"a",2,ident())
        other_order=self.db.submit_group_order(self.friend["id"],other["join_code"],{self.item["id"]:1},ident())
        req=self.join(party=2);self.approve(req)
        self.assertEqual(self.db.seats(self.friend["id"])["occupied"],4)
        # Another family member joins seats already reserved at that table.
        req2=self.join(party=1);self.approve(req2)
        self.assertEqual(self.db.seats(self.friend["id"])["occupied"],4)
        second=self.submit(self.friend,1)
        self.submit(self.friend,1,second["id"])
        with self.assertRaises(RuleError): self.submit(self.home,1,second["id"])
        kitchen={o["id"]:o for o in self.db.kitchen_orders("a")}
        self.assertEqual(kitchen[first["id"]]["label"],self.home["label"])
        self.assertEqual(kitchen[second["id"]]["label"],self.friend["label"])
        self.assertEqual(kitchen[second["id"]]["ticket_number"],2)
        g=self.db.group(self.friend["id"],self.secret)
        self.assertEqual(g["total_guests"],5)
        self.assertEqual(g["total_paise"],3*self.item["price_paise"])
        self.assertNotIn(other_order["id"],{o["id"] for o in g["orders"]})
        for o in (first,second): self.serve(o)
        self.db.request_bill(self.friend["id"],self.secret,"CASH")
        with self.assertRaises(RuleError): self.join()
        self.db.confirm_cash("a",self.group["id"])
        self.db.confirm_cash("a",self.group["id"])
        report=self.db.report_activity("a",today())
        self.assertEqual(report["collected_paise"],3*self.item["price_paise"])
        self.assertEqual(report["pending_paise"],self.item["price_paise"])
        self.db.close_group("a",self.group["id"])
        self.assertEqual(self.db.seats(self.home["id"])["occupied"],0)
        self.assertEqual(self.db.seats(self.friend["id"])["occupied"],2)
        self.assertIsNone(self.db.invite_code(self.home["id"],self.secret))
        with self.assertRaises(RuleError): self.join()

    def test_capacity_takeaway_cross_restaurant_and_rejection(self):
        self.db.set_capacity("a",self.friend["id"],1)
        req=self.join(party=2)
        with self.assertRaises(RuleError): self.approve(req)
        self.db.resolve_join(self.home["id"],self.secret,req,False)
        self.assertEqual(self.db.join_status(self.friend["id"],req)["status"],"REJECTED")
        with self.assertRaises(RuleError): self.join(self.foreign)
        with self.assertRaises(RuleError): self.join(self.db.takeaway_point("a")|{"restaurant_id":"a"})
        self.assertEqual(self.db.seats(self.friend["id"])["occupied"],0)

    def test_attempt_rate_limit_and_request_expiry(self):
        invalid="ZZ999" if self.short!="ZZ999" else "AA000"
        for _ in range(5):
            with self.assertRaisesRegex(RuleError,"unavailable"):
                self.db.request_join(self.friend["id"],"a",invalid,1)
        with self.assertRaisesRegex(RuleError,"Too many"):
            self.join()
        import time
        with patch("dining.time.time",return_value=time.time()+301):
            request=self.join()
        with patch("dining.time.time",return_value=time.time()+902):
            self.assertEqual(self.db.join_status(self.friend["id"],request),{"status":"EXPIRED"})
            with self.assertRaises(RuleError): self.approve(request)

    def test_cancel_and_legacy_group_lazy_code(self):
        with self.db.tx(True) as c:
            self.db.q(c,"DELETE FROM dining_group_codes WHERE group_id=?",(self.group["id"],))
        short=self.db.invite_code(self.home["id"],self.secret)
        self.assertRegex(short,r"^[A-Z]{2}[0-9]{3}$")
        self.short=short
        req=self.join()
        self.db.cancel_join(self.friend["id"],req)
        self.assertEqual(self.db.join_status(self.friend["id"],req)["status"],"REJECTED")
        with self.assertRaises(RuleError): self.approve(req)
        self.assertEqual(self.db.seats(self.friend["id"])["occupied"],0)

    def test_same_table_approval_does_not_reserve_again(self):
        request=self.join(self.home,3)
        self.approve(request)
        self.assertEqual(self.db.seats(self.home["id"])["occupied"],3)
        self.assertEqual(self.db.join_status(self.home["id"],request)["status"],"APPROVED")

if __name__=="__main__": unittest.main()
