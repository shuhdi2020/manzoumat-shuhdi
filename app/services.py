# -*- coding: utf-8 -*-
"""محرك منظومة شُهدي المحاسبي.

قواعد ملزمة:
- كل عملية تولّد قيداً مزدوجاً متوازناً، وإلا رُفض الحفظ.
- الأرصدة مشتقة من القيود والحركات دائماً — لا تحديث يدوي أبداً.
- التكلفة بمتوسط مرجح متحرك، وربح الفاتورة محفوظ لحظة بيعها.
- فروقات تسكير الصندوق عبر حساب «فروقات الصندوق» مع سبب موثق،
  ولا تُعتبر إيراداً أو مصروفاً عادياً تلقائياً.
"""
import datetime
import os
import shutil
import sqlite3

from . import db as dbmod


class BusinessError(Exception):
    """خطأ عمل يُعرض للمستخدم بلغة واضحة."""


def today() -> str:
    return datetime.date.today().isoformat()


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def audit(con, user_id, action, entity=None, entity_id=None, details=None):
    con.execute(
        "INSERT INTO audit_log(user_id,action,entity,entity_id,details) VALUES(?,?,?,?,?)",
        (user_id, action, entity, entity_id, details),
    )


def account_id(con, code: str) -> int:
    row = con.execute("SELECT id FROM accounts WHERE code=?", (code,)).fetchone()
    if not row:
        raise BusinessError(f"حساب غير موجود: {code}")
    return row[0]


def post_journal(con, entry_date, doc_type, doc_id, memo, user_id, lines):
    """lines: [(code, debit, credit, party_id)] — يجب أن يتوازن القيد."""
    total_debit = sum(l[1] for l in lines)
    total_credit = sum(l[2] for l in lines)
    if total_debit != total_credit:
        raise BusinessError("قيد غير متوازن — رُفض الحفظ")
    if total_debit == 0:
        return None
    cur = con.execute(
        "INSERT INTO journal_entries(entry_date,doc_type,doc_id,memo,user_id) VALUES(?,?,?,?,?)",
        (entry_date, doc_type, doc_id, memo, user_id),
    )
    entry_id = cur.lastrowid
    for code, debit, credit, party_id in lines:
        if debit == 0 and credit == 0:
            continue
        con.execute(
            "INSERT INTO journal_lines(entry_id,account_id,debit,credit,party_id) VALUES(?,?,?,?,?)",
            (entry_id, account_id(con, code), debit, credit, party_id),
        )
    return entry_id


# ---------------------------------------------------------------- المستخدمون
ROLES = ("manager", "cashier", "accountant", "store")


def create_user(con, username, password, role="cashier", user_id=None):
    if not username.strip():
        raise BusinessError("اكتب اسم المستخدم")
    if role not in ROLES:
        raise BusinessError("دور غير معروف")
    if len(password) < 4:
        raise BusinessError("كلمة السر قصيرة — 4 خانات على الأقل")
    digest, salt = dbmod.hash_password(password)
    try:
        cur = con.execute(
            "INSERT INTO users(username,password_hash,salt,role) VALUES(?,?,?,?)",
            (username.strip(), digest, salt, role),
        )
    except sqlite3.IntegrityError:
        raise BusinessError("اسم المستخدم موجود أصلاً")
    audit(con, user_id, "إضافة مستخدم", "user", cur.lastrowid,
          f"{username.strip()} — {role}")
    return cur.lastrowid


def _get_user(con, user_id):
    row = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if not row:
        raise BusinessError("المستخدم غير موجود")
    return row


def _active_managers(con):
    return con.execute(
        "SELECT COUNT(*) FROM users WHERE role='manager' AND active=1").fetchone()[0]


def update_user_role(con, target_id, role, actor_id=None):
    if role not in ROLES:
        raise BusinessError("دور غير معروف")
    target = _get_user(con, target_id)
    if (target["role"] == "manager" and target["active"] and role != "manager"
            and _active_managers(con) <= 1):
        raise BusinessError("لا يمكن تغيير دور آخر مدير نشط — عيّن مديراً آخر أولاً")
    con.execute("UPDATE users SET role=? WHERE id=?", (role, target_id))
    audit(con, actor_id, "تعديل دور مستخدم", "user", target_id,
          f"{target['username']}: {target['role']} ← {role}")


def reset_user_password(con, target_id, new_password, actor_id=None):
    target = _get_user(con, target_id)
    if len(new_password or "") < 4:
        raise BusinessError("كلمة السر قصيرة — 4 خانات على الأقل")
    digest, salt = dbmod.hash_password(new_password)
    con.execute("UPDATE users SET password_hash=?,salt=? WHERE id=?",
                (digest, salt, target_id))
    audit(con, actor_id, "إعادة تعيين كلمة سر", "user", target_id,
          target["username"])


def set_user_active(con, target_id, active, actor_id=None):
    target = _get_user(con, target_id)
    if not active and actor_id is not None and int(actor_id) == int(target_id):
        raise BusinessError("لا يمكنك تعطيل حسابك بنفسك")
    if (not active and target["role"] == "manager" and target["active"]
            and _active_managers(con) <= 1):
        raise BusinessError("لا يمكن تعطيل آخر مدير نشط — عيّن مديراً آخر أولاً")
    con.execute("UPDATE users SET active=? WHERE id=?",
                (1 if active else 0, target_id))
    audit(con, actor_id, "تفعيل مستخدم" if active else "تعطيل مستخدم",
          "user", target_id, target["username"])


def update_user(con, target_id, username, role, new_password=None, actor_id=None):
    """تعديل اسم/دور/كلمة سر مستخدم — حفظ صريح وتدقيق لكل تغيير."""
    target = _get_user(con, target_id)
    username = (username or "").strip()
    if not username:
        raise BusinessError("اكتب اسم المستخدم")
    if role not in ROLES:
        raise BusinessError("دور غير معروف")
    if con.execute("SELECT 1 FROM users WHERE username=? AND id!=?",
                   (username, target_id)).fetchone():
        raise BusinessError(f"اسم المستخدم «{username}» موجود أصلاً — اختر اسماً آخر")
    if (target["role"] == "manager" and target["active"] and role != "manager"
            and _active_managers(con) <= 1):
        raise BusinessError("لا يمكن تخفيض دور آخر مدير نشط — عيّن مديراً آخر أولاً")
    if new_password and len(new_password) < 4:
        raise BusinessError("كلمة السر قصيرة — 4 خانات على الأقل")
    changed = False
    if username != target["username"]:
        con.execute("UPDATE users SET username=? WHERE id=?", (username, target_id))
        audit(con, actor_id, "تعديل اسم مستخدم", "user", target_id,
              f"{target['username']} ← {username}")
        changed = True
    if role != target["role"]:
        con.execute("UPDATE users SET role=? WHERE id=?", (role, target_id))
        audit(con, actor_id, "تعديل دور مستخدم", "user", target_id,
              f"{username}: {target['role']} ← {role}")
        changed = True
    if new_password:
        digest, salt = dbmod.hash_password(new_password)
        con.execute("UPDATE users SET password_hash=?,salt=? WHERE id=?",
                    (digest, salt, target_id))
        audit(con, actor_id, "إعادة تعيين كلمة سر", "user", target_id, username)
        changed = True
    if not changed:
        raise BusinessError("لا يوجد تغيير لحفظه — عدّل قيمة واحدة على الأقل")
    return _get_user(con, target_id)


def user_has_history(con, target_id):
    """أي أثر للمستخدم: تدقيق قام به أو حركات باسمه (عدا سجل إنشائه)."""
    if con.execute("SELECT 1 FROM audit_log WHERE user_id=? LIMIT 1",
                   (target_id,)).fetchone():
        return True
    if con.execute(
            "SELECT 1 FROM audit_log WHERE entity='user' AND entity_id=?"
            " AND action!='إضافة مستخدم' LIMIT 1", (target_id,)).fetchone():
        return True
    for table in ("journal_entries", "stock_moves", "invoices",
                  "cash_moves", "day_closes", "payroll_runs"):
        try:
            if con.execute(f"SELECT 1 FROM {table} WHERE user_id=? LIMIT 1",
                           (target_id,)).fetchone():
                return True
        except sqlite3.OperationalError:
            continue
    return False


