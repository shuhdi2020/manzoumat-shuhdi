# -*- coding: utf-8 -*-
"""شاشات المرحلة الأولى: لوحة متابعة، أصناف، عملاء، صندوق وتسكير، حول."""
import datetime
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QPushButton,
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
        root.addWidget(QLabel("⚠ أصناف قربت تنتهي صلاحيتها (30 يوم)"))
        self.expiry_table = W.make_table(
            ["الصنف", "المخزون", "انتهاء الصلاحية", "المتبقي"], [300, 120, 160, 140])
        root.addWidget(self.expiry_table)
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
        import datetime as _dt
        soon = []
        for item in con.execute(
                "SELECT * FROM items WHERE active=1 AND expiry_date IS NOT NULL"
                " AND expiry_date<>'' ORDER BY expiry_date"):
            try:
                exp = _dt.date.fromisoformat(item["expiry_date"])
            except ValueError:
                continue
            left = (exp - _dt.date.today()).days
            if left <= 30:
                stock = svc.item_stock(con, item["id"])
                if stock > 0:
                    soon.append((item["name"], stock, item["expiry_date"],
                                 "منتهية!" if left < 0 else f"{left} يوم"))
        self.expiry_table.setRowCount(len(soon))
        for i, (name, stock, exp, left) in enumerate(soon):
            W.set_row(self.expiry_table, i, [name, fmt_qty(stock), exp, left])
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
        self.expiry = QLineEdit()
        self.expiry.setPlaceholderText("2026-12-31 (اختياري)")
        form.addRow("انتهاء الصلاحية", self.expiry)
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
                expiry_date=self.expiry.text().strip() or None,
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
            self.diff_label.setText("—")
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


