# -*- coding: utf-8 -*-
"""عناصر واجهة مشتركة — بساطة من أول نظرة."""
from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..config import fmt_money, fmt_qty, to_minor


def set_class(widget, cls):
    widget.setProperty("class", cls)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def title(text, hint=None, badge=None, title_class=None):
    box = QVBoxLayout()
    box.setSpacing(2)
    lbl = QLabel(text)
    if title_class:
        lbl.setProperty("class", title_class)
    else:
        lbl.setObjectName("pageTitle")
    if badge:
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(lbl)
        b = QLabel(badge)
        b.setProperty("class", "returnBadge")
        row.addWidget(b)
        row.addStretch()
        box.addLayout(row)
        box.title_label = lbl
        box.badge_label = b
    else:
        box.addWidget(lbl)
        box.title_label = lbl
        box.badge_label = None
    if hint:
        h = QLabel(hint)
        h.setProperty("class", "hint")
        box.addWidget(h)
    return box


def card(title_text, value_text):
    frame = QFrame()
    frame.setProperty("class", "card")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(16, 12, 16, 12)
    t = QLabel(title_text)
    t.setProperty("class", "cardTitle")
    v = QLabel(value_text)
    v.setProperty("class", "cardValue")
    lay.addWidget(t)
    lay.addWidget(v)
    frame.value_label = v
    return frame


def primary_btn(text):
    b = QPushButton(text)
    b.setProperty("class", "primary")
    b.setCursor(Qt.PointingHandCursor)
    return b


def ghost_btn(text):
    b = QPushButton(text)
    b.setProperty("class", "ghost")
    b.setCursor(Qt.PointingHandCursor)
    return b


def edit_btn(text="تعديل"):
    b = QPushButton(text)
    b.setProperty("class", "edit")
    b.setCursor(Qt.PointingHandCursor)
    return b


def delete_line_btn():
    b = QPushButton("✕")
    b.setProperty("class", "deleteLine")
    b.setToolTip("حذف السطر")
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    return b


def danger_btn(text="حذف"):
    b = QPushButton(text)
    b.setProperty("class", "danger")
    b.setCursor(Qt.PointingHandCursor)
    return b


def cancel_btn(text="إلغاء"):
    b = QPushButton(text)
    b.setProperty("class", "cancel")
    b.setCursor(Qt.PointingHandCursor)
    return b


def utility_btn(text):
    """طباعة وتصدير ونسخ احتياطي: رمادي مزرقّ مميز."""
    b = QPushButton(text)
    b.setProperty("class", "utility")
    b.setCursor(Qt.PointingHandCursor)
    return b


def warn_btn(text="تعطيل"):
    b = QPushButton(text)
    b.setProperty("class", "warn")
    b.setCursor(Qt.PointingHandCursor)
    return b


def success_btn(text="تفعيل"):
    b = QPushButton(text)
    b.setProperty("class", "success")
    b.setCursor(Qt.PointingHandCursor)
    return b


def error_label():
    lbl = QLabel("")
    lbl.setProperty("class", "bad")
    lbl.setWordWrap(True)
    lbl.hide()
    return lbl


def set_inline_error(lbl, message):
    lbl.setText(str(message))
    lbl.show()


def make_table(headers, widths=None):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.verticalHeader().setVisible(False)
    table.setAlternatingRowColors(True)
    if widths:
        for i, w in enumerate(widths):
            table.setColumnWidth(i, w)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def fix_invoice_table(table):
    """عمود الصنف يتمدد، وعمود الحذف يبقى ضيقاً في محله."""
    from PySide6.QtWidgets import QHeaderView
    header = table.horizontalHeader()
    header.setStretchLastSection(False)
    header.setSectionResizeMode(0, QHeaderView.Stretch)


def set_row(table, row, values, aligns=None):
    for col, value in enumerate(values):
        item = QTableWidgetItem(str(value))
        item.setTextAlignment(Qt.AlignCenter)
        table.setItem(row, col, item)


def money_input(placeholder="0"):
    edit = QLineEdit()
    edit.setPlaceholderText(placeholder)
    edit.setAlignment(Qt.AlignCenter)
    return edit