def delete_user(con, target_id, actor_id=None):
    """حذف نهائي فقط لمستخدم بلا تاريخ؛ صاحب التاريخ يُعطَّل لا يُمحى."""
    target = _get_user(con, target_id)
    if actor_id is not None and int(actor_id) == int(target_id):
        raise BusinessError("لا يمكنك حذف حسابك بنفسك")
    if (target["role"] == "manager" and target["active"]
            and _active_managers(con) <= 1):
        raise BusinessError("لا يمكن حذف آخر مدير نشط — عيّن مديراً آخر أولاً")
    if user_has_history(con, target_id):
        raise BusinessError(
            f"المستخدم «{target['username']}» له سجل تدقيق أو حركات، "
            "فلا يُحذف نهائياً حتى يبقى الأثر — البديل: عطّله بزر التعطيل")
    con.execute("DELETE FROM users WHERE id=?", (target_id,))
    audit(con, actor_id, "حذف مستخدم نهائياً", "user", target_id,
          target["username"])


def authenticate(con, username, password):
    row = con.execute(
        "SELECT * FROM users WHERE username=? AND active=1", (username.strip(),)
    ).fetchone()
    if not row or not dbmod.verify_password(password, row["password_hash"], row["salt"]):
        raise BusinessError("اسم المستخدم أو كلمة السر غير صحيحة")
    return row


# ---------------------------------------------------------------- الأطراف
def add_party(con, name, kind="customer", phone="", area="", sale_type="retail",
              debt_ceiling=0, opening_balance=0, user_id=None):
    """opening_balance موجب: عليه للمحل، سالب: له عند المحل."""
    if not name.strip():
        raise BusinessError("اكتب اسم العميل/المورد")
    cur = con.execute(
        "INSERT INTO parties(name,kind,phone,area,sale_type,debt_ceiling,opening_balance)"
        " VALUES(?,?,?,?,?,?,?)",
        (name.strip(), kind, phone, area, sale_type, debt_ceiling, opening_balance),
    )
    party_id = cur.lastrowid
    if opening_balance:
        if opening_balance > 0:
            lines = [("1050", opening_balance, 0, party_id),
                     ("3020", 0, opening_balance, None)]
        else:
            lines = [("3020", -opening_balance, 0, None),
                     ("2010", 0, -opening_balance, party_id)]
        post_journal(con, today(), "opening_party", party_id,
                     f"رصيد أول مدة: {name}", user_id, lines)
    audit(con, user_id, "إضافة طرف", "party", party_id, name)
    return party_id


def party_balance(con, party_id) -> int:
    """موجب: عليه للمحل. سالب: له عند المحل. مشتق من القيود دائماً."""
    row = con.execute(
        "SELECT COALESCE(SUM(debit-credit),0) FROM journal_lines WHERE party_id=?",
        (party_id,),
    ).fetchone()
    return row[0]


def update_party(con, party_id, name, kind="customer", phone="", area="",
                 sale_type="retail", debt_ceiling=0, user_id=None):
    """تعديل بطاقة الطرف فقط — الرصيد الافتتاحي قيد مرحّل لا يُعدَّل من هنا."""
    if not name.strip():
        raise BusinessError("اكتب اسم العميل/المورد")
    if kind not in ("customer", "supplier", "both"):
        raise BusinessError("نوع طرف غير معروف")
    if debt_ceiling < 0:
        raise BusinessError("سقف الدين لا يكون سالباً")
    row = con.execute("SELECT * FROM parties WHERE id=?", (party_id,)).fetchone()
    if not row:
        raise BusinessError("العميل/المورد غير موجود")
    con.execute(
        "UPDATE parties SET name=?,kind=?,phone=?,area=?,sale_type=?,debt_ceiling=?"
        " WHERE id=?",
        (name.strip(), kind, phone.strip(), area.strip(), sale_type,
         debt_ceiling, party_id))
    audit(con, user_id, "تعديل طرف", "party", party_id,
          f"{row['name']} ← {name.strip()}")


def party_has_movements(con, party_id) -> bool:
    return bool(
        con.execute("SELECT 1 FROM invoices WHERE party_id=? LIMIT 1",
                    (party_id,)).fetchone()
        or con.execute("SELECT 1 FROM journal_lines WHERE party_id=? LIMIT 1",
                       (party_id,)).fetchone())


def delete_or_deactivate_party(con, party_id, user_id=None) -> str:
    """حذف فعلي بلا حركات؛ تعطيل مع رصيد/حركات حفاظاً على التاريخ."""
    row = con.execute("SELECT * FROM parties WHERE id=?", (party_id,)).fetchone()
    if not row:
        raise BusinessError("العميل/المورد غير موجود")
    if party_balance(con, party_id) != 0 or party_has_movements(con, party_id):
        con.execute("UPDATE parties SET active=0 WHERE id=?", (party_id,))
        audit(con, user_id, "تعطيل طرف", "party", party_id, row["name"])
        return "deactivated"
    con.execute("DELETE FROM parties WHERE id=?", (party_id,))
    audit(con, user_id, "حذف طرف", "party", party_id, row["name"])
    return "deleted"


def reactivate_party(con, party_id, user_id=None):
    row = con.execute("SELECT name FROM parties WHERE id=?", (party_id,)).fetchone()
    if not row:
        raise BusinessError("العميل/المورد غير موجود")
    con.execute("UPDATE parties SET active=1 WHERE id=?", (party_id,))
    audit(con, user_id, "تفعيل طرف", "party", party_id, row["name"])


# ---------------------------------------------------------------- الأصناف
def item_stock(con, item_id) -> int:
    """رصيد المخزون بالوحدات الأساسية (ملي) — مشتق من الحركات."""
    row = con.execute(
        "SELECT COALESCE(SUM(qty_in-qty_out),0) FROM stock_moves WHERE item_id=?",
        (item_id,),
    ).fetchone()
    return row[0]


def _recompute_avg_cost(con, item_id, in_qty_milli, in_unit_cost):
    stock_before = item_stock(con, item_id)
    row = con.execute("SELECT cost_avg FROM items WHERE id=?", (item_id,)).fetchone()
    old_avg = row[0]
    total_qty = stock_before + in_qty_milli
    if total_qty > 0:
        new_avg = round((stock_before * old_avg + in_qty_milli * in_unit_cost) / total_qty)
    else:
        new_avg = in_unit_cost
    con.execute("UPDATE items SET cost_avg=? WHERE id=?", (new_avg, item_id))
    return new_avg


def add_item(con, code, name, group_id=None, warehouse_id=None, unit="قطعة",
             pack_qty=1000, cost=0, price_retail=0, price_wholesale1=0,
             price_wholesale2=0, reorder_limit=0, opening_qty=0,
             is_service=0, user_id=None, expiry_date=None):
    if not name.strip():
        raise BusinessError("اكتب اسم الصنف")
    if min(cost, price_retail, price_wholesale1, price_wholesale2,
           reorder_limit, opening_qty) < 0:
        raise BusinessError("الأسعار والكميات لا تكون سالبة")
    _validate_expiry(expiry_date)
    if not code.strip():
        code = next_item_code(con)
    try:
        cur = con.execute(
            "INSERT INTO items(code,name,group_id,warehouse_id,unit,pack_qty,cost_avg,"
            "price_retail,price_wholesale1,price_wholesale2,reorder_limit,is_service,"
            "expiry_date) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (code.strip(), name.strip(), group_id, warehouse_id, unit, pack_qty,
             cost, price_retail, price_wholesale1, price_wholesale2,
             reorder_limit, is_service, expiry_date),
        )
    except sqlite3.IntegrityError:
        existing = con.execute("SELECT id,name FROM items WHERE code=?",
                               (code.strip(),)).fetchone()
        raise BusinessError(
            f"هذا الباركود مسجل أصلاً لصنف «{existing['name']}»" if existing
            else "هذا الباركود مسجل أصلاً")
    item_id = cur.lastrowid
    if opening_qty and not is_service:
        value = round(opening_qty * cost / 1000)
        con.execute(
            "INSERT INTO stock_moves(item_id,warehouse_id,qty_in,unit_cost,doc_type,doc_id,move_date,user_id)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (item_id, warehouse_id, opening_qty, cost, "opening", item_id, today(), user_id),
        )
        post_journal(con, today(), "opening_item", item_id,
                     f"رصيد أول مدة صنف: {name}", user_id,
                     [("1040", value, 0, None), ("3020", 0, value, None)])
    audit(con, user_id, "إضافة صنف", "item", item_id, name)
    return item_id


ADD_QTY_SOURCES = {
    "opening": "كمية افتتاحية",
    "cash": "شراء نقدي",
    "credit": "شراء آجل من مورد",
}


