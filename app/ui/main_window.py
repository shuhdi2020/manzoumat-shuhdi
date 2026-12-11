# -*- coding: utf-8 -*-
"""النافذة الرئيسية — تنقّل جانبي بسيط، اسم المنظومة على كل الشاشات."""
import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton, QScrollArea,
    QScroller, QStackedWidget,
    QVBoxLayout, QWidget,
)

from ..config import APP_NAME, DESIGNER_NAME
from .pages import (AboutPage, CashboxPage, DashboardPage, ExpensesPage, ItemsPage,
                    PartiesPage, PurchasesPage, ReportsPage, SettingsPage)
from .calculator import CalculatorDialog
from .pos import PosPage

PAGES = [
    ("لوحة المتابعة", "dashboard"),
    ("نقطة البيع", "pos"),
    ("ترجيع مبيعات", "returns"),
    ("الأصناف", "items"),
    ("العملاء والموردون", "parties"),
    ("المشتريات", "purchases"),
    ("المصروفات والإيرادات", "expenses"),
    ("الصندوق وتسكير اليوم", "cashbox"),
    ("التقارير", "reports"),
    ("الإعدادات والمستخدمون", "settings"),
    ("حول المنظومة", "about"),
]

ROLES = {"manager": "مدير", "cashier": "كاشير",
         "accountant": "محاسب", "store": "مخزن"}


class MainWindow(QMainWindow):
    def __init__(self, con, user):
        super().__init__()
        self.con, self.user = con, user
        self.setWindowTitle(APP_NAME)
        self.resize(1280, 800)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(250)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 20, 16, 16)
        side.setSpacing(6)
        brand = QLabel("شُهدي")
        brand.setObjectName("brand")
        brand.setAlignment(Qt.AlignCenter)
        side.addWidget(brand)
        sub = QLabel(APP_NAME)
        sub.setObjectName("brandSub")
        sub.setAlignment(Qt.AlignCenter)
        side.addWidget(sub)
        side.addSpacing(18)

        self.stack = QStackedWidget()
        self.pages = {
            "dashboard": DashboardPage(con, user),
            "pos": PosPage(con, user, "sale"),
            "returns": PosPage(con, user, "return"),
            "items": ItemsPage(con, user),
            "parties": PartiesPage(con, user),
            "purchases": PurchasesPage(con, user),
            "expenses": ExpensesPage(con, user),
            "cashbox": CashboxPage(con, user),
            "reports": ReportsPage(con, user),
            "settings": SettingsPage(con, user),
            "about": AboutPage(con, user),
        }
        self.nav_buttons = {}
        for label, key in PAGES:
            btn = QPushButton(label)
            btn.setProperty("class", "nav")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self.show_page(k))
            side.addWidget(btn)
            self.nav_buttons[key] = btn
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            QScroller.grabGesture(scroll.viewport(),
                                  QScroller.LeftMouseButtonGesture)
            scroll.setWidget(self.pages[key])
            self.stack.addWidget(scroll)
        side.addStretch()
        self.clock_label = QLabel("")
        self.clock_label.setObjectName("brand")
        self.clock_label.setAlignment(Qt.AlignCenter)
        side.addWidget(self.clock_label)
        self.date_label = QLabel("")
        self.date_label.setObjectName("brandSub")
        self.date_label.setAlignment(Qt.AlignCenter)
        side.addWidget(self.date_label)
        calc_btn = QPushButton("🧮  الحاسبة")
        calc_btn.setProperty("class", "nav")
        calc_btn.setCursor(Qt.PointingHandCursor)
        calc_btn.clicked.connect(lambda: CalculatorDialog(self).exec())
        side.addWidget(calc_btn)
        side.addSpacing(10)
        who = QLabel(f"{user['username']} — {ROLES.get(user['role'], user['role'])}")
        who.setObjectName("brandSub")
        who.setAlignment(Qt.AlignCenter)
        side.addWidget(who)

        side_scroll = QScrollArea()
        side_scroll.setWidgetResizable(True)
        side_scroll.setFrameShape(QFrame.NoFrame)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        QScroller.grabGesture(side_scroll.viewport(),
                              QScroller.LeftMouseButtonGesture)
        side_scroll.setWidget(sidebar)
        layout.addWidget(side_scroll)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        header = QFrame()
        header.setObjectName("sidebar")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(24, 10, 24, 10)
        self.header_date = QLabel("")
        self.header_date.setObjectName("brandSub")
        self.header_date.setStyleSheet("font-size:17px;")
        self.header_clock = QLabel("")
        self.header_clock.setObjectName("brand")
        self.header_clock.setStyleSheet("font-size:26px;")
        header_layout.addWidget(self.header_date)
        header_layout.addStretch()
        header_layout.addWidget(self.header_clock)
        content_layout.addWidget(header)
        content_layout.addWidget(self.stack, 1)
        layout.addWidget(content, 1)
        self.setCentralWidget(central)
        self.statusBar().showMessage(f"{APP_NAME} — {DESIGNER_NAME}")
        self._tick()
        timer = QTimer(self)
        timer.timeout.connect(self._tick)
        timer.start(1000)
        self.show_page("dashboard")

    def _tick(self):
        days = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس",
                "الجمعة", "السبت", "الأحد"]
        now = datetime.datetime.now()
        clock = now.strftime("%I:%M:%S %p").replace("AM", "صباحاً").replace("PM", "مساءً")
        date = f"{days[now.weekday()]} — {now.strftime('%Y-%m-%d')}"
        self.clock_label.setText(clock)
        self.date_label.setText(date)
        if hasattr(self, "header_clock"):
            self.header_clock.setText(clock)
            self.header_date.setText(date)

    def show_page(self, key):
        for k, btn in self.nav_buttons.items():
            btn.setChecked(k == key)
        page = self.pages[key]
        self.stack.setCurrentIndex([k for _, k in PAGES].index(key))
        if hasattr(page, "refresh"):
            page.refresh()
        if hasattr(page, "refresh_parties"):
            page.refresh_parties()
        if hasattr(page, "refresh_suppliers"):
            page.refresh_suppliers()
