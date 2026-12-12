# -*- coding: utf-8 -*-
"""هوية منظومة شُهدي البصرية: كحلي فخم وذهبي، خط عربي كبير واضح."""
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from ..config import COLORS as C

QSS = f"""
* {{ font-family: "Segoe UI", "Tahoma", sans-serif; font-size: 15px; color: {C['ink']}; }}
QMainWindow, QDialog {{ background: {C['ivory']}; }}
QWidget#sidebar {{ background: {C['navy_dark']}; }}
QLabel#brand {{ color: {C['gold']}; font-size: 28px; font-weight: 900; font-family: 'Lemonada', sans-serif; letter-spacing: 1px; padding: 16px 10px 12px 10px; }}
QLabel#brandSub {{ color: {C['gold_light']}; font-size: 12px; }}
QPushButton.nav {{
    background: transparent; color: #D8DEEA; border: none; text-align: left;
    padding: 12px 16px; font-size: 16px; border-radius: 10px;
}}
QPushButton.nav:hover {{ background: {C['navy_soft']}; color: white; }}
QPushButton.nav:checked {{ background: {C['gold']}; color: {C['navy_dark']}; font-weight: bold; }}
QLabel#pageTitle {{ font-size: 24px; font-weight: bold; color: {C['navy']}; }}
QLabel.returnTitle {{ font-size: 24px; font-weight: bold; color: {C['red']}; }}
QLabel.returnBadge {{
    background: #FDECEA; color: {C['red']}; font-weight: bold; font-size: 14px;
    border: 1px solid #E8B4AE; border-radius: 10px; padding: 4px 14px;
}}
QLabel.hint {{ color: {C['muted']}; font-size: 13px; }}
QFrame.card {{
    background: {C['white']}; border: 1px solid {C['line']}; border-radius: 14px;
}}
QLabel.cardTitle {{ color: {C['muted']}; font-size: 13px; }}
QLabel.cardValue {{ font-size: 26px; font-weight: bold; color: {C['navy']}; }}
QPushButton.primary {{
    background: {C['gold']}; color: {C['navy_dark']}; font-weight: bold;
    border: none; border-radius: 10px; padding: 10px 22px; font-size: 16px;
}}
QPushButton.primary:hover {{ background: {C['gold_light']}; }}
QPushButton.returnPrimary {{
    background: {C['red']}; color: white; font-weight: bold;
    border: none; border-radius: 10px; padding: 10px 22px; font-size: 16px;
}}
QPushButton.returnPrimary:hover {{ background: #A93226; }}
QPushButton.ghost {{
    background: {C['white']}; color: {C['navy']}; border: 1px solid {C['line']};
    border-radius: 10px; padding: 10px 18px; font-size: 15px;
}}
QPushButton.ghost:hover {{ border-color: {C['gold']}; }}
QPushButton.danger {{
    background: {C['red']}; color: white; font-weight: bold;
    border: none; border-radius: 10px; padding: 10px 18px;
}}
QPushButton.edit {{
    background: {C['white']}; color: {C['navy']}; font-weight: bold;
    border: 1px solid {C['gold']}; border-radius: 10px; padding: 10px 18px;
}}
QPushButton.edit:hover {{ background: {C['gold_light']}; }}
QPushButton.dangerSoft {{
    background: #FDECEA; color: {C['red']}; font-weight: bold;
    border: 1px solid #E8B4AE; border-radius: 10px; padding: 10px 18px;
}}
QPushButton.dangerSoft:hover {{ background: #FADBD8; }}
QPushButton.deleteLine {{
    background: #FDECEA; color: {C['red']}; font-weight: bold; font-size: 16px;
    border: 1px solid #E8B4AE; border-radius: 8px; padding: 2px 10px; margin: 3px 8px;
}}
QPushButton.deleteLine:hover {{ background: #C0392B; color: white; }}
QPushButton:disabled {{
    background: #ECE7DA; color: #A39E8F; border: 1px solid {C['line']};
}}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit {{
    background: {C['white']}; border: 1px solid {C['line']}; border-radius: 9px;
    padding: 8px 10px; font-size: 16px; selection-background-color: {C['gold']};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 2px solid {C['gold']};
}}
QTableWidget {{
    background: {C['white']}; border: 1px solid {C['line']}; border-radius: 12px;
    gridline-color: {C['line']}; font-size: 15px;
}}
QHeaderView::section {{
    background: {C['navy']}; color: white; font-weight: bold;
    padding: 8px; border: none; font-size: 14px;
}}
QTableWidget::item:selected {{ background: {C['gold_light']}; color: {C['navy_dark']}; }}
QTableWidget.returnTable {{ border: 2px solid #E8B4AE; }}
QTableWidget.returnTable QHeaderView::section {{ background: #922B21; color: white; }}
QTableWidget.returnTable::item:selected {{ background: #FADBD8; color: {C['ink']}; }}
QLabel.total {{ font-size: 30px; font-weight: bold; color: {C['navy']}; }}
QLabel.totalReturn {{ font-size: 30px; font-weight: bold; color: {C['red']}; }}
QLabel.ok {{ color: {C['green']}; font-weight: bold; }}
QLabel.bad {{ color: {C['red']}; font-weight: bold; }}
QLabel.warn {{ color: {C['amber']}; font-weight: bold; }}
QStatusBar {{ background: {C['navy_dark']}; color: #D8DEEA; }}
"""


def apply_theme(app: QApplication):
    app.setStyleSheet(QSS)
    font = QFont("Segoe UI", 11)
    app.setFont(font)