def add_quantity(con, item_id, qty_milli, unit_cost, source="opening",
                 party_id=None, user_id=None, move_date=None):
    """إضافة كمية لصنف موجود بقيد مزدوج وحركة مخزون موثقة.

    افتتاحية: مدين مخزون / دائن أرصدة افتتاحية (حقوق ملكية).
    نقدي: مدين مخزون / دائن صندوق + حركة صندوق.
    آجل: مدين مخزون / دائن ذمم المورد (party_id إلزامي).
    """
    item = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    if not item:
        raise BusinessError("الصنف غير موجود")
    if not item["active"]:
        raise BusinessError(f"الصنف «{item['name']}» معطّل — فعّله أولاً قبل إضافة كمية")
    if item["is_service"]:
        raise BusinessError(f"«{item['name']}» خدمة بلا مخزون — لا تُضاف له كمية")
    if qty_milli <= 0:
        raise BusinessError("اكتب كمية مضافة أكبر من صفر")
    if unit_cost < 0:
        raise BusinessError("سعر تكلفة الوحدة لا يكون سالباً")
    if source not in ADD_QTY_SOURCES:
        raise BusinessError("اختر مصدر الكمية: افتتاحية أو شراء نقدي أو شراء آجل")
    supplier = None
    if source == "credit":
        if not party_id:
            raise BusinessError("الشراء الآجل يحتاج اختيار مورد")
        supplier = con.execute(
            "SELECT * FROM parties WHERE id=? AND active=1"
            " AND kind IN ('supplier','both')", (party_id,)).fetchone()
        if not supplier:
            raise BusinessError("اختر مورداً نشطاً من القائمة")
    move_date = move_date or today()
    value = round(qty_milli * unit_cost / 1000)
    new_avg = _recompute_avg_cost(con, item_id, qty_milli, unit_cost)
    doc_type = f"add_qty_{source}"
    cur = con.execute(
        "INSERT INTO stock_moves(item_id,warehouse_id,qty_in,unit_cost,doc_type,doc_id,move_date,user_id)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (item_id, item["warehouse_id"], qty_milli, unit_cost, doc_type,
         item_id, move_date, user_id),
    )
    move_id = cur.lastrowid
    credit = {"opening": ("3020", None), "cash": ("1010", None),
              "credit": ("2010", party_id)}[source]
    memo = (f"إضافة كمية ({ADD_QTY_SOURCES[source]}): {item['name']}"
            + (f" — {supplier['name']}" if supplier else ""))
    post_journal(con, move_date, doc_type, move_id, memo, user_id,
                 [("1040", value, 0, None), (credit[0], 0, value, credit[1])])
    if source == "cash":
        _cash_move(con, "out", value, "purchase", doc_type, move_id, user_id,
                   memo, move_date)
    audit(con, user_id, "إضافة كمية", "item", item_id,
          f"{item['name']}: +{qty_milli / 1000:g} × {unit_cost} "
          f"({ADD_QTY_SOURCES[source]}"
          + (f" — {supplier['name']}" if supplier else "") + ")")
    return {"stock": item_stock(con, item_id), "value": value,
            "cost_avg": new_avg, "move_id": move_id}


def next_item_code(con) -> str:
    row = con.execute(
        "SELECT MAX(CAST(code AS INTEGER)) FROM items WHERE code GLOB '[0-9]*'"
    ).fetchone()
    nxt = (row[0] or 1000) + 1
    while con.execute("SELECT 1 FROM items WHERE code=?", (str(nxt),)).fetchone():
        nxt += 1
    return str(nxt)


def add_item_barcode(con, item_id, barcode, unit_name="قطعة", pack_qty=1000, price=0):
    try:
        cur = con.execute(
            "INSERT INTO item_barcodes(item_id,barcode,unit_name,pack_qty,price) VALUES(?,?,?,?,?)",
            (item_id, barcode.strip(), unit_name, pack_qty, price),
        )
    except sqlite3.IntegrityError:
        raise BusinessError("هذا الباركود مسجل أصلاً")
    return cur.lastrowid


def _validate_expiry(expiry_date):
    if expiry_date:
        try:
            datetime.date.fromisoformat(expiry_date)
        except ValueError:
            raise BusinessError("تاريخ انتهاء الصلاحية غير صحيح — اكتبه هكذا: 2026-12-31")


def update_item(con, item_id, code, name, group_id=None, unit="قطعة", cost=0,
                price_retail=0, price_wholesale1=0, price_wholesale2=0,
                reorder_limit=0, expiry_date=None, alt_barcodes=None,
                user_id=None):
    """تعديل بطاقة الصنف بحفظ صريح. كمية المخزون لا تُمس هنا أبداً
    (تسوية جرد فقط)، والتكلفة متوسط مرجح لا يتغير مع وجود مخزون."""
    if not name.strip():
        raise BusinessError("اكتب اسم الصنف")
    if min(cost, price_retail, price_wholesale1, price_wholesale2,
           reorder_limit) < 0:
        raise BusinessError("الأسعار وحد الطلب لا تكون سالبة")
    _validate_expiry(expiry_date)
    if not code.strip():
        raise BusinessError("اكتب كود الصنف")
    if min(cost, price_retail, price_wholesale1, price_wholesale2,
           reorder_limit) < 0:
        raise BusinessError("الأسعار وحد الطلب لا تكون سالبة")
    _validate_expiry(expiry_date)
    row = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    if not row:
        raise BusinessError("الصنف غير موجود")
    code = code.strip()
    clash = con.execute("SELECT name FROM items WHERE code=? AND id<>?",
                        (code, item_id)).fetchone()
    if clash:
        raise BusinessError(f"هذا الكود مسجل أصلاً لصنف «{clash['name']}»")
    alts = []
    for b in (alt_barcodes or []):
        b = (b or "").strip()
        if b and b not in alts:
            alts.append(b)
    for b in alts:
        if b == code:
            raise BusinessError("الباركود البديل لا يكون نفس كود الصنف")
        other = con.execute(
            "SELECT i.name FROM item_barcodes b JOIN items i ON i.id=b.item_id"
            " WHERE b.barcode=? AND b.item_id<>?", (b, item_id)).fetchone()
        if other:
            raise BusinessError(f"الباركود البديل «{b}» مسجل أصلاً لصنف «{other['name']}»")
        if con.execute("SELECT 1 FROM items WHERE code=? AND id<>?",
                       (b, item_id)).fetchone():
            raise BusinessError(f"الباركود البديل «{b}» هو كود صنف آخر أصلاً")
    if cost != row["cost_avg"] and item_stock(con, item_id) != 0:
        raise BusinessError(
            "لا يمكن تغيير التكلفة والمخزون موجود: التكلفة متوسط مرجح "
            "تتغير بفواتير الشراء، وتغييرها يدوياً يلخبط قيمة المخزون")
    con.execute(
        "UPDATE items SET code=?,name=?,group_id=?,unit=?,cost_avg=?,"
        "price_retail=?,price_wholesale1=?,price_wholesale2=?,reorder_limit=?,"
        "expiry_date=? WHERE id=?",
        (code, name.strip(), group_id, unit, cost, price_retail,
         price_wholesale1, price_wholesale2, reorder_limit, expiry_date, item_id))
    if alt_barcodes is not None:
        existing = {r["barcode"]: r for r in con.execute(
            "SELECT * FROM item_barcodes WHERE item_id=?", (item_id,))}
        for b in existing:
            if b not in alts:
                con.execute("DELETE FROM item_barcodes WHERE item_id=? AND barcode=?",
                            (item_id, b))
        for b in alts:
            if b not in existing:
                con.execute(
                    "INSERT INTO item_barcodes(item_id,barcode,unit_name,pack_qty,price)"
                    " VALUES(?,?,?,?,?)", (item_id, b, unit, 1000, price_retail))
    audit(con, user_id, "تعديل صنف", "item", item_id,
          f"{row['name']} ({row['code']}) ← {name.strip()} ({code})")


def item_has_movements(con, item_id) -> bool:
    return bool(
        con.execute("SELECT 1 FROM stock_moves WHERE item_id=? LIMIT 1",
                    (item_id,)).fetchone()
        or con.execute("SELECT 1 FROM invoice_lines WHERE item_id=? LIMIT 1",
                       (item_id,)).fetchone())