class PurchasesPage(QWidget):
    """مشتريات وترجيعها — إنشاء صنف من كود مجهول أثناء الشراء."""
    def __init__(self, con, user):
        super().__init__()
        self.con, self.user = con, user
        self.lines = []
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)
        root.addLayout(W.title("المشتريات", "امسح الباركود أو ابحث — الكود المجهول ينشئ صنفاً جديداً"))
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("باركود / كود / اسم الصنف…")
        self.search.setProperty("enter_executes", True)
        self.search.returnPressed.connect(self.on_search)
        top.addWidget(self.search, 3)
        self.supplier = QComboBox()
        top.addWidget(self.supplier, 2)
        self.mode = QComboBox()
        self.mode.addItem("فاتورة شراء", "purchase")
        self.mode.addItem("ترجيع مشتريات", "purchase_return")
        top.addWidget(self.mode)
        root.addLayout(top)
        body = QHBoxLayout()
        self.table = W.make_table(["الصنف", "الكمية", "تكلفة الوحدة", "القيمة", ""],
                                  [260, 110, 140, 130, 60])
        self.table.cellClicked.connect(
            lambda r, c: (self.lines.pop(r), self.refresh_table()) if c == 4 and r < len(self.lines) else None)
        body.addWidget(self.table, 3)
        side = QVBoxLayout()
        side.setSpacing(10)
        self.total_label = QLabel("0")
        self.total_label.setProperty("class", "total")
        self.total_label.setAlignment(Qt.AlignCenter)
        side.addWidget(QLabel("الإجمالي"))
        side.addWidget(self.total_label)
        side.addWidget(QLabel("مصروفات على الشراء (نقل وغيره)"))
        self.extra = W.money_input()
        side.addWidget(self.extra)
        side.addWidget(QLabel("المدفوع"))
        self.paid = W.money_input()
        side.addWidget(self.paid)
        post = W.primary_btn("ترحيل")
        post.clicked.connect(self.post)
        side.addWidget(post)
        clear = W.ghost_btn("مسح الكل")
        clear.clicked.connect(self.clear)
        side.addWidget(clear)
        side.addStretch()
        body.addLayout(side, 1)
        root.addLayout(body)
        self.refresh_suppliers()

    def refresh_suppliers(self):
        self.supplier.clear()
        self.supplier.addItem("بدون مورد (نقدي)", None)
        for r in self.con.execute(
                "SELECT id,name FROM parties WHERE active=1 AND kind IN ('supplier','both')"
                " ORDER BY name"):
            self.supplier.addItem(r["name"], r["id"])

    def on_search(self):
        text = self.search.text().strip()
        if not text:
            return
        found = svc.find_by_barcode(self.con, text)
        if found:
            item = found[0]
            self.ask_qty_cost(item)
            self.search.clear()
            return
        rows = self.con.execute(
            "SELECT * FROM items WHERE active=1 AND name LIKE ? LIMIT 1",
            (f"%{text}%",)).fetchone()
        if rows:
            self.ask_qty_cost(rows)
            self.search.clear()
            return
        if W.confirm(self, f"الكود «{text}» غير موجود. تنشئ صنفاً جديداً بهذا الكود؟"):
            dlg = ItemDialog(self.con, self.user, self)
            dlg.code.setText(text)
            if dlg.exec():
                item = self.con.execute("SELECT * FROM items WHERE code=?",
                                        (text,)).fetchone()
                if item:
                    self.ask_qty_cost(item)
        self.search.clear()

    def ask_qty_cost(self, item):
        dlg = QDialog(self)
        dlg.setWindowTitle(item["name"])
        form = QFormLayout(dlg)
        qty = W.money_input("1")
        cost = W.money_input()
        cost.setText(str(item["cost_avg"] // 1000) if item["cost_avg"] else "")
        form.addRow("الكمية", qty)
        form.addRow("تكلفة الوحدة", cost)
        save = W.primary_btn("إضافة")
        form.addRow(save)

        def do():
            try:
                q, c = W.read_qty(qty), W.read_money(cost)
            except ValueError:
                W.show_error(dlg, "أرقام غير صحيحة")
                return
            self.lines.append({"item_id": item["id"], "name": item["name"],
                               "qty": q, "unit_cost": c})
            self.refresh_table()
            dlg.accept()
        save.clicked.connect(do)
        dlg.exec()

    def refresh_table(self):
        self.table.setRowCount(len(self.lines))
        total = 0
        for i, l in enumerate(self.lines):
            value = round(l["qty"] * l["unit_cost"] / 1000)
            total += value
            W.set_row(self.table, i, [l["name"], fmt_qty(l["qty"]),
                                      fmt_money(l["unit_cost"]), fmt_money(value), "✗"])
        self.total_label.setText(fmt_money(total))

    def clear(self):
        self.lines = []
        self.paid.clear()
        self.extra.clear()
        self.refresh_table()

    def post(self):
        if not self.lines:
            W.show_error(self, "الفاتورة فارغة")
            return
        try:
            paid = W.read_money(self.paid)
            lines = [(l["item_id"], l["qty"], l["unit_cost"]) for l in self.lines]
            if self.mode.currentData() == "purchase":
                _, number = svc.post_purchase(
                    self.con, lines, party_id=self.supplier.currentData(), paid=paid,
                    extra_cost=W.read_money(self.extra), user_id=self.user["id"])
            else:
                _, number = svc.post_purchase_return(
                    self.con, lines, party_id=self.supplier.currentData(),
                    received_back=paid, user_id=self.user["id"])
            self.con.commit()
        except (svc.BusinessError, ValueError) as exc:
            self.con.rollback()
            W.show_error(self, str(exc))
            return
        W.show_info(self, f"تم الترحيل — {number}")
        self.clear()


class ExpensesPage(QWidget):
    def __init__(self, con, user):
        super().__init__()
        self.con, self.user = con, user
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)
        root.addLayout(W.title("المصروفات والإيرادات"))
        form = QFormLayout()
        self.kind = QComboBox()
        self.kind.addItem("مصروف", "expense")
        self.kind.addItem("إيراد آخر", "revenue")
        self.amount = W.money_input()
        self.memo = QLineEdit()
        self.memo.setPlaceholderText("إيجار، كهرباء، نقل…")
        form.addRow("النوع", self.kind)
        form.addRow("المبلغ", self.amount)
        form.addRow("البيان", self.memo)
        root.addLayout(form)
        save = W.primary_btn("تسجيل")
        save.clicked.connect(self.save)
        root.addWidget(save)
        root.addWidget(QLabel("حركات الصندوق اليوم"))
        self.table = W.make_table(["النوع", "المبلغ", "البيان"], [220, 160, 340])
        root.addWidget(self.table)

    def save(self):
        try:
            amount = W.read_money(self.amount)
            if self.kind.currentData() == "expense":
                svc.record_expense(self.con, amount, self.memo.text() or "مصروف",
                                   user_id=self.user["id"])
            else:
                svc.record_revenue(self.con, amount, self.memo.text() or "إيراد",
                                   user_id=self.user["id"])
            self.con.commit()
        except (svc.BusinessError, ValueError) as exc:
            self.con.rollback()
            W.show_error(self, str(exc))
            return
        self.amount.clear()
        self.memo.clear()
        self.refresh()

    def refresh(self):
        rows = self.con.execute(
            "SELECT * FROM cash_moves WHERE move_date=? ORDER BY id DESC",
            (svc.today(),)).fetchall()
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            sign = "+" if r["direction"] == "in" else "−"
            W.set_row(self.table, i, [r["kind"], f"{sign} {fmt_money(r['amount'])}",
                                      r["notes"] or "—"])


class ReportsPage(QWidget):
    def __init__(self, con, user):
        super().__init__()
        self.con, self.user = con, user
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)
        root.addLayout(W.title("التقارير", "أرقام من القيود مباشرة — لا تحديث يدوي"))
        top = QHBoxLayout()
        self.report = QComboBox()
        for label, key in [("مبيعات الفترة", "sales"), ("ربح الأصناف", "items"),
                           ("الديون", "debts"), ("ميزان المراجعة", "trial"),
                           ("قائمة الدخل", "income"), ("الميزانية", "balance")]:
            self.report.addItem(label, key)
        top.addWidget(self.report, 2)
        self.date_from = QLineEdit(svc.today()[:8] + "01")
        self.date_to = QLineEdit(svc.today())
        top.addWidget(QLabel("من"))
        top.addWidget(self.date_from)
        top.addWidget(QLabel("إلى"))
        top.addWidget(self.date_to)
        show = W.primary_btn("عرض")
        show.clicked.connect(self.refresh)
        top.addWidget(show)
        root.addLayout(top)
        self.table = W.make_table(["", "", "", ""], [320, 180, 180, 180])
        root.addWidget(self.table)

    def _fill(self, headers, rows):
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            W.set_row(self.table, i, row)

    def refresh(self):
        con, key = self.con, self.report.currentData()
        dfrom, dto = self.date_from.text().strip(), self.date_to.text().strip()
        if key == "sales":
            rows = [(r["invoice_date"], r["n"], fmt_money(r["total"]),
                     fmt_money(r["profit"]))
                    for r in svc.sales_report(con, dfrom, dto)]
            self._fill(["التاريخ", "عدد الفواتير", "المبيعات", "الربح"], rows)
        elif key == "items":
            rows = [(r["name"], fmt_qty(r["qty"]), fmt_money(r["sales"]),
                     fmt_money(r["sales"] - r["cost"]))
                    for r in svc.item_profit_report(con, dfrom, dto)]
            self._fill(["الصنف", "الكمية المباعة", "المبيعات", "الربح"], rows)
        elif key == "debts":
            kinds = {"customer": "عميل", "supplier": "مورد", "both": "عميل ومورد"}
            rows = [(name, kinds.get(kind, kind), W.balance_words(bal))
                    for name, kind, bal in svc.debtors_report(con)]
            self._fill(["الاسم", "النوع", "الرصيد"], rows)
        elif key == "trial":
            rows = [(r["code"], r["name"], fmt_money(r["d"]), fmt_money(r["c"]))
                    for r in svc.trial_balance(con) if r["d"] or r["c"]]
            self._fill(["الكود", "الحساب", "مدين", "دائن"], rows)
        elif key == "income":
            inc = svc.income_statement(con, dfrom, dto)
            names = {"5020": "المصروفات", "5030": "خصم مسموح به",
                     "5040": "تالف ومنتهي", "5050": "فروقات الصندوق",
                     "5060": "المرتبات", "5070": "الإهلاك"}
            rows = [("المبيعات", fmt_money(inc["sales"])),
                    ("مردودات المبيعات", fmt_money(inc["returns"])),
                    ("صافي المبيعات", fmt_money(inc["net_sales"])),
                    ("تكلفة البضاعة المباعة", fmt_money(inc["cogs"])),
                    ("مجمل الربح", fmt_money(inc["gross"]))]
            rows += [(names[c], fmt_money(v)) for c, v in inc["expenses"].items() if v]
            rows += [("إيرادات أخرى", fmt_money(inc["other_income"])),
                     ("صافي الربح", fmt_money(inc["net"]))]
            self._fill(["البند", "المبلغ"], rows)
        elif key == "balance":
            bs = svc.balance_sheet(con)
            names = {"1010": "الصندوق", "1020": "الخزينة", "1030": "المصرف",
                     "1040": "المخزون", "1050": "ذمم العملاء",
                     "1060": "أصول ثابتة", "1070": "مجمع الإهلاك"}
            rows = [(names[c], fmt_money(v)) for c, v in bs["assets"].items() if v]
            rows.append(("إجمالي الأصول", fmt_money(bs["total_assets"])))
            rows.append(("ذمم الموردين", fmt_money(bs["total_liabilities"])))
            rows.append(("رأس المال والأرصدة الافتتاحية",
                         fmt_money(sum(bs["equity"].values()))))
            rows.append(("أرباح متراكمة", fmt_money(bs["retained"])))
            rows.append(("إجمالي الالتزامات وحقوق الملكية",
                         fmt_money(bs["total_liabilities"] + bs["total_equity"])))
            self._fill(["البند", "المبلغ"], rows)


