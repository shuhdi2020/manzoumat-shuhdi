# -*- coding: utf-8 -*-
"""شاشات المرحلة الأولى: لوحة متابعة، أصناف، عملاء، صندوق وتسكير، حول."""
import datetime
import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QPushButton,
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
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
    def __init__(self, con, user, parent=None, item_id=None):
        super().__init__(parent)
        self.con, self.user, self.item_id = con, user, item_id
        self.setWindowTitle("تعديل صنف" if item_id else "بطاقة صنف")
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
        self.wholesale2 = W.money_input()
        self.opening = W.money_input()
        self.reorder = W.money_input()
        form.addRow("رقم الكود (باركود)", self.code)
        form.addRow("اسم الصنف", self.name)
        form.addRow("المجموعة", self.group)
        form.addRow("الوحدة", self.unit)
        form.addRow("سعر التكلفة", self.cost)
        form.addRow("سعر البيع قطاعي", self.retail)
        form.addRow("سعر البيع جملة", self.wholesale1)
        form.addRow("سعر البيع جملة 2", self.wholesale2)
        if item_id:
            stock = svc.item_stock(con, item_id)
            stock_lbl = QLabel(f"{fmt_qty(stock)} — الكمية لا تُعدَّل من هنا؛ "
                               "تتغير بالبيع والشراء وتسوية الجرد فقط")
            stock_lbl.setProperty("class", "hint")
            stock_lbl.setWordWrap(True)
            form.addRow("المخزون الحالي", stock_lbl)
        else:
            self.opening.setText("0")
            form.addRow("كمية افتتاحية (اختيارية)", self.opening)
        form.addRow("حد الطلب", self.reorder)
        self.expiry = QLineEdit()
        self.expiry.setPlaceholderText("2026-12-31 (اختياري)")
        form.addRow("انتهاء الصلاحية", self.expiry)
        self.alt_barcodes = QLineEdit()
        self.alt_barcodes.setPlaceholderText("اختياري — افصل بينها بفاصلة")
        form.addRow("باركودات بديلة", self.alt_barcodes)
        self.error = W.error_label()
        form.addRow(self.error)
        btns = QHBoxLayout()
        save = W.primary_btn("حفظ التعديل" if item_id else "حفظ الصنف")
        save.clicked.connect(self.save)
        cancel = W.cancel_btn("إلغاء")
        cancel.clicked.connect(self.reject)
        btns.addWidget(save)
        btns.addWidget(cancel)
        form.addRow(btns)

        if item_id:
            row = con.execute(
                "SELECT i.*, g.name AS gname FROM items i"
                " LEFT JOIN item_groups g ON g.id=i.group_id WHERE i.id=?",
                (item_id,)).fetchone()
            self.code.setText(row["code"])
            self.name.setText(row["name"])
            self.group.setCurrentText(row["gname"] or "")
            if self.unit.findText(row["unit"]) < 0:
                self.unit.addItem(row["unit"])
            self.unit.setCurrentText(row["unit"])
            self.cost.setText(fmt_money(row["cost_avg"]))
            self.retail.setText(fmt_money(row["price_retail"]))
            self.wholesale1.setText(fmt_money(row["price_wholesale1"]))
            self.wholesale2.setText(fmt_money(row["price_wholesale2"]))
            self.reorder.setText(fmt_qty(row["reorder_limit"]))
            self.expiry.setText(row["expiry_date"] or "")
            self.alt_barcodes.setText("، ".join(
                r[0] for r in con.execute(
                    "SELECT barcode FROM item_barcodes WHERE item_id=? ORDER BY id",
                    (item_id,))))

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
            alts = [b.strip() for b in
                    self.alt_barcodes.text().replace("،", ",").split(",") if b.strip()]
            common = dict(group_id=group_id, unit=self.unit.currentText(),
                          cost=W.read_money(self.cost),
                          price_retail=W.read_money(self.retail),
                          price_wholesale1=W.read_money(self.wholesale1),
                          price_wholesale2=W.read_money(self.wholesale2),
                          reorder_limit=W.read_qty(self.reorder),
                          expiry_date=self.expiry.text().strip() or None,
                          user_id=self.user["id"])
            if self.item_id:
                svc.update_item(self.con, self.item_id, self.code.text(),
                                self.name.text(), alt_barcodes=alts, **common)
            else:
                new_id = svc.add_item(
                    self.con, self.code.text(), self.name.text(),
                    warehouse_id=warehouse,
                    opening_qty=W.read_qty(self.opening), **common)
                for b in alts:
                    svc.add_item_barcode(self.con, new_id, b,
                                         self.unit.currentText(), 1000,
                                         W.read_money(self.retail))
            self.con.commit()
        except (svc.BusinessError, ValueError) as exc:
            self.con.rollback()
            W.set_inline_error(self.error, exc)
            return
        self.accept()


