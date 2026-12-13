"""The AI voice call: the agent on the voice platform, and the daily limit on browser calls.

    python -m app.voice        # create or update the agent (run once on the server, and after changing prompts or prices)

The agent's ids are kept in the database, so nothing has to be copied into .env.
"""

import sys
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import laundry as L
from . import prompts
from .config import settings
from .db import session
from .models import Setting, VoiceCall
from .retell import Platform
from .tools import definitions

MAX_CALL_MS = 2 * 60 * 1000      # a demo call ends by itself after two minutes
REFUND_SECONDS = 25                # a call that fails this soon after its start is not counted


def stored(db: Session, key: str) -> str:
    row = db.get(Setting, key)
    return row.value if row else ""


def store(db: Session, key: str, value: str) -> None:
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value


# ------------------------------------------------------------------ what is sent to the platform

def tools() -> list[dict]:
    base = settings().public_base_url
    out = [{"type": "end_call", "name": "end_call", "description": "End the call after the goodbye, when the caller needs nothing else."}]
    for t in definitions("premium"):
        if t["name"] == "order_status":   # a caller has no chat order to look up
            continue
        out.append({
            "type": "custom", "name": t["name"], "description": t["description"], "url": f"{base}/voice/tools/{t['name']}", "method": "POST",
            "parameters": {"type": "object", "properties": t["properties"], "required": t["required"]},
            "speak_during_execution": True, "speak_after_execution": True,
            "execution_message_description": t["waiting"], "timeout_ms": 10000,
        })
    return out


def llm_body() -> dict:
    return {
        "model_config": {"type": "cascading", "primary": {"model": settings().retell_model}, "temperature": 0},
        "start_speaker": "agent",
        "begin_message": prompts.voice_begin(),
        "general_prompt": prompts.voice_prompt(),
        "general_tools": tools(),
    }


def agent_body(llm_id: str, voice_id: str) -> dict:
    langs = settings().voice_languages or ["en-US"]
    return {
        "agent_name": f"{L.SHORT} demo front desk",
        "response_engine": {"type": "retell-llm", "llm_id": llm_id},
        "voice_id": voice_id,
        "language": langs[0] if len(langs) == 1 else langs,
        "timezone": "Asia/Dubai",
        "end_call_after_silence_ms": 20000,
        "max_call_duration_ms": MAX_CALL_MS,   # no call can run up a bill
    }


def pick_voice(voices: list[dict]) -> str:
    def score(v: dict) -> int:
        return ((4 if (v.get("gender") or "").lower() == "female" else 0)
                + (2 if any(a in (v.get("accent") or "").lower() for a in ("british", "american")) else 0)
                + (1 if (v.get("provider") or "").lower() == "retell" else 0))
    if not voices:
        raise RuntimeError("The voice platform returned no voices.")
    return max(voices, key=score)["voice_id"]


def setup_agent() -> str:
    """Make or update the agent. Returns its id."""
    s = settings()
    if not s.retell_api_key:
        raise RuntimeError("RETELL_API_KEY is empty in .env.")
    if not s.public_base_url.startswith("https://"):
        raise RuntimeError("PUBLIC_BASE_URL must be the real https address of this app: the voice platform calls it during a call.")
    api = Platform(s.retell_api_key)
    with session() as db:
        voice = stored(db, "voice_id") or pick_voice(api.voices())
        store(db, "voice_id", voice)
        llm = api.save_llm(stored(db, "llm_id"), llm_body())
        agent = api.save_agent(stored(db, "agent_id"), agent_body(llm["llm_id"], voice))
        store(db, "llm_id", llm["llm_id"])
        store(db, "agent_id", agent["agent_id"])
        return agent["agent_id"]


# ------------------------------------------------------------------ the browser call and its limit

def ready(db: Session) -> bool:
    return bool(settings().retell_public_key and stored(db, "agent_id"))


def calls_today(db: Session, visitor: str, address: str) -> tuple[int, int]:
    today = L.now().date().isoformat()
    mine = db.scalar(select(func.count(VoiceCall.id)).where(VoiceCall.day == today, VoiceCall.visitor == visitor)) or 0
    here = db.scalar(select(func.count(VoiceCall.id)).where(VoiceCall.day == today, VoiceCall.address == address)) or 0
    return mine, here


def allowed(db: Session, visitor: str, address: str) -> bool:
    mine, here = calls_today(db, visitor, address)
    return mine < settings().voice_calls_per_visitor_per_day and here < settings().voice_calls_per_address_per_day


def start_call(db: Session, visitor: str, address: str) -> dict:
    """What the browser needs to start the call, or why it cannot. A start counts against today's limit."""
    if not ready(db):
        return {"ok": False, "reason": "off"}
    if not allowed(db, visitor, address):
        return {"ok": False, "reason": "limit"}
    db.add(VoiceCall(visitor=visitor, address=address, day=L.now().date().isoformat()))
    at = L.now()
    return {"ok": True, "public_key": settings().retell_public_key, "agent_id": stored(db, "agent_id"), "max_seconds": MAX_CALL_MS // 1000,
            "variables": {"now": at.strftime("%A %d %B %Y, %H:%M"), "today": at.date().isoformat()}, "metadata": {"visitor": visitor}}


def refund(db: Session, visitor: str) -> bool:
    """A call that never connected (no microphone, a network error) gives the visitor their call back."""
    row = db.scalar(select(VoiceCall).where(VoiceCall.visitor == visitor).order_by(VoiceCall.id.desc()))
    if row is None or row.created_at is None:
        return False
    made = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=timezone.utc)
    if (datetime.now(timezone.utc) - made).total_seconds() > REFUND_SECONDS:
        return False
    db.delete(row)
    return True


def reset_today() -> int:
    """Forget today's calls, so everyone can call again (for testing):  python -m app.voice reset"""
    with session() as db:
        return db.execute(delete(VoiceCall).where(VoiceCall.day == L.now().date().isoformat())).rowcount


def main() -> int:
    if sys.argv[1:] == ["reset"]:
        print(f"Calls forgotten: {reset_today()}. Everyone can call again today.")
        return 0
    try:
        print(f"Voice agent ready: {setup_agent()}")
    except Exception as exc:  # noqa: BLE001
        print(f"Could not set up the voice agent: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
