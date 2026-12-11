# -*- coding: utf-8 -*-
"""طباعة الفواتير وملصقات الباركود — عربي واضح، بلا هوية مصمم على الفاتورة."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPageLayout, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrintPreviewDialog, QPrinter

from ..config import APP_NAME, fmt_money, fmt_qty

# أنماط Code 39 (9 عناصر: 5 خطوط و4 فراغات)
_CODE39 = {
    '0': 'nnnwwnwnn', '1': 'wnnwnnnnw', '2': 'nnwwnnnnw', '3': 'wnwwnnnnn',
    '4': 'nnnwwnnnw', '5': 'wnnwwnnnn', '6': 'nnwwwnnnn', '7': 'nnnwnnwnw',
    '8': 'wnnwnnwnn', '9': 'nnwwnnwnn', 'A': 'wnnnnwnnw', 'B': 'nnwnnwnnw',
    'C': 'wnwnnwnnn', 'D': 'nnnnwwnnw', 'E': 'wnnnwwnnn', 'F': 'nnwnwwnnn',
    'G': 'nnnnnwwnw', 'H': 'wnnnnwwnn', 'I': 'nnwnnwwnn', 'J': 'nnnnwwwnn',
    'K': 'wnnnnnnww', 'L': 'nnwnnnnww', 'M': 'wnwnnnnwn', 'N': 'nnnnwnnww',
    'O': 'wnnnwnnwn', 'P': 'nnwnwnnwn', 'Q': 'nnnnnnwww', 'R': 'wnnnnnwwn',
    'S': 'nnwnnnwwn', 'T': 'nnnnwnwwn', 'U': 'wwnnnnnnw', 'V': 'nwwnnnnnw',
    'W': 'wwwnnnnnn', 'X': 'nwnnwnnnw', 'Y': 'wwnnwnnnn', 'Z': 'nwwnwnnnn',
    '-': 'nwnnnnwnw', '.': 'wwnnnnwnn', ' ': 'nwwnnnwnn', '*': 'nwnnwnwnn',
}


def draw_barcode(painter: QPainter, text: str, x, y, width, height):
    code = "*" + "".join(c if c in _CODE39 else "-" for c in text.upper()) + "*"
    units = sum(3 if ch == 'w' else 1 for c in code for ch in _CODE39[c])
    units += len(code) - 1
    unit = width / units
    cursor = x
    painter.setPen(Qt.NoPen)
    painter.setBrush(Qt.black)
    for c in code:
        pattern = _CODE39[c]
        for i, ch in enumerate(pattern):
            w = unit * (3 if ch == 'w' else 1)
            if i % 2 == 0:
                painter.drawRect(cursor, y, w, height)
            cursor += w
        cursor += unit


def invoice_html(con, invoice_id) -> str:
    inv = con.execute("SELECT * FROM invoices WHERE id=?", (invoice_id,)).fetchone()
    shop = con.execute(
        "SELECT value FROM settings WHERE key='shop_name'").fetchone()[0]
    currency = con.execute(
        "SELECT value FROM settings WHERE key='currency'").fetchone()[0]
    party = None
    if inv["party_id"]:
        party = con.execute("SELECT name FROM parties WHERE id=?",
                            (inv["party_id"],)).fetchone()[0]
    titles = {"sale": "فاتورة بيع", "sale_return": "فاتورة ترجيع",
              "purchase": "فاتورة شراء", "purchase_return": "ترجيع مشتريات"}
    rows = ""
    for line in con.execute(
            "SELECT l.*, i.name FROM invoice_lines l JOIN items i ON i.id=l.item_id"
            " WHERE l.invoice_id=?", (invoice_id,)):
        rows += (f"<tr><td>{line['name']}</td><td>{fmt_qty(line['qty'])}</td>"
                 f"<td>{fmt_money(line['unit_price'])}</td>"
                 f"<td>{fmt_money(line['line_total'])}</td></tr>")
    remaining = inv["total"] - inv["paid"]
    return f"""
    <div dir="rtl" style="font-family:'Segoe UI',Tahoma,sans-serif;">
      <h2 style="text-align:center;color:#12264F;">{shop or APP_NAME}</h2>
      <h3 style="text-align:center;">{titles.get(inv['type'], inv['type'])} — {inv['number']}</h3>
      <p>التاريخ: {inv['invoice_date']}{' — العميل: ' + party if party else ''}</p>
      <table border="1" cellspacing="0" cellpadding="6" width="100%">
        <tr style="background:#12264F;color:white;">
          <th>الصنف</th><th>الكمية</th><th>السعر</th><th>القيمة</th></tr>
        {rows}
      </table>
      <p>الإجمالي: <b>{fmt_money(inv['subtotal'])}</b>
      {'— الخصم: ' + fmt_money(inv['discount']) if inv['discount'] else ''}</p>
      <p>الصافي: <b>{fmt_money(inv['total'])} {currency}</b>
      — المدفوع: {fmt_money(inv['paid'])}
      {'— المتبقي: ' + fmt_money(remaining) if remaining > 0 else ''}</p>
      <p style="text-align:center;color:#6B7686;">شكراً لتعاملكم معنا</p>
    </div>"""


def print_invoice(parent, con, invoice_id):
    printer = QPrinter(QPrinter.HighResolution)
    printer.setPageSize(QPageSize(QPageSize.A5))
    dialog = QPrintPreviewDialog(printer, parent)
    dialog.setWindowTitle("طباعة الفاتورة")

    def render(pr):
        doc = QTextDocument()
        doc.setHtml(invoice_html(con, invoice_id))
        doc.print_(pr)

    dialog.paintRequested.connect(render)
    dialog.exec()


def print_labels(parent, items):
    """items: [(name, code, price_minor)] — ملصقات باركود."""
    printer = QPrinter(QPrinter.HighResolution)
    printer.setPageSize(QPageSize(QPageSize.A4))
    dialog = QPrintPreviewDialog(printer, parent)
    dialog.setWindowTitle("طباعة ملصقات الباركود")

    def render(pr):
        painter = QPainter(pr)
        page = pr.pageRect(QPrinter.DevicePixel)
        cols, rows = 3, 8
        cell_w = page.width() / cols
        cell_h = page.height() / rows
        for idx, (name, code, price) in enumerate(items):
            col, row = idx % cols, (idx // cols) % rows
            if idx and idx % (cols * rows) == 0:
                pr.newPage()
            x = page.left() + col * cell_w
            y = page.top() + row * cell_h
            painter.setPen(Qt.black)
            painter.drawText(x + 10, y + 30, cell_w - 20, 40,
                             Qt.AlignCenter | Qt.TextWordWrap, name)
            draw_barcode(painter, code, x + 30, y + 60, cell_w - 60, cell_h - 130)
            painter.drawText(x + 10, y + cell_h - 55, cell_w - 20, 25,
                             Qt.AlignCenter, code)
            painter.drawText(x + 10, y + cell_h - 30, cell_w - 20, 25,
                             Qt.AlignCenter, fmt_money(price))
        painter.end()

    dialog.paintRequested.connect(render)
    dialog.exec()
