# -*- coding: utf-8 -*-
"""شاشات المرحلة الأولى: لوحة متابعة، أصناف، عملاء، صندوق وتسكير، حول."""
import datetime
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QVBoxLayout, QWidget,
)

from .. import services as svc
from ..config import (APP_NAME, DESIGNER_NAME, DESIGNER_PHONE, VERSION,
                      fmt_money, fmt_qty)
from . import widgets as W


class DashboardPage(QWidget):
    def __init__(self, con, user):
        super().__init__()
        self.con, self.user = con, user
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)
        root.addLayout(W.title("لوحة المتابعة", "صورة اليوم في نظرة واحدة"))
        cards = QHBoxLayout()
        self.c_sales = W.card("مبيعات اليوم", "0")
        self.c_profit = W.card("ربح اليوم", "0")
        self.c_cash = W.card("رصيد الصندوق", "0")
        self.c_debt = W.card("ديون العملاء", "0")
        for c in (self.c_sales, self.c_profit, self.c_cash, self.c_debt):
            cards.addWidget(c)
        root.addLayout(cards)
        root.addWidget(QLabel("أصناف تحت حد الطلب"))
        self.low_table = W.make_table(["الصنف", "المخزون", "حد الطلب"], [300, 140, 140])
        root.addWidget(self.low_table)
        self.alerts = QLabel("")
        root.addWidget(self.alerts)
        root.addStretch()

    def refresh(self):
        con = self.con
        today = svc.today()
        row = con.execute(
            "SELECT COALESCE(SUM(total),0), COALESCE(SUM(profit),0) FROM invoices"
            " WHERE type='sale' AND status='posted' AND invoice_date=?",
            (today,)).fetchone()
        self.c_sales.value_label.setText(fmt_money(row[0]))
        self.c_profit.value_label.setText(fmt_money(row[1]))
        self.c_cash.value_label.setText(fmt_money(svc.cashbox_balance(con)))
        debt = con.execute(
            "SELECT COALESCE(SUM(l.debit-l.credit),0) FROM journal_lines l"
            " JOIN accounts a ON a.id=l.account_id WHERE a.code='1050'").fetchone()[0]
        self.c_debt.value_label.setText(fmt_money(debt))
        lows = []
        for item in con.execute(
                "SELECT * FROM items WHERE active=1 AND is_service=0 AND reorder_limit>0"):
            stock = svc.item_stock(con, item["id"])
            if stock <= item["reorder_limit"]:
                lows.append((item["name"], stock, item["reorder_limit"]))
        self.low_table.setRowCount(len(lows))
        for i, (name, stock, limit) in enumerate(lows):
            W.set_row(self.low_table, i, [name, fmt_qty(stock), fmt_qty(limit)])
        problems = svc.integrity_check(con)
        if problems:
            self.alerts.setText("تنبيه سلامة: " + "، ".join(problems))
            self.alerts.setProperty("class", "bad")
        else:
            self.alerts.setText("فحص السلامة: كل القيود والأرصدة متطابقة ✓")
            self.alerts.setProperty("class", "ok")
        self.alerts.style().unpolish(self.alerts)
        self.alerts.style().polish(self.alerts)