def delete_or_deactivate_item(con, item_id, user_id=None) -> str:
    """حذف فعلي بلا حركات؛ تعطيل مع حركات فيختفي من البيع ويبقى تاريخه."""
    row = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    if not row:
        raise BusinessError("الصنف غير موجود")
    if item_has_movements(con, item_id):
        con.execute("UPDATE items SET active=0 WHERE id=?", (item_id,))
        audit(con, user_id, "تعطيل صنف", "item", item_id,
              f"{row['name']} ({row['code']})")
        return "deactivated"
    con.execute("DELETE FROM item_barcodes WHERE item_id=?", (item_id,))
    con.execute("DELETE FROM items WHERE id=?", (item_id,))
    audit(con, user_id, "حذف صنف", "item", item_id,
          f"{row['name']} ({row['code']})")
    return "deleted"


def reactivate_item(con, item_id, user_id=None):
    row = con.execute("SELECT name,code FROM items WHERE id=?", (item_id,)).fetchone()
    if not row:
        raise BusinessError("الصنف غير موجود")
    con.execute("UPDATE items SET active=1 WHERE id=?", (item_id,))
    audit(con, user_id, "تفعيل صنف", "item", item_id,
          f"{row['name']} ({row['code']})")


def find_by_barcode(con, barcode):
    """يعيد (item_row, pack_qty_milli, price) أو None. قراءة واحدة تكفي للبدائل."""
    barcode = (barcode or "").strip()
    if not barcode:
        return None
    row = con.execute("SELECT * FROM items WHERE code=? AND active=1",
                      (barcode,)).fetchone()
    if row:
        return row, 1000, row["price_retail"]
    alt = con.execute(
        "SELECT i.*, b.pack_qty AS alt_pack, b.price AS alt_price, b.unit_name AS alt_unit"
        " FROM item_barcodes b JOIN items i ON i.id=b.item_id"
        " WHERE b.barcode=? AND i.active=1", (barcode,)).fetchone()
    if alt:
        return alt, alt["alt_pack"], alt["alt_price"]
    return None


def price_for_party(item, sale_type: str) -> int:
    return {
        "retail": item["price_retail"],
        "wholesale1": item["price_wholesale1"] or item["price_retail"],
        "wholesale2": item["price_wholesale2"] or item["price_retail"],
        "cost": item["cost_avg"],
    }.get(sale_type, item["price_retail"])


# ---------------------------------------------------------------- الفواتير
_PREFIX = {"sale": "97", "sale_return": "93", "purchase": "91", "purchase_return": "92"}


def next_invoice_number(con, inv_type) -> str:
    prefix = _PREFIX[inv_type]
    row = con.execute(
        "SELECT MAX(CAST(SUBSTR(number,3) AS INTEGER)) FROM invoices WHERE type=?",
        (inv_type,)).fetchone()
    return f"{prefix}{(row[0] or 0) + 1:07d}"


def _cash_move(con, direction, amount, kind, doc_type, doc_id, user_id, notes=None,
               move_date=None):
    if amount <= 0:
        return None
    cur = con.execute(
        "INSERT INTO cash_moves(direction,amount,kind,doc_type,doc_id,move_date,user_id,notes)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (direction, amount, kind, doc_type, doc_id, move_date or today(), user_id, notes),
    )
    return cur.lastrowid


def post_sale(con, lines, party_id=None, paid=0, discount=0, user_id=None,
              notes=None, invoice_date=None, held=False):
    """lines: [(item_id, qty_milli, unit_price)] بالوحدة الأساسية."""
    if not lines:
        raise BusinessError("الفاتورة فارغة")
    invoice_date = invoice_date or today()
    prepared, subtotal, cost_total = [], 0, 0
    allow_negative = con.execute(
        "SELECT value FROM settings WHERE key='allow_negative_sale'").fetchone()[0] == "1"
    for item_id, qty, unit_price in lines:
        item = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        if not item:
            raise BusinessError("صنف غير موجود")
        if qty <= 0:
            raise BusinessError(f"كمية غير صحيحة للصنف «{item['name']}»")
        if not item["is_service"] and not held and not allow_negative:
            if item_stock(con, item_id) < qty:
                raise BusinessError(f"المخزون لا يكفي للصنف «{item['name']}»")
        line_total = round(qty * unit_price / 1000)
        line_cost = round(qty * item["cost_avg"] / 1000)
        prepared.append((item, qty, unit_price, line_total, line_cost))
        subtotal += line_total
        cost_total += line_cost
    total = subtotal - discount
    if total < 0:
        raise BusinessError("الخصم أكبر من إجمالي الفاتورة")
    if paid > total:
        paid = total
    remaining = total - paid
    if remaining > 0 and not party_id:
        raise BusinessError("البيع الآجل يحتاج اختيار عميل")
    if remaining > 0 and party_id:
        party = con.execute("SELECT * FROM parties WHERE id=?", (party_id,)).fetchone()
        ceiling = party["debt_ceiling"]
        if ceiling and party_balance(con, party_id) + remaining > ceiling:
            mode = con.execute(
                "SELECT value FROM settings WHERE key='debt_ceiling_mode'").fetchone()[0]
            if mode == "block":
                raise BusinessError(
                    f"تجاوز سقف دين العميل «{party['name']}» — البيع الآجل مرفوض")
    number = next_invoice_number(con, "sale")
    profit = total - cost_total
    cur = con.execute(
        "INSERT INTO invoices(number,type,party_id,invoice_date,subtotal,discount,total,"
        "paid,cost_total,profit,status,notes,user_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (number, "sale", party_id, invoice_date, subtotal, discount, total, paid,
         cost_total, profit, "held" if held else "posted", notes, user_id),
    )
    inv_id = cur.lastrowid
    for item, qty, unit_price, line_total, line_cost in prepared:
        con.execute(
            "INSERT INTO invoice_lines(invoice_id,item_id,barcode,qty,unit_price,line_total,unit_cost,line_cost)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (inv_id, item["id"], item["code"], qty, unit_price, line_total,
             item["cost_avg"], line_cost),
        )
    if held:
        audit(con, user_id, "فاتورة معلقة", "invoice", inv_id, number)
        return inv_id, number
    for item, qty, unit_price, line_total, line_cost in prepared:
        if not item["is_service"]:
            con.execute(
                "INSERT INTO stock_moves(item_id,warehouse_id,qty_out,unit_cost,doc_type,doc_id,move_date,user_id)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (item["id"], item["warehouse_id"], qty, item["cost_avg"],
                 "sale", inv_id, invoice_date, user_id),
            )
    journal = []
    if paid:
        journal.append(("1010", paid, 0, None))
    if remaining:
        journal.append(("1050", remaining, 0, party_id))
    if discount:
        journal.append(("5030", discount, 0, None))
    journal.append(("4010", 0, subtotal, None))
    if cost_total:
        journal.append(("5010", cost_total, 0, None))
        journal.append(("1040", 0, cost_total, None))
    post_journal(con, invoice_date, "sale", inv_id, f"فاتورة بيع {number}", user_id, journal)
    _cash_move(con, "in", paid, "sale", "sale", inv_id, user_id, move_date=invoice_date)
    audit(con, user_id, "فاتورة بيع", "invoice", inv_id, number)
    return inv_id, number


