"""The "laundry" business type: Ritter's facts, price list, pickup rules and time slots.

The prices were read from ritterlaundry.com/prices on 13 December 2026. To update them,
change PRICES here: the chat agent, the voice agent and the totals all read this file.
"""

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Dubai")
NAME = "Yasin Ritter Laundry"
SHORT = "Ritter Laundry"
ADDRESS = "Complex 3A, Jabal Ali Industrial First, Jebel Ali Freezone, Dubai"
PHONE = "056 277 4979"
OPEN, CLOSE = 8, 23                      # open daily 08:00 to 23:00
FREE_PICKUP_FROM = 50                    # AED
PICKUP_FEE = 10                          # AED, below the line above
EXPRESS = {"standard": 0, "next_day": 50, "same_day": 75}
SAME_DAY_COLLECT_BEFORE = 12             # o'clock
LOYALTY_EVERY = 5                        # orders
VOUCHER = 50                             # AED
STATUSES = ["booked", "picked_up", "washing", "ready", "out_for_delivery", "delivered"]

# group -> [(item, AED, unit)]
PRICES: dict[str, list[tuple[str, int, str]]] = {
    "Wash & Fold": [("Wash & Fold", 8, "per kg")],
    "Dry Cleaning & Iron": [
        ("T-Shirt", 8, ""), ("Shirt", 8, ""), ("Polo Shirt", 8, ""), ("Trouser", 8, ""), ("Jeans", 8, ""), ("Shorts", 6, ""),
        ("Hoodie", 12, ""), ("Abaya", 18, ""), ("Kandura", 15, ""), ("Suit (2 Piece)", 35, ""), ("Suit (3 Piece)", 45, ""),
        ("Jacket / Blazer", 20, ""), ("Dress (Simple)", 20, ""), ("Dress (Evening)", 40, ""), ("Sweater", 15, ""), ("Skirt", 12, ""),
        ("Underwear", 3, ""), ("Socks", 2, ""), ("Baby Clothes", 5, ""), ("Cap", 7, ""), ("Tie", 6, ""), ("Scarf", 8, ""),
    ],
    "Bedding & Towels": [
        ("Bedsheet (Single)", 15, ""), ("Bedsheet (King)", 20, ""), ("Duvet Cover", 25, ""), ("Blanket (Single)", 30, ""),
        ("Blanket (King)", 45, ""), ("Comforter/Duvet", 55, ""), ("Pillow", 15, ""), ("Pillow Cover", 4, ""), ("Bath Towel", 10, ""),
        ("Hand Towel", 5, ""), ("Face Towel", 4, ""), ("Bath Mat", 6, ""),
    ],
    "Shoe Cleaning": [("Standard Shoes", 30, "per pair"), ("High Value (Branded) Shoes", 100, "per pair")],
    "Carpet Cleaning": [("Carpet Cleaning", 29, "per sqm")],
    "Curtain Cleaning": [("Sheer Curtain", 15, "per sqm"), ("Blackout Curtain", 20, "per sqm")],
    "Sofa Cleaning": [("Sofa 1 Seater", 79, ""), ("Sofa 2 Seater", 120, ""), ("Sofa 3 Seater", 160, ""), ("Sofa 4 Seater", 220, ""),
                      ("Sofa 5 Seater", 289, "")],
    "Tailoring": [("Curtain Alteration", 150, "")],
}
NOTES = [
    "Stitching and alterations: AED 20 to 100, quoted after seeing the garment (a photo on WhatsApp gives a first estimate).",
    "Ironing only (no washing): 50% of the listed price per item, for example shirt AED 4, hoodie AED 6, abaya AED 9.",
    "Carpets and curtains are measured on collection and the total is confirmed before cleaning.",
    "Other sofa sizes are quoted on the same scale from a photo.",
    "An item that is not on the list: price on request, the team confirms on WhatsApp.",
]
COMMERCIAL = ["hotels", "holiday homes", "serviced apartments", "staff accommodation", "restaurants", "salons"]