class ItemDialog(QDialog):
    def __init__(self, con, user, parent=None):
        super().__init__(parent)
        self.con, self.user = con, user
        self.setWindowTitle("بطاقة صنف")
        self.setMinimumWidth(460)
        form = QFormLayout(self)
        self.code = QLineEdit()
        self.code.setPlaceholderText("اتركه فارغاً ليُصرف تلقائياً")
        self.name = QLineEdit()
        self.group = QComboBox()
        self.group.setEditable(True)
        for r in con.execute("SELECT name FROM item_groups ORDER BY name"):
            self.group.addItem(r[0])
        self.unit = QComboBox()
        self.unit.addItems(["قطعة", "علبة", "صندوق", "كيلو", "متر", "دستة", "لتر"])
        self.cost = W.money_input()
        self.retail = W.money_input()
        self.wholesale1 = W.money_input()
        self.opening = W.money_input()
        self.reorder = W.money_input()
        form.addRow("رقم الكود (باركود)", self.code)
        form.addRow("اسم الصنف", self.name)
        form.addRow("المجموعة", self.group)
        form.addRow("الوحدة", self.unit)
        form.addRow("سعر التكلفة", self.cost)
        form.addRow("سعر البيع قطاعي", self.retail)
        form.addRow("سعر البيع جملة", self.wholesale1)
        form.addRow("رصيد أول المدة (كمية)", self.opening)
        form.addRow("حد الطلب", self.reorder)
        btns = QHBoxLayout()
        save = W.primary_btn("حفظ الصنف")
        save.clicked.connect(self.save)
        cancel = W.ghost_btn("إلغاء")
        cancel.clicked.connect(self.reject)
        btns.addWidget(save)
        btns.addWidget(cancel)
        form.addRow(btns)

    def save(self):
        try:
            group_id = None
            gname = self.group.currentText().strip()
            if gname:
                self.con.execute("INSERT OR IGNORE INTO item_groups(name) VALUES(?)",
                                 (gname,))
                group_id = self.con.execute(
                    "SELECT id FROM item_groups WHERE name=?", (gname,)).fetchone()[0]
            warehouse = self.con.execute(
                "SELECT id FROM warehouses ORDER BY id LIMIT 1").fetchone()[0]
            svc.add_item(
                self.con, self.code.text(), self.name.text(), group_id=group_id,
                warehouse_id=warehouse, unit=self.unit.currentText(),
                cost=W.read_money(self.cost), price_retail=W.read_money(self.retail),
                price_wholesale1=W.read_money(self.wholesale1),
                reorder_limit=W.read_qty(self.reorder),
                opening_qty=W.read_qty(self.opening), user_id=self.user["id"])
            self.con.commit()
        except (svc.BusinessError, ValueError) as exc:
            self.con.rollback()
            W.show_error(self, str(exc))
            return
        self.accept()


class ItemsPage(QWidget):
    def __init__(self, con, user):
        super().__init__()
        self.con, self.user = con, user
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)
        root.addLayout(W.title("الأصناف", "بطاقة صنف بسيطة — الاسم والسعر والمخزون في نظرة واحدة"))
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("بحث بالاسم أو الكود…")
        self.search.textChanged.connect(self.refresh)
        top.addWidget(self.search, 3)
        add = W.primary_btn("إضافة صنف")
        add.clicked.connect(self.add_item)
        top.addWidget(add)
        labels = W.ghost_btn("طباعة ملصقات")
        labels.clicked.connect(self.print_labels)
        top.addWidget(labels)
        root.addLayout(top)
        self.table = W.make_table(
            ["الكود", "الصنف", "المجموعة", "المخزون", "التكلفة", "قطاعي", "جملة"],
            [120, 260, 140, 110, 110, 110, 110])
        root.addWidget(self.table)

    def add_item(self):
        dlg = ItemDialog(self.con, self.user, self)
        if dlg.exec():
            self.refresh()

    def print_labels(self):
        from .printing import print_labels
        rows = self.con.execute(
            "SELECT name,code,price_retail FROM items WHERE active=1 ORDER BY name"
        ).fetchall()
        if not rows:
            W.show_info(self, "لا توجد أصناف")
            return
        print_labels(self, [(r["name"], r["code"], r["price_retail"]) for r in rows])

    def refresh(self):
        text = self.search.text().strip()
        rows = self.con.execute(
            "SELECT i.*, g.name AS gname FROM items i"
            " LEFT JOIN item_groups g ON g.id=i.group_id"
            " WHERE i.active=1 AND (i.name LIKE ? OR i.code LIKE ?)"
            " ORDER BY i.name", (f"%{text}%", f"%{text}%")).fetchall()
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            W.set_row(self.table, i, [
                r["code"], r["name"], r["gname"] or "—",
                fmt_qty(svc.item_stock(self.con, r["id"])),
                fmt_money(r["cost_avg"]), fmt_money(r["price_retail"]),
                fmt_money(r["price_wholesale1"]) if r["price_wholesale1"] else "—"])