class AddQuantityDialog(QDialog):
    """إضافة كمية لصنف موجود — مصدر واضح وقيد محاسبي تلقائي."""

    def __init__(self, con, user, item_id, parent=None):
        super().__init__(parent)
        self.con, self.user, self.item_id = con, user, item_id
        item = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        self.item = item
        self.current_stock = svc.item_stock(con, item_id)
        self.setWindowTitle(f"إضافة كمية لصنف موجود — {item['name']}")
        self.setMinimumWidth(460)
        form = QFormLayout(self)
        self.current_lbl = QLabel(fmt_qty(self.current_stock))
        form.addRow("المخزون الحالي", self.current_lbl)
        self.qty = W.money_input()
        self.qty.textChanged.connect(self._update_after)
        form.addRow("الكمية المضافة", self.qty)
        self.cost = W.money_input()
        self.cost.setText(fmt_money(item["cost_avg"]))
        form.addRow("سعر تكلفة الوحدة", self.cost)
        self.source = QComboBox()
        self.source.addItem("كمية افتتاحية", "opening")
        self.source.addItem("شراء نقدي", "cash")
        self.source.addItem("شراء آجل من مورد", "credit")
        self.source.currentIndexChanged.connect(self._sync_supplier)
        form.addRow("المصدر", self.source)
        self.supplier = QComboBox()
        self.supplier.addItem("اختر المورد…", None)
        for r in con.execute(
                "SELECT id,name FROM parties WHERE active=1"
                " AND kind IN ('supplier','both') ORDER BY name"):
            self.supplier.addItem(r["name"], r["id"])
        self.supplier_lbl = QLabel("المورد")
        form.addRow(self.supplier_lbl, self.supplier)
        self.after_lbl = QLabel(fmt_qty(self.current_stock))
        self.after_lbl.setProperty("class", "cardValue")
        form.addRow("المخزون بعد الإضافة", self.after_lbl)
        self.error = W.error_label()
        form.addRow(self.error)
        btns = QHBoxLayout()
        save = W.primary_btn("حفظ الكمية")
        save.clicked.connect(self.save)
        cancel = W.cancel_btn("إلغاء")
        cancel.clicked.connect(self.reject)
        btns.addWidget(save)
        btns.addWidget(cancel)
        form.addRow(btns)
        self._sync_supplier()
        self.qty.setFocus()

    def _sync_supplier(self):
        credit = self.source.currentData() == "credit"
        self.supplier_lbl.setVisible(credit)
        self.supplier.setVisible(credit)

    def _update_after(self):
        try:
            added = W.read_qty(self.qty)
        except ValueError:
            added = 0
        self.after_lbl.setText(fmt_qty(self.current_stock + max(added, 0)))

    def save(self):
        try:
            qty = W.read_qty(self.qty)
            cost = W.read_money(self.cost)
            if qty <= 0:
                raise svc.BusinessError("اكتب كمية مضافة أكبر من صفر")
            if cost < 0:
                raise svc.BusinessError("سعر تكلفة الوحدة لا يكون سالباً")
            source = self.source.currentData()
            party_id = self.supplier.currentData() if source == "credit" else None
            if source == "credit" and not party_id:
                raise svc.BusinessError("الشراء الآجل يحتاج اختيار مورد من القائمة")
            svc.add_quantity(self.con, self.item_id, qty, cost, source,
                             party_id=party_id, user_id=self.user["id"])
            self.con.commit()
        except (svc.BusinessError, ValueError) as exc:
            self.con.rollback()
            W.set_inline_error(self.error, exc)
            return
        self.accept()


class ItemsPage(QWidget):
    def __init__(self, con, user):
        super().__init__()
        self.con, self.user = con, user
        self._ids, self._active = [], []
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
        self.add_qty_btn = W.primary_btn("إضافة كمية")
        self.add_qty_btn.clicked.connect(self.add_quantity)
        top.addWidget(self.add_qty_btn)
        self.edit_btn = W.edit_btn("تعديل صنف")
        self.edit_btn.clicked.connect(self.edit_item)
        top.addWidget(self.edit_btn)
        self.delete_btn = W.danger_btn("حذف صنف")
        self.delete_btn.clicked.connect(self.delete_item)
        top.addWidget(self.delete_btn)
        labels = W.utility_btn("طباعة ملصقات")
        labels.clicked.connect(self.print_labels)
        top.addWidget(labels)
        root.addLayout(top)
        self.show_inactive = QCheckBox("إظهار الأصناف المعطلة")
        self.show_inactive.toggled.connect(self.refresh)
        root.addWidget(self.show_inactive)
        self.table = W.make_table(
            ["الكود", "الصنف", "المجموعة", "المخزون", "التكلفة", "قطاعي", "جملة", "الحالة"],
            [110, 240, 130, 100, 100, 100, 100, 90])
        self.table.itemSelectionChanged.connect(self._sync_buttons)
        self.table.cellDoubleClicked.connect(lambda r, c: self.edit_item())
        root.addWidget(self.table)
        self._sync_buttons()

    def _selected_id(self):
        row = self.table.currentRow()
        return self._ids[row] if 0 <= row < len(self._ids) else None

    def _sync_buttons(self):
        item_id = self._selected_id()
        self.edit_btn.setEnabled(item_id is not None)
        self.delete_btn.setEnabled(item_id is not None)
        self.add_qty_btn.setEnabled(
            item_id is not None and self._active[self.table.currentRow()])
        if item_id is not None:
            active = self._active[self.table.currentRow()]
            self.delete_btn.setText("حذف صنف" if active else "تفعيل صنف")
            W.set_class(self.delete_btn, "danger" if active else "success")

    def add_item(self):
        if ItemDialog(self.con, self.user, self).exec():
            self.refresh()

    def add_quantity(self):
        item_id = self._selected_id()
        if item_id is None:
            return
        if AddQuantityDialog(self.con, self.user, item_id, self).exec():
            self.refresh()

    def edit_item(self):
        item_id = self._selected_id()
        if item_id is None:
            return
        if ItemDialog(self.con, self.user, self, item_id=item_id).exec():
            self.refresh()

    def delete_item(self):
        item_id = self._selected_id()
        if item_id is None:
            return
        row = self.con.execute("SELECT name,code,active FROM items WHERE id=?",
                               (item_id,)).fetchone()
        if not row["active"]:
            svc.reactivate_item(self.con, item_id, self.user["id"])
            self.con.commit()
            W.show_info(self, f"فُعّل الصنف «{row['name']}» من جديد")
            self.refresh()
            return
        has_moves = svc.item_has_movements(self.con, item_id)
        if has_moves:
            msg = (f"الصنف «{row['name']}» له حركات وفواتير سابقة، فلا يُحذف نهائياً "
                   "حفاظاً على تاريخه وتقاريره.\n"
                   "سيُعطَّل ويختفي من البيع والبحث، "
                   "ويمكنك تفعيله لاحقاً من «إظهار الأصناف المعطلة».\n\nمتأكد؟")
        else:
            msg = f"سيُحذف الصنف «{row['name']}» ({row['code']}) نهائياً.\n\nمتأكد؟"
        if not W.confirm(self, msg):
            return
        try:
            result = svc.delete_or_deactivate_item(self.con, item_id, self.user["id"])
            self.con.commit()
        except svc.BusinessError as exc:
            self.con.rollback()
            W.show_error(self, str(exc))
            return
        W.show_info(self, "عُطّل الصنف واختفى من البيع، وتاريخه محفوظ"
                    if result == "deactivated" else "حُذف الصنف نهائياً")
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
        active_sql = "" if self.show_inactive.isChecked() else "i.active=1 AND "
        rows = self.con.execute(
            "SELECT i.*, g.name AS gname FROM items i"
            " LEFT JOIN item_groups g ON g.id=i.group_id"
            f" WHERE {active_sql}(i.name LIKE ? OR i.code LIKE ?)"
            " ORDER BY i.active DESC, i.name", (f"%{text}%", f"%{text}%")).fetchall()
        self._ids = [r["id"] for r in rows]
        self._active = [bool(r["active"]) for r in rows]
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            W.set_row(self.table, i, [
                r["code"], r["name"], r["gname"] or "—",
                fmt_qty(svc.item_stock(self.con, r["id"])),
                fmt_money(r["cost_avg"]), fmt_money(r["price_retail"]),
                fmt_money(r["price_wholesale1"]) if r["price_wholesale1"] else "—",
                "نشط" if r["active"] else "معطّل"])
        self._sync_buttons()


