# -*- coding: utf-8 -*-
"""منظومة شُهدي — نقطة التشغيل: إعداد أولي، دخول، نافذة رئيسية.
تعمل كلياً بدون إنترنت. هوية المصمم في الدخول و«حول» فقط."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit,
    QPushButton, QVBoxLayout, QWidget,
)


class EnterTraversal(QObject):
    """Enter ينقل للخانة التالية في كل البرنامج، وفي آخر خانة ينفذ."""
    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress and event.key() in (
                Qt.Key_Return, Qt.Key_Enter):
            focus = QApplication.focusWidget()
            if isinstance(focus, (QLineEdit, QComboBox)):
                # خانة بحث نقطة البيع تنفذ الإضافة بنفسها
                if focus.property("enter_executes"):
                    return False
                if not focus.focusNextChild():
                    window = focus.window()
                    for btn in window.findChildren(QPushButton):
                        if btn.property("class") == "primary" and btn.isVisible():
                            btn.click()
                            break
                return True
        return False

from app import db as dbmod
from app import services as svc
from app.config import APP_NAME, DESIGNER_NAME, DESIGNER_PHONE
from app.ui import widgets as W
from app.ui.main_window import MainWindow
from app.ui.theme import apply_theme


class SetupDialog(QDialog):
    """إعداد أولي: اسم المحل اختياري، المدير يُختار هنا — لا حساب افتراضي."""

    def __init__(self, con):
        super().__init__()
        self.con = con
        self.setWindowTitle(APP_NAME)
        self.setMinimumWidth(460)
        root = QVBoxLayout(self)
        brand = QLabel("شُهدي")
        brand.setObjectName("brand")
        brand.setAlignment(Qt.AlignCenter)
        root.addWidget(brand)
        root.addWidget(QLabel("أهلاً بك في منظومة شُهدي — إعداد أولي بسيط"))
        form = QFormLayout()
        self.shop = QLineEdit()
        self.shop.setPlaceholderText("اختياري")
        self.currency = QComboBox()
        self.currency.addItems(["جنيه سوداني", "ريال سعودي", "درهم إماراتي",
                                "جنيه مصري", "دينار ليبي", "دولار"])
        self.username = QLineEdit()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        form.addRow("اسم المحل", self.shop)
        form.addRow("العملة", self.currency)
        form.addRow("اسم المدير", self.username)
        form.addRow("كلمة السر", self.password)
        root.addLayout(form)
        save = W.primary_btn("بدء العمل")
        save.clicked.connect(self.save)
        root.addWidget(save)
        credit = QLabel(f"تطوير وتصميم: {DESIGNER_NAME} — {DESIGNER_PHONE}")
        credit.setAlignment(Qt.AlignCenter)
        credit.setProperty("class", "hint")
        root.addWidget(credit)

    def save(self):
        if not self.username.text().strip():
            W.show_error(self, "اكتب اسم المدير")
            return
        try:
            svc.create_user(self.con, self.username.text(), self.password.text(),
                            "manager")
            self.con.execute("UPDATE settings SET value=? WHERE key='shop_name'",
                             (self.shop.text().strip(),))
            self.con.execute("UPDATE settings SET value=? WHERE key='currency'",
                             (self.currency.currentText(),))
            self.con.execute("UPDATE settings SET value='1' WHERE key='setup_done'")
            self.con.commit()
        except svc.BusinessError as exc:
            self.con.rollback()
            W.show_error(self, str(exc))
            return
        self.accept()


class LoginDialog(QDialog):
    def __init__(self, con):
        super().__init__()
        self.con = con
        self.user = None
        self.setWindowTitle(APP_NAME)
        self.setMinimumWidth(420)
        root = QVBoxLayout(self)
        brand = QLabel("شُهدي")
        brand.setObjectName("brand")
        brand.setAlignment(Qt.AlignCenter)
        root.addWidget(brand)
        sub = QLabel(APP_NAME)
        sub.setAlignment(Qt.AlignCenter)
        root.addWidget(sub)
        form = QFormLayout()
        self.username = QComboBox()
        self.username.setEditable(True)
        for r in con.execute("SELECT username FROM users WHERE active=1 ORDER BY username"):
            self.username.addItem(r[0])
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.password.returnPressed.connect(self.login)
        form.addRow("اسم المستخدم", self.username)
        form.addRow("كلمة السر", self.password)
        root.addLayout(form)
        btn = W.primary_btn("دخول")
        btn.clicked.connect(self.login)
        root.addWidget(btn)
        credit = QLabel(f"تطوير وتصميم: {DESIGNER_NAME} — {DESIGNER_PHONE}")
        credit.setAlignment(Qt.AlignCenter)
        credit.setProperty("class", "hint")
        root.addWidget(credit)

    def login(self):
        try:
            self.user = svc.authenticate(self.con, self.username.currentText(),
                                         self.password.text())
        except svc.BusinessError as exc:
            W.show_error(self, str(exc))
            return
        self.accept()


def main():
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setLayoutDirection(Qt.RightToLeft)
    apply_theme(app)
    traversal = EnterTraversal(app)
    app.installEventFilter(traversal)
    icon_path = os.path.join(os.path.dirname(__file__), "..", "assets", "shuhdi.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))
    con = dbmod.connect()
    dbmod.init_db(con)
    setup_done = con.execute(
        "SELECT value FROM settings WHERE key='setup_done'").fetchone()[0]
    if setup_done != "1":
        if not SetupDialog(con).exec():
            return 0
    login = LoginDialog(con)
    if not login.exec():
        return 0
    window = MainWindow(con, login.user)
    window.showMaximized()
    code = app.exec()
    # نسخ احتياطي تلقائي عند الإغلاق
    try:
        import datetime
        folder = os.path.join(os.path.dirname(dbmod.default_db_path()), "backups")
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        svc.backup_db(con, os.path.join(folder, f"backup-{stamp}.db"))
    except Exception:
        pass
    return code


if __name__ == "__main__":
    sys.exit(main())
