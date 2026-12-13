"""Order status steps, the loyalty counter, and what the dashboard shows."""

import json
import secrets
from datetime import timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import laundry as L
from .models import Lead, Message, Order
from .tools import lead_card, new_ref, order_card

DEMO_PAST_ORDERS = 4     # the demo customer starts at 4 of 5, so the voucher can be seen after one order

STATUS_WORDS = {
    "en": {"booked": "Pickup booked", "picked_up": "Picked up", "washing": "Washing", "ready": "Ready", "out_for_delivery": "Out for delivery",
           "delivered": "Delivered"},
    "ar": {"booked": "تم حجز الاستلام", "picked_up": "تم الاستلام", "washing": "قيد الغسيل", "ready": "جاهز", "out_for_delivery": "في الطريق للتوصيل",
           "delivered": "تم التوصيل"},
}
STATUS_TEXT = {
    "en": {"picked_up": "Order {ref}: our driver has picked up your laundry.", "washing": "Order {ref}: your laundry is being washed.",
           "ready": "Order {ref}: your laundry is clean and ready.", "out_for_delivery": "Order {ref}: our driver is on the way to you.",
           "delivered": "Order {ref}: delivered. Thank you for choosing Ritter Laundry."},
    "ar": {"picked_up": "الطلب {ref}: استلم السائق ملابسك.", "washing": "الطلب {ref}: ملابسك قيد الغسيل الآن.",
           "ready": "الطلب {ref}: ملابسك نظيفة وجاهزة.", "out_for_delivery": "الطلب {ref}: السائق في الطريق إليك.",
           "delivered": "الطلب {ref}: تم التوصيل. شكراً لاختيارك مغسلة ريتر."},
}
VOUCHER_TEXT = {
    "en": "That was your 5th order. Here is your free AED 50 wash voucher.",
    "ar": "كان هذا طلبك الخامس. هذه قسيمة غسيل مجانية بقيمة 50 درهماً.",
}
SAMPLE_TEXT = {"en": "Sample order created for the demo.", "ar": "تم إنشاء طلب تجريبي للعرض."}


def say(db: Session, visitor: str, role: str, text: str, kind: str = "text", data: dict | None = None) -> Message:
    m = Message(visitor=visitor, role=role, kind=kind, text=text[:4000], data=json.dumps(data, ensure_ascii=False) if data else "")
    db.add(m)
    db.flush()
    return m


def _stamp(dt) -> str:  # noqa: ANN001
    if dt is None:
        return ""
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat(timespec="seconds")


def message_json(m: Message) -> dict:
    return {"id": m.id, "from": "me" if m.role == "customer" else "them", "kind": m.kind, "text": m.text,
            "data": json.loads(m.data) if m.data else None, "at": _stamp(m.created_at)}


def loyalty(db: Session, visitor: str) -> dict:
    delivered = db.scalar(select(func.count(Order.id)).where(Order.visitor == visitor, Order.status == "delivered")) or 0
    done = DEMO_PAST_ORDERS + delivered
    return {"done": done, "every": L.LOYALTY_EVERY, "stamps": done % L.LOYALTY_EVERY, "vouchers": done // L.LOYALTY_EVERY, "voucher_aed": L.VOUCHER}


def active_order(db: Session, visitor: str) -> Order | None:
    return db.scalar(select(Order).where(Order.visitor == visitor, Order.status != "delivered").order_by(Order.id.desc()))


def sample_order(db: Session, visitor: str, lang: str) -> list[Message]:
    day = L.now().date() + timedelta(days=1)
    q = L.quote([{"name": "Wash & Fold", "qty": 6}, {"name": "Shirt", "qty": 4}], "Dubai Marina")
    o = Order(ref=new_ref(db), visitor=visitor, source="sample", name="Demo Customer", phone="050 555 0100", area="Dubai Marina",
              address="Marina Gate 1, Apt 1204", day=day.isoformat(), slot="10:00-12:00", items="6 kg Wash & Fold, 4 x Shirt", express="standard",
              total=q["total"], pickup_fee=q["pickup_fee"], status="booked")
    db.add(o)
    db.flush()
    return [say(db, visitor, "system", SAMPLE_TEXT[lang], "booked", order_card(o))]


def advance(db: Session, visitor: str, lang: str) -> list[Message]:
    """Move the visitor's open order one step on and tell them in the chat. With no open order, make a sample one."""
    lang = lang if lang in STATUS_TEXT else "en"
    o = active_order(db, visitor)
    if o is None:
        return sample_order(db, visitor, lang)
    o.status = L.STATUSES[L.STATUSES.index(o.status) + 1]
    db.flush()
    out = [say(db, visitor, "ai", STATUS_TEXT[lang][o.status].format(ref=o.ref), "status", {"ref": o.ref, "status": o.status})]
    if o.status == "delivered":
        loy = loyalty(db, visitor)
        if loy["stamps"] == 0:
            out.append(say(db, visitor, "ai", VOUCHER_TEXT[lang], "voucher", {"code": f"RITTER50-{secrets.token_hex(2).upper()}", "aed": L.VOUCHER}))
    return out


def state(db: Session, visitor: str) -> dict:
    newest = db.scalar(select(Order).where(Order.visitor == visitor).order_by(Order.id.desc()))
    return {"order": order_card(newest) if newest else None, "steps": L.STATUSES, "loyalty": loyalty(db, visitor)}


def _stamps(orders_done: int) -> int:
    """1 to 5: where a customer is on the loyalty card (5 = the voucher order)."""
    return 0 if orders_done <= 0 else (orders_done - 1) % L.LOYALTY_EVERY + 1


def dashboard(db: Session, visitor: str) -> dict:
    mine = loyalty(db, visitor)["done"]
    rows = list(db.scalars(select(Order).where(or_(Order.visitor == "", Order.visitor == visitor)).order_by(Order.visitor.desc(), Order.id.desc()).limit(60)))
    rows.sort(key=lambda o: (o.visitor == "", o.id if o.visitor == "" else -o.id))
    orders = [{**order_card(o), "phone": o.phone, "source": o.source, "yours": o.visitor == visitor and bool(visitor),
               "loyalty": _stamps(mine if o.visitor == visitor and visitor else o.loyalty)}
              for o in rows]
    leads = [{**lead_card(x), "yours": x.visitor == visitor and bool(visitor)}
             for x in db.scalars(select(Lead).where(or_(Lead.visitor == "", Lead.visitor == visitor)).order_by(Lead.visitor.desc(), Lead.id.desc()).limit(30))]
    open_ = [o for o in rows if o.status != "delivered"]
    return {"orders": orders, "leads": leads, "every": L.LOYALTY_EVERY,
            "stats": {"orders": len(rows), "in_progress": len(open_), "pickups_waiting": sum(o.status == "booked" for o in rows),
                      "revenue": sum(o.total for o in rows), "commercial_leads": sum(x["kind"] == "commercial" for x in leads)}}
