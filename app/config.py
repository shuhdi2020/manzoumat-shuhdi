# -*- coding: utf-8 -*-
"""منظومة شُهدي — الإعدادات والهوية الثابتة."""

APP_NAME = "منظومة شُهدي"
DESIGNER_NAME = "شُهدي حيدر"
DESIGNER_PHONE = "00249928251520"
VERSION = "1.0.0"

# الهوية البصرية: كحلي فخم وذهبي
COLORS = {
    "navy": "#12264F",
    "navy_dark": "#0B1A38",
    "navy_soft": "#1D3A6E",
    "gold": "#C9A24B",
    "gold_light": "#E3C57C",
    "ivory": "#F7F3EA",
    "white": "#FFFFFF",
    "ink": "#1B2432",
    "muted": "#6B7686",
    "green": "#1E8E5A",
    "red": "#C0392B",
    "amber": "#D98E00",
    "line": "#E2DCCB",
}

# المبالغ تُخزَّن بوحدات صغرى صحيحة (الألف = 1) لدقة كاملة بلا أخطاء كسور.
MONEY_SCALE = 1000
QTY_SCALE = 1000


def to_minor(amount) -> int:
    """تحويل مبلغ عشري إلى وحدات صغرى صحيحة."""
    return int(round(float(amount) * MONEY_SCALE))


def from_minor(minor: int) -> float:
    return (minor or 0) / MONEY_SCALE


def fmt_money(minor: int, decimals: int = 0) -> str:
    """رقم ذكي: فواصل آلاف، بلا أصفار زائدة."""
    value = from_minor(minor)
    if decimals <= 0 and abs(value - round(value)) < 0.0005:
        return f"{int(round(value)):,}"
    text = f"{value:,.{max(decimals, 3)}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def fmt_qty(qty_milli: int) -> str:
    value = (qty_milli or 0) / QTY_SCALE
    if abs(value - round(value)) < 0.0005:
        return f"{int(round(value)):,}"
    text = f"{value:,.3f}".rstrip("0").rstrip(".")
    return text
