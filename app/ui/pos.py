# -*- coding: utf-8 -*-
"""نقطة البيع والترجيع — سرعة وبساطة، باركود أو بحث بالاسم."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QVBoxLayout, QWidget,
)

from .. import services as svc
from ..config import fmt_money, fmt_qty, to_minor
from . import widgets as W


class PosPage(QWidget):
    def __init__(self, con, user, mode="sale"):
        super().__init__()
        self.con, self.user, self.mode = con, user, mode
        self.lines = []  # dicts: item_id, name, qty(milli base), unit_price, unit_cost
        self._build()
        self.refresh_parties()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)
        is_return = self.mode != "sale"
        root.addLayout(W.title(
            "نقطة البيع" if self.mode == "sale" else "ترجيع مبيعات",
            "امسح الباركود أو ابحث بالاسم — عدّل الكمية والسعر داخل الخلية، و+ تزيد الكمية و− تنقصها، و✕ لحذف السطر",
            badge="مرتجع" if is_return else None,
            title_class="returnTitle" if is_return else None))

        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("باركود / كود / اسم الصنف…")
        self.search.setProperty("enter_executes", True)
        self.search.returnPressed.connect(self.on_search)
        top.addWidget(self.search, 3)
        self.party_combo = QComboBox()
        top.addWidget(self.party_combo, 2)
        root.addLayout(top)
        # شريط الإجراءات فوق جدول الفاتورة دائماً — قاعدة دائمة
        actions = QHBoxLayout()
        actions.setSpacing(10)
        actions.addStretch()
        self.post_btn = W.primary_btn("ترحيل الفاتورة" if self.mode == "sale"
                                      else "ترحيل الترجيع")
        if is_return:
            self.post_btn.setProperty("class", "returnPrimary")
        self.post_btn.clicked.connect(self.post)
        actions.addWidget(self.post_btn)
        if self.mode == "sale":
            hold_btn = W.ghost_btn("تعليق الفاتورة")
            hold_btn.clicked.connect(self.hold)
            actions.addWidget(hold_btn)
            recall_btn = W.utility_btn("استرجاع معلقة")
            recall_btn.clicked.connect(self.recall)
            actions.addWidget(recall_btn)
        clear_btn = W.ghost_btn("مسح الكل")
        clear_btn.clicked.connect(self.clear)
        actions.addWidget(clear_btn)
        root.addLayout(actions)

        self.suggestions = QListWidget()
        self.suggestions.setMaximumHeight(110)
        self.suggestions.hide()
        self.suggestions.itemActivated.connect(self.pick_suggestion)
        root.addWidget(self.suggestions)

        body = QHBoxLayout()
        self.table = W.make_table(
            ["الصنف", "الكمية", "السعر", "القيمة", "الكود", "حذف"],
            [230, 100, 100, 120, 100, 70])
        W.fix_invoice_table(self.table)
        if is_return:
            self.table.setProperty("class", "returnTable")
        self._qty_keys = W.QtyKeyFilter(self.table, self.adjust_selected_qty)
        self.table.installEventFilter(self._qty_keys)
        self._refreshing = False
        self._delegate = W.InlineNumberDelegate(self.table)
        self.table.setItemDelegate(self._delegate)
        self.table.itemChanged.connect(self.on_item_changed)
        self._delegate.committed.connect(self._after_inline_commit)
        self._delegate.cancelled.connect(lambda r, c: self.refresh_table())
        self.stock_warn = QLabel("")
        self.stock_warn.setProperty("class", "warn")
        self.stock_warn.setWordWrap(True)
        self.stock_warn.hide()
        body.addWidget(self.table, 3)

        side = QVBoxLayout()
        side.setSpacing(10)
        self.total_label = QLabel("0")
        self.total_label.setProperty(
            "class", "total" if self.mode == "sale" else "totalReturn")
        self.total_label.setAlignment(Qt.AlignCenter)
        side.addWidget(QLabel("الإجمالي"))
        side.addWidget(self.total_label)
        if self.mode == "sale":
            side.addWidget(QLabel("الخصم"))
            self.discount_edit = W.money_input()
            self.discount_edit.textChanged.connect(self.refresh_totals)
            side.addWidget(self.discount_edit)
        side.addWidget(QLabel("المدفوع" if self.mode == "sale" else "المُعاد نقداً"))
        self.paid_edit = W.money_input()
        self.paid_edit.textChanged.connect(self.refresh_totals)
        side.addWidget(self.paid_edit)
        self.remaining_label = QLabel("")
        self.remaining_label.setAlignment(Qt.AlignCenter)
        side.addWidget(self.remaining_label)
        side.addStretch()
        body.addLayout(side, 1)
        root.addLayout(body)
        root.addWidget(self.stock_warn)

    # ------------------------------------------------------------- البيانات
    def refresh_parties(self):
        self.party_combo.clear()
        self.party_combo.addItem("مبيعات نقدية" if self.mode == "sale" else "بدون عميل", None)
        for row in self.con.execute(
                "SELECT id,name FROM parties WHERE active=1 AND kind IN ('customer','both')"
                " ORDER BY name"):
            self.party_combo.addItem(row["name"], row["id"])

    def on_search(self):
        text = self.search.text().strip()
        if not text:
            return
        found = svc.find_by_barcode(self.con, text)
        if found:
            item, pack_qty, price = found
            self.add_line(item, pack_qty, price)
            self.search.clear()
            self.suggestions.hide()
            return
        rows = self.con.execute(
            "SELECT * FROM items WHERE active=1 AND name LIKE ? ORDER BY name LIMIT 12",
            (f"%{text}%",)).fetchall()
        if len(rows) == 1:
            self.add_line(rows[0], 1000, rows[0]["price_retail"])
            self.search.clear()
            return
        if rows:
            self.suggestions.clear()
            for r in rows:
                self.suggestions.addItem(f"{r['name']} — {fmt_money(r['price_retail'])}")
                self.suggestions.item(self.suggestions.count() - 1).setData(
                    Qt.UserRole, r["id"])
            self.suggestions.show()
            self.suggestions.setFocus()
            self.suggestions.setCurrentRow(0)
        else:
            W.show_error(self, "الصنف غير موجود — تأكد من الكود أو أضفه من شاشة الأصناف")

    def pick_suggestion(self, list_item):
        item_id = list_item.data(Qt.UserRole)
        item = self.con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        self.add_line(item, 1000, item["price_retail"])
        self.suggestions.hide()
        self.search.clear()
        self.search.setFocus()

    def add_line(self, item, qty_milli, unit_price):
        # سعر الوحدة الأساسية: سعر العبوة مقسوماً على مقدارها
        base_price = round(unit_price * 1000 / qty_milli) if qty_milli else unit_price
        for line in self.lines:
            if line["item_id"] == item["id"] and line["unit_price"] == base_price:
                line["qty"] += qty_milli
                self.refresh_table()
                return
        self.lines.append({
            "item_id": item["id"], "name": item["name"], "code": item["code"],
            "qty": qty_milli,
            "unit_price": base_price, "unit_cost": item["cost_avg"],
        })
        self.refresh_table()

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
                    W.show_error(self, "السعر لا يكون سالباً"),
                    self.refresh_table()))
                return
            from ..config import to_minor
            line["unit_price"] = to_minor(value)
        QTimer.singleShot(0, self.refresh_table)

    def _after_inline_commit(self, row, col):
        # Enter في الكمية ينقل للسعر، وفي السعر يرجع للبحث
        def move():
            if col == 1 and row < len(self.lines):
                self.table.setCurrentCell(row, 2)
                self.table.editItem(self.table.item(row, 2))
            else:
                self.search.setFocus()
                self.search.selectAll()
        QTimer.singleShot(30, move)

    def _check_stock_warning(self):
        if self.mode != "sale":
            self.stock_warn.hide()
            return
        wanted = {}
        for line in self.lines:
            wanted[line["item_id"]] = wanted.get(line["item_id"], 0) + line["qty"]
        msgs = []
        for item_id, qty in wanted.items():
            item = self.con.execute(
                "SELECT name,is_service FROM items WHERE id=?", (item_id,)).fetchone()
            if item and not item["is_service"]:
                stock = svc.item_stock(self.con, item_id)
                if qty > stock:
                    msgs.append(f"«{item['name']}» المطلوب {fmt_qty(qty)} "
                                f"والمخزون {fmt_qty(stock)}")
        if msgs:
            self.stock_warn.setText("⚠ الكمية تتجاوز المخزون: " + "؛ ".join(msgs))
            self.stock_warn.show()
        else:
            self.stock_warn.hide()

    def refresh_table(self):
        self._refreshing = True
        self.table.setRowCount(len(self.lines))
        for i, line in enumerate(self.lines):
            if not line.get("code"):
                found = self.con.execute(
                    "SELECT code FROM items WHERE id=?",
                    (line["item_id"],)).fetchone()
                line["code"] = found["code"] if found else ""
            W.set_row(self.table, i, [
                line["name"], fmt_qty(line["qty"]), fmt_money(line["unit_price"]),
                fmt_money(svc.invoice_line_total(line["qty"], line["unit_price"])),
                line["code"], ""])
            btn = W.delete_line_btn()
            btn.clicked.connect(lambda _checked=False, r=i: self.delete_line(r))
            self.table.setCellWidget(i, 5, btn)
        W.make_cells_editable(self.table, (1, 2))
        self._refreshing = False
        self.refresh_totals()
        self._check_stock_warning()

    def totals(self):
        subtotal = sum(svc.invoice_line_total(l["qty"], l["unit_price"])
                       for l in self.lines)
        discount = W.read_money(self.discount_edit) if self.mode == "sale" else 0
        return subtotal, discount, subtotal - discount

    def refresh_totals(self):
        _, _, total = self.totals()
        self.total_label.setText(fmt_money(total))
        try:
            paid = W.read_money(self.paid_edit)
        except ValueError:
            paid = 0
        remaining = total - paid
        if remaining > 0:
            self.remaining_label.setText(f"المتبقي على الحساب: {fmt_money(remaining)}")
            self.remaining_label.setProperty("class", "warn")
        elif remaining < 0:
            self.remaining_label.setText(f"الباقي للزبون: {fmt_money(-remaining)}")
            self.remaining_label.setProperty("class", "ok")
        else:
            self.remaining_label.setText("مسددة بالكامل" if total else "")
            self.remaining_label.setProperty("class", "ok")
        self.remaining_label.style().unpolish(self.remaining_label)
        self.remaining_label.style().polish(self.remaining_label)

    def clear(self):
        self.lines = []
        self.paid_edit.clear()
        if self.mode == "sale":
            self.discount_edit.clear()
        self.refresh_table()

    def post(self):
        if not self.lines:
            W.show_error(self, "الفاتورة فارغة")
            return
        party_id = self.party_combo.currentData()
        try:
            paid = W.read_money(self.paid_edit)
            if self.mode == "sale":
                discount = W.read_money(self.discount_edit)
                inv_id, number = svc.post_sale(
                    self.con,
                    [(l["item_id"], l["qty"], l["unit_price"]) for l in self.lines],
                    party_id=party_id, paid=paid, discount=discount,
                    notes=svc.price_override_notes(self.lines) or None,
                    user_id=self.user["id"])
            else:
                inv_id, number = svc.post_sale_return(
                    self.con,
                    [(l["item_id"], l["qty"], l["unit_price"], l["unit_cost"])
                     for l in self.lines],
                    party_id=party_id, paid_back=paid,
                    notes=svc.price_override_notes(self.lines) or None,
                    user_id=self.user["id"])
            self.con.commit()
        except (svc.BusinessError, ValueError) as exc:
            self.con.rollback()
            W.show_error(self, str(exc))
            return
        if W.confirm(self, f"تم الترحيل — رقم الفاتورة {number}\nتطبع الفاتورة؟"):
            from .printing import print_invoice
            print_invoice(self, self.con, inv_id)
        self.clear()
        self.search.setFocus()

    def hold(self):
        if not self.lines:
            W.show_error(self, "الفاتورة فارغة")
            return
        try:
            _, number = svc.post_sale(
                self.con,
                [(l["item_id"], l["qty"], l["unit_price"]) for l in self.lines],
                party_id=self.party_combo.currentData(), held=True,
                notes=svc.price_override_notes(self.lines) or None,
                user_id=self.user["id"])
            self.con.commit()
        except svc.BusinessError as exc:
            self.con.rollback()
            W.show_error(self, str(exc))
            return
        W.show_info(self, f"عُلّقت الفاتورة {number} — استرجعها متى شئت")
        self.clear()

    def recall(self):
        held = svc.list_held(self.con)
        if not held:
            W.show_info(self, "لا توجد فواتير معلقة")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("الفواتير المعلقة")
        dlg.setMinimumWidth(460)
        lay = QVBoxLayout(dlg)
        hint = QLabel("ضغط مزدوج لاسترجاع الفاتورة وتعديلها قبل الترحيل، "
                      "أو اخترها واحذفها")
        hint.setProperty("class", "hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lst = QListWidget()
        lay.addWidget(lst)
        state = {"held": held}

        def fill():
            lst.clear()
            for inv in state["held"]:
                lst.addItem(f"{inv['number']} — {fmt_money(inv['total'])}"
                            f"{' — ' + inv['party_name'] if inv['party_name'] else ''}")
            if state["held"]:
                lst.setCurrentRow(0)
        fill()
        btns = QHBoxLayout()
        recall_btn = W.primary_btn("استرجاع")
        delete_btn = W.danger_btn("حذف الفاتورة المعلقة")
        btns.addWidget(recall_btn)
        btns.addWidget(delete_btn)
        lay.addLayout(btns)

        def pick():
            row = lst.currentRow()
            if not (0 <= row < len(state["held"])):
                return
            inv = state["held"][row]
            self.lines = [{
                "item_id": l["item_id"], "name": l["name"], "code": l["code"],
                "qty": l["qty"],
                "unit_price": l["unit_price"], "orig_price": l["unit_price"],
                "unit_cost": l["cost_avg"],
            } for l in svc.held_lines(self.con, inv["id"])]
            svc.delete_held(self.con, inv["id"], self.user["id"])
            self.con.commit()
            self.refresh_table()
            dlg.accept()

        def delete():
            row = lst.currentRow()
            if not (0 <= row < len(state["held"])):
                return
            inv = state["held"][row]
            if not W.confirm(dlg, f"حذف الفاتورة المعلقة {inv['number']} "
                                  f"({fmt_money(inv['total'])}) نهائياً؟"):
                return
            svc.delete_held(self.con, inv["id"], self.user["id"])
            self.con.commit()
            state["held"] = svc.list_held(self.con)
            if not state["held"]:
                dlg.accept()
                return
            fill()

        recall_btn.clicked.connect(pick)
        delete_btn.clicked.connect(delete)
        lst.itemActivated.connect(lambda _item: pick())
        dlg.exec()
