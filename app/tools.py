"""What the agents can do: price an order, offer pickup windows, book a pickup, look up an order, save a commercial lead.

The chat agent and the voice agent share these. Every tool returns plain JSON the model reads.
"""

import json
import random
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import laundry as L
from .models import Lead, Message, Order

ITEMS = {"type": "array", "description": "The items. qty is pieces, or kg for wash and fold, sqm for carpet and curtains, pairs for shoes.",
         "items": {"type": "object", "properties": {"name": {"type": "string"}, "qty": {"type": "number"}}, "required": ["name", "qty"]}}
EXPRESS = {"type": "string", "enum": ["standard", "next_day", "same_day"], "description": "standard = 2 days, free. next_day = +AED 50. same_day = +AED 75, pickup before 12:00."}


@dataclass
class Ctx:
    visitor: str
    channel: str = "chat"            # chat or voice
    lang: str = "en"
    cards: list[dict] = field(default_factory=list)   # cards to show in the chat after this turn


def definitions(plan: str) -> list[dict]:
    out = [
        {"name": "quote", "waiting": "Let me work that out.",
         "description": "Work out the price of an order: each line, the pickup charge for the area and the express charge. Use it for every total.",
         "properties": {"items": ITEMS, "area": {"type": "string", "description": "The pickup area, if known."}, "express": EXPRESS}, "required": ["items"]},
        {"name": "pickup_slots", "waiting": "Let me check the pickup times.",
         "description": "The two-hour pickup windows still open on a day.",
         "properties": {"day": {"type": "string", "description": "YYYY-MM-DD, or today, or tomorrow."}}, "required": ["day"]},
        {"name": "book_pickup", "waiting": "One moment, I am booking that.",
         "description": "Book a pickup once you have the name, phone, area, address, day, window and items.",
         "properties": {
             "name": {"type": "string"}, "phone": {"type": "string"}, "area": {"type": "string"},
             "address": {"type": "string", "description": "Building, flat or villa number, street."},
             "day": {"type": "string", "description": "YYYY-MM-DD, or today, or tomorrow."},
             "slot": {"type": "string", "description": "A two-hour window like 10:00-12:00."},
             "items": ITEMS, "express": EXPRESS,
             "items_note": {"type": "string", "description": "The items in the customer's own words, when they are not exact."}},
         "required": ["name", "phone", "area", "address", "day", "slot", "items"]},
    ]
    if plan in {"standard", "premium"}:
        out.append({"name": "order_status", "waiting": "Let me look that up.",
                    "description": "Where an order is now. With no reference it returns this customer's newest order.",
                    "properties": {"ref": {"type": "string", "description": "The order reference, like RL-1043."}}, "required": []})
    if plan == "premium":
        out.append({"name": "commercial_lead", "waiting": "I am passing this to the team.",
                    "description": "Save a business that wants regular laundry service, once you know its type, weekly volume and pickup days.",
                    "properties": {
                        "business_name": {"type": "string"},
                        "business_type": {"type": "string", "description": "hotel, holiday home, serviced apartment, staff accommodation, restaurant, salon or other."},
                        "weekly_volume": {"type": "string", "description": "For example 300 kg a week, or 500 pieces a week."},
                        "pickup_days": {"type": "string", "description": "For example daily, or Monday, Wednesday and Friday."},
                        "contact_name": {"type": "string"}, "phone": {"type": "string"}, "area": {"type": "string"}},
                    "required": ["business_type", "weekly_volume", "pickup_days"]})
    return out


def _s(args: dict, key: str, limit: int = 240) -> str:
    return str(args.get(key) or "").strip()[:limit]


def _items(args: dict) -> list[dict]:
    raw = args.get("items")
    return [i for i in raw if isinstance(i, dict)][:40] if isinstance(raw, list) else []


def new_ref(db: Session) -> str:
    for _ in range(20):
        ref = f"RL-{random.randint(2000, 9999)}"
        if db.scalar(select(Order.id).where(Order.ref == ref)) is None:
            return ref
    return f"RL-{(db.scalar(select(func.max(Order.id))) or 0) + 10000}"


def items_words(q: dict, note: str = "") -> str:
    parts = [f"{ln['qty']} {'kg' if ln['unit'] == 'per kg' else 'sqm' if ln['unit'] == 'per sqm' else 'x'} {ln['item']}" for ln in q["lines"]]
    parts += [f"{n} (price on request)" for n in q["not_on_the_list"]]
    return (", ".join(parts) or note or "Items confirmed on pickup")[:400]


def order_card(o: Order) -> dict:
    return {"ref": o.ref, "name": o.name, "area": o.area, "address": o.address, "day": o.day, "slot": o.slot, "items": o.items,
            "express": o.express, "total": o.total, "pickup_fee": o.pickup_fee, "status": o.status}


def quote(db: Session, ctx: Ctx, args: dict) -> dict:
    return L.quote(_items(args), _s(args, "area", 80), _s(args, "express", 12) or "standard")


def pickup_slots(db: Session, ctx: Ctx, args: dict) -> dict:
    day = L.parse_day(_s(args, "day", 20))
    if day is None:
        return {"ok": False, "problem": "Give the day as YYYY-MM-DD, today or tomorrow."}
    open_ = L.slots(day)
    return {"ok": True, "day": day.isoformat(), "weekday": day.strftime("%A"), "windows": open_,
            "note": "" if open_ else "No windows left on that day. Offer the next day."}