class PartyDialog(QDialog):
    def __init__(self, con, user, parent=None):
        super().__init__(parent)
        self.con, self.user = con, user
        self.setWindowTitle("بطاقة عميل / مورد")
        self.setMinimumWidth(440)
        form = QFormLayout(self)
        self.name = QLineEdit()
        self.kind = QComboBox()
        self.kind.addItem("عميل", "customer")
        self.kind.addItem("مورد", "supplier")
        self.kind.addItem("عميل ومورد", "both")
        self.phone = QLineEdit()
        self.sale_type = QComboBox()
        self.sale_type.addItem("قطاعي", "retail")
        self.sale_type.addItem("جملة 1", "wholesale1")
        self.sale_type.addItem("جملة 2", "wholesale2")
        self.ceiling = W.money_input()
        self.opening = W.money_input()
        self.opening_dir = QComboBox()
        self.opening_dir.addItem("عليه للمحل", 1)
        self.opening_dir.addItem("له عند المحل", -1)
        form.addRow("الاسم", self.name)
        form.addRow("النوع", self.kind)
        form.addRow("الهاتف", self.phone)
        form.addRow("نوع البيع (السعر)", self.sale_type)
        form.addRow("سقف الدين (0 = بلا سقف)", self.ceiling)
        form.addRow("رصيد أول المدة", self.opening)
        form.addRow("اتجاه الرصيد", self.opening_dir)
        btns = QHBoxLayout()
        save = W.primary_btn("حفظ")
        save.clicked.connect(self.save)
        cancel = W.ghost_btn("إلغاء")
        cancel.clicked.connect(self.reject)
        btns.addWidget(save)
        btns.addWidget(cancel)
        form.addRow(btns)

    def save(self):
        try:
            opening = W.read_money(self.opening) * self.opening_dir.currentData()
            svc.add_party(
                self.con, self.name.text(), kind=self.kind.currentData(),
                phone=self.phone.text(), sale_type=self.sale_type.currentData(),
                debt_ceiling=W.read_money(self.ceiling), opening_balance=opening,
                user_id=self.user["id"])
            self.con.commit()
        except (svc.BusinessError, ValueError) as exc:
            self.con.rollback()
            W.show_error(self, str(exc))
            return
        self.accept()


class PartiesPage(QWidget):
    def __init__(self, con, user):
        super().__init__()
        self.con, self.user = con, user
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)
        root.addLayout(W.title("العملاء والموردون", "الرصيد بالكلمات: عليه للمحل أو له عند المحل"))
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("بحث بالاسم…")
        self.search.textChanged.connect(self.refresh)
        top.addWidget(self.search, 3)
        add = W.primary_btn("إضافة")
        add.clicked.connect(self.add_party)
        top.addWidget(add)
        root.addLayout(top)
        self.table = W.make_table(["الاسم", "النوع", "الهاتف", "الرصيد"],
                                  [280, 120, 160, 260])
        root.addWidget(self.table)
        actions = QHBoxLayout()
        receive = W.primary_btn("استلام مبلغ")
        receive.clicked.connect(lambda: self.money_dialog("in"))
        pay = W.ghost_btn("صرف مبلغ")
        pay.clicked.connect(lambda: self.money_dialog("out"))
        actions.addWidget(receive)
        actions.addWidget(pay)
        actions.addStretch()
        root.addLayout(actions)

    def add_party(self):
        if PartyDialog(self.con, self.user, self).exec():
            self.refresh()

    def selected_party(self):
        row = self.table.currentRow()
        if row < 0:
            W.show_error(self, "اختر عميلاً/مورداً من الجدول أولاً")
            return None
        return self._ids[row]

    def money_dialog(self, direction):
        party_id = self.selected_party()
        if party_id is None:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("استلام مبلغ" if direction == "in" else "صرف مبلغ")
        form = QFormLayout(dlg)
        amount = W.money_input()
        notes = QLineEdit()
        form.addRow("المبلغ", amount)
        form.addRow("ملاحظات", notes)
        save = W.primary_btn("حفظ")
        form.addRow(save)

        def do_save():
            try:
                value = W.read_money(amount)
                if direction == "in":
                    svc.receive_payment(self.con, party_id, value,
                                        user_id=self.user["id"], notes=notes.text())
                else:
                    svc.pay_party(self.con, party_id, value,
                                  user_id=self.user["id"], notes=notes.text())
                self.con.commit()
            except (svc.BusinessError, ValueError) as exc:
                self.con.rollback()
                W.show_error(dlg, str(exc))
                return
            dlg.accept()
            self.refresh()

        save.clicked.connect(do_save)
        dlg.exec()

    def refresh(self):
        text = self.search.text().strip()
        rows = self.con.execute(
            "SELECT * FROM parties WHERE active=1 AND name LIKE ? ORDER BY name",
            (f"%{text}%",)).fetchall()
        self._ids = [r["id"] for r in rows]
        kinds = {"customer": "عميل", "supplier": "مورد", "both": "عميل ومورد"}
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            W.set_row(self.table, i, [
                r["name"], kinds.get(r["kind"], r["kind"]), r["phone"] or "—",
                W.balance_words(svc.party_balance(self.con, r["id"]))])


