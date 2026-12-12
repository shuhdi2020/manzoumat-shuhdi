# -*- coding: utf-8 -*-
"""اختبارات إضافة كمية لصنف موجود — قيد مزدوج لكل مصدر."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import db as dbmod
from app import services as svc
from app.config import to_minor as M


class AddQuantityTest(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.con = dbmod.connect(self.path)
        dbmod.init_db(self.con)
        self.uid = svc.create_user(self.con, "مدير", "1234", "manager")
        self.con.commit()

    def tearDown(self):
        self.con.close()
        os.unlink(self.path)

    def assert_balanced(self):
        rows = svc.trial_balance(self.con)
        self.assertEqual(sum(r["d"] for r in rows), sum(r["c"] for r in rows))
        self.assertEqual(svc.integrity_check(self.con), [])

    def test_opening_quantity_stock_avg_and_balance(self):
        con, uid = self.con, self.uid
        meat = svc.add_item(con, "1001", "meat", cost=M(500),
                            price_retail=M(600), opening_qty=10_000,
                            user_id=uid)
        result = svc.add_quantity(con, meat, 10_000, M(700), "opening",
                                  user_id=uid)
        self.assertEqual(result["stock"], 20_000)
        self.assertEqual(svc.item_stock(con, meat), 20_000)
        self.assertEqual(result["cost_avg"], M(600))
        self.assertEqual(svc.account_balance(con, "1040"), M(12_000))
        self.assertEqual(svc.account_balance(con, "3020"), -M(12_000))
        self.assertTrue(con.execute(
            "SELECT 1 FROM stock_moves WHERE item_id=? AND doc_type='add_qty_opening'",
            (meat,)).fetchone())
        self.assertTrue(con.execute(
            "SELECT 1 FROM audit_log WHERE action='إضافة كمية' AND entity_id=?",
            (meat,)).fetchone())
        self.assert_balanced()

    def test_cash_purchase_reduces_cashbox(self):
        con, uid = self.con, self.uid
        svc.record_revenue(con, M(100_000), "رأس مال تشغيلي", user_id=uid)
        item = svc.add_item(con, "1001", "meat", cost=M(500), user_id=uid)
        svc.add_quantity(con, item, 20_000, M(500), "cash", user_id=uid)
        self.assertEqual(svc.item_stock(con, item), 20_000)
        self.assertEqual(svc.cashbox_balance(con), M(90_000))
        self.assertEqual(svc.account_balance(con, "1010"), M(90_000))
        self.assertEqual(svc.account_balance(con, "1040"), M(10_000))
        self.assert_balanced()

    def test_credit_purchase_increases_supplier_debt(self):
        con, uid = self.con, self.uid
        supplier = svc.add_party(con, "مورد اللحوم", kind="supplier",
                                 user_id=uid)
        item = svc.add_item(con, "1001", "meat", cost=M(500), user_id=uid)
        svc.add_quantity(con, item, 20_000, M(500), "credit",
                         party_id=supplier, user_id=uid)
        self.assertEqual(svc.item_stock(con, item), 20_000)
        # سالب: له عند المحل (ذمة مورد)
        self.assertEqual(svc.party_balance(con, supplier), -M(10_000))
        self.assertEqual(svc.account_balance(con, "2010"), -M(10_000))
        self.assertEqual(svc.cashbox_balance(con), 0)
        self.assert_balanced()

    def test_rejects_invalid_quantity_cost_and_credit_without_supplier(self):
        con, uid = self.con, self.uid
        item = svc.add_item(con, "1001", "meat", cost=M(500), user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.add_quantity(con, item, 0, M(500), "opening", user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.add_quantity(con, item, -5_000, M(500), "opening", user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.add_quantity(con, item, 5_000, -1, "opening", user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.add_quantity(con, item, 5_000, M(500), "credit", user_id=uid)
        self.assertEqual(svc.item_stock(con, item), 0)
        self.assert_balanced()

    def test_new_item_with_opening_quantity(self):
        con, uid = self.con, self.uid
        item = svc.add_item(con, "1001", "meat", cost=M(500),
                            price_retail=M(600), opening_qty=20_000,
                            user_id=uid)
        self.assertEqual(svc.item_stock(con, item), 20_000)
        self.assertEqual(svc.account_balance(con, "1040"), M(10_000))
        self.assertEqual(svc.account_balance(con, "3020"), -M(10_000))
        self.assert_balanced()


if __name__ == "__main__":
    unittest.main()