def post_sale_return(con, lines, party_id=None, paid_back=0, ref_invoice_id=None,
                     user_id=None, notes=None, invoice_date=None):
    """lines: [(item_id, qty_milli, unit_price, unit_cost)] — بالتكلفة الأصلية متى أمكن."""
    if not lines:
        raise BusinessError("فاتورة الترجيع فارغة")
    invoice_date = invoice_date or today()
    if ref_invoice_id:
        for item_id, qty, *_ in lines:
            sold = con.execute(
                "SELECT COALESCE(SUM(qty),0) FROM invoice_lines WHERE invoice_id=? AND item_id=?",
                (ref_invoice_id, item_id)).fetchone()[0]
            returned = con.execute(
                "SELECT COALESCE(SUM(l.qty),0) FROM invoice_lines l"
                " JOIN invoices i ON i.id=l.invoice_id"
                " WHERE i.type='sale_return' AND i.ref_invoice_id=? AND l.item_id=?",
                (ref_invoice_id, item_id)).fetchone()[0]
            if qty > sold - returned:
                item = con.execute("SELECT name FROM items WHERE id=?", (item_id,)).fetchone()
                raise BusinessError(
                    f"كمية ترجيع «{item['name']}» أكبر من المباعة في الفاتورة الأصلية")
    subtotal = sum(round(q * p / 1000) for _, q, p, _ in lines)
    cost_total = sum(round(q * c / 1000) for _, q, _, c in lines)
    if paid_back > subtotal:
        paid_back = subtotal
    remaining = subtotal - paid_back
    if remaining > 0 and not party_id:
        raise BusinessError("الترجيع على الحساب يحتاج اختيار عميل")
    number = next_invoice_number(con, "sale_return")
    cur = con.execute(
        "INSERT INTO invoices(number,type,party_id,invoice_date,subtotal,total,paid,"
        "cost_total,profit,status,ref_invoice_id,notes,user_id)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (number, "sale_return", party_id, invoice_date, subtotal, subtotal, paid_back,
         cost_total, -(subtotal - cost_total), "posted", ref_invoice_id, notes, user_id),
    )
    inv_id = cur.lastrowid
    for item_id, qty, unit_price, unit_cost in lines:
        item = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        con.execute(
            "INSERT INTO invoice_lines(invoice_id,item_id,barcode,qty,unit_price,line_total,unit_cost,line_cost)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (inv_id, item_id, item["code"], qty, unit_price,
             round(qty * unit_price / 1000), unit_cost, round(qty * unit_cost / 1000)),
        )
        if not item["is_service"]:
            _recompute_avg_cost(con, item_id, qty, unit_cost)
            con.execute(
                "INSERT INTO stock_moves(item_id,warehouse_id,qty_in,unit_cost,doc_type,doc_id,move_date,user_id)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (item_id, item["warehouse_id"], qty, unit_cost,
                 "sale_return", inv_id, invoice_date, user_id),
            )
    journal = [("4020", subtotal, 0, None)]
    if paid_back:
        journal.append(("1010", 0, paid_back, None))
    if remaining:
        journal.append(("1050", 0, remaining, party_id))
    if cost_total:
        journal.append(("1040", cost_total, 0, None))
        journal.append(("5010", 0, cost_total, None))
    post_journal(con, invoice_date, "sale_return", inv_id,
                 f"ترجيع مبيعات {number}", user_id, journal)
    _cash_move(con, "out", paid_back, "sale_return", "sale_return", inv_id, user_id,
               move_date=invoice_date)
    audit(con, user_id, "ترجيع مبيعات", "invoice", inv_id, number)
    return inv_id, number


def post_purchase(con, lines, party_id=None, paid=0, discount=0, extra_cost=0,
                  user_id=None, notes=None, invoice_date=None):
    """lines: [(item_id, qty_milli, unit_cost)] — المصروفات على الشراء تُحمَّل على التكلفة."""
    if not lines:
        raise BusinessError("فاتورة الشراء فارغة")
    invoice_date = invoice_date or today()
    subtotal = sum(round(q * c / 1000) for _, q, c in lines)
    total = subtotal - discount + extra_cost
    if paid > total:
        paid = total
    remaining = total - paid
    if remaining > 0 and not party_id:
        raise BusinessError("الشراء الآجل يحتاج اختيار مورد")
    number = next_invoice_number(con, "purchase")
    cur = con.execute(
        "INSERT INTO invoices(number,type,party_id,invoice_date,subtotal,discount,total,"
        "paid,cost_total,status,notes,user_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (number, "purchase", party_id, invoice_date, subtotal, discount, total, paid,
         total, "posted", notes, user_id),
    )
    inv_id = cur.lastrowid
    for item_id, qty, unit_cost in lines:
        item = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        share = round(extra_cost * round(qty * unit_cost / 1000) / subtotal) if subtotal else 0
        landed_cost = unit_cost + (round(share * 1000 / qty) if qty else 0)
        con.execute(
            "INSERT INTO invoice_lines(invoice_id,item_id,barcode,qty,unit_price,line_total,unit_cost,line_cost)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (inv_id, item_id, item["code"], qty, unit_cost,
             round(qty * unit_cost / 1000), landed_cost, round(qty * landed_cost / 1000)),
        )
        if not item["is_service"]:
            _recompute_avg_cost(con, item_id, qty, landed_cost)
            con.execute(
                "INSERT INTO stock_moves(item_id,warehouse_id,qty_in,unit_cost,doc_type,doc_id,move_date,user_id)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (item_id, item["warehouse_id"], qty, landed_cost,
                 "purchase", inv_id, invoice_date, user_id),
            )
    journal = [("1040", total, 0, None)]
    if paid:
        journal.append(("1010", 0, paid, None))
    if remaining:
        journal.append(("2010", 0, remaining, party_id))
    post_journal(con, invoice_date, "purchase", inv_id,
                 f"فاتورة شراء {number}", user_id, journal)
    _cash_move(con, "out", paid, "purchase", "purchase", inv_id, user_id,
               move_date=invoice_date)
    audit(con, user_id, "فاتورة شراء", "invoice", inv_id, number)
    return inv_id, number


# ---------------------------------------------------------------- النقدية
def receive_payment(con, party_id, amount, user_id=None, notes=None, move_date=None):
    if amount <= 0:
        raise BusinessError("اكتب مبلغاً صحيحاً")
    move_date = move_date or today()
    post_journal(con, move_date, "payment_in", party_id, "استلام مبلغ من عميل", user_id,
                 [("1010", amount, 0, None), ("1050", 0, amount, party_id)])
    _cash_move(con, "in", amount, "payment_in", "party", party_id, user_id, notes, move_date)
    audit(con, user_id, "استلام مبلغ", "party", party_id, str(amount))


def pay_party(con, party_id, amount, user_id=None, notes=None, move_date=None):
    if amount <= 0:
        raise BusinessError("اكتب مبلغاً صحيحاً")
    move_date = move_date or today()
    post_journal(con, move_date, "payment_out", party_id, "صرف مبلغ", user_id,
                 [("2010", amount, 0, party_id), ("1010", 0, amount, None)])
    _cash_move(con, "out", amount, "payment_out", "party", party_id, user_id, notes, move_date)
    audit(con, user_id, "صرف مبلغ", "party", party_id, str(amount))


def _ensure_date_open(con, move_date, cashbox="main"):
    """منع تصحيح حركة في يوم مسكّر أو فترة مقفلة."""
    row = con.execute(
        "SELECT value FROM settings WHERE key='period_closed_until'").fetchone()
    if row and row[0] and move_date <= row[0]:
        raise BusinessError(
            "هذه الحركة في فترة مقفلة — لا يمكن تعديلها أو حذفها. "
            "البديل: سجّل حركة تصحيحية بتاريخ اليوم مع بيان واضح")
    closed = con.execute(
        "SELECT MAX(close_date) FROM day_closes WHERE cashbox=?", (cashbox,)).fetchone()[0]
    if closed and move_date <= closed:
        raise BusinessError(
            "يوم هذه الحركة مسكّر بتسكير اليوم — لا يمكن تعديلها أو حذفها. "
            "البديل: سجّل حركة تصحيحية بتاريخ اليوم مع بيان واضح")


def _move_account_code(con, move):
    """حساب الحركة الأصلي من قيدها المرتبط، أو الافتراضي للبيانات القديمة."""
    row = con.execute(
        "SELECT a.code FROM journal_entries e"
        " JOIN journal_lines l ON l.entry_id=e.id"
        " JOIN accounts a ON a.id=l.account_id"
        " WHERE e.doc_type IN ('expense','revenue','correction') AND e.doc_id=?"
        " AND a.code != '1010' ORDER BY e.id DESC LIMIT 1", (move["id"],)).fetchone()
    if row:
        return row[0]
    return "5020" if move["kind"] == "expense" else "4030"


def expense_revenue_status(con, cash_move_id):
    """حالة الحركة: '' سارية، 'مصححة' بعد تعديل، 'ملغاة' بعد حذف/عكس."""
    row = con.execute(
        "SELECT action FROM audit_log WHERE entity='cash_move' AND entity_id=?"
        " AND action IN ('تعديل حركة','إلغاء حركة','قيد عكسي')"
        " ORDER BY id DESC LIMIT 1", (cash_move_id,)).fetchone()
    if not row:
        return ""
    return "مصححة" if row[0] == "تعديل حركة" else "ملغاة"


def _get_editable_move(con, cash_move_id):
    move = con.execute("SELECT * FROM cash_moves WHERE id=?",
                       (cash_move_id,)).fetchone()
    if not move:
        raise BusinessError("الحركة غير موجودة")
    if move["kind"] not in ("expense", "revenue"):
        raise BusinessError(
            "حركات البيع والشراء لا تُعدَّل ولا تُحذف من هنا — "
            "تصحيحها من فاتورتها أو مرتجعها")
    status = expense_revenue_status(con, cash_move_id)
    if status:
        raise BusinessError(f"هذه الحركة {status} أصلاً — لا يمكن تعديلها أو حذفها مرة ثانية")
    _ensure_date_open(con, move["move_date"], move["cashbox"])
    return move