class SettingsPage(QWidget):
    def __init__(self, con, user):
        super().__init__()
        self.con, self.user = con, user
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)
        root.addLayout(W.title("الإعدادات والمستخدمون"))
        form = QFormLayout()
        self.shop = QLineEdit(self._get("shop_name"))
        self.currency = QComboBox()
        self.currency.addItems(["جنيه سوداني", "ريال سعودي", "درهم إماراتي",
                                "جنيه مصري", "دينار ليبي", "دولار"])
        self.currency.setCurrentText(self._get("currency"))
        self.decimals = QComboBox()
        self.decimals.addItem("بدون كسور", "0")
        self.decimals.addItem("خانتان", "2")
        self.decimals.addItem("ثلاث خانات", "3")
        form.addRow("اسم المحل", self.shop)
        form.addRow("العملة", self.currency)
        form.addRow("الكسور", self.decimals)
        root.addLayout(form)
        save = W.primary_btn("حفظ الإعدادات")
        save.clicked.connect(self.save_settings)
        root.addWidget(save)
        root.addWidget(QLabel("المستخدمون"))
        self.users_table = W.make_table(["المستخدم", "الدور"], [300, 200])
        root.addWidget(self.users_table)
        uform = QFormLayout()
        self.new_user = QLineEdit()
        self.new_pass = QLineEdit()
        self.new_pass.setEchoMode(QLineEdit.Password)
        self.new_role = QComboBox()
        for label, key in [("مدير", "manager"), ("كاشير", "cashier"),
                           ("محاسب", "accountant"), ("مخزن", "store")]:
            self.new_role.addItem(label, key)
        uform.addRow("اسم مستخدم جديد", self.new_user)
        uform.addRow("كلمة السر", self.new_pass)
        uform.addRow("الدور", self.new_role)
        root.addLayout(uform)
        add = W.ghost_btn("إضافة مستخدم")
        add.clicked.connect(self.add_user)
        root.addWidget(add)
        backup = W.ghost_btn("نسخ احتياطي الآن")
        backup.clicked.connect(self.backup_now)
        root.addWidget(backup)
        restore = W.ghost_btn("استرجاع نسخة احتياطية")
        restore.clicked.connect(self.restore_backup)
        root.addWidget(restore)
        reset = QPushButton("⚠  تصفير البرنامج بالكامل")
        reset.setStyleSheet(
            "background:#B3261E;color:white;font-weight:bold;"
            "border-radius:10px;padding:14px;font-size:16px;")
        reset.setCursor(Qt.PointingHandCursor)
        reset.clicked.connect(self.reset_all)
        root.addWidget(reset)
        root.addStretch()

    def _get(self, key):
        row = self.con.execute("SELECT value FROM settings WHERE key=?",
                               (key,)).fetchone()
        return row[0] if row else ""

    def save_settings(self):
        for key, value in [("shop_name", self.shop.text().strip()),
                           ("currency", self.currency.currentText()),
                           ("decimals", self.decimals.currentData())]:
            self.con.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
                             (key, value))
        self.con.commit()
        W.show_info(self, "حُفظت الإعدادات")

    def add_user(self):
        try:
            svc.create_user(self.con, self.new_user.text(), self.new_pass.text(),
                            self.new_role.currentData())
            self.con.commit()
        except svc.BusinessError as exc:
            self.con.rollback()
            W.show_error(self, str(exc))
            return
        self.new_user.clear()
        self.new_pass.clear()
        self.refresh()

    def backup_now(self):
        import datetime
        from .. import db as dbmod
        folder = os.path.join(os.path.dirname(dbmod.default_db_path()), "backups")
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        path = svc.backup_db(self.con, os.path.join(folder, f"backup-{stamp}.db"))
        W.show_info(self, f"تم النسخ الاحتياطي:\n{path}")

    def restore_backup(self):
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        from .. import db as dbmod
        folder = os.path.join(os.path.dirname(dbmod.default_db_path()), "backups")
        path, _ = QFileDialog.getOpenFileName(
            self, "اختر النسخة الاحتياطية", folder, "نسخ احتياطية (*.db)")
        if not path:
            return
        answer = QMessageBox.question(
            self, "استرجاع نسخة احتياطية",
            "سيتم استبدال البيانات الحالية بهذه النسخة.\n"
            "ستُحفظ نسخة من البيانات الحالية أولاً للأمان.\n\nمتأكد؟")
        if answer != QMessageBox.Yes:
            return
        import datetime, shutil, sqlite3
        # التحقق أن الملف قاعدة بيانات سليمة من المنظومة
        try:
            check = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            ok = check.execute(
                "SELECT name FROM sqlite_master WHERE name='invoices'").fetchone()
            check.close()
            if not ok:
                raise ValueError
        except Exception:
            W.show_error(self, "هذا الملف ليس نسخة احتياطية سليمة من المنظومة")
            return
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        svc.backup_db(self.con, os.path.join(folder, f"before-restore-{stamp}.db"))
        self.con.close()
        shutil.copyfile(path, dbmod.default_db_path())
        W.show_info(self, "تم الاسترجاع بنجاح. أغلق البرنامج وافتحه من جديد.")
        self.window().close()

    def reset_all(self):
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        from .. import db as dbmod
        # الرسالة الأولى: احترازية
        first = QMessageBox.warning(
            self, "⚠ تصفير البرنامج",
            "تنبيه احترازي: تصفير البرنامج يمسح كل البيانات نهائياً —\n"
            "الأصناف والعملاء والفواتير والحسابات والمستخدمين —\n"
            "ويصبح البرنامج كأنه جديد من أول مرة.\n\n"
            "هل أنت متأكد أنك تريد المتابعة؟",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if first != QMessageBox.Yes:
            return
        # أثناء التأكيد: كتابة كلمة التصفير
        text, ok = QInputDialog.getText(
            self, "تأكيد التصفير",
            "للتأكيد النهائي اكتب كلمة: تصفير")
        if not ok or text.strip() != "تصفير":
            W.show_info(self, "أُلغي التصفير — بياناتك كما هي.")
            return
        import datetime, os as _os
        folder = _os.path.join(_os.path.dirname(dbmod.default_db_path()), "backups")
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        svc.backup_db(self.con, _os.path.join(folder, f"before-reset-{stamp}.db"))
        self.con.close()
        _os.remove(dbmod.default_db_path())
        # بعد التأكيد
        W.show_info(self, "تم تصفير البرنامج بنجاح ✓\n"
                          "حُفظت نسخة أمان من البيانات القديمة في مجلد النسخ الاحتياطية.\n"
                          "أغلق البرنامج وافتحه من جديد لبدء الإعداد.")
        self.window().close()

    def refresh(self):
        roles = {"manager": "مدير", "cashier": "كاشير",
                 "accountant": "محاسب", "store": "مخزن"}
        rows = self.con.execute(
            "SELECT username,role FROM users WHERE active=1 ORDER BY username").fetchall()
        self.users_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            W.set_row(self.users_table, i, [r["username"], roles.get(r["role"], r["role"])])
