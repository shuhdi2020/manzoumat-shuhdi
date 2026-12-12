# -*- coding: utf-8 -*-
"""اختبارات المحرك المحاسبي — سيناريوهات بحساب يدوي مستقل."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import db as dbmod
from app import services as svc
from app.config import to_minor as M


class CoreTest(unittest.TestCase):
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

    def test_full_scenario(self):
        con, uid = self.con, self.uid
        # عميل عليه أول مدة 500
        cust = svc.add_party(con, "عبد الرحمن", opening_balance=M(500), user_id=uid)
        self.assertEqual(svc.party_balance(con, cust), M(500))
        # صنف: أول مدة 100 بتكلفة 10، قطاعي 15
        item = svc.add_item(con, "1005", "طماطم", cost=M(10), price_retail=M(15),
                            opening_qty=100_000, user_id=uid)
        self.assertEqual(svc.item_stock(con, item), 100_000)
        # شراء 50 بتكلفة 12 نقداً → متوسط مرجح (1000+600)/150 = 10.667
        supp = svc.add_party(con, "مورد الخضار", kind="supplier", user_id=uid)
        svc.post_purchase(con, [(item, 50_000, M(12))], party_id=supp,
                          paid=M(600), user_id=uid)
        avg = con.execute("SELECT cost_avg FROM items WHERE id=?", (item,)).fetchone()[0]
        self.assertAlmostEqual(avg, M(10.667), delta=2)
        self.assertEqual(svc.item_stock(con, item), 150_000)
        # بيع نقدي 10 × 15 = 150، تكلفة 106.67، ربح 43.33
        inv1, _ = svc.post_sale(con, [(item, 10_000, M(15))], paid=M(150), user_id=uid)
        row = con.execute("SELECT total,profit FROM invoices WHERE id=?", (inv1,)).fetchone()
        self.assertEqual(row["total"], M(150))
        self.assertAlmostEqual(row["profit"], M(43.333), delta=5)
        # بيع آجل 20 × 15 = 300، مدفوع 100 → دين إضافي 200
        inv2, _ = svc.post_sale(con, [(item, 20_000, M(15))], party_id=cust,
                                paid=M(100), user_id=uid)
        self.assertEqual(svc.party_balance(con, cust), M(700))
        self.assertEqual(svc.item_stock(con, item), 120_000)
        # ترجيع 5 من الفاتورة الآجلة بسعرها وتكلفتها → الدين ينقص 75
        avg_now = con.execute("SELECT cost_avg FROM items WHERE id=?", (item,)).fetchone()[0]
        svc.post_sale_return(con, [(item, 5_000, M(15), avg_now)], party_id=cust,
                             ref_invoice_id=inv2, user_id=uid)
        self.assertEqual(svc.party_balance(con, cust), M(625))
        self.assertEqual(svc.item_stock(con, item), 125_000)
        # ترجيع أكبر من المباع مرفوض
        with self.assertRaises(svc.BusinessError):
            svc.post_sale_return(con, [(item, 16_000, M(15), avg_now)],
                                 party_id=cust, ref_invoice_id=inv2, user_id=uid)
        # استلام 150 من العميل، مصروف 30
        svc.receive_payment(con, cust, M(150), user_id=uid)
        self.assertEqual(svc.party_balance(con, cust), M(475))
        svc.record_expense(con, M(30), "نقل", user_id=uid)
        # الصندوق: -600 شراء +150 +100 +150 -30 = -230؟ لا: الشراء نقدي 600 خرجت
        # المتوقع = 150+100+150-30-600 = -230 → نضيف إيراداً لتصحيح السيناريو
        svc.record_revenue(con, M(1000), "رأس مال تشغيلي", user_id=uid)
        self.assertEqual(svc.cashbox_balance(con), M(770))
        # تسكير بعجز 20 مع سبب → فروقات صندوق مدينة 20، الصندوق صفر
        result = svc.close_day(con, M(750), "فرق عدّ — يراجع غداً", user_id=uid)
        self.assertEqual(result["diff"], M(-20))
        self.assertEqual(svc.cashbox_balance(con), 0)
        diff_acc = con.execute(
            "SELECT COALESCE(SUM(l.debit-l.credit),0) FROM journal_lines l"
            " JOIN accounts a ON a.id=l.account_id WHERE a.code='5050'").fetchone()[0]
        self.assertEqual(diff_acc, M(20))
        # تسكير ثانٍ بلا حركات مرفوض، وبلا سبب مرفوض
        with self.assertRaises(svc.BusinessError):
            svc.close_day(con, 0, "محاولة ثانية", user_id=uid)
        # ميزان مراجعة متوازن وسلامة نظيفة
        rows = svc.trial_balance(con)
        self.assertEqual(sum(r["d"] for r in rows), sum(r["c"] for r in rows))
        self.assertEqual(svc.integrity_check(con), [])
        con.commit()

    def test_day_close_requires_reason(self):
        with self.assertRaises(svc.BusinessError):
            svc.close_day(self.con, 0, "", user_id=self.uid)

    def test_credit_sale_requires_party_and_ceiling(self):
        con, uid = self.con, self.uid
        item = svc.add_item(con, "2001", "سكر", cost=M(5), price_retail=M(8),
                            opening_qty=10_000, user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.post_sale(con, [(item, 1_000, M(8))], paid=0, user_id=uid)
        cust = svc.add_party(con, "زبون", debt_ceiling=M(50), user_id=uid)
        con.execute("UPDATE settings SET value='block' WHERE key='debt_ceiling_mode'")
        with self.assertRaises(svc.BusinessError):
            svc.post_sale(con, [(item, 10_000, M(8))], party_id=cust, paid=0, user_id=uid)

    def test_duplicate_barcode_and_alternate(self):
        con, uid = self.con, self.uid
        item = svc.add_item(con, "3001", "زبادي", cost=M(2), price_retail=M(3),
                            opening_qty=100_000, user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.add_item(con, "3001", "زبادي آخر", user_id=uid)
        svc.add_item_barcode(con, item, "3002", "قطعة", 1000, M(3))
        svc.add_item_barcode(con, item, "*3001", "صندوق", 24_000, M(60))
        found = svc.find_by_barcode(con, "3002")
        self.assertEqual(found[0]["id"], item)
        found_box = svc.find_by_barcode(con, "*3001")
        self.assertEqual(found_box[1], 24_000)
        # بيع صندوق واحد = 24 وحدة من المخزون
        svc.post_sale(con, [(item, 24_000, M(2.5))], paid=M(60), user_id=uid)
        self.assertEqual(svc.item_stock(con, item), 76_000)

    def test_negative_sale_blocked_by_default(self):
        con, uid = self.con, self.uid
        item = svc.add_item(con, "4001", "حليب", cost=M(4), price_retail=M(6),
                            opening_qty=0, user_id=uid)
        with self.assertRaises(svc.BusinessError):
            svc.post_sale(con, [(item, 1_000, M(6))], paid=M(6), user_id=uid)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class Phase2Phase3Test(CoreTest):
    def test_purchases_expenses_reports(self):
        con, uid = self.con, self.uid
        svc.record_revenue(con, M(100000), "رأس مال", user_id=uid)
        supp = svc.add_party(con, "مورد", kind="supplier", user_id=uid)
        item = svc.add_item(con, "5001", "زيت", cost=M(100), price_retail=M(150),
                            user_id=uid)
        svc.post_purchase(con, [(item, 100_000, M(100))], party_id=supp,
                          paid=M(4000), user_id=uid)
        self.assertEqual(svc.party_balance(con, supp), M(-6000))
        svc.post_purchase_return(con, [(item, 10_000, M(100))], party_id=supp,
                                 user_id=uid)
        self.assertEqual(svc.party_balance(con, supp), M(-5000))
        self.assertEqual(svc.item_stock(con, item), 90_000)
        svc.record_damaged(con, item, 5_000, "انتهت الصلاحية", user_id=uid)
        self.assertEqual(svc.item_stock(con, item), 85_000)
        svc.stock_adjust(con, item, 80_000, "جرد شهري", user_id=uid)
        self.assertEqual(svc.item_stock(con, item), 80_000)
        svc.post_sale(con, [(item, 20_000, M(150))], paid=M(3000), user_id=uid)
        svc.record_expense(con, M(500), "إيجار", user_id=uid)
        inc = svc.income_statement(con)
        self.assertEqual(inc["net_sales"], M(3000))
        self.assertEqual(inc["cogs"], M(2000))
        bs = svc.balance_sheet(con)
        self.assertEqual(bs["total_assets"],
                         bs["total_liabilities"] + bs["total_equity"])
        rows = svc.trial_balance(con)
        self.assertEqual(sum(r["d"] for r in rows), sum(r["c"] for r in rows))
        self.assertEqual(svc.integrity_check(con), [])
        con.commit()

    def test_assets_payroll(self):
        con, uid = self.con, self.uid
        svc.record_revenue(con, M(50000), "رأس مال", user_id=uid)
        svc.add_fixed_asset(con, "ثلاجة عرض", M(12000), life_months=60, user_id=uid)
        dep = svc.monthly_depreciation(con, user_id=uid)
        self.assertEqual(dep, M(200))
        con.execute("INSERT INTO employees(name,salary) VALUES('عامل',?)", (M(3000),))
        total = svc.run_payroll(con, "2026-12", user_id=uid)
        self.assertEqual(total, M(3000))
        with self.assertRaises(svc.BusinessError):
            svc.run_payroll(con, "2026-12", user_id=uid)
        bs = svc.balance_sheet(con)
        self.assertEqual(bs["total_assets"],
                         bs["total_liabilities"] + bs["total_equity"])
        con.commit()


class InvoiceLineEditTest(unittest.TestCase):
    def test_plus_minus_and_delete_line(self):
        lines = [{"name": "meat", "qty": 2000, "unit_price": M(600)},
                 {"name": "سكر", "qty": 1000, "unit_price": M(100)}]
        self.assertEqual(svc.adjust_line_qty(lines, 0, 1000), 3000)
        self.assertEqual(svc.adjust_line_qty(lines, 0, -1000), 2000)
        self.assertEqual(svc.adjust_line_qty(lines, 0, -1000), 1000)
        # الناقص عند 1 لا يحذف ولا ينقص عن 1
        self.assertEqual(svc.adjust_line_qty(lines, 0, -1000), 1000)
        self.assertEqual(len(lines), 2)
        removed = svc.delete_invoice_line(lines, 0)
        self.assertEqual(removed["name"], "meat")
        self.assertEqual([l["name"] for l in lines], ["سكر"])
        self.assertIsNone(svc.delete_invoice_line(lines, 5))
        self.assertIsNone(svc.adjust_line_qty(lines, 5, 1000))
