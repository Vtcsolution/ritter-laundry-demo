"""Sample orders and leads, so the dashboard looks like a working laundry. All of it is invented."""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import laundry as L
from .models import Lead, Order

# name, area, address, items, express, status, days from today, slot, loyalty count
ORDERS = [
    ("Sara Al Mansoori", "Dubai Marina", "Marina Heights, Apt 2203", [("Wash & Fold", 7), ("Abaya", 2)], "standard", "booked", 1, "10:00-12:00", 3),
    ("James Carter", "JBR", "Sadaf 4, Apt 1506", [("Shirt", 6), ("Suit (2 Piece)", 1)], "next_day", "booked", 0, "18:00-20:00", 1),
    ("Priya Nair", "Discovery Gardens", "Building 42, Flat 310", [("Wash & Fold", 9)], "standard", "picked_up", 0, "08:00-10:00", 4),
    ("Omar Haddad", "Al Furjan", "Villa 118, Street 7", [("Kandura", 5), ("Comforter/Duvet", 1)], "standard", "picked_up", 0, "10:00-12:00", 2),
    ("Elena Petrova", "Dubai Marina", "Princess Tower, Apt 4410", [("Dress (Evening)", 2), ("Jacket / Blazer", 1)], "same_day", "washing", 0, "08:00-10:00", 5),
    ("Ahmed Khalid", "JAFZA", "LOB 16, Office 421", [("Shirt", 10), ("Trouser", 5)], "standard", "washing", -1, "14:00-16:00", 2),
    ("Fatima Al Zaabi", "Jebel Ali Village", "Villa 23, Cluster B", [("Bedsheet (King)", 4), ("Bath Towel", 8), ("Pillow Cover", 8)], "standard", "washing", -1, "16:00-18:00", 4),
    ("Daniel Weber", "The Gardens", "Building 71, Flat 205", [("Wash & Fold", 5), ("Standard Shoes", 1)], "standard", "ready", -1, "10:00-12:00", 1),
    ("Mariam Yousef", "Discovery Gardens", "Building 12, Flat 108", [("Abaya", 3), ("Scarf", 4)], "standard", "ready", -2, "12:00-14:00", 3),
    ("Rahul Mehta", "Jebel Ali Industrial", "Camp 4, Block C", [("Wash & Fold", 14)], "standard", "ready", -2, "18:00-20:00", 5),
    ("Sophie Laurent", "JBR", "Rimal 2, Apt 904", [("Sofa 3 Seater", 1)], "standard", "out_for_delivery", -2, "10:00-12:00", 2),
    ("Khalid Al Suwaidi", "Al Furjan", "Villa 56, Street 12", [("Carpet Cleaning", 12)], "standard", "out_for_delivery", -2, "14:00-16:00", 1),
    ("Hannah Schmidt", "Dubai Marina", "Cayan Tower, Apt 3102", [("Wash & Fold", 6), ("Hoodie", 2)], "next_day", "out_for_delivery", -1, "08:00-10:00", 4),
    ("Yusuf Rahman", "JAFZA", "JAFZA South, Warehouse 9", [("Blanket (King)", 3), ("Duvet Cover", 3)], "standard", "delivered", -3, "10:00-12:00", 3),
    ("Aisha Malik", "The Gardens", "Building 104, Flat 412", [("Shirt", 8), ("Jeans", 3), ("T-Shirt", 6)], "standard", "delivered", -3, "16:00-18:00", 5),
    ("Lucas Martin", "Jebel Ali Village", "Villa 9, Cluster A", [("Suit (3 Piece)", 1), ("Tie", 3)], "next_day", "delivered", -4, "12:00-14:00", 2),
    ("Noor Abdullah", "Discovery Gardens", "Building 33, Flat 601", [("Wash & Fold", 8), ("Bath Mat", 2)], "standard", "delivered", -4, "18:00-20:00", 1),
    ("Thomas Becker", "Business Bay", "Bay Square 6, Apt 702", [("Sheer Curtain", 14)], "standard", "delivered", -5, "10:00-12:00", 1),
]
LEADS = [
    ("Palm View Hotel", "hotel", "450 kg a week", "Daily", "Layla Hassan", "050 555 0142", "Dubai Marina"),
    ("Marina Stay Holiday Homes", "holiday home", "120 sets of linen a week", "Monday, Wednesday, Saturday", "Peter Novak", "050 555 0167", "JBR"),
    ("Glow Beauty Salon", "salon", "200 towels a week", "Tuesday and Friday", "Rania Saad", "050 555 0119", "Al Furjan"),
]


def seed(db: Session) -> int:
    """Add the sample data once. Returns how many orders were added."""
    if db.scalar(select(Order.id).where(Order.visitor == "").limit(1)) is not None:
        return 0
    today = L.now().date()
    for n, (name, area, address, items, express, status, offset, slot, loyalty) in enumerate(ORDERS):
        q = L.quote([{"name": i, "qty": k} for i, k in items], area, express)
        words = ", ".join(f"{k} {'kg' if i == 'Wash & Fold' else 'sqm' if 'Carpet' in i or 'Curtain' in i else 'x'} {i}" for i, k in items)
        db.add(Order(ref=f"RL-{1042 - n}", visitor="", source="seed", name=name, phone=f"050 555 01{n:02d}", area=area, address=address,
                     day=(today + timedelta(days=offset)).isoformat(), slot=slot, items=words, express=express, total=q["total"],
                     pickup_fee=q["pickup_fee"], status=status, loyalty=loyalty))
    for business, kind, volume, days, contact, phone, area in LEADS:
        db.add(Lead(visitor="", kind="commercial", business=business, business_type=kind, volume=volume, pickup_days=days, contact=contact,
                    phone=phone, area=area, note="Sample lead"))
    return len(ORDERS)