def _reverse_move(con, move, memo, user_id, move_date=None):
    """قيد عكسي + حركة صندوق عكسية للأصل دون مساس به."""
    amount, account = move["amount"], _move_account_code(con, move)
    date = move_date or move["move_date"]
    if move["kind"] == "expense":
        post_journal(con, date, "reversal", move["id"], memo, user_id,
                     [("1010", amount, 0, None), (account, 0, amount, None)])
        _cash_move(con, "in", amount, "reversal", "cash_move", move["id"],
                   user_id, memo, date)
    else:
        post_journal(con, date, "reversal", move["id"], memo, user_id,
                     [(account, amount, 0, None), ("1010", 0, amount, None)])
        _cash_move(con, "out", amount, "reversal", "cash_move", move["id"],
                   user_id, memo, date)


def record_expense(con, amount, memo, user_id=None, move_date=None, account="5020"):
    if amount <= 0:
        raise BusinessError("اكتب مبلغاً صحيحاً")
    move_date = move_date or today()
    move_id = _cash_move(con, "out", amount, "expense", None, None, user_id, memo, move_date)
    post_journal(con, move_date, "expense", move_id, memo, user_id,
                 [(account, amount, 0, None), ("1010", 0, amount, None)])
    audit(con, user_id, "مصروف", "cash_move", move_id, memo)
    return move_id


def record_revenue(con, amount, memo, user_id=None, move_date=None):
    if amount <= 0:
        raise BusinessError("اكتب مبلغاً صحيحاً")
    move_date = move_date or today()
    move_id = _cash_move(con, "in", amount, "revenue", None, None, user_id, memo, move_date)
    post_journal(con, move_date, "revenue", move_id, memo, user_id,
                 [("1010", amount, 0, None), ("4030", 0, amount, None)])
    audit(con, user_id, "إيراد", "cash_move", move_id, memo)
    return move_id


def edit_expense_revenue(con, cash_move_id, amount, memo, move_date,
                         kind=None, user_id=None):
    """تعديل مصروف/إيراد: عكسي للأصل + قيد مصحح مرتبط، بلا مسح للتاريخ."""
    move = _get_editable_move(con, cash_move_id)
    kind = kind or move["kind"]
    memo = (memo or "").strip()
    if kind not in ("expense", "revenue"):
        raise BusinessError("اختر نوع الحركة: مصروف أو إيراد")
    if amount <= 0:
        raise BusinessError("اكتب مبلغاً صحيحاً أكبر من صفر")
    if not memo:
        raise BusinessError("اكتب بيان الحركة")
    try:
        datetime.date.fromisoformat(move_date)
    except (TypeError, ValueError):
        raise BusinessError("اكتب تاريخاً صحيحاً بصيغة سنة-شهر-يوم")
    _ensure_date_open(con, move_date, move["cashbox"])
    if (amount == move["amount"] and memo == (move["notes"] or "")
            and move_date == move["move_date"] and kind == move["kind"]):
        raise BusinessError("لا يوجد تغيير لحفظه — عدّل قيمة واحدة على الأقل")
    before = (f"{'مصروف' if move['kind']=='expense' else 'إيراد'} {move['amount']}"
              f" بتاريخ {move['move_date']}: {move['notes'] or ''}")
    _reverse_move(con, move, f"قيد عكسي لتعديل حركة #{cash_move_id}", user_id)
    account = _move_account_code(con, move) if kind == move["kind"] else (
        "5020" if kind == "expense" else "4030")
    direction = "out" if kind == "expense" else "in"
    new_id = _cash_move(con, direction, amount, kind, "correction", cash_move_id,
                        user_id, memo, move_date)
    lines = ([(account, amount, 0, None), ("1010", 0, amount, None)]
             if kind == "expense" else
             [("1010", amount, 0, None), (account, 0, amount, None)])
    post_journal(con, move_date, "correction", new_id,
                 f"تصحيح حركة #{cash_move_id}: {memo}", user_id, lines)
    after = (f"{'مصروف' if kind=='expense' else 'إيراد'} {amount}"
             f" بتاريخ {move_date}: {memo}")
    audit(con, user_id, "تعديل حركة", "cash_move", cash_move_id,
          f"قبل: {before} | بعد: {after} | الحركة المصححة #{new_id}")
    return new_id


def delete_expense_revenue(con, cash_move_id, reason, user_id=None):
    """حذف مصروف/إيراد = إلغاء بقيد عكسي موثق السبب، والأصل باقٍ."""
    if not (reason or "").strip():
        raise BusinessError("اكتب سبب الحذف — التوثيق إلزامي")
    move = _get_editable_move(con, cash_move_id)
    memo = f"إلغاء حركة #{cash_move_id}: {reason.strip()}"
    _reverse_move(con, move, memo, user_id)
    audit(con, user_id, "إلغاء حركة", "cash_move", cash_move_id, reason.strip())


def reverse_expense_revenue(con, cash_move_id, reason, user_id=None):
    """توافق خلفي: القيد العكسي هو نفسه إلغاء الحركة الموثق."""
    delete_expense_revenue(con, cash_move_id, reason, user_id=user_id)


def cashbox_balance(con, cashbox="main") -> int:
    row = con.execute(
        "SELECT COALESCE(SUM(CASE direction WHEN 'in' THEN amount ELSE -amount END),0)"
        " FROM cash_moves WHERE cashbox=?", (cashbox,)).fetchone()
    return row[0]


def day_summary(con, day=None, cashbox="main"):
    day = day or today()
    row = con.execute(
        "SELECT COALESCE(SUM(CASE WHEN direction='in' THEN amount ELSE 0 END),0),"
        " COALESCE(SUM(CASE WHEN direction='out' THEN amount ELSE 0 END),0)"
        " FROM cash_moves WHERE cashbox=? AND move_date=?", (cashbox, day)).fetchone()
    return {"cash_in": row[0], "cash_out": row[1], "net": row[0] - row[1],
            "expected": cashbox_balance(con, cashbox)}


def close_day(con, actual, reason, user_id=None, cashbox="main", close_date=None):
    """تسكير اليوم: الفرق عبر حساب فروقات الصندوق مع سبب موثق إلزامي،
    ثم إيداع الفعلي وتصفير الصندوق. لا يُعتبر الفرق إيراداً/مصروفاً عادياً."""
    close_date = close_date or today()
    if not (reason or "").strip():
        raise BusinessError("اكتب سبب الفرق — توثيق السبب إلزامي في تسكير الصندوق")
    expected = cashbox_balance(con, cashbox)
    already = con.execute(
        "SELECT 1 FROM day_closes WHERE cashbox=? AND close_date=?",
        (cashbox, close_date)).fetchone()
    moved_after = con.execute(
        "SELECT 1 FROM cash_moves WHERE cashbox=? AND move_date=? AND kind!='day_close_deposit'"
        " AND created_at > COALESCE((SELECT MAX(created_at) FROM day_closes"
        " WHERE cashbox=? AND close_date=?),'')",
        (cashbox, close_date, cashbox, close_date)).fetchone()
    if already and not moved_after:
        raise BusinessError("اليوم مسكّر أصلاً — ما في حركات جديدة بعد التسكير")
    if expected == 0 and actual == 0 and not con.execute(
            "SELECT 1 FROM cash_moves WHERE cashbox=? AND move_date=?",
            (cashbox, close_date)).fetchone():
        raise BusinessError("اليوم مسكّر أصلاً — الصندوق صفر وما في حركات اليوم")
    diff = actual - expected
    cur = con.execute(
        "INSERT INTO day_closes(close_date,cashbox,expected,actual,diff,reason,user_id)"
        " VALUES(?,?,?,?,?,?,?)",
        (close_date, cashbox, expected, actual, diff, reason.strip(), user_id))
    close_id = cur.lastrowid
    if diff > 0:  # زيادة: مدين الصندوق / دائن فروقات الصندوق
        post_journal(con, close_date, "day_close", close_id,
                     f"زيادة صندوق — {reason.strip()}", user_id,
                     [("1010", diff, 0, None), ("5050", 0, diff, None)])
        _cash_move(con, "in", diff, "adjust", "day_close", close_id, user_id,
                   reason.strip(), close_date)
    elif diff < 0:  # عجز: مدين فروقات الصندوق / دائن الصندوق
        post_journal(con, close_date, "day_close", close_id,
                     f"عجز صندوق — {reason.strip()}", user_id,
                     [("5050", -diff, 0, None), ("1010", 0, -diff, None)])
        _cash_move(con, "out", -diff, "adjust", "day_close", close_id, user_id,
                   reason.strip(), close_date)
    if actual > 0:  # إيداع الفعلي وتصفير الصندوق لليوم التالي
        post_journal(con, close_date, "day_close_deposit", close_id,
                     "إيداع نقدية اليوم في الخزينة", user_id,
                     [("1020", actual, 0, None), ("1010", 0, actual, None)])
        _cash_move(con, "out", actual, "day_close_deposit", "day_close", close_id,
                   user_id, None, close_date)
    audit(con, user_id, "تسكير اليوم", "day_close", close_id,
          f"متوقع {expected} فعلي {actual} فرق {diff}: {reason.strip()}")
    return {"expected": expected, "actual": actual, "diff": diff, "close_id": close_id}