# area -> other ways people write it
AREAS: dict[str, list[str]] = {
    "Jebel Ali Industrial": ["jebel ali industrial", "jabal ali industrial", "jebel ali industrial area", "jai"],
    "JAFZA": ["jafza", "jebel ali free zone", "jebel ali freezone", "free zone"],
    "Jebel Ali Village": ["jebel ali village", "jabal ali village"],
    "Discovery Gardens": ["discovery gardens", "discovery garden"],
    "Al Furjan": ["al furjan", "furjan"],
    "The Gardens": ["the gardens", "gardens"],
    "Dubai Marina": ["dubai marina", "marina"],
    "JBR": ["jbr", "jumeirah beach residence"],
}
AREAS_AR = {
    "Jebel Ali Industrial": ["جبل علي الصناعية", "المنطقة الصناعية"], "JAFZA": ["جافزا", "المنطقة الحرة"],
    "Jebel Ali Village": ["قرية جبل علي"], "Discovery Gardens": ["ديسكفري جاردنز", "ديسكفري"], "Al Furjan": ["الفرجان"],
    "The Gardens": ["ذا جاردنز", "الحدائق"], "Dubai Marina": ["دبي مارينا", "مارينا", "المارينا"], "JBR": ["جي بي آر", "جميرا بيتش ريزيدنس"],
}


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


_BY_NAME = {_plain(name): (name, price, unit) for rows in PRICES.values() for name, price, unit in rows}
_ALIASES = {
    "wash and fold": "wash fold", "wash fold kg": "wash fold", "laundry": "wash fold", "tshirt": "t shirt", "tee": "t shirt",
    "trousers": "trouser", "pants": "trouser", "blazer": "jacket blazer", "jacket": "jacket blazer", "suit": "suit 2 piece",
    "2 piece suit": "suit 2 piece", "3 piece suit": "suit 3 piece", "dress": "dress simple", "evening dress": "dress evening",
    "duvet": "comforter duvet", "comforter": "comforter duvet", "bedsheet": "bedsheet single", "bed sheet": "bedsheet single",
    "king bedsheet": "bedsheet king", "blanket": "blanket single", "king blanket": "blanket king", "towel": "bath towel",
    "shoes": "standard shoes", "sneakers": "standard shoes", "branded shoes": "high value branded shoes", "carpet": "carpet cleaning",
    "rug": "carpet cleaning", "curtain": "sheer curtain", "curtains": "sheer curtain", "sofa": "sofa 3 seater",
    "kandoora": "kandura", "thobe": "kandura", "jumper": "sweater", "pillowcase": "pillow cover", "pillow case": "pillow cover",
}


def price_of(name: str) -> tuple[str, int, str] | None:
    """The listed item a customer's word means, or None when it is not on the list."""
    key = _plain(name)
    for candidate in (key, key.removesuffix("s"), _ALIASES.get(key, ""), _ALIASES.get(key.removesuffix("s"), "")):
        if candidate in _BY_NAME:
            return _BY_NAME[candidate]
    return None


def area_of(text: str) -> str | None:
    """The scheduled pickup area a customer's words mean, or None for anywhere else."""
    key = _plain(text)
    raw = (text or "").strip()
    for area, names in AREAS.items():
        if any(key == n or (len(n) > 4 and n in key) for n in names):
            return area
    for area, names in AREAS_AR.items():
        if any(n in raw for n in names):
            return area
    return None


