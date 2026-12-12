# -*- coding: utf-8 -*-
"""اختبارات التعديل/الحذف/التعطيل — حفظ صريح وحماية التاريخ المحاسبي."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import db as dbmod
from app import services as svc
from app.config import to_minor as M


class EditDeleteTest(unittest.TestCase):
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

    def test_update_item_and_duplicate_code_rejected(self):
        con, uid = self.con, self.uid
        meat = svc.add_item(con, "1001", "meat", cost=M(500),
                            price_retail=M(600), price_wholesale1=M(550),
                            user_id=uid)
        svc.add_item(con, "1002", "سكر", user_id=uid)
        svc.update_item(con, meat, "1001", "لحم بقري", unit="كيلو",
                        cost=M(520), price_retail=M(650),
                        price_wholesale1=M(600), price_wholesale2=M(580),
                        reorder_limit=5_000, expiry_date="2026-12-31",
                        alt_barcodes=["MEAT-ALT"], user_id=uid)
        row = con.execute("SELECT * FROM items WHERE id=?", (meat,)).fetchone()
        self.assertEqual(row["name"], "لحم بقري")
        self.assertEqual(row["price_retail"], M(650))
        self.assertEqual(row["price_wholesale2"], M(580))
        self.assertEqual(svc.find_by_barcode(con, "MEAT-ALT")[0]["id"], meat)
        with self.assertRaises(svc.BusinessError):
            svc.update_item(con, meat, "1002", "لحم", user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.update_item(con, meat, "1001", "لحم",
                            alt_barcodes=["1002"], user_id=uid)
        audit = con.execute(
            "SELECT COUNT(*) FROM audit_log WHERE action='تعديل صنف'"
        ).fetchone()[0]
        self.assertEqual(audit, 1)

    def test_cost_locked_with_stock(self):
        con, uid = self.con, self.uid
        item = svc.add_item(con, "2001", "زيت", cost=M(100),
                            opening_qty=10_000, user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.update_item(con, item, "2001", "زيت", cost=M(90), user_id=uid)
        # تعديل السعر مسموح دائماً
        svc.update_item(con, item, "2001", "زيت", cost=M(100),
                        price_retail=M(150), user_id=uid)

    def test_delete_item_without_movements(self):
        con, uid = self.con, self.uid
        item = svc.add_item(con, "3001", "صنف غلط", user_id=uid)
        svc.add_item_barcode(con, item, "3001-ALT")
        self.assertEqual(svc.delete_or_deactivate_item(con, item, uid), "deleted")
        self.assertIsNone(con.execute(
            "SELECT 1 FROM items WHERE id=?", (item,)).fetchone())

    def test_deactivate_item_with_movements_hides_from_sale(self):
        con, uid = self.con, self.uid
        item = svc.add_item(con, "4001", "حليب", cost=M(10),
                            price_retail=M(15), opening_qty=20_000, user_id=uid)
        svc.post_sale(con, [(item, 1_000, M(15))], paid=M(15), user_id=uid)
        self.assertEqual(
            svc.delete_or_deactivate_item(con, item, uid), "deactivated")
        self.assertIsNone(svc.find_by_barcode(con, "4001"))
        # التاريخ باقٍ: الفاتورة والمخزون كما هما
        self.assertEqual(svc.item_stock(con, item), 19_000)
        svc.reactivate_item(con, item, uid)
        self.assertIsNotNone(svc.find_by_barcode(con, "4001"))

    def test_update_and_deactivate_party_with_balance(self):
        con, uid = self.con, self.uid
        cust = svc.add_party(con, "زبون", opening_balance=M(300), user_id=uid)
        svc.update_party(con, cust, "زبون النور", phone="0900000000",
                         area="أم درمان", sale_type="wholesale1",
                         debt_ceiling=M(1000), user_id=uid)
        row = con.execute("SELECT * FROM parties WHERE id=?", (cust,)).fetchone()
        self.assertEqual(row["name"], "زبون النور")
        self.assertEqual(row["area"], "أم درمان")
        self.assertEqual(svc.party_balance(con, cust), M(300))
        self.assertEqual(
            svc.delete_or_deactivate_party(con, cust, uid), "deactivated")
        self.assertEqual(svc.party_balance(con, cust), M(300))
        svc.reactivate_party(con, cust, uid)
        self.assertEqual(con.execute(
            "SELECT active FROM parties WHERE id=?", (cust,)).fetchone()[0], 1)

    def test_delete_party_without_movements(self):
        con, uid = self.con, self.uid
        party = svc.add_party(con, "اسم غلط", user_id=uid)
        self.assertEqual(
            svc.delete_or_deactivate_party(con, party, uid), "deleted")

    def test_user_protections(self):
        con, uid = self.con, self.uid
        cashier = svc.create_user(con, "كاشير", "5678", "cashier", user_id=uid)
        # لا تعطيل للنفس ولا لآخر مدير ولا تخفيض دوره
        with self.assertRaises(svc.BusinessError):
            svc.set_user_active(con, uid, False, actor_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.set_user_active(con, uid, False, actor_id=cashier)
        with self.assertRaises(svc.BusinessError):
            svc.update_user_role(con, uid, "cashier", actor_id=cashier)
        # تعديل دور وإعادة كلمة سر وتعطيل/تفعيل للكاشير
        svc.update_user_role(con, cashier, "accountant", actor_id=uid)
        svc.reset_user_password(con, cashier, "9999", actor_id=uid)
        self.assertEqual(
            svc.authenticate(con, "كاشير", "9999")["role"], "accountant")
        svc.set_user_active(con, cashier, False, actor_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.authenticate(con, "كاشير", "9999")
        svc.set_user_active(con, cashier, True, actor_id=uid)
        self.assertIsNotNone(svc.authenticate(con, "كاشير", "9999"))

    def test_reverse_expense_once(self):
        con, uid = self.con, self.uid
        svc.record_revenue(con, M(1000), "رأس مال", user_id=uid)
        svc.record_expense(con, M(200), "نقل بالغلط", user_id=uid)
        move_id = con.execute(
            "SELECT id FROM cash_moves WHERE kind='expense'").fetchone()[0]
        self.assertEqual(svc.cashbox_balance(con), M(800))
        with self.assertRaises(svc.BusinessError):
            svc.reverse_expense_revenue(con, move_id, "", user_id=uid)
        svc.reverse_expense_revenue(con, move_id, "سُجل مرتين", user_id=uid)
        self.assertEqual(svc.cashbox_balance(con), M(1000))
        with self.assertRaises(svc.BusinessError):
            svc.reverse_expense_revenue(con, move_id, "مرة أخرى", user_id=uid)
        self.assertEqual(svc.integrity_check(con), [])

    def test_edit_expense_reversal_and_corrected(self):
        con, uid = self.con, self.uid
        svc.record_revenue(con, M(1000), "رأس مال", user_id=uid)
        move_id = svc.record_expense(con, M(200), "نقل", user_id=uid)
        self.assertEqual(svc.cashbox_balance(con), M(800))
        new_id = svc.edit_expense_revenue(
            con, move_id, M(150), "نقل بضاعة", svc.today(), user_id=uid)
        # الصندوق والتقارير بالمبلغ المصحح، والأصل والعكسي باقيان
        self.assertEqual(svc.cashbox_balance(con), M(850))
        self.assertEqual(svc.expense_revenue_status(con, move_id), "مصححة")
        self.assertEqual(svc.expense_revenue_status(con, new_id), "")
        kinds = [r[0] for r in con.execute(
            "SELECT kind FROM cash_moves ORDER BY id")]
        self.assertEqual(kinds, ["revenue", "expense", "reversal", "expense"])
        exp = con.execute(
            "SELECT COALESCE(SUM(l.debit-l.credit),0) FROM journal_lines l"
            " JOIN accounts a ON a.id=l.account_id WHERE a.code='5020'"
        ).fetchone()[0]
        self.assertEqual(exp, M(150))
        audit = con.execute(
            "SELECT details FROM audit_log WHERE action='تعديل حركة'"
            " AND entity_id=?", (move_id,)).fetchone()[0]
        self.assertIn("قبل:", audit)
        self.assertIn("بعد:", audit)
        # لا تعديل ولا حذف مرة ثانية للأصل المصحح
        with self.assertRaises(svc.BusinessError):
            svc.edit_expense_revenue(con, move_id, M(100), "نقل",
                                     svc.today(), user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.delete_expense_revenue(con, move_id, "حذف", user_id=uid)
        self.assertEqual(svc.integrity_check(con), [])

    def test_delete_revenue_once_with_reason(self):
        con, uid = self.con, self.uid
        move_id = svc.record_revenue(con, M(300), "إيراد بالغلط", user_id=uid)
        self.assertEqual(svc.cashbox_balance(con), M(300))
        with self.assertRaises(svc.BusinessError):
            svc.delete_expense_revenue(con, move_id, "  ", user_id=uid)
        svc.delete_expense_revenue(con, move_id, "سُجل مرتين", user_id=uid)
        self.assertEqual(svc.cashbox_balance(con), 0)
        self.assertEqual(svc.expense_revenue_status(con, move_id), "ملغاة")
        # الأصل باقٍ في السجل
        self.assertIsNotNone(con.execute(
            "SELECT 1 FROM cash_moves WHERE id=?", (move_id,)).fetchone())
        with self.assertRaises(svc.BusinessError):
            svc.delete_expense_revenue(con, move_id, "مرة أخرى", user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.edit_expense_revenue(con, move_id, M(200), "إيراد",
                                     svc.today(), user_id=uid)
        self.assertEqual(svc.integrity_check(con), [])

    def test_sale_move_not_editable_here(self):
        con, uid = self.con, self.uid
        item = svc.add_item(con, "3001", "سكر", cost=M(10),
                            price_retail=M(15), opening_qty=10_000, user_id=uid)
        svc.post_sale(con, [(item, 1_000, M(15))], paid=M(15), user_id=uid)
        move_id = con.execute(
            "SELECT id FROM cash_moves WHERE kind='sale'").fetchone()[0]
        with self.assertRaises(svc.BusinessError):
            svc.edit_expense_revenue(con, move_id, M(10), "بيع",
                                     svc.today(), user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.delete_expense_revenue(con, move_id, "حذف", user_id=uid)

    def test_locked_day_and_period_block_edit_delete(self):
        con, uid = self.con, self.uid
        svc.record_revenue(con, M(1000), "رأس مال", user_id=uid)
        move_id = svc.record_expense(con, M(200), "إيجار", user_id=uid)
        svc.close_day(con, M(800), "عد مطابق", user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.edit_expense_revenue(con, move_id, M(150), "إيجار",
                                     svc.today(), user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.delete_expense_revenue(con, move_id, "حذف", user_id=uid)
        # فترة مقفلة أيضاً
        con2_move = svc.record_expense(con, M(50), "كهرباء",
                                       move_date="2026-01-15", user_id=uid)
        svc.close_period(con, "2026-01-31", user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.delete_expense_revenue(con, con2_move, "حذف", user_id=uid)

    def test_update_user_name_role_password(self):
        con, uid = self.con, self.uid
        cashier = svc.create_user(con, "كاشير1", "1111", "cashier", user_id=uid)
        svc.create_user(con, "محاسب1", "2222", "accountant", user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.update_user(con, cashier, "محاسب1", "cashier", actor_id=uid)
        svc.update_user(con, cashier, "كاشير المحل", "store",
                        new_password="9999", actor_id=uid)
        row = con.execute("SELECT username,role FROM users WHERE id=?",
                          (cashier,)).fetchone()
        self.assertEqual((row["username"], row["role"]), ("كاشير المحل", "store"))
        self.assertIsNotNone(svc.authenticate(con, "كاشير المحل", "9999"))
        actions = [r[0] for r in con.execute(
            "SELECT action FROM audit_log WHERE entity='user' AND entity_id=?"
            " ORDER BY id", (cashier,))]
        self.assertIn("تعديل اسم مستخدم", actions)
        self.assertIn("تعديل دور مستخدم", actions)
        self.assertIn("إعادة تعيين كلمة سر", actions)
        # كلمة السر لا تُسجل في التدقيق
        details = " ".join(r[0] or "" for r in con.execute(
            "SELECT details FROM audit_log WHERE entity='user' AND entity_id=?",
            (cashier,)))
        self.assertNotIn("9999", details)

    def test_delete_user_no_history_and_with_history(self):
        con, uid = self.con, self.uid
        fresh = svc.create_user(con, "جديد", "1111", "cashier", user_id=uid)
        svc.delete_user(con, fresh, actor_id=uid)
        self.assertIsNone(con.execute(
            "SELECT 1 FROM users WHERE id=?", (fresh,)).fetchone())
        # مستخدم له تاريخ: قام بحركة
        worker = svc.create_user(con, "عامل", "1111", "cashier", user_id=uid)
        svc.record_expense(con, M(10), "نقل", user_id=worker)
        with self.assertRaises(svc.BusinessError):
            svc.delete_user(con, worker, actor_id=uid)
        # التعطيل هو البديل ويعمل
        svc.set_user_active(con, worker, False, actor_id=uid)
        self.assertEqual(con.execute(
            "SELECT active FROM users WHERE id=?", (worker,)).fetchone()[0], 0)

    def test_user_self_and_last_manager_protection(self):
        con, uid = self.con, self.uid
        with self.assertRaises(svc.BusinessError):
            svc.delete_user(con, uid, actor_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.set_user_active(con, uid, False, actor_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.update_user(con, uid, "مدير", "cashier", actor_id=uid)
        # مدير آخر يحاول حذف/تعطيل/تخفيض آخر مدير نشط وحيد
        other = svc.create_user(con, "مساعد", "1111", "cashier", user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.delete_user(con, uid, actor_id=other)
        with self.assertRaises(svc.BusinessError):
            svc.set_user_active(con, uid, False, actor_id=other)
        with self.assertRaises(svc.BusinessError):
            svc.update_user(con, uid, "مدير", "store", actor_id=other)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class InlineLineEditTest(unittest.TestCase):
    def test_recalculation_and_override_notes(self):
        # سطر meat: كمية 1 × 600 ثم تعديل داخل الخلية إلى 3 × 650
        self.assertEqual(svc.invoice_line_total(1_000, M(600)), M(600))
        self.assertEqual(svc.invoice_line_total(3_000, M(650)), M(1950))
        lines = [{"name": "meat", "qty": 3_000, "unit_price": M(650),
                  "orig_price": M(600)}]
        notes = svc.price_override_notes(lines)
        self.assertIn("تعديل سعر: meat من 600 إلى 650", notes)
        lines[0]["unit_price"] = M(600)
        self.assertEqual(svc.price_override_notes(lines), "")