# ---------------------------------------------------------------- التقارير والسلامة
def trial_balance(con):
    rows = con.execute(
        "SELECT a.code, a.name, a.type,"
        " COALESCE(SUM(l.debit),0) AS d, COALESCE(SUM(l.credit),0) AS c"
        " FROM accounts a LEFT JOIN journal_lines l ON l.account_id=a.id"
        " GROUP BY a.id ORDER BY a.code").fetchall()
    return rows


def integrity_check(con):
    """فحص سلامة ذاتي: قيود متوازنة، مخزون، صندوق مقابل حسابه."""
    problems = []
    bad = con.execute(
        "SELECT e.id FROM journal_entries e JOIN journal_lines l ON l.entry_id=e.id"
        " GROUP BY e.id HAVING SUM(l.debit) != SUM(l.credit)").fetchall()
    if bad:
        problems.append(f"قيود غير متوازنة: {len(bad)}")
    cash_account = con.execute(
        "SELECT COALESCE(SUM(l.debit-l.credit),0) FROM journal_lines l"
        " JOIN accounts a ON a.id=l.account_id WHERE a.code='1010'").fetchone()[0]
    if cash_account != cashbox_balance(con):
        problems.append("رصيد الصندوق لا يطابق حسابه في القيود")
    stock_value = con.execute(
        "SELECT COALESCE(SUM(l.debit-l.credit),0) FROM journal_lines l"
        " JOIN accounts a ON a.id=l.account_id WHERE a.code='1040'").fetchone()[0]
    items_value = 0
    for item in con.execute("SELECT id,cost_avg FROM items WHERE is_service=0"):
        items_value += round(item_stock(con, item["id"]) * item["cost_avg"] / 1000)
    if abs(stock_value - items_value) > 1000:  # سماح تقريب بسيط
        problems.append("قيمة المخزون في القيود لا تطابق الأصناف")
    return problems


def backup_db(con, dest_path):
    con.commit()
    src = con.execute("PRAGMA database_list").fetchone()[2]
    os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
    shutil.copyfile(src, dest_path)
    return dest_path


# ---------------------------------------------------------------- الفواتير المعلقة
def list_held(con):
    return con.execute(
        "SELECT i.*, p.name AS party_name FROM invoices i"
        " LEFT JOIN parties p ON p.id=i.party_id"
        " WHERE i.status='held' ORDER BY i.id DESC").fetchall()


def held_lines(con, invoice_id):
    return con.execute(
        "SELECT l.*, i.name, i.code, i.cost_avg FROM invoice_lines l"
        " JOIN items i ON i.id=l.item_id WHERE l.invoice_id=?",
        (invoice_id,)).fetchall()


def delete_held(con, invoice_id, user_id=None):
    con.execute("DELETE FROM invoice_lines WHERE invoice_id=?", (invoice_id,))
    con.execute("DELETE FROM invoices WHERE id=? AND status='held'", (invoice_id,))
    audit(con, user_id, "حذف فاتورة معلقة", "invoice", invoice_id)


# ---------------------------------------------------------------- المرحلة الثانية
def post_purchase_return(con, lines, party_id=None, received_back=0,
                         ref_invoice_id=None, user_id=None, notes=None,
                         invoice_date=None):
    """lines: [(item_id, qty_milli, unit_cost)]"""
    if not lines:
        raise BusinessError("فاتورة الترجيع فارغة")
    invoice_date = invoice_date or today()
    subtotal = sum(round(q * c / 1000) for _, q, c in lines)
    if received_back > subtotal:
        received_back = subtotal
    remaining = subtotal - received_back
    if remaining > 0 and not party_id:
        raise BusinessError("الترجيع على الحساب يحتاج اختيار مورد")
    number = next_invoice_number(con, "purchase_return")
    cur = con.execute(
        "INSERT INTO invoices(number,type,party_id,invoice_date,subtotal,total,paid,"
        "cost_total,status,ref_invoice_id,notes,user_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (number, "purchase_return", party_id, invoice_date, subtotal, subtotal,
         received_back, subtotal, "posted", ref_invoice_id, notes, user_id))
    inv_id = cur.lastrowid
    for item_id, qty, unit_cost in lines:
        item = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        if item_stock(con, item_id) < qty:
            raise BusinessError(f"المخزون لا يكفي لترجيع «{item['name']}»")
        con.execute(
            "INSERT INTO invoice_lines(invoice_id,item_id,barcode,qty,unit_price,line_total,unit_cost,line_cost)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (inv_id, item_id, item["code"], qty, unit_cost,
             round(qty * unit_cost / 1000), unit_cost, round(qty * unit_cost / 1000)))
        con.execute(
            "INSERT INTO stock_moves(item_id,warehouse_id,qty_out,unit_cost,doc_type,doc_id,move_date,user_id)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (item_id, item["warehouse_id"], qty, unit_cost,
             "purchase_return", inv_id, invoice_date, user_id))
    journal = []
    if received_back:
        journal.append(("1010", received_back, 0, None))
    if remaining:
        journal.append(("2010", remaining, 0, party_id))
    journal.append(("1040", 0, subtotal, None))
    post_journal(con, invoice_date, "purchase_return", inv_id,
                 f"ترجيع مشتريات {number}", user_id, journal)
    _cash_move(con, "in", received_back, "purchase_return", "purchase_return",
               inv_id, user_id, move_date=invoice_date)
    audit(con, user_id, "ترجيع مشتريات", "invoice", inv_id, number)
    return inv_id, number


def record_damaged(con, item_id, qty_milli, reason, user_id=None, move_date=None):
    """عوادم: تالف أو منتهي الصلاحية — يخرج من المخزون بالتكلفة."""
    if qty_milli <= 0:
        raise BusinessError("اكتب كمية صحيحة")
    if not (reason or "").strip():
        raise BusinessError("اكتب سبب التلف/الانتهاء")
    item = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    if item_stock(con, item_id) < qty_milli:
        raise BusinessError(f"المخزون لا يكفي للصنف «{item['name']}»")
    move_date = move_date or today()
    value = round(qty_milli * item["cost_avg"] / 1000)
    con.execute(
        "INSERT INTO stock_moves(item_id,warehouse_id,qty_out,unit_cost,doc_type,doc_id,move_date,user_id)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (item_id, item["warehouse_id"], qty_milli, item["cost_avg"],
         "damaged", None, move_date, user_id))
    post_journal(con, move_date, "damaged", item_id,
                 f"عوادم {item['name']}: {reason.strip()}", user_id,
                 [("5040", value, 0, None), ("1040", 0, value, None)])
    audit(con, user_id, "عوادم", "item", item_id, reason.strip())
    return value


def stock_adjust(con, item_id, counted_qty_milli, reason, user_id=None):
    """جرد: مطابقة المخزون للعد الفعلي مع سبب موثق."""
    if not (reason or "").strip():
        raise BusinessError("اكتب سبب التسوية")
    item = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    current = item_stock(con, item_id)
    diff = counted_qty_milli - current
    if diff == 0:
        return 0
    value = round(abs(diff) * item["cost_avg"] / 1000)
    if diff > 0:
        con.execute(
            "INSERT INTO stock_moves(item_id,warehouse_id,qty_in,unit_cost,doc_type,doc_id,move_date,user_id)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (item_id, item["warehouse_id"], diff, item["cost_avg"],
             "adjust", None, today(), user_id))
        post_journal(con, today(), "stock_adjust", item_id,
                     f"تسوية جرد زيادة {item['name']}: {reason.strip()}", user_id,
                     [("1040", value, 0, None), ("4030", 0, value, None)])
    else:
        con.execute(
            "INSERT INTO stock_moves(item_id,warehouse_id,qty_out,unit_cost,doc_type,doc_id,move_date,user_id)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (item_id, item["warehouse_id"], -diff, item["cost_avg"],
             "adjust", None, today(), user_id))
        post_journal(con, today(), "stock_adjust", item_id,
                     f"تسوية جرد عجز {item['name']}: {reason.strip()}", user_id,
                     [("5040", value, 0, None), ("1040", 0, value, None)])
    audit(con, user_id, "تسوية جرد", "item", item_id, reason.strip())
    return diff