class CashboxPage(QWidget):
    def __init__(self, con, user):
        super().__init__()
        self.con, self.user = con, user
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)
        root.addLayout(W.title("الصندوق وتسكير اليوم",
                               "الفرق يُعالج عبر حساب فروقات الصندوق مع توثيق السبب"))
        cards = QHBoxLayout()
        self.c_in = W.card("مقبوضات اليوم", "0")
        self.c_out = W.card("صادر اليوم", "0")
        self.c_expected = W.card("الرصيد المتوقع في الدرج", "0")
        for c in (self.c_in, self.c_out, self.c_expected):
            cards.addWidget(c)
        root.addLayout(cards)
        form = QFormLayout()
        self.actual = W.money_input()
        self.actual.textChanged.connect(self.refresh_diff)
        self.reason = QLineEdit()
        self.reason.setPlaceholderText("سبب الفرق (إلزامي عند وجود فرق)")
        self.diff_label = QLabel("")
        form.addRow("العد الفعلي", self.actual)
        form.addRow("الفرق", self.diff_label)
        form.addRow("سبب الفرق", self.reason)
        root.addLayout(form)
        close_btn = W.primary_btn("تسكير اليوم")
        close_btn.clicked.connect(self.close_day)
        root.addWidget(close_btn)
        root.addWidget(QLabel("حركات اليوم"))
        self.table = W.make_table(["النوع", "المبلغ", "ملاحظات"], [220, 160, 320])
        root.addWidget(self.table)

    def refresh(self):
        s = svc.day_summary(self.con)
        self.c_in.value_label.setText(fmt_money(s["cash_in"]))
        self.c_out.value_label.setText(fmt_money(s["cash_out"]))
        self.c_expected.value_label.setText(fmt_money(s["expected"]))
        kinds = {"sale": "بيع", "sale_return": "ترجيع", "purchase": "شراء",
                 "payment_in": "استلام", "payment_out": "صرف", "expense": "مصروف",
                 "revenue": "إيراد", "adjust": "تسوية فرق",
                 "day_close_deposit": "إيداع تسكير"}
        rows = self.con.execute(
            "SELECT * FROM cash_moves WHERE move_date=? ORDER BY id DESC",
            (svc.today(),)).fetchall()
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            sign = "+" if r["direction"] == "in" else "−"
            W.set_row(self.table, i, [kinds.get(r["kind"], r["kind"]),
                                      f"{sign} {fmt_money(r['amount'])}",
                                      r["notes"] or "—"])
        self.refresh_diff()

    def refresh_diff(self):
        try:
            actual = W.read_money(self.actual)
        except ValueError:
            actual = 0
        expected = svc.cashbox_balance(self.con)
        diff = actual - expected
        if not self.actual.text().strip():
            self.diff_label.setText("اكتب العد الفعلي")
            cls = "hint"
        elif diff == 0:
            self.diff_label.setText("مطابق ✓")
            cls = "ok"
        elif diff > 0:
            self.diff_label.setText(f"زيادة {fmt_money(diff)}")
            cls = "warn"
        else:
            self.diff_label.setText(f"عجز {fmt_money(-diff)}")
            cls = "bad"
        self.diff_label.setProperty("class", cls)
        self.diff_label.style().unpolish(self.diff_label)
        self.diff_label.style().polish(self.diff_label)

    def close_day(self):
        try:
            actual = W.read_money(self.actual)
            result = svc.close_day(self.con, actual, self.reason.text(),
                                   user_id=self.user["id"])
            self.con.commit()
        except (svc.BusinessError, ValueError) as exc:
            self.con.rollback()
            W.show_error(self, str(exc))
            return
        diff = result["diff"]
        msg = "تم تسكير اليوم وتصفير الصندوق."
        if diff > 0:
            msg += f" الزيادة {fmt_money(diff)} سُجلت في حساب فروقات الصندوق."
        elif diff < 0:
            msg += f" العجز {fmt_money(-diff)} سُجل في حساب فروقات الصندوق."
        else:
            msg += " العد مطابق تماماً."
        W.show_info(self, msg)
        self.actual.clear()
        self.reason.clear()
        self.refresh()


class AboutPage(QWidget):
    def __init__(self, con, user):
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)
        root.addLayout(W.title("حول المنظومة"))
        info = QLabel(
            f"{APP_NAME}\nالإصدار {VERSION}\n\n"
            f"تطوير وتصميم: {DESIGNER_NAME}\n"
            f"الدعم الفني: {DESIGNER_PHONE}\n\n"
            "منظومة محاسبية ومبيعات تعمل بدون إنترنت — قيود متوازنة، "
            "أرصدة مشتقة دائماً، ونسخ احتياطي تلقائي.")
        info.setAlignment(Qt.AlignCenter)
        root.addWidget(info)
        root.addStretch()
