# -*- coding: utf-8 -*-
"""حاسبة مدمجة — أزرار كبيرة، لوحة مفاتيح، نتيجة فورية."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QGridLayout, QLabel, QPushButton, QVBoxLayout


class CalculatorDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("الحاسبة")
        self.setMinimumWidth(340)
        self.expr = ""
        root = QVBoxLayout(self)
        self.display = QLabel("0")
        self.display.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.display.setStyleSheet(
            "font-size:32px;font-weight:bold;background:white;"
            "border:1px solid #E2DCCB;border-radius:10px;padding:10px 14px;")
        root.addWidget(self.display)
        grid = QGridLayout()
        grid.setSpacing(8)
        buttons = [
            ["C", "⌫", "%", "÷"],
            ["7", "8", "9", "×"],
            ["4", "5", "6", "−"],
            ["1", "2", "3", "+"],
            ["0", ".", "=", ""],
        ]
        for r, row in enumerate(buttons):
            for c, label in enumerate(row):
                if not label:
                    continue
                btn = QPushButton(label)
                btn.setMinimumHeight(54)
                btn.setCursor(Qt.PointingHandCursor)
                if label == "=":
                    btn.setProperty("class", "primary")
                elif label in "÷×−+%":
                    btn.setProperty("class", "ghost")
                else:
                    btn.setStyleSheet(
                        "font-size:20px;background:white;border:1px solid #E2DCCB;"
                        "border-radius:10px;")
                btn.clicked.connect(lambda _=False, t=label: self.press(t))
                grid.addWidget(btn, r, c)
        root.addLayout(grid)

    def press(self, key):
        if key == "C":
            self.expr = ""
        elif key == "⌫":
            self.expr = self.expr[:-1]
        elif key == "=":
            self.evaluate()
            return
        else:
            self.expr += key
        self.display.setText(self.expr or "0")

    def evaluate(self):
        expr = (self.expr.replace("×", "*").replace("÷", "/")
                .replace("−", "-").replace("%", "/100"))
        try:
            value = eval(expr, {"__builtins__": {}}, {})  # أرقام وعوامل فقط
            if isinstance(value, float) and value.is_integer():
                value = int(value)
            self.expr = f"{value:,}" if isinstance(value, (int, float)) else str(value)
            self.expr = self.expr.replace(",", "")
            self.display.setText(f"{value:,}" if isinstance(value, (int, float))
                                 else str(value))
        except Exception:
            self.display.setText("خطأ")
            self.expr = ""

    def keyPressEvent(self, event):
        key = event.text()
        mapping = {"*": "×", "/": "÷", "-": "−", "+": "+", "%": "%",
                   ".": ".", "=": "=", "\r": "=", "\n": "="}
        if key.isdigit():
            self.press(key)
        elif key in mapping:
            self.press(mapping[key])
        elif event.key() == Qt.Key_Backspace:
            self.press("⌫")
        elif event.key() == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)