def book_pickup(db: Session, ctx: Ctx, args: dict) -> dict:
    name, phone, area, address = _s(args, "name", 120), _s(args, "phone", 32), _s(args, "area", 80), _s(args, "address")
    missing = [k for k, v in (("name", name), ("phone", phone), ("area", area), ("address", address)) if not v]
    if missing:
        return {"ok": False, "problem": f"Still needed: {', '.join(missing)}. Ask the customer."}
    if sum(ch.isdigit() for ch in phone) < 7:
        return {"ok": False, "problem": "That phone number looks too short. Ask for it again."}
    day = L.parse_day(_s(args, "day", 20))
    if day is None:
        return {"ok": False, "problem": "Give the day as YYYY-MM-DD, today or tomorrow."}
    slot = _s(args, "slot", 20)
    problem = L.slot_ok(day, slot)
    if problem:
        return {"ok": False, "problem": problem, "windows_open": L.slots(day)}
    slot = L.clean_slot(slot)
    express = _s(args, "express", 12) or "standard"
    if express == "same_day" and (day != L.now().date() or int(slot[:2]) >= L.SAME_DAY_COLLECT_BEFORE):
        return {"ok": False, "problem": f"Same-day express needs a pickup today before {L.SAME_DAY_COLLECT_BEFORE}:00. Offer next-day express (+AED 50) or standard."}
    q = L.quote(_items(args), area, express)
    order = Order(ref=new_ref(db), visitor=ctx.visitor, source=ctx.channel, name=name, phone=phone, area=q["pickup_area"] or area, address=address,
                  day=day.isoformat(), slot=slot, items=items_words(q, _s(args, "items_note", 300)), express=q["express"], total=q["total"],
                  pickup_fee=q["pickup_fee"], status="booked")
    db.add(order)
    db.flush()
    card = order_card(order)
    ctx.cards.append({"kind": "booked", "data": card})
    if ctx.channel == "voice":   # a call has no chat turn to carry the card, so it is saved here
        db.add(Message(visitor=ctx.visitor, role="system", kind="booked", text=f"Pickup booked by phone: {order.ref}", data=json.dumps(card, ensure_ascii=False)))
    return {"ok": True, "reference": order.ref, "day": order.day, "weekday": day.strftime("%A"), "window": order.slot, "estimated_total_aed": order.total,
            "pickup_charge": order.pickup_fee, "area_is_scheduled": q["area_is_scheduled"],
            "say": "Confirm the reference, day, window and estimated total. The final total is confirmed when the items are weighed or counted."
                   + ("" if q["area_is_scheduled"] else " This area is on request: say the team will confirm the pickup and its charge.")}


def order_status(db: Session, ctx: Ctx, args: dict) -> dict:
    ref = _s(args, "ref", 16).upper()
    q = select(Order).where(Order.visitor == ctx.visitor)
    order = db.scalar(q.where(Order.ref == ref)) if ref else db.scalar(q.order_by(Order.id.desc()))
    if order is None:
        return {"ok": False, "problem": "No order found for this customer. Ask for the reference, or offer to book a pickup."}
    return {"ok": True, "reference": order.ref, "status": order.status.replace("_", " "), "steps": [s.replace("_", " ") for s in L.STATUSES],
            "pickup": f"{order.day} {order.slot}", "items": order.items, "estimated_total_aed": order.total}


def commercial_lead(db: Session, ctx: Ctx, args: dict) -> dict:
    kind, volume, days = _s(args, "business_type", 60), _s(args, "weekly_volume", 80), _s(args, "pickup_days", 120)
    missing = [k for k, v in (("business type", kind), ("weekly volume", volume), ("pickup days", days)) if not v]
    if missing:
        return {"ok": False, "problem": f"Still needed: {', '.join(missing)}. Ask the customer."}
    lead = Lead(visitor=ctx.visitor, kind="commercial", business=_s(args, "business_name", 160), business_type=kind, volume=volume, pickup_days=days,
                contact=_s(args, "contact_name", 120), phone=_s(args, "phone", 32), area=_s(args, "area", 80), note=f"From the AI {ctx.channel}")
    db.add(lead)
    db.flush()
    card = lead_card(lead)
    ctx.cards.append({"kind": "lead", "data": card})
    if ctx.channel == "voice":
        db.add(Message(visitor=ctx.visitor, role="system", kind="lead", text="Commercial lead saved by phone", data=json.dumps(card, ensure_ascii=False)))
    return {"ok": True, "say": "Thank them and say the commercial team will send a contract offer within one working day."}


def lead_card(lead: Lead) -> dict:
    return {"id": lead.id, "kind": lead.kind, "business": lead.business, "business_type": lead.business_type, "volume": lead.volume,
            "pickup_days": lead.pickup_days, "contact": lead.contact, "phone": lead.phone, "area": lead.area, "note": lead.note}


TOOLS = {"quote": quote, "pickup_slots": pickup_slots, "book_pickup": book_pickup, "order_status": order_status, "commercial_lead": commercial_lead}


def run(db: Session, ctx: Ctx, name: str, args: dict, plan: str = "premium") -> dict:
    if name not in {t["name"] for t in definitions(plan)}:
        return {"ok": False, "problem": "That is not available here."}
    try:
        return TOOLS[name](db, ctx, args if isinstance(args, dict) else {})
    except Exception as exc:  # noqa: BLE001 - the agent must get an answer it can speak, never a crash
        return {"ok": False, "problem": f"Something went wrong ({type(exc).__name__}). Apologise and offer the phone number {L.PHONE}."}