def quote(items: list[dict], area: str = "", express: str = "standard") -> dict:
    """Price a list of {name, qty}. qty is pieces, or kg / sqm / pairs for items priced that way."""
    lines, unknown, subtotal = [], [], 0.0
    for it in items or []:
        name = str(it.get("name") or "").strip()
        try:
            qty = max(0.0, min(float(it.get("qty") or 1), 2000.0))
        except (TypeError, ValueError):
            qty = 1.0
        found = price_of(name)
        if not name:
            continue
        if found is None:
            unknown.append(name)
            continue
        listed, price, unit = found
        amount = price * qty
        subtotal += amount
        lines.append({"item": listed, "qty": int(qty) if qty == int(qty) else qty, "unit": unit or "each", "price": price, "amount": round(amount)})
    express = express if express in EXPRESS else "standard"
    scheduled = area_of(area)
    if not area:
        fee, fee_words = (0 if subtotal >= FREE_PICKUP_FROM else PICKUP_FEE), ""
    elif scheduled is None:
        fee, fee_words = 0, "on request"
    else:
        fee = 0 if subtotal >= FREE_PICKUP_FROM else PICKUP_FEE
        fee_words = "free" if fee == 0 else f"AED {PICKUP_FEE}"
    if not fee_words:
        fee_words = "free" if fee == 0 else f"AED {PICKUP_FEE}"
    total = round(subtotal + fee + EXPRESS[express])
    return {
        "lines": lines, "not_on_the_list": unknown, "subtotal": round(subtotal), "express": express, "express_fee": EXPRESS[express],
        "pickup_area": scheduled or (area.strip() if area else ""), "area_is_scheduled": scheduled is not None if area else None,
        "pickup_fee": fee_words, "total": total, "currency": "AED",
        "note": ("Outside the scheduled areas: the team confirms pickup availability and charge (AED 10 or on request)." if area and scheduled is None
                 else f"Pickup and delivery is free from AED {FREE_PICKUP_FROM}; below that it is AED {PICKUP_FEE}."),
    }


def now() -> datetime:
    return datetime.now(TZ)


def parse_day(text: str, today: date | None = None) -> date | None:
    today = today or now().date()
    t = (text or "").strip().lower()
    if t in {"today", "اليوم"}:
        return today
    if t in {"tomorrow", "غدا", "غداً", "بكرة"}:
        return today + timedelta(days=1)
    try:
        return date.fromisoformat(t[:10])
    except ValueError:
        return None


def slots(day: date, at: datetime | None = None) -> list[str]:
    """Two-hour pickup windows still open on a day, inside opening hours."""
    at = at or now()
    out = []
    for start in range(OPEN, CLOSE - 1, 2):
        if day == at.date() and start <= at.hour:
            continue
        out.append(f"{start:02d}:00-{min(start + 2, CLOSE):02d}:00")
    return out if day >= at.date() else []


def slot_ok(day: date, slot: str, at: datetime | None = None) -> str | None:
    """None when the window can be booked, otherwise the reason in words."""
    at = at or now()
    m = re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))?\s*(?:-|to)\s*(\d{1,2})(?::(\d{2}))?\s*", slot or "")
    if not m:
        return "Give the time as a window like 10:00-12:00."
    start, end = int(m.group(1)), int(m.group(3))
    if day < at.date():
        return "That day has passed."
    if day > at.date() + timedelta(days=30):
        return "Pickups can be booked up to 30 days ahead."
    if start < OPEN or end > CLOSE or end <= start:
        return f"Pickups are between {OPEN:02d}:00 and {CLOSE:02d}:00."
    if day == at.date() and start <= at.hour:
        return "That time has passed today. Offer a later window."
    return None


def clean_slot(slot: str) -> str:
    m = re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))?\s*(?:-|to)\s*(\d{1,2})(?::(\d{2}))?\s*", slot or "")
    return f"{int(m.group(1)):02d}:{m.group(2) or '00'}-{int(m.group(3)):02d}:{m.group(4) or '00'}" if m else (slot or "").strip()


def price_list_text() -> str:
    out = []
    for group, rows in PRICES.items():
        out.append(f"{group}: " + "; ".join(f"{name} AED {price}{(' ' + unit) if unit else ''}" for name, price, unit in rows))
    return "\n".join(f"- {line}" for line in out + NOTES)
