# -*- coding: utf-8 -*-
"""عناصر واجهة مشتركة — بساطة من أول نظرة."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..config import fmt_money, fmt_qty, to_minor


def title(text, hint=None):
    box = QVBoxLayout()
    box.setSpacing(2)
    lbl = QLabel(text)
    lbl.setObjectName("pageTitle")
    box.addWidget(lbl)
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


def danger_btn(text="حذف"):
    b = QPushButton(text)
    b.setProperty("class", "dangerSoft")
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
    box.exec()


def show_info(parent, message):
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Information)
    box.setWindowTitle("منظومة شُهدي")
    box.setText(str(message))
    box.exec()


def confirm(parent, message) -> bool:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Question)
    box.setWindowTitle("منظومة شُهدي")
    box.setText(message)
    yes = box.addButton("نعم", QMessageBox.YesRole)
    box.addButton("إلغاء", QMessageBox.NoRole)
    box.exec()
    return box.clickedButton() is yes


def balance_words(balance_minor: int) -> str:
    """الرصيد بالكلمات لا بالإشارات."""
    if balance_minor > 0:
        return f"عليه للمحل {fmt_money(balance_minor)}"
    if balance_minor < 0:
        return f"له عند المحل {fmt_money(-balance_minor)}"
    return "مسدد — لا عليه ولا له"