class PartyDialog(QDialog):
    def __init__(self, con, user, parent=None, party_id=None):
        super().__init__(parent)
        self.con, self.user, self.party_id = con, user, party_id
        self.setWindowTitle("تعديل عميل / مورد" if party_id else "بطاقة عميل / مورد")
        self.setMinimumWidth(440)
        form = QFormLayout(self)
        self.name = QLineEdit()
        self.kind = QComboBox()
        self.kind.addItem("عميل", "customer")
        self.kind.addItem("مورد", "supplier")
        self.kind.addItem("عميل ومورد", "both")
        self.phone = QLineEdit()
        self.area = QLineEdit()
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
        form.addRow("المنطقة", self.area)
        form.addRow("نوع البيع (السعر)", self.sale_type)
        form.addRow("سقف الدين (0 = بلا سقف)", self.ceiling)
        if party_id:
            bal = svc.party_balance(con, party_id)
            bal_lbl = QLabel(f"{W.balance_words(bal)} — الرصيد مشتق من القيود "
                             "ولا يُعدَّل من هنا؛ يتصحح باستلام/صرف مبلغ")
            bal_lbl.setProperty("class", "hint")
            bal_lbl.setWordWrap(True)
            form.addRow("الرصيد الحالي", bal_lbl)
        else:
            form.addRow("رصيد أول المدة", self.opening)
            form.addRow("اتجاه الرصيد", self.opening_dir)
        self.error = W.error_label()
        form.addRow(self.error)
        btns = QHBoxLayout()
        save = W.primary_btn("حفظ التعديل" if party_id else "حفظ")
        save.clicked.connect(self.save)
        cancel = W.cancel_btn("إلغاء")
        cancel.clicked.connect(self.reject)
        btns.addWidget(save)
        btns.addWidget(cancel)
        form.addRow(btns)
        if party_id:
            row = con.execute("SELECT * FROM parties WHERE id=?",
                              (party_id,)).fetchone()
            self.name.setText(row["name"])
            self.kind.setCurrentIndex(max(0, self.kind.findData(row["kind"])))
            self.phone.setText(row["phone"] or "")
            self.area.setText(row["area"] or "")
            self.sale_type.setCurrentIndex(
                max(0, self.sale_type.findData(row["sale_type"])))
            self.ceiling.setText(fmt_money(row["debt_ceiling"]))

    def save(self):
        try:
            common = dict(kind=self.kind.currentData(), phone=self.phone.text(),
                          area=self.area.text(),
                          sale_type=self.sale_type.currentData(),
                          debt_ceiling=W.read_money(self.ceiling),
                          user_id=self.user["id"])
            if self.party_id:
                svc.update_party(self.con, self.party_id, self.name.text(), **common)
            else:
                opening = W.read_money(self.opening) * self.opening_dir.currentData()
                svc.add_party(self.con, self.name.text(),
                              opening_balance=opening, **common)
            self.con.commit()
        except (svc.BusinessError, ValueError) as exc:
            self.con.rollback()
            W.set_inline_error(self.error, exc)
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
        self.edit_btn = W.edit_btn("تعديل")
        self.edit_btn.clicked.connect(self.edit_party)
        top.addWidget(self.edit_btn)
        self.delete_btn = W.danger_btn("حذف")
        self.delete_btn.clicked.connect(self.delete_party)
        top.addWidget(self.delete_btn)
        receive = W.primary_btn("استلام مبلغ")
        receive.clicked.connect(lambda: self.money_dialog("in"))
        top.addWidget(receive)
        pay = W.warn_btn("صرف مبلغ")
        pay.clicked.connect(lambda: self.money_dialog("out"))
        top.addWidget(pay)
        root.addLayout(top)
        self.show_inactive = QCheckBox("إظهار المعطّلين")
        self.show_inactive.toggled.connect(self.refresh)
        root.addWidget(self.show_inactive)
        self.table = W.make_table(["الاسم", "النوع", "الهاتف", "المنطقة", "الرصيد", "الحالة"],
                                  [240, 110, 140, 130, 240, 90])
        self.table.itemSelectionChanged.connect(self._sync_buttons)
        self.table.cellDoubleClicked.connect(lambda r, c: self.edit_party())
        root.addWidget(self.table)

    def add_party(self):
        if PartyDialog(self.con, self.user, self).exec():
            self.refresh()

    def _sync_buttons(self):
        row = self.table.currentRow()
        ok = 0 <= row < len(getattr(self, "_ids", []))
        self.edit_btn.setEnabled(ok)
        self.delete_btn.setEnabled(ok)
        if ok:
            self.delete_btn.setText("حذف" if self._active[row] else "تفعيل")
            W.set_class(self.delete_btn,
                        "danger" if self._active[row] else "success")

    def edit_party(self):
        row = self.table.currentRow()
        if 0 <= row < len(self._ids):
            if PartyDialog(self.con, self.user, self,
                           party_id=self._ids[row]).exec():
                self.refresh()

    def delete_party(self):
        row = self.table.currentRow()
        if not (0 <= row < len(self._ids)):
            return
        party_id = self._ids[row]
        rec = self.con.execute("SELECT name,active FROM parties WHERE id=?",
                               (party_id,)).fetchone()
        if not rec["active"]:
            svc.reactivate_party(self.con, party_id, self.user["id"])
            self.con.commit()
            W.show_info(self, f"فُعّل «{rec['name']}» من جديد")
            self.refresh()
            return
        bal = svc.party_balance(self.con, party_id)
        if bal != 0 or svc.party_has_movements(self.con, party_id):
            msg = (f"«{rec['name']}» له حركات أو رصيد ({W.balance_words(bal)})، "
                   "فلا يُحذف نهائياً حفاظاً على تاريخه.\nسيُعطَّل ويختفي من "
                   "القوائم، ويمكنك تفعيله لاحقاً من «إظهار المعطّلين».\n\nمتأكد؟")
        else:
            msg = f"سيُحذف «{rec['name']}» نهائياً.\n\nمتأكد؟"
        if not W.confirm(self, msg):
            return
        try:
            result = svc.delete_or_deactivate_party(
                self.con, party_id, self.user["id"])
            self.con.commit()
        except svc.BusinessError as exc:
            self.con.rollback()
            W.show_error(self, str(exc))
            return
        W.show_info(self, "عُطّل واختفى من القوائم، وتاريخه محفوظ"
                    if result == "deactivated" else "حُذف نهائياً")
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
        active_sql = "" if self.show_inactive.isChecked() else "active=1 AND "
        rows = self.con.execute(
            f"SELECT * FROM parties WHERE {active_sql}name LIKE ?"
            " ORDER BY active DESC, name",
            (f"%{text}%",)).fetchall()
        self._ids = [r["id"] for r in rows]
        self._active = [bool(r["active"]) for r in rows]
        kinds = {"customer": "عميل", "supplier": "مورد", "both": "عميل ومورد"}
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            W.set_row(self.table, i, [
                r["name"], kinds.get(r["kind"], r["kind"]), r["phone"] or "—",
                r["area"] or "—",
                W.balance_words(svc.party_balance(self.con, r["id"])),
                "نشط" if r["active"] else "معطّل"])
        self._sync_buttons()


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
        # زر الإجراء فوق القسم الذي يخدمه وبجانب عنوانه — قاعدة دائمة
        close_header = QHBoxLayout()
        close_header.addWidget(QLabel("عدّ الدرج وتسكير اليوم"))
        close_header.addStretch()
        close_btn = W.primary_btn("تسكير اليوم")
        close_btn.setFixedWidth(220)
        close_btn.clicked.connect(self.close_day)
        close_header.addWidget(close_btn)
        root.addLayout(close_header)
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
        note = QLabel("الحركات المرحّلة وتسكير اليوم لا يُعدَّلان ولا يُحذفان — "
                      "التصحيح بحركة جديدة أو قيد عكسي موثق")
        note.setProperty("class", "hint")
        note.setWordWrap(True)
        root.addWidget(note)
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
                 "revenue": "إيراد", "adjust": "تسوية فرق", "reversal": "قيد عكسي",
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
        self._title = W.title(
            "المشتريات",
            "امسح الباركود أو ابحث — عدّل الكمية والتكلفة داخل الخلية، و+ تزيد الكمية و− تنقصها، و✕ لحذف السطر",
            badge="مرتجع")
        self._title.badge_label.hide()
        root.addLayout(self._title)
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
        self.mode.currentIndexChanged.connect(self._apply_mode_style)
        top.addWidget(self.mode)
        root.addLayout(top)
        # شريط الإجراءات فوق جدول الفاتورة دائماً — قاعدة دائمة
        actions = QHBoxLayout()
        actions.setSpacing(10)
        actions.addStretch()
        self.post_btn = W.primary_btn("ترحيل")
        self.post_btn.clicked.connect(self.post)
        actions.addWidget(self.post_btn)
        clear = W.ghost_btn("مسح الكل")
        clear.clicked.connect(self.clear)
        actions.addWidget(clear)
        root.addLayout(actions)
        body = QHBoxLayout()
        self.table = W.make_table(
            ["الصنف", "الكمية", "تكلفة الوحدة", "القيمة", "الكود", "حذف"],
            [220, 100, 130, 120, 100, 70])
        W.fix_invoice_table(self.table)
        self._qty_keys = W.QtyKeyFilter(self.table, self.adjust_selected_qty)
        self.table.installEventFilter(self._qty_keys)
        self._refreshing = False
        self._delegate = W.InlineNumberDelegate(self.table)
        self.table.setItemDelegate(self._delegate)
        self.table.itemChanged.connect(self.on_item_changed)
        self._delegate.committed.connect(self._after_inline_commit)
        self._delegate.cancelled.connect(lambda r, c: self.refresh_table())
        body.addWidget(self.table, 3)
        side = QVBoxLayout()
        side.setSpacing(10)
        self.total_label = QLabel("0")
        self.total_label.setProperty("class", "total")
        self.total_label.setAlignment(Qt.AlignCenter)
        side.addWidget(QLabel("الإجمالي"))
        side.addWidget(self.total_label)
        self.extra_label = QLabel("مصروفات على الشراء (نقل وغيره)")
        side.addWidget(self.extra_label)
        self.extra = W.money_input()
        side.addWidget(self.extra)
        self.paid_label = QLabel("المدفوع")
        side.addWidget(self.paid_label)
        self.paid = W.money_input()
        side.addWidget(self.paid)
        side.addStretch()
        body.addLayout(side, 1)
        root.addLayout(body)
        self.refresh_suppliers()
        self._apply_mode_style()

    def _apply_mode_style(self):
        """ترجيع المشتريات بهوية حمراء واضحة حتى لا يختلط بالشراء."""
        is_return = self.mode.currentData() == "purchase_return"
        title_lbl = self._title.title_label
        title_lbl.setText("ترجيع مشتريات" if is_return else "المشتريات")
        if is_return:
            title_lbl.setObjectName("")
            W.set_class(title_lbl, "returnTitle")
            self._title.badge_label.show()
        else:
            W.set_class(title_lbl, "")
            title_lbl.setObjectName("pageTitle")
            title_lbl.style().unpolish(title_lbl)
            title_lbl.style().polish(title_lbl)
            self._title.badge_label.hide()
        W.set_class(self.table, "returnTable" if is_return else "")
        for w in (self.table.horizontalHeader(), self.table.viewport()):
            w.style().unpolish(w)
            w.style().polish(w)
        self.table.update()
        W.set_class(self.total_label, "totalReturn" if is_return else "total")
        W.set_class(self.post_btn, "returnPrimary" if is_return else "primary")
        self.post_btn.setText("ترحيل الترجيع" if is_return else "ترحيل")
        self.paid_label.setText("المُستلم نقداً" if is_return else "المدفوع")
        self.extra_label.setVisible(not is_return)
        self.extra.setVisible(not is_return)
        self.mode.setStyleSheet(
            "color: #C0392B; font-weight: bold; border: 2px solid #E8B4AE;"
            if is_return else "")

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
                               "code": item["code"], "qty": q,
                               "unit_cost": c, "orig_cost": c})
            self.refresh_table()
            dlg.accept()
        save.clicked.connect(do)
        dlg.exec()

    def delete_line(self, row):
        if svc.delete_invoice_line(self.lines, row) is not None:
            self.refresh_table()
            if self.lines:
                self.table.setCurrentCell(min(row, len(self.lines) - 1), 1)
                self.table.setFocus()

    def adjust_selected_qty(self, delta_milli):
        row = self.table.currentRow()
        if svc.adjust_line_qty(self.lines, row, delta_milli) is not None:
            self.refresh_table()
            self.table.setCurrentCell(row, 1)
            self.table.setFocus()

    def on_item_changed(self, item):
        if self._refreshing:
            return
        row, col = item.row(), item.column()
        if col not in (1, 2) or not (0 <= row < len(self.lines)):
            return
        text = item.text().strip().replace(",", "")
        try:
            value = float(text)
        except ValueError:
            value = None
        line = self.lines[row]
        if col == 1:
            if value is None or value <= 0:
                QTimer.singleShot(0, lambda: (
                    W.show_error(self, "الكمية يجب أن تكون أكبر من صفر"),
                    self.refresh_table()))
                return
            line["qty"] = int(round(value * 1000))
        else:
            if value is None or value < 0:
                QTimer.singleShot(0, lambda: (
                    W.show_error(self, "التكلفة لا تكون سالبة"),
                    self.refresh_table()))
                return
            from ..config import to_minor
            line["unit_cost"] = to_minor(value)
        QTimer.singleShot(0, self.refresh_table)

    def _after_inline_commit(self, row, col):
        def move():
            if col == 1 and row < len(self.lines):
                self.table.setCurrentCell(row, 2)
                self.table.editItem(self.table.item(row, 2))
            else:
                self.search.setFocus()
                self.search.selectAll()
        QTimer.singleShot(30, move)

    def refresh_table(self):
        self._refreshing = True
        self.table.setRowCount(len(self.lines))
        total = 0
        for i, l in enumerate(self.lines):
            value = svc.invoice_line_total(l["qty"], l["unit_cost"])
            total += value
            if not l.get("code"):
                found = self.con.execute(
                    "SELECT code FROM items WHERE id=?",
                    (l["item_id"],)).fetchone()
                l["code"] = found["code"] if found else ""
            W.set_row(self.table, i, [l["name"], fmt_qty(l["qty"]),
                                      fmt_money(l["unit_cost"]), fmt_money(value),
                                      l["code"], ""])
            btn = W.delete_line_btn()
            btn.clicked.connect(lambda _checked=False, r=i: self.delete_line(r))
            self.table.setCellWidget(i, 5, btn)
        W.make_cells_editable(self.table, (1, 2))
        self._refreshing = False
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
                    extra_cost=W.read_money(self.extra),
                    notes=svc.price_override_notes(
                        self.lines, "unit_cost", "orig_cost", "تعديل تكلفة") or None,
                    user_id=self.user["id"])
            else:
                _, number = svc.post_purchase_return(
                    self.con, lines, party_id=self.supplier.currentData(),
                    received_back=paid,
                    notes=svc.price_override_notes(
                        self.lines, "unit_cost", "orig_cost", "تعديل تكلفة") or None,
                    user_id=self.user["id"])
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
        self._ids, self._kinds, self._status = [], [], []
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)
        root.addLayout(W.title(
            "المصروفات والإيرادات",
            "اختر حركة ثم عدّل أو احذف — التصحيح بقيد عكسي موثق ولا يمسح التاريخ"))
        # زر الإجراء فوق القسم الذي يخدمه وبجانب عنوانه — قاعدة دائمة
        reg_header = QHBoxLayout()
        reg_header.addWidget(QLabel("تسجيل حركة جديدة"))
        reg_header.addStretch()
        save = W.primary_btn("تسجيل")
        save.setFixedWidth(200)
        save.clicked.connect(self.save)
        reg_header.addWidget(save)
        root.addLayout(reg_header)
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
        # أزرار الإجراء بجانب عنوان الجدول فوقه مباشرة حتى تبقى ظاهرة
        # دائماً بلا تمرير على الشاشات الصغيرة (1366×768).
        header = QHBoxLayout()
        header.addWidget(QLabel("حركات الصندوق — الأحدث أولاً"))
        header.addStretch()
        self.edit_btn = W.edit_btn("تعديل")
        self.edit_btn.clicked.connect(self.edit_selected)
        header.addWidget(self.edit_btn)
        self.delete_btn = W.danger_btn("حذف")
        self.delete_btn.clicked.connect(self.delete_selected)
        header.addWidget(self.delete_btn)
        root.addLayout(header)
        self.table = W.make_table(
            ["التاريخ", "النوع", "المبلغ", "البيان", "الحالة"],
            [130, 180, 150, 360, 110])
        self.table.itemSelectionChanged.connect(self._sync_buttons)
        self.table.cellDoubleClicked.connect(lambda r, c: self.edit_selected())
        root.addWidget(self.table)
        self._sync_buttons()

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

    def _selected_id(self):
        row = self.table.currentRow()
        return self._ids[row] if 0 <= row < len(self._ids) else None

    def _sync_buttons(self):
        row = self.table.currentRow()
        ok = (0 <= row < len(self._ids)
              and self._kinds[row] in ("expense", "revenue")
              and not self._status[row])
        self.edit_btn.setEnabled(ok)
        self.delete_btn.setEnabled(ok)

    def _dialog(self, title):
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.setMinimumWidth(440)
        form = QFormLayout(dlg)
        return dlg, form

    @staticmethod
    def _dialog_buttons(form, save_text, danger=False):
        error = W.error_label()
        form.addRow(error)
        save = W.danger_btn(save_text) if danger else W.primary_btn(save_text)
        cancel = W.cancel_btn("إلغاء")
        btns = QHBoxLayout()
        btns.addWidget(save)
        btns.addWidget(cancel)
        form.addRow(btns)
        return error, save, cancel

    def edit_selected(self):
        move_id = self._selected_id()
        if move_id is None or not self.edit_btn.isEnabled():
            return
        move = self.con.execute("SELECT * FROM cash_moves WHERE id=?",
                                (move_id,)).fetchone()
        dlg, form = self._dialog("تعديل حركة")
        kind = QComboBox()
        kind.addItem("مصروف", "expense")
        kind.addItem("إيراد آخر", "revenue")
        kind.setCurrentIndex(0 if move["kind"] == "expense" else 1)
        amount = W.money_input()
        amount.setText(fmt_money(move["amount"]))
        memo = QLineEdit(move["notes"] or "")
        date = QLineEdit(move["move_date"])
        date.setPlaceholderText("سنة-شهر-يوم")
        form.addRow("النوع", kind)
        form.addRow("المبلغ", amount)
        form.addRow("البيان", memo)
        form.addRow("التاريخ", date)
        note = QLabel("الحفظ يلغي الأصل بقيد عكسي ويسجل قيداً مصححاً مرتبطاً به، "
                      "فيبقى التاريخ كاملاً وتتحدث الصندوق والتقارير بدقة.")
        note.setWordWrap(True)
        note.setProperty("class", "hint")
        form.addRow(note)
        error, save, cancel = self._dialog_buttons(form, "حفظ التعديل")
        cancel.clicked.connect(dlg.reject)

        def do_save():
            try:
                svc.edit_expense_revenue(
                    self.con, move_id, W.read_money(amount), memo.text(),
                    date.text().strip(), kind=kind.currentData(),
                    user_id=self.user["id"])
                self.con.commit()
            except (svc.BusinessError, ValueError) as exc:
                self.con.rollback()
                W.set_inline_error(error, exc)
                return
            dlg.accept()
            self.refresh()
        save.clicked.connect(do_save)
        date.returnPressed.connect(do_save)
        dlg.exec()

    def delete_selected(self):
        move_id = self._selected_id()
        if move_id is None or not self.delete_btn.isEnabled():
            return
        dlg, form = self._dialog("حذف حركة")
        note = QLabel("الحذف هنا إلغاء بقيد عكسي موثق السبب: تظهر الحركة «ملغاة» "
                      "في القائمة ويبقى أصلها في السجل، ولا يمكن تعديلها أو حذفها مرة ثانية.")
        note.setWordWrap(True)
        form.addRow(note)
        reason = QLineEdit()
        reason.setPlaceholderText("سبب الحذف (إلزامي)")
        form.addRow("السبب", reason)
        error, save, cancel = self._dialog_buttons(form, "حذف بقيد عكسي", danger=True)
        cancel.clicked.connect(dlg.reject)

        def do_delete():
            try:
                svc.delete_expense_revenue(self.con, move_id, reason.text(),
                                           user_id=self.user["id"])
                self.con.commit()
            except svc.BusinessError as exc:
                self.con.rollback()
                W.set_inline_error(error, exc)
                return
            dlg.accept()
            self.refresh()
        save.clicked.connect(do_delete)
        reason.returnPressed.connect(do_delete)
        dlg.exec()

    def refresh(self):
        kinds_ar = {"sale": "بيع", "sale_return": "ترجيع مبيعات",
                    "purchase": "شراء", "purchase_return": "ترجيع مشتريات",
                    "payment_in": "استلام مبلغ", "payment_out": "صرف مبلغ",
                    "expense": "مصروف", "revenue": "إيراد",
                    "adjust": "تسوية فرق", "reversal": "قيد عكسي",
                    "day_close_deposit": "إيداع تسكير", "payroll": "مرتبات"}
        rows = self.con.execute(
            "SELECT * FROM cash_moves ORDER BY id DESC LIMIT 100").fetchall()
        self._ids = [r["id"] for r in rows]
        self._kinds = [r["kind"] for r in rows]
        self._status = [svc.expense_revenue_status(self.con, r["id"])
                        if r["kind"] in ("expense", "revenue") else "—"
                        for r in rows]
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            sign = "+" if r["direction"] == "in" else "−"
            W.set_row(self.table, i, [r["move_date"],
                                      kinds_ar.get(r["kind"], r["kind"]),
                                      f"{sign} {fmt_money(r['amount'])}",
                                      r["notes"] or "—",
                                      self._status[i] or "سارية"])
        self._sync_buttons()


