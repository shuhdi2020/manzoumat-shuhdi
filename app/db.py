# -*- coding: utf-8 -*-
"""قاعدة بيانات منظومة شُهدي — SQLite محلية، تعمل بدون إنترنت.

المبدأ الحاكم: مصدر واحد للحقيقة. القيود والحركات هي الأصل،
وكل الأرصدة مشتقة منها لحظياً — لا أرصدة مخزنة قابلة للاختلاف.
"""
import hashlib
import os
import secrets
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'cashier',  -- manager/cashier/accountant/store
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    type TEXT NOT NULL  -- asset/liability/equity/revenue/expense
);
CREATE TABLE IF NOT EXISTS journal_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_date TEXT NOT NULL,
    doc_type TEXT NOT NULL,
    doc_id INTEGER,
    memo TEXT,
    user_id INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS journal_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL REFERENCES journal_entries(id),
    account_id INTEGER NOT NULL REFERENCES accounts(id),
    debit INTEGER NOT NULL DEFAULT 0,
    credit INTEGER NOT NULL DEFAULT 0,
    party_id INTEGER
);
CREATE TABLE IF NOT EXISTS parties (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'customer',  -- customer/supplier/both
    phone TEXT,
    area TEXT,
    sale_type TEXT NOT NULL DEFAULT 'retail',  -- retail/wholesale1/wholesale2/cost
    debt_ceiling INTEGER NOT NULL DEFAULT 0,   -- 0 = بلا سقف
    opening_balance INTEGER NOT NULL DEFAULT 0, -- موجب: عليه للمحل، سالب: له عند المحل
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS item_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS warehouses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    group_id INTEGER REFERENCES item_groups(id),
    warehouse_id INTEGER REFERENCES warehouses(id),
    unit TEXT NOT NULL DEFAULT 'قطعة',
    pack_qty INTEGER NOT NULL DEFAULT 1000,       -- مقدار العبوة (ملي)
    cost_avg INTEGER NOT NULL DEFAULT 0,          -- متوسط تكلفة الوحدة (وحدات صغرى)
    price_retail INTEGER NOT NULL DEFAULT 0,
    price_wholesale1 INTEGER NOT NULL DEFAULT 0,
    price_wholesale2 INTEGER NOT NULL DEFAULT 0,
    reorder_limit INTEGER NOT NULL DEFAULT 0,     -- حد الطلب (ملي)
    expiry_date TEXT,                              -- تاريخ انتهاء الصلاحية
    photo_path TEXT,
    is_service INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS item_barcodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL REFERENCES items(id),
    barcode TEXT NOT NULL UNIQUE,
    unit_name TEXT NOT NULL DEFAULT 'قطعة',
    pack_qty INTEGER NOT NULL DEFAULT 1000,  -- كم وحدة أساسية في هذه الوحدة (ملي)
    price INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS stock_moves (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL REFERENCES items(id),
    warehouse_id INTEGER,
    qty_in INTEGER NOT NULL DEFAULT 0,   -- ملي
    qty_out INTEGER NOT NULL DEFAULT 0,  -- ملي
    unit_cost INTEGER NOT NULL DEFAULT 0,
    doc_type TEXT NOT NULL,
    doc_id INTEGER,
    move_date TEXT NOT NULL,
    user_id INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL UNIQUE,
    type TEXT NOT NULL,  -- sale/sale_return/purchase/purchase_return
    party_id INTEGER REFERENCES parties(id),
    invoice_date TEXT NOT NULL,
    subtotal INTEGER NOT NULL DEFAULT 0,
    discount INTEGER NOT NULL DEFAULT 0,
    total INTEGER NOT NULL DEFAULT 0,
    paid INTEGER NOT NULL DEFAULT 0,
    cost_total INTEGER NOT NULL DEFAULT 0,
    profit INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'posted',  -- posted/held/cancelled
    ref_invoice_id INTEGER,
    notes TEXT,
    user_id INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS invoice_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id INTEGER NOT NULL REFERENCES invoices(id),
    item_id INTEGER NOT NULL REFERENCES items(id),
    barcode TEXT,
    qty INTEGER NOT NULL,          -- وحدات أساسية (ملي)
    unit_price INTEGER NOT NULL,   -- سعر الوحدة الأساسية
    line_total INTEGER NOT NULL,
    unit_cost INTEGER NOT NULL DEFAULT 0,
    line_cost INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS cash_moves (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cashbox TEXT NOT NULL DEFAULT 'main',
    direction TEXT NOT NULL,  -- in/out
    amount INTEGER NOT NULL,
    kind TEXT NOT NULL,       -- sale/payment_in/payment_out/expense/revenue/day_close_deposit/adjust
    doc_type TEXT,
    doc_id INTEGER,
    move_date TEXT NOT NULL,
    user_id INTEGER,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS day_closes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    close_date TEXT NOT NULL,
    cashbox TEXT NOT NULL DEFAULT 'main',
    expected INTEGER NOT NULL,
    actual INTEGER NOT NULL,
    diff INTEGER NOT NULL,
    reason TEXT NOT NULL,
    user_id INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    action TEXT NOT NULL,
    entity TEXT,
    entity_id INTEGER,
    details TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_jl_account ON journal_lines(account_id);
CREATE INDEX IF NOT EXISTS idx_jl_party ON journal_lines(party_id);
CREATE INDEX IF NOT EXISTS idx_sm_item ON stock_moves(item_id);
CREATE INDEX IF NOT EXISTS idx_inv_type_date ON invoices(type, invoice_date);
CREATE INDEX IF NOT EXISTS idx_cm_date ON cash_moves(move_date);
"""

# دليل الحسابات الأساسي
CHART = [
    ("1010", "الصندوق", "asset"),
    ("1020", "الخزينة", "asset"),
    ("1030", "المصرف", "asset"),
    ("1040", "المخزون", "asset"),
    ("1050", "ذمم العملاء", "asset"),
    ("1060", "أصول ثابتة", "asset"),
    ("1070", "مجمع إهلاك الأصول", "asset"),
    ("2010", "ذمم الموردين", "liability"),
    ("3010", "رأس المال", "equity"),
    ("3020", "أرصدة افتتاحية", "equity"),
    ("4010", "المبيعات", "revenue"),
    ("4020", "مردودات المبيعات", "revenue"),
    ("4030", "إيرادات أخرى", "revenue"),
    ("4040", "خصم مكتسب", "revenue"),
    ("5010", "تكلفة البضاعة المباعة", "expense"),
    ("5020", "المصروفات", "expense"),
    ("5030", "خصم مسموح به", "expense"),
    ("5040", "تالف ومنتهي الصلاحية", "expense"),
    ("5050", "فروقات الصندوق", "expense"),
    ("5060", "المرتبات", "expense"),
    ("5070", "إهلاك الأصول", "expense"),
]


def default_db_path() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, "ManzoumatShuhdi")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "data.db")


def connect(path: str = None) -> sqlite3.Connection:
    con = sqlite3.connect(path or default_db_path())
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=FULL")
    return con


def init_db(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)
    cols = [r[1] for r in con.execute("PRAGMA table_info(items)")]
    if "expiry_date" not in cols:
        con.execute("ALTER TABLE items ADD COLUMN expiry_date TEXT")
    con.executescript(EXTRA_SCHEMA)
    for code, name, typ in CHART:
        con.execute(
            "INSERT OR IGNORE INTO accounts(code,name,type) VALUES(?,?,?)",
            (code, name, typ),
        )
    con.execute("INSERT OR IGNORE INTO warehouses(name) VALUES('الصالة')")
    defaults = {
        "currency": "جنيه سوداني",
        "decimals": "0",
        "shop_name": "",
        "setup_done": "0",
        "allow_negative_sale": "0",
        "debt_ceiling_mode": "warn",  # warn/block
    }
    for k, v in defaults.items():
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
    con.commit()


def hash_password(password: str, salt: str = None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                  bytes.fromhex(salt), 120_000)
    return digest.hex(), salt


def verify_password(password: str, stored_hash: str, salt: str) -> bool:
    digest, _ = hash_password(password, salt)
    return secrets.compare_digest(digest, stored_hash)

EXTRA_SCHEMA = """
CREATE TABLE IF NOT EXISTS fixed_assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    cost INTEGER NOT NULL,
    purchase_date TEXT NOT NULL,
    life_months INTEGER NOT NULL DEFAULT 60,
    salvage INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS employees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    salary INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS payroll_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    period TEXT NOT NULL,
    total INTEGER NOT NULL,
    run_date TEXT NOT NULL,
    user_id INTEGER
);
"""
