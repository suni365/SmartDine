import tempfile
import unittest
from pathlib import Path

from store import Store, RuleError


class StockEditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Store(path=str(Path(self.temp.name) / "stock.db"))
        self.db.init("restaurant-a", "Cafe A", seed=True)
        self.db.init("restaurant-b", "Cafe B", seed=True)
        self.item = self.db.menu("restaurant-a")[0]
        self.item_id = self.item["id"]

    def tearDown(self):
        self.temp.cleanup()

    def current(self):
        return next(i["stock"] for i in self.db.menu("restaurant-a") if i["id"] == self.item_id)

    def test_set_absolute_count_and_restore_availability(self):
        original = self.current()
        self.db.set_stock("restaurant-a", self.item_id, 0, expected_stock=original)
        self.assertEqual(self.current(), 0)
        self.assertNotIn(self.item_id, [i["id"] for i in self.db.menu("restaurant-a", available=True)])
        self.db.set_stock("restaurant-a", self.item_id, 7, expected_stock=0)
        self.assertEqual(self.current(), 7)
        self.assertIn(self.item_id, [i["id"] for i in self.db.menu("restaurant-a", available=True)])

    def test_reject_invalid_and_cross_restaurant_edits(self):
        for value in (-1, 1.5, True, 100001, "4"):
            with self.subTest(value=value), self.assertRaises(RuleError):
                self.db.set_stock("restaurant-a", self.item_id, value)
        with self.assertRaises(RuleError):
            self.db.set_stock("restaurant-b", self.item_id, 9)
        self.assertEqual(self.current(), self.item["stock"])

    def test_reject_stale_edit(self):
        original = self.current()
        self.db.set_stock("restaurant-a", self.item_id, original + 2, expected_stock=original)
        with self.assertRaisesRegex(RuleError, "Stock changed"):
            self.db.set_stock("restaurant-a", self.item_id, 99, expected_stock=original)
        self.assertEqual(self.current(), original + 2)


if __name__ == "__main__":
    unittest.main()