def read_money(edit) -> int:
    text = edit.text().strip().replace(",", "")
    if not text:
        return 0
    return to_minor(float(text))


def read_qty(edit) -> int:
    text = edit.text().strip().replace(",", "")
    if not text:
        return 0
    return int(round(float(text) * 1000))


def show_error(parent, message):
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Warning)
    box.setWindowTitle("منظومة شُهدي")
    box.setText(str(message))
    ok = box.addButton("حسناً", QMessageBox.AcceptRole)
    ok.setProperty("class", "primary")
    box.exec()


def show_info(parent, message):
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Information)
    box.setWindowTitle("منظومة شُهدي")
    box.setText(str(message))
    ok = box.addButton("حسناً", QMessageBox.AcceptRole)
    ok.setProperty("class", "primary")
    box.exec()


def confirm(parent, message) -> bool:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Question)
    box.setWindowTitle("منظومة شُهدي")
    box.setText(message)
    yes = box.addButton("نعم", QMessageBox.YesRole)
    yes.setProperty("class", "primary")
    no = box.addButton("إلغاء", QMessageBox.NoRole)
    no.setProperty("class", "cancel")
    box.exec()
    return box.clickedButton() is yes


def balance_words(balance_minor: int) -> str:
    """الرصيد بالكلمات لا بالإشارات."""
    if balance_minor > 0:
        return f"عليه للمحل {fmt_money(balance_minor)}"
    if balance_minor < 0:
        return f"له عند المحل {fmt_money(-balance_minor)}"
    return "مسدد — لا عليه ولا له"


from PySide6.QtCore import QEvent, Signal
from PySide6.QtWidgets import QStyledItemDelegate


class InlineNumberDelegate(QStyledItemDelegate):
    """تحرير داخل الخلية: Enter يثبت وينقل، Esc يلغي ويرجع للقيمة."""
    committed = Signal(int, int)
    cancelled = Signal(int, int)

    def createEditor(self, parent, option, index):
        editor = QLineEdit(parent)
        editor.setAlignment(Qt.AlignCenter)
        editor.setProperty("inline_row", index.row())
        editor.setProperty("inline_col", index.column())
        editor.installEventFilter(self)
        return editor

    def eventFilter(self, editor, event):
        if event.type() == QEvent.KeyPress:
            row = editor.property("inline_row")
            col = editor.property("inline_col")
            if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                self.commitData.emit(editor)
                self.closeEditor.emit(editor, QStyledItemDelegate.NoHint)
                self.committed.emit(row, col)
                return True
            if event.key() == Qt.Key_Escape:
                self.closeEditor.emit(
                    editor, QStyledItemDelegate.RevertModelCache)
                self.cancelled.emit(row, col)
                return True
        return super().eventFilter(editor, event)


def make_cells_editable(table, editable_cols):
    """يجعل خلايا أعمدة محددة فقط قابلة للتحرير في محلها."""
    from PySide6.QtWidgets import QAbstractItemView
    table.setEditTriggers(
        QAbstractItemView.DoubleClicked
        | QAbstractItemView.SelectedClicked
        | QAbstractItemView.EditKeyPressed)
    for r in range(table.rowCount()):
        for c in range(table.columnCount()):
            item = table.item(r, c)
            if item is None:
                continue
            if c in editable_cols:
                item.setFlags(item.flags() | Qt.ItemIsEditable)
            else:
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)


class QtyKeyFilter(QObject):
    """+ تزيد كمية السطر المحدد و− تنقصها، فقط وتركيز الجدول عليه.

    الحقول النصية ومحرر الخلية لا تمر أحداثهما هنا، فالكتابة فيها عادية.
    """
    def __init__(self, table, adjust):
        super().__init__(table)
        self.table, self.adjust = table, adjust

    def eventFilter(self, obj, event):
        if obj is self.table and event.type() == QEvent.KeyPress:
            text = event.text()
            if event.key() == Qt.Key_Plus or text == "+":
                self.adjust(1000)
                return True
            if event.key() == Qt.Key_Minus or text == "-":
                self.adjust(-1000)
                return True
        return super().eventFilter(obj, event)
