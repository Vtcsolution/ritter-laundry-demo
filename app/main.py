"""The server.

    uvicorn app.main:app --port 8410
"""

import json
import logging
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import chat, laundry, orders, prompts, voice
from .config import settings
from .db import session
from .limits import Limiter, client_ip
from .models import Lead, Message
from .retell import verified
from .seed import seed
from .tools import Ctx, run

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
WEB = Path(__file__).parent / "web"
LOGO = "https://ritterlaundry.com/__l5e/assets-v1/97fee09c-581c-4e57-8600-3e9332f5f8b1/ritter-logo-transparent.png"

chat_limit = Limiter(20, 10 * 60)        # AI messages per visitor per 10 minutes
address_limit = Limiter(120, 60 * 60)    # AI messages per address per hour
start_limit = Limiter(60, 60 * 60)       # new chats per address per hour
step_limit = Limiter(60, 10 * 60)        # "next step" presses per visitor per 10 minutes
form_limit = Limiter(5, 60 * 60)         # "request a call" forms per address per hour


@asynccontextmanager
async def lifespan(_: FastAPI):
    with session() as db:
        seed(db)
    yield


app = FastAPI(title="Ritter Laundry demo", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")   # a private demo: keep it out of search engines
    return response


def _visitor(value: str) -> str:
    """A visitor id made by this server, or a new one."""
    return value if re.fullmatch(r"[A-Za-z0-9_-]{16,64}", value or "") else secrets.token_urlsafe(18)


def _known(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", value or ""):
        raise HTTPException(status_code=400, detail="Open the page again.")
    return value


def _lang(value: str) -> str:
    return "ar" if value == "ar" else "en"


def _version(name: str) -> int:
    return int((WEB / "assets" / name).stat().st_mtime)


# ------------------------------------------------------------------ the page

@app.get("/")
def page() -> HTMLResponse:
    html = (WEB / "index.html").read_text(encoding="utf-8")
    for name in ("colors.css", "demo.css", "i18n.js", "demo.js"):
        html = html.replace(f"/static/{name}", f"/static/{name}?v={_version(name)}")
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.get("/robots.txt")
def robots() -> PlainTextResponse:
    return PlainTextResponse("User-agent: *\nDisallow: /\n")


@app.get("/api/config")
def config() -> dict:
    s = settings()
    with session() as db:
        voice_on = voice.ready(db)
    return {"name": laundry.NAME, "short": laundry.SHORT, "phone": laundry.PHONE, "logo": LOGO, "ai_on": chat.ai_on(),
            "voice_on": voice_on, "voice_seconds": voice.MAX_CALL_MS // 1000,
            "greatodeal": {"whatsapp": s.greatodeal_whatsapp, "url": s.greatodeal_url}}


# ------------------------------------------------------------------ the chat

class StartIn(BaseModel):
    visitor: str = Field("", max_length=80)
    lang: str = Field("en", max_length=5)


class SendIn(StartIn):
    text: str = Field(..., min_length=1, max_length=2000)
    plan: str = Field("basic", max_length=12)


def _messages(db, visitor: str, after: int = 0) -> list[dict]:
    rows = db.scalars(select(Message).where(Message.visitor == visitor, Message.id > after).order_by(Message.id).limit(200))
    return [orders.message_json(m) for m in rows]


@app.post("/chat/start")
def chat_start(body: StartIn, request: Request) -> dict:
    visitor = _visitor(body.visitor)
    if visitor != body.visitor and not start_limit.ok(client_ip(request)):
        raise HTTPException(status_code=429, detail="Too many new chats from here. Try again in an hour.")
    with session() as db:
        return {"visitor": visitor, "intro": prompts.intro(_lang(body.lang)), "greeting": prompts.GREETING[_lang(body.lang)], "messages": _messages(db, visitor), "state": orders.state(db, visitor)}


@app.post("/chat/send")
def chat_send(body: SendIn, request: Request) -> dict:
    visitor, lang, ip = _known(body.visitor), _lang(body.lang), client_ip(request)
    with session() as db:
        if not (chat_limit.ok(f"{visitor}|{ip}") and address_limit.ok(ip)):
            return {"messages": [orders.message_json(orders.say(db, visitor, "ai", prompts.BUSY[lang], "notice"))], "state": orders.state(db, visitor)}
        new = chat.send(db, visitor, body.text, body.plan, lang)
        return {"messages": [orders.message_json(m) for m in new], "state": orders.state(db, visitor)}


@app.get("/chat/messages")
def chat_messages(visitor: str, after: int = 0) -> dict:
    visitor = _known(visitor)
    with session() as db:
        return {"messages": _messages(db, visitor, max(0, after)), "state": orders.state(db, visitor)}


# ------------------------------------------------------------------ orders and the dashboard

@app.post("/api/orders/next")
def order_next(body: StartIn, request: Request) -> dict:
    visitor = _known(body.visitor)
    if not step_limit.ok(f"{visitor}|{client_ip(request)}"):
        raise HTTPException(status_code=429, detail="Slow down a little.")
    with session() as db:
        new = orders.advance(db, visitor, _lang(body.lang))
        return {"messages": [orders.message_json(m) for m in new], "state": orders.state(db, visitor)}


@app.get("/api/dashboard")
def dashboard(visitor: str = "") -> dict:
    with session() as db:
        return orders.dashboard(db, visitor if re.fullmatch(r"[A-Za-z0-9_-]{16,64}", visitor or "") else "")


# ------------------------------------------------------------------ the voice call

class CallIn(BaseModel):
    visitor: str = Field(..., max_length=80)


class CallRequestIn(CallIn):
    name: str = Field(..., min_length=1, max_length=120)
    phone: str = Field(..., min_length=5, max_length=32)
    when: str = Field("", max_length=120)


@app.post("/voice/start")
def voice_start(body: CallIn, request: Request) -> dict:
    with session() as db:
        return voice.start_call(db, _known(body.visitor), client_ip(request))


@app.post("/voice/failed")
def voice_failed(body: CallIn) -> dict:
    """The browser says the call never connected: the visitor gets their call back."""
    with session() as db:
        return {"ok": voice.refund(db, _known(body.visitor))}


@app.get("/voice/allowed")
def voice_allowed(visitor: str, request: Request) -> dict:
    with session() as db:
        return {"on": voice.ready(db), "allowed": voice.allowed(db, _known(visitor), client_ip(request))}


@app.post("/api/call-request")
def call_request(body: CallRequestIn, request: Request) -> dict:
    visitor = _known(body.visitor)
    if not form_limit.ok(client_ip(request)):
        raise HTTPException(status_code=429, detail="Too many requests from here. Try again later.")
    with session() as db:
        db.add(Lead(visitor=visitor, kind="call", contact=body.name.strip(), phone=body.phone.strip(), note=f"Asked for a call. Best time: {body.when.strip() or 'any time'}"))
    return {"ok": True}


@app.post("/voice/tools/{name}")
async def voice_tool(name: str, request: Request) -> JSONResponse:
    """The voice platform runs a tool during a call. Only requests it signed with our key are accepted."""
    raw = (await request.body()).decode("utf-8")
    if not verified(raw, settings().retell_api_key, request.headers.get("x-retell-signature")):
        raise HTTPException(status_code=401, detail="Unauthorized")
    try:
        body = json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Bad JSON") from exc
    call = body.get("call") if isinstance(body.get("call"), dict) else {}
    args = body.get("args") if isinstance(body.get("args"), dict) else {}
    meta = call.get("metadata") if isinstance(call.get("metadata"), dict) else {}
    visitor = str(meta.get("visitor") or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", visitor):
        visitor = f"call-{str(call.get('call_id') or secrets.token_hex(8))[:40]}"
    with session() as db:
        return JSONResponse(run(db, Ctx(visitor=visitor, channel="voice"), name, args, "premium"))


app.mount("/static", StaticFiles(directory=WEB / "assets"), name="static")
