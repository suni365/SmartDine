"""Short invitation lookup, legacy compatibility and guessing protections."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from dining import DiningStore, FAMILY_JOIN_MAX_FAILURES
from store import RuleError, ident

class FamilyInvites(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=DiningStore(path=str(Path(self.tmp.name)/"demo.db"))
        self.db.init("r","Restaurant",True)
        self.table,self.other=self.db.tables("r")[:2]
        for t in (self.table,self.other): self.db.set_capacity("r",t["id"],6)
        self.g=self.db.create_group(self.table["id"],"r",2,ident())
        self.code=self.g["join_code"]

    def test_short_format_stable_scoped_and_not_an_order_credential(self):
        short=self.db.family_number(self.table["id"],self.code)
        self.assertRegex(short,r"^[A-Z]{2}[0-9]{2}$")
        self.assertEqual(self.db.family_number(self.table["id"],self.code),short)
        joined=self.db.join_family(self.table["token"]," "+short.lower()+" ")
        self.assertEqual(joined["join_code"],self.code)
        self.assertEqual(self.db.seats(self.table["id"])["occupied"],2)
        with self.assertRaises(RuleError): self.db.join_family(self.other["token"],short)
        with self.assertRaises(RuleError): self.db.group(self.table["id"],short)
        self.assertEqual(self.db.join_family(self.table["token"],self.code)["id"],self.g["id"])
        self.db.close_group("r",self.g["id"])
        with self.assertRaises(RuleError): self.db.join_family(self.table["token"],short)

    def test_collision_retry_and_table_scope(self):
        other=self.db.create_group(self.table["id"],"r",2,ident())
        with patch("dining.secrets.choice",side_effect=list("AB12AB12CD34")):
            self.assertEqual(self.db.family_number(self.table["id"],self.code),"AB12")
            self.assertEqual(self.db.family_number(self.table["id"],other["join_code"]),"CD34")
        self.assertEqual(self.db.join_family(self.table["token"],"CD34")["id"],other["id"])

    def test_guesses_throttled_across_store_instances(self):
        short=self.db.family_number(self.table["id"],self.code)
        other=DiningStore(path=self.db.path)
        bad="ZZ99" if short!="ZZ99" else "XX99"
        with patch("dining.time.time",return_value=1000):
            for _ in range(FAMILY_JOIN_MAX_FAILURES):
                with self.assertRaisesRegex(RuleError,"not found"): other.join_family(self.table["token"],bad)
            with self.assertRaisesRegex(RuleError,"Too many"): self.db.join_family(self.table["token"],short)
        with patch("dining.time.time",return_value=1301):
            self.assertEqual(self.db.join_family(self.table["token"],short)["join_code"],self.code)

    def test_short_invite_stops_when_bill_requested(self):
        short=self.db.family_number(self.table["id"],self.code)
        item=self.db.menu("r",available=True)[0]
        o=self.db.submit_group_order(self.table["id"],self.code,{item["id"]:1},ident())
        for stage in ("NEW","PREPARING","READY"): self.db.advance("r",o["id"],stage)
        self.db.request_bill(self.table["id"],self.code,"CASH")
        with self.assertRaises(RuleError): self.db.join_family(self.table["token"],short)
        self.db.confirm_cash("r",self.g["id"])
        self.assertEqual(self.db.group(self.table["id"],self.code)["total_paise"],item["price_paise"])
