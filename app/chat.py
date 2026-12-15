"""The AI chat agent. The loop is the CRM's: read the conversation, let the model call tools, save the answer.

Cards (pickup booked, commercial lead) are added to the chat by the tools, not written by the model.
"""

import json
import logging
from datetime import datetime, time, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import laundry as L
from . import prompts
from .config import settings
from .models import Message, Order
from .orders import STATUS_WORDS, loyalty, say
from .tools import Ctx, definitions, run

log = logging.getLogger("chat")
HISTORY = 14          # messages the agent reads back
MAX_STEPS = 6         # tool rounds per customer message
MAX_TEXT = 600        # characters in one customer message
PLANS = ("basic", "standard", "premium")


def _history(db: Session, visitor: str) -> list[dict]:
    """The conversation as the model reads it: customer = user, everything else = assistant, turns merged."""
    rows = list(db.scalars(select(Message).where(Message.visitor == visitor, Message.kind.in_(("text", "status", "voucher")))
                           .order_by(Message.id.desc()).limit(HISTORY)))[::-1]
    out: list[dict] = []
    for m in rows:
        role = "user" if m.role == "customer" else "assistant"
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n" + m.text
        else:
            out.append({"role": role, "content": m.text})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


def _tools(plan: str) -> list[dict]:
    return [{"name": t["name"], "description": t["description"],
             "input_schema": {"type": "object", "properties": t["properties"], "required": t["required"]}}
            for t in definitions(plan)]


def ai_on() -> bool:
    return bool(settings().anthropic_api_key or settings().openai_api_key)


def _client():
    """The Anthropic key when there is one, otherwise the OpenAI key."""
    s = settings()
    if s.anthropic_api_key:
        import anthropic

        return anthropic.Anthropic(api_key=s.anthropic_api_key, max_retries=2, timeout=60)
    from .openai_chat import OpenAIChat

    return OpenAIChat(s.openai_api_key, s.openai_model)


def _orders_note(db: Session, visitor: str) -> str:
    rows = list(db.scalars(select(Order).where(Order.visitor == visitor).order_by(Order.id.desc()).limit(5)))
    loy = loyalty(db, visitor)
    lines = [f"- {o.ref}: {STATUS_WORDS['en'][o.status]}, pickup {o.day} {o.slot}, {o.items}, about AED {o.total}" for o in rows]
    return ("## This customer\n" + ("\n".join(lines) if lines else "- No orders yet in this chat.")
            + f"\n- Loyalty: {loy['stamps']} of {loy['every']} orders towards the next free AED {loy['voucher_aed']} voucher.\n")


def think(db: Session, visitor: str, plan: str, lang: str, ctx: Ctx, client=None) -> str:  # noqa: ANN001
    """The agent's answer to the conversation so far. Tools run inside; their effects are saved."""
    messages = _history(db, visitor)
    if not messages:
        return ""
    system = prompts.chat_prompt(plan, lang, L.now().strftime("%A %d %B %Y, %H:%M"), _orders_note(db, visitor))
    client = client or _client()
    words = ""
    for _ in range(MAX_STEPS):
        r = client.messages.create(model=settings().chat_model, max_tokens=500, system=system, tools=_tools(plan), messages=messages)
        content, calls = [], []
        for block in r.content:
            if block.type == "text":
                content.append({"type": "text", "text": block.text})
                words = block.text.strip() or words
            elif block.type == "tool_use":
                content.append({"type": "tool_use", "id": block.id, "name": block.name, "input": block.input})
                calls.append(block)
        if r.stop_reason != "tool_use" or not calls:
            break
        messages.append({"role": "assistant", "content": content})
        results = []
        for c in calls:
            out = run(db, ctx, c.name, c.input if isinstance(c.input, dict) else {}, plan)
            results.append({"type": "tool_result", "tool_use_id": c.id, "content": json.dumps(out, ensure_ascii=False, default=str)})
        messages.append({"role": "user", "content": results})
        words = ""
    return words


def replies_today(db: Session) -> int:
    start = datetime.combine(datetime.now(timezone.utc).date(), time.min, tzinfo=timezone.utc)
    return db.scalar(select(func.count(Message.id)).where(Message.role == "ai", Message.kind == "text", Message.created_at >= start)) or 0


def send(db: Session, visitor: str, text: str, plan: str = "basic", lang: str = "en", client=None) -> list[Message]:  # noqa: ANN001
    """Save the customer's message, run the agent, and return every new line (the customer's, the answer, any cards)."""
    plan = plan if plan in PLANS else "basic"
    lang = lang if lang in prompts.GREETING else "en"
    out = [say(db, visitor, "customer", text.strip()[:MAX_TEXT])]
    if (not ai_on() and client is None) or replies_today(db) >= settings().ai_replies_per_day:
        return out + [say(db, visitor, "ai", prompts.OFFLINE[lang], "notice")]
    ctx = Ctx(visitor=visitor, channel="chat", lang=lang)
    try:
        words = think(db, visitor, plan, lang, ctx, client)
    except Exception:  # noqa: BLE001 - a model outage must never lose the customer's message
        log.exception("chat agent failed for visitor %s", visitor[:8])
        words = ""
    out.append(say(db, visitor, "ai", words) if words else say(db, visitor, "ai", prompts.SORRY[lang], "notice"))
    for card in ctx.cards:   # shown even when the words failed: the booking itself was saved
        out.append(say(db, visitor, "system", "", card["kind"], card["data"]))
    return out