def transfer_to_safe(con, amount, user_id=None, memo="تحويل للخزينة"):
    if amount <= 0:
        raise BusinessError("اكتب مبلغاً صحيحاً")
    if cashbox_balance(con) < amount:
        raise BusinessError("رصيد الصندوق لا يكفي")
    post_journal(con, today(), "transfer", None, memo, user_id,
                 [("1020", amount, 0, None), ("1010", 0, amount, None)])
    _cash_move(con, "out", amount, "transfer", None, None, user_id, memo)
    audit(con, user_id, "تحويل خزينة", None, None, memo)


# ---------------------------------------------------------------- المرحلة الثالثة
def account_balance(con, code):
    return con.execute(
        "SELECT COALESCE(SUM(l.debit-l.credit),0) FROM journal_lines l"
        " JOIN accounts a ON a.id=l.account_id WHERE a.code=?", (code,)).fetchone()[0]


def income_statement(con, date_from=None, date_to=None):
    def total(code):
        q = ("SELECT COALESCE(SUM(l.debit-l.credit),0) FROM journal_lines l"
             " JOIN journal_entries e ON e.id=l.entry_id"
             " JOIN accounts a ON a.id=l.account_id WHERE a.code=?")
        params = [code]
        if date_from:
            q += " AND e.entry_date>=?"
            params.append(date_from)
        if date_to:
            q += " AND e.entry_date<=?"
            params.append(date_to)
        return con.execute(q, params).fetchone()[0]
    sales = -total("4010")
    returns = total("4020")
    net_sales = sales - returns
    cogs = total("5010")
    gross = net_sales - cogs
    expenses = {code: total(code) for code in
                ("5020", "5030", "5040", "5050", "5060", "5070")}
    other_income = -total("4030") - total("4040")
    net = gross - sum(expenses.values()) + other_income
    return {"sales": sales, "returns": returns, "net_sales": net_sales,
            "cogs": cogs, "gross": gross, "expenses": expenses,
            "other_income": other_income, "net": net}


def balance_sheet(con):
    assets = {c: account_balance(con, c) for c in ("1010", "1020", "1030", "1040", "1050", "1060", "1070")}
    liabilities = {"2010": -account_balance(con, "2010")}
    equity = {"3010": -account_balance(con, "3010"),
              "3020": -account_balance(con, "3020")}
    retained = income_statement(con)["net"]
    return {"assets": assets, "total_assets": sum(assets.values()),
            "liabilities": liabilities,
            "total_liabilities": sum(liabilities.values()),
            "equity": equity, "retained": retained,
            "total_equity": sum(equity.values()) + retained}


def sales_report(con, date_from, date_to):
    return con.execute(
        "SELECT invoice_date, COUNT(*) AS n, SUM(total) AS total, SUM(profit) AS profit"
        " FROM invoices WHERE type='sale' AND status='posted'"
        " AND invoice_date BETWEEN ? AND ? GROUP BY invoice_date ORDER BY invoice_date",
        (date_from, date_to)).fetchall()


def item_profit_report(con, date_from, date_to):
    return con.execute(
        "SELECT i.name, SUM(l.qty) AS qty, SUM(l.line_total) AS sales,"
        " SUM(l.line_cost) AS cost FROM invoice_lines l"
        " JOIN invoices inv ON inv.id=l.invoice_id JOIN items i ON i.id=l.item_id"
        " WHERE inv.type='sale' AND inv.status='posted'"
        " AND inv.invoice_date BETWEEN ? AND ? GROUP BY i.id ORDER BY sales DESC",
        (date_from, date_to)).fetchall()


def debtors_report(con):
    rows = []
    for p in con.execute("SELECT * FROM parties WHERE active=1 ORDER BY name"):
        bal = party_balance(con, p["id"])
        if bal != 0:
            rows.append((p["name"], p["kind"], bal))
    return rows


def add_fixed_asset(con, name, cost, life_months=60, salvage=0, user_id=None,
                    purchase_date=None):
    if not name.strip() or cost <= 0:
        raise BusinessError("اكتب اسم الأصل وتكلفته")
    purchase_date = purchase_date or today()
    cur = con.execute(
        "INSERT INTO fixed_assets(name,cost,purchase_date,life_months,salvage)"
        " VALUES(?,?,?,?,?)", (name.strip(), cost, purchase_date, life_months, salvage))
    asset_id = cur.lastrowid
    post_journal(con, purchase_date, "fixed_asset", asset_id,
                 f"شراء أصل: {name}", user_id,
                 [("1060", cost, 0, None), ("1010", 0, cost, None)])
    _cash_move(con, "out", cost, "fixed_asset", "asset", asset_id, user_id, name,
               purchase_date)
    audit(con, user_id, "أصل ثابت", "asset", asset_id, name)
    return asset_id


def monthly_depreciation(con, user_id=None):
    """إهلاك شهري بالقسط الثابت لكل الأصول النشطة."""
    total = 0
    for a in con.execute("SELECT * FROM fixed_assets WHERE active=1"):
        monthly = round((a["cost"] - a["salvage"]) / max(a["life_months"], 1))
        total += monthly
    if total:
        post_journal(con, today(), "depreciation", None, "إهلاك شهري", user_id,
                     [("5070", total, 0, None), ("1070", 0, total, None)])
        audit(con, user_id, "إهلاك شهري", None, None, str(total))
    return total


def run_payroll(con, period, user_id=None):
    employees = con.execute(
        "SELECT * FROM employees WHERE active=1 AND salary>0").fetchall()
    if not employees:
        raise BusinessError("لا يوجد موظفون برواتب")
    if con.execute("SELECT 1 FROM payroll_runs WHERE period=?", (period,)).fetchone():
        raise BusinessError(f"مرتبات {period} صُرفت أصلاً")
    total = sum(e["salary"] for e in employees)
    cur = con.execute(
        "INSERT INTO payroll_runs(period,total,run_date,user_id) VALUES(?,?,?,?)",
        (period, total, today(), user_id))
    post_journal(con, today(), "payroll", cur.lastrowid,
                 f"مرتبات {period}", user_id,
                 [("5060", total, 0, None), ("1010", 0, total, None)])
    _cash_move(con, "out", total, "payroll", "payroll", cur.lastrowid, user_id,
               f"مرتبات {period}")
    audit(con, user_id, "صرف مرتبات", "payroll", cur.lastrowid, period)
    return total


def close_period(con, close_date, user_id=None):
    """إغلاق فترة: يمنع أي ترحيل بتاريخ قبل الإغلاق."""
    con.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('period_closed_until',?)",
                (close_date,))
    audit(con, user_id, "إغلاق فترة", None, None, close_date)


# ---------------------------------------------------------------- سطور الفواتير
def adjust_line_qty(lines, row, delta_milli):
    """زيادة/نقصان كمية سطر بمقدار ثابت، بحد أدنى 1 دون حذف السطر."""
    if not (0 <= row < len(lines)):
        return None
    qty = lines[row]["qty"]
    if delta_milli > 0:
        qty += delta_milli
    elif qty > 1000:
        qty = max(1000, qty + delta_milli)
    lines[row]["qty"] = qty
    return qty


def delete_invoice_line(lines, row):
    """حذف سطر فاتورة غير مرحّلة فوراً؛ يعيد السطر المحذوف أو None."""
    if 0 <= row < len(lines):
        return lines.pop(row)
    return None


def invoice_line_total(qty_milli, unit_price) -> int:
    return round(qty_milli * unit_price / 1000)


def price_override_notes(lines, price_key="unit_price", orig_key="orig_price",
                         label="تعديل سعر") -> str:
    """توثيق تعديل سعر/تكلفة سطر فاتورة عن سعر الصنف الأساسي."""
    notes = []
    for line in lines:
        orig = line.get(orig_key)
        if orig is not None and line.get(price_key) != orig:
            notes.append(f"{label}: {line['name']} من {orig // 1000} إلى "
                         f"{line[price_key] // 1000}")
    return "؛ ".join(notes)