class ReportsPage(QWidget):
    def __init__(self, con, user):
        super().__init__()
        self.con, self.user = con, user
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)
        root.addLayout(W.title("التقارير", "قراءة فقط — أرقام من القيود مباشرة، لا تعديل ولا حذف من هنا"))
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
        root.setContentsMargins(20, 12, 20, 12)
        root.setSpacing(10)
        root.addLayout(W.title("الإعدادات والمستخدمون"))
        # صف واحد مضغوط حتى تبقى كل الأزرار ظاهرة بلا تمرير على 1366×768
        form = QHBoxLayout()
        form.setSpacing(10)
        self.shop = QLineEdit(self._get("shop_name"))
        self.shop.setPlaceholderText("اسم المحل")
        self.currency = QComboBox()
        self.currency.addItems(["جنيه سوداني", "ريال سعودي", "درهم إماراتي",
                                "جنيه مصري", "دينار ليبي", "دولار"])
        self.currency.setCurrentText(self._get("currency"))
        self.decimals = QComboBox()
        self.decimals.addItem("بدون كسور", "0")
        self.decimals.addItem("خانتان", "2")
        self.decimals.addItem("ثلاث خانات", "3")
        form.addWidget(QLabel("اسم المحل"))
        form.addWidget(self.shop, 2)
        form.addWidget(QLabel("العملة"))
        form.addWidget(self.currency, 1)
        form.addWidget(QLabel("الكسور"))
        form.addWidget(self.decimals, 1)
        save = W.primary_btn("حفظ الإعدادات")
        save.setFixedWidth(200)
        save.clicked.connect(self.save_settings)
        form.addWidget(save)
        root.addLayout(form)
        # أزرار الإجراءات دائماً فوق الجدول بجانب عنوانه — قاعدة دائمة
        root.addWidget(QLabel("المستخدمون"))
        uform = QHBoxLayout()
        uform.setSpacing(10)
        self.new_user = QLineEdit()
        self.new_user.setPlaceholderText("اسم مستخدم جديد")
        self.new_pass = QLineEdit()
        self.new_pass.setPlaceholderText("كلمة السر")
        self.new_pass.setEchoMode(QLineEdit.Password)
        self.new_role = QComboBox()
        for label, key in [("مدير", "manager"), ("كاشير", "cashier"),
                           ("محاسب", "accountant"), ("مخزن", "store")]:
            self.new_role.addItem(label, key)
        uform.addWidget(QLabel("مستخدم جديد"))
        uform.addWidget(self.new_user, 2)
        uform.addWidget(self.new_pass, 2)
        uform.addWidget(QLabel("الدور"))
        uform.addWidget(self.new_role, 1)
        add = W.primary_btn("إضافة مستخدم")
        add.clicked.connect(self.add_user)
        uform.addWidget(add)
        root.addLayout(uform)
        ubtns = QHBoxLayout()
        ubtns.addStretch()
        self.edit_user_btn = W.edit_btn("تعديل مستخدم")
        self.edit_user_btn.clicked.connect(self.edit_user)
        ubtns.addWidget(self.edit_user_btn)
        self.delete_user_btn = W.danger_btn("حذف نهائي")
        self.delete_user_btn.clicked.connect(self.delete_user)
        ubtns.addWidget(self.delete_user_btn)
        self.active_btn = W.warn_btn("تعطيل")
        self.active_btn.clicked.connect(self.toggle_active)
        ubtns.addWidget(self.active_btn)
        root.addLayout(ubtns)
        self.users_table = W.make_table(["المستخدم", "الدور", "الحالة"],
                                        [280, 180, 120])
        self.users_table.setMinimumHeight(100)
        self.users_table.itemSelectionChanged.connect(self._sync_user_buttons)
        self.users_table.cellDoubleClicked.connect(lambda r, c: self.edit_user())
        root.addWidget(self.users_table)
        root.addWidget(QLabel("النسخ الاحتياطي والأمان"))
        tools = QHBoxLayout()
        tools.setSpacing(10)
        backup = W.utility_btn("نسخ احتياطي الآن")
        backup.clicked.connect(self.backup_now)
        tools.addWidget(backup, 1)
        restore = W.utility_btn("استرجاع نسخة احتياطية")
        restore.clicked.connect(self.restore_backup)
        tools.addWidget(restore, 1)
        reset = W.danger_btn("⚠  تصفير البرنامج بالكامل")
        reset.clicked.connect(self.reset_all)
        tools.addWidget(reset, 1)
        root.addLayout(tools)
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
                            self.new_role.currentData(), user_id=self.user["id"])
            self.con.commit()
        except svc.BusinessError as exc:
            self.con.rollback()
            W.show_error(self, str(exc))
            return
        self.new_user.clear()
        self.new_pass.clear()
        self.refresh()

    def _selected_user_id(self):
        row = self.users_table.currentRow()
        ids = getattr(self, "_user_ids", [])
        return ids[row] if 0 <= row < len(ids) else None

    def _sync_user_buttons(self):
        uid = self._selected_user_id()
        is_self = uid is not None and int(uid) == int(self.user["id"])
        self.edit_user_btn.setEnabled(uid is not None)
        self.delete_user_btn.setEnabled(uid is not None and not is_self)
        self.active_btn.setEnabled(uid is not None and not is_self)
        if uid is not None:
            row = self.users_table.currentRow()
            self.active_btn.setText("تعطيل" if self._user_active[row] else "تفعيل")
            W.set_class(self.active_btn,
                        "warn" if self._user_active[row] else "success")

    def edit_user(self):
        uid = self._selected_user_id()
        if uid is None:
            return
        rec = self.con.execute("SELECT username,role FROM users WHERE id=?",
                               (uid,)).fetchone()
        dlg = QDialog(self)
        dlg.setWindowTitle(f"تعديل مستخدم — {rec['username']}")
        dlg.setMinimumWidth(420)
        form = QFormLayout(dlg)
        username = QLineEdit(rec["username"])
        role = QComboBox()
        for label, key in [("مدير", "manager"), ("كاشير", "cashier"),
                           ("محاسب", "accountant"), ("مخزن", "store")]:
            role.addItem(label, key)
        role.setCurrentIndex(max(0, role.findData(rec["role"])))
        new_pass = QLineEdit()
        new_pass.setEchoMode(QLineEdit.Password)
        new_pass.setPlaceholderText("فارغة = بلا تغيير")
        confirm_pass = QLineEdit()
        confirm_pass.setEchoMode(QLineEdit.Password)
        confirm_pass.setPlaceholderText("فارغة = بلا تغيير")
        form.addRow("اسم المستخدم", username)
        form.addRow("الدور", role)
        form.addRow("كلمة سر جديدة", new_pass)
        form.addRow("تأكيد كلمة السر", confirm_pass)
        error = W.error_label()
        form.addRow(error)
        save = W.primary_btn("حفظ التعديل")
        cancel = W.cancel_btn("إلغاء")
        cancel.clicked.connect(dlg.reject)
        btns = QHBoxLayout()
        btns.addWidget(save)
        btns.addWidget(cancel)
        form.addRow(btns)

        def do_save():
            if new_pass.text() != confirm_pass.text():
                W.set_inline_error(error, "كلمتا السر غير متطابقتين")
                return
            try:
                updated = svc.update_user(
                    self.con, uid, username.text(), role.currentData(),
                    new_password=new_pass.text() or None,
                    actor_id=self.user["id"])
                self.con.commit()
            except svc.BusinessError as exc:
                self.con.rollback()
                W.set_inline_error(error, exc)
                return
            if int(uid) == int(self.user["id"]):
                # تحديث اسم/دور الجلسة والشريط الجانبي فوراً
                try:
                    self.user["username"] = updated["username"]
                    self.user["role"] = updated["role"]
                except TypeError:
                    pass
                win = self.window()
                if hasattr(win, "refresh_user_label"):
                    win.refresh_user_label()
            dlg.accept()
            self.refresh()
        save.clicked.connect(do_save)
        confirm_pass.returnPressed.connect(do_save)
        dlg.exec()

    def delete_user(self):
        uid = self._selected_user_id()
        if uid is None:
            return
        rec = self.con.execute("SELECT username FROM users WHERE id=?",
                               (uid,)).fetchone()
        if not W.confirm(
                self, f"حذف المستخدم «{rec['username']}» نهائياً؟\n"
                      "هذا حذف نهائي لا رجعة فيه، ويُسمح فقط لمستخدم بلا "
                      "سجل تدقيق أو حركات. من له تاريخ يُعطَّل ولا يُحذف."):
            return
        try:
            svc.delete_user(self.con, uid, actor_id=self.user["id"])
            self.con.commit()
        except svc.BusinessError as exc:
            self.con.rollback()
            W.show_error(self, str(exc))
            return
        self.refresh()

    def toggle_active(self):
        uid = self._selected_user_id()
        if uid is None:
            return
        rec = self.con.execute("SELECT username,active FROM users WHERE id=?",
                               (uid,)).fetchone()
        if rec["active"] and not W.confirm(
                self, f"تعطيل المستخدم «{rec['username']}»؟ لن يستطيع الدخول "
                      "حتى يُفعَّل من جديد، وتاريخه محفوظ."):
            return
        try:
            svc.set_user_active(self.con, uid, not rec["active"],
                                actor_id=self.user["id"])
            self.con.commit()
        except svc.BusinessError as exc:
            self.con.rollback()
            W.show_error(self, str(exc))
            return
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
            "SELECT id,username,role,active FROM users"
            " ORDER BY active DESC, username").fetchall()
        self._user_ids = [r["id"] for r in rows]
        self._user_active = [bool(r["active"]) for r in rows]
        self.users_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            W.set_row(self.users_table, i, [r["username"],
                                            roles.get(r["role"], r["role"]),
                                            "نشط" if r["active"] else "معطّل"])
        self._sync_user_buttons()
