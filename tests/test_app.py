"""The demo end to end, with a made-up model so no key and no network are needed."""

import json
import shutil
import subprocess
import time
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("RETELL_API_KEY", "test-key")
    monkeypatch.setenv("RETELL_PUBLIC_KEY", "public-key")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://demo.test")
    from app import main

    for limiter in (main.chat_limit, main.address_limit, main.start_limit, main.step_limit, main.form_limit):
        limiter.hits.clear()
    with TestClient(main.app) as c:
        yield c


class FakeModel:
    """Plays back scripted answers: a list of tool calls and/or text per model turn."""

    def __init__(self, turns):
        self.turns, self.seen = list(turns), []
        self.messages = self

    def create(self, **kw):
        self.seen.append(kw)
        turn = self.turns.pop(0)
        blocks = []
        for n, part in enumerate(turn):
            if isinstance(part, str):
                blocks.append(SimpleNamespace(type="text", text=part))
            else:
                blocks.append(SimpleNamespace(type="tool_use", id=f"t{len(self.seen)}{n}", name=part[0], input=part[1]))
        return SimpleNamespace(content=blocks, stop_reason="tool_use" if any(not isinstance(p, str) for p in turn) else "end_turn")


def visitor_of(client, lang="en"):
    return client.post("/chat/start", json={"visitor": "", "lang": lang}).json()


def booking(day="tomorrow", slot="10:00-12:00", **more):
    from app import laundry

    d = laundry.now().date() + timedelta(days=1) if day == "tomorrow" else day
    return {"name": "Sara Khan", "phone": "0501234567", "area": "Dubai Marina", "address": "Marina Gate 1, Apt 5", "day": str(d), "slot": slot,
            "items": [{"name": "Wash & Fold", "qty": 5}, {"name": "Shirt", "qty": 3}], **more}


# ------------------------------------------------------------------ prices and rules

def test_prices_match_the_website():
    from app import laundry as L

    assert L.price_of("wash and fold")[1] == 8
    assert L.price_of("Socks")[1] == 2 and L.price_of("3 piece suit")[1] == 45
    assert L.price_of("carpet")[1:] == (29, "per sqm") and L.price_of("branded shoes")[1] == 100
    assert L.price_of("Sofa 5 Seater")[1] == 289 and L.price_of("shirts")[1] == 8
    assert L.price_of("wedding tent") is None


def test_pickup_is_free_from_50_in_the_scheduled_areas():
    from app import laundry as L

    big = L.quote([{"name": "Wash & Fold", "qty": 7}], "JBR")
    assert (big["subtotal"], big["pickup_fee"], big["total"]) == (56, "free", 56)
    small = L.quote([{"name": "Shirt", "qty": 2}], "jafza")
    assert (small["subtotal"], small["pickup_fee"], small["total"]) == (16, "AED 10", 26)
    far = L.quote([{"name": "Shirt", "qty": 10}], "Deira")
    assert far["area_is_scheduled"] is False and far["pickup_fee"] == "on request" and far["total"] == 80
    assert L.quote([{"name": "Shirt", "qty": 10}], "Dubai Marina", "same_day")["total"] == 80 + 75
    assert L.quote([{"name": "Shirt", "qty": 10}], "Dubai Marina", "next_day")["total"] == 80 + 50
    assert L.quote([{"name": "unicorn cape", "qty": 1}])["not_on_the_list"] == ["unicorn cape"]
    assert L.area_of("دبي مارينا") == "Dubai Marina" and L.area_of("Jumeirah Beach Residence") == "JBR" and L.area_of("Deira") is None


def test_pickup_windows_stay_inside_opening_hours():
    from app import laundry as L

    day = L.now().date() + timedelta(days=1)
    assert L.slots(day)[0] == "08:00-10:00" and L.slots(day)[-1].endswith("-22:00")
    assert L.slot_ok(day, "10:00-12:00") is None
    assert L.slot_ok(day, "06:00-08:00") and L.slot_ok(day, "22:00-24:00") and L.slot_ok(day - timedelta(days=3), "10:00-12:00")


# ------------------------------------------------------------------ the page

def test_the_page_has_three_tabs_and_ritters_look(client):
    r = client.get("/")
    assert r.status_code == 200 and r.headers["x-robots-tag"].startswith("noindex")
    for word in ("AI Assistant Demo", 'data-plan="basic"', 'data-plan="standard"', 'data-plan="premium"', "Cormorant+Garamond", "Jost", "Demo by Greatodeal", "demo.js?v="):
        assert word in r.text
    css = client.get("/static/colors.css").text
    assert "--tiffany: oklch(82.5% .085 188.1)" in css and "--primary: oklch(18% .006 270)" in css
    cfg = client.get("/api/config").json()
    assert cfg["logo"].endswith("ritter-logo-transparent.png") and cfg["ai_on"] is False
    assert client.get("/health").json() == {"ok": True}


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_scripts_have_no_syntax_error(tmp_path):
    for name in ("demo.js", "i18n.js"):
        copy = tmp_path / name.replace(".js", ".mjs")
        copy.write_text((ROOT / "app" / "web" / "assets" / name).read_text(encoding="utf-8"), encoding="utf-8")
        done = subprocess.run(["node", "--check", str(copy)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr


def test_every_line_on_the_page_has_arabic():
    import re

    ar = (ROOT / "app" / "web" / "assets" / "i18n.js").read_text(encoding="utf-8")
    html = (ROOT / "app" / "web" / "index.html").read_text(encoding="utf-8")
    missing = [t for t in re.findall(r'data-tp?="([^"]+)"', html) if f'"{t.replace("&amp;", "&")}":' not in ar]
    assert not missing, missing


# ------------------------------------------------------------------ the chat

def test_a_new_visitor_is_greeted_in_their_language(client):
    en, ar = visitor_of(client), visitor_of(client, "ar")
    assert en["visitor"] != ar["visitor"] and "Ritter" in en["greeting"] and "ريتر" in ar["greeting"]
    assert en["intro"].startswith("Hi Mr Ritter, we created this demo for you") and ar["intro"].startswith("مرحباً السيد ريتر")
    assert en["state"]["loyalty"]["stamps"] == 4 and en["state"]["order"] is None


def test_without_a_key_the_chat_says_so_and_keeps_the_message(client):
    v = visitor_of(client)["visitor"]
    d = client.post("/chat/send", json={"visitor": v, "text": "Hello", "plan": "basic", "lang": "en"}).json()
    assert [m["from"] for m in d["messages"]] == ["me", "them"] and d["messages"][1]["kind"] == "notice"


def test_the_agent_quotes_then_books_and_a_card_is_shown(client):
    from app import chat
    from app.db import session

    v = visitor_of(client)["visitor"]
    model = FakeModel([[("quote", {"items": [{"name": "Wash & Fold", "qty": 5}, {"name": "Shirt", "qty": 3}], "area": "Dubai Marina"})],
                       [("book_pickup", booking())], ["Booked. Your reference is on the card."]])
    with session() as db:
        new = chat.send(db, v, "Book a pickup for 5 kg and 3 shirts", "basic", "en", client=model)
        kinds = [(m.role, m.kind) for m in new]
    assert kinds == [("customer", "text"), ("ai", "text"), ("system", "booked")]
    card = json.loads(new[2].data)
    assert card["total"] == 5 * 8 + 3 * 8 and card["pickup_fee"] == "free" and card["ref"].startswith("RL-") and card["area"] == "Dubai Marina"
    assert "AED 8" in model.seen[0]["system"] and "Suit (3 Piece) AED 45" in model.seen[0]["system"]
    assert {t["name"] for t in model.seen[0]["tools"]} == {"quote", "pickup_slots", "book_pickup"}
    board = client.get(f"/api/dashboard?visitor={v}").json()
    assert board["orders"][0]["yours"] and board["orders"][0]["ref"] == card["ref"] and len(board["orders"]) == 19


def test_booking_rules_are_checked(client):
    from app import laundry as L
    from app.db import session
    from app.tools import Ctx, run

    with session() as db:
        ctx = Ctx(visitor="v" * 20)
        assert "Still needed" in run(db, ctx, "book_pickup", {**booking(), "phone": ""})["problem"]
        assert run(db, ctx, "book_pickup", booking(slot="05:00-07:00"))["ok"] is False
        assert "Same-day" in run(db, ctx, "book_pickup", booking(express="same_day"))["problem"]
        assert run(db, ctx, "book_pickup", booking(day=str(L.now().date() - timedelta(days=1))))["ok"] is False
        far = run(db, ctx, "book_pickup", {**booking(), "area": "Deira"})
        assert far["ok"] and far["pickup_charge"] == "on request" and "team will confirm" in far["say"]
        assert run(db, ctx, "commercial_lead", {"business_type": "hotel"}, "premium")["ok"] is False
        assert run(db, ctx, "commercial_lead", {"business_type": "hotel"}, "basic")["problem"] == "That is not available here."


def test_each_package_gets_its_own_tools_and_arabic_is_asked_for(client):
    from app import chat
    from app.db import session

    v = visitor_of(client, "ar")["visitor"]
    model = FakeModel([["أهلاً"], ["Hello"]])
    with session() as db:
        chat.send(db, v, "مرحبا", "premium", "ar", client=model)
        chat.send(db, v, "hi", "standard", "en", client=model)
    assert {t["name"] for t in model.seen[0]["tools"]} == {"quote", "pickup_slots", "book_pickup", "order_status", "commercial_lead"}
    assert "page language right now is Arabic" in model.seen[0]["system"] and "Hotels and other businesses" in model.seen[0]["system"]
    assert {t["name"] for t in model.seen[1]["tools"]} == {"quote", "pickup_slots", "book_pickup", "order_status"}


def test_a_hotel_becomes_a_commercial_lead_card(client):
    from app import chat
    from app.db import session

    v = visitor_of(client)["visitor"]
    model = FakeModel([[("commercial_lead", {"business_name": "Sea View Hotel", "business_type": "hotel", "weekly_volume": "300 kg a week",
                                             "pickup_days": "daily", "contact_name": "Ali", "phone": "0501112222", "area": "JBR"})],
                       ["Thank you. The team will send an offer."]])
    with session() as db:
        new = chat.send(db, v, "I manage a hotel", "premium", "en", client=model)
        assert [m.kind for m in new] == ["text", "text", "lead"]
    leads = client.get(f"/api/dashboard?visitor={v}").json()["leads"]
    assert leads[0]["yours"] and leads[0]["business"] == "Sea View Hotel" and len(leads) == 4


def test_chat_messages_are_rate_limited(client):
    from app import main

    v = visitor_of(client)["visitor"]
    main.chat_limit.count = 2
    try:
        kinds = [client.post("/chat/send", json={"visitor": v, "text": "hi", "plan": "basic", "lang": "en"}).json()["messages"][-1]["text"] for _ in range(3)]
    finally:
        main.chat_limit.count = 20
    assert "very fast" in kinds[2] and "very fast" not in kinds[1]
    assert client.post("/chat/send", json={"visitor": "x", "text": "hi"}).status_code == 400


# ------------------------------------------------------------------ status steps and loyalty

def test_steps_move_one_at_a_time_and_the_fifth_order_gives_a_voucher(client):
    v = visitor_of(client)["visitor"]
    step = lambda: client.post("/api/orders/next", json={"visitor": v, "lang": "en"}).json()  # noqa: E731
    first = step()
    assert first["messages"][0]["kind"] == "booked" and first["state"]["order"]["status"] == "booked"
    seen = [step() for _ in range(5)]
    assert [s["state"]["order"]["status"] for s in seen] == ["picked_up", "washing", "ready", "out_for_delivery", "delivered"]
    assert [m["kind"] for m in seen[-1]["messages"]] == ["status", "voucher"]
    assert seen[-1]["messages"][1]["data"]["aed"] == 50 and seen[-1]["messages"][1]["data"]["code"].startswith("RITTER50-")
    assert seen[-1]["state"]["loyalty"] == {"done": 5, "every": 5, "stamps": 0, "vouchers": 1, "voucher_aed": 50}
    assert step()["messages"][0]["kind"] == "booked"   # a new sample order after the delivered one
    ar = visitor_of(client, "ar")["visitor"]
    client.post("/api/orders/next", json={"visitor": ar, "lang": "ar"})
    assert "استلم" in client.post("/api/orders/next", json={"visitor": ar, "lang": "ar"}).json()["messages"][0]["text"]


def test_the_dashboard_has_sample_orders_and_hides_other_visitors(client):
    a, b = visitor_of(client)["visitor"], visitor_of(client)["visitor"]
    client.post("/api/orders/next", json={"visitor": a, "lang": "en"})
    mine, theirs, nobody = (client.get(f"/api/dashboard?visitor={x}").json() for x in (a, b, ""))
    assert len(nobody["orders"]) == 18 and len(theirs["orders"]) == 18 and len(mine["orders"]) == 19
    assert mine["orders"][0]["yours"] and not any(o["yours"] for o in theirs["orders"])
    assert {o["status"] for o in nobody["orders"]} == {"booked", "picked_up", "washing", "ready", "out_for_delivery", "delivered"}
    assert all(1 <= o["loyalty"] <= 5 for o in nobody["orders"]) and nobody["stats"]["commercial_leads"] == 3


# ------------------------------------------------------------------ the voice call

def test_one_call_a_day_then_the_request_a_call_form(client):
    from app import voice
    from app.db import session

    v = visitor_of(client)["visitor"]
    assert client.post("/voice/start", json={"visitor": v}).json() == {"ok": False, "reason": "off"}   # no agent yet
    with session() as db:
        voice.store(db, "agent_id", "agent_123")
    first = client.post("/voice/start", json={"visitor": v}).json()
    assert first["ok"] and first["agent_id"] == "agent_123" and first["max_seconds"] == 120 and first["metadata"] == {"visitor": v}
    assert client.post("/voice/start", json={"visitor": v}).json() == {"ok": False, "reason": "limit"}
    assert client.get(f"/voice/allowed?visitor={v}").json() == {"on": True, "allowed": False}
    assert client.post("/voice/failed", json={"visitor": v}).json() == {"ok": True}      # it never connected: the call is given back
    assert client.get(f"/voice/allowed?visitor={v}").json() == {"on": True, "allowed": True}
    assert client.post("/voice/start", json={"visitor": v}).json()["ok"]
    assert voice.reset_today() == 1 and client.get(f"/voice/allowed?visitor={v}").json()["allowed"] is True
    r = client.post("/api/call-request", json={"visitor": v, "name": "Sara", "phone": "0501234567", "when": "after 5pm"})
    assert r.json() == {"ok": True}
    lead = client.get(f"/api/dashboard?visitor={v}").json()["leads"][0]
    assert lead["kind"] == "call" and lead["contact"] == "Sara" and "after 5pm" in lead["note"]


def test_the_agent_sent_to_the_voice_platform_stops_at_two_minutes(client):
    from app import voice

    body = voice.agent_body("llm_1", "voice_1")
    assert body["max_call_duration_ms"] == 120000
    names = [t["name"] for t in voice.tools()]
    assert names == ["end_call", "quote", "pickup_slots", "book_pickup", "commercial_lead"]
    assert voice.tools()[1]["url"] == "https://demo.test/voice/tools/quote"
    assert voice.llm_body()["begin_message"].startswith("Hi Mr Ritter. We created this demo for you.") and "Thank you for calling" in voice.llm_body()["begin_message"]
    assert "{{now}}" in voice.llm_body()["general_prompt"] and "AED 8" in voice.llm_body()["general_prompt"]


def test_voice_tools_need_the_platform_signature(client):
    from app.retell import sign

    v = visitor_of(client)["visitor"]
    raw = json.dumps({"call": {"call_id": "c1", "metadata": {"visitor": v}}, "args": booking()})
    assert client.post("/voice/tools/book_pickup", content=raw).status_code == 401
    assert client.post("/voice/tools/book_pickup", content=raw, headers={"x-retell-signature": sign(raw, "wrong-key")}).status_code == 401
    old = sign(raw, "test-key", int(time.time() * 1000) - 10 * 60 * 1000)
    assert client.post("/voice/tools/book_pickup", content=raw, headers={"x-retell-signature": old}).status_code == 401
    ok = client.post("/voice/tools/book_pickup", content=raw, headers={"x-retell-signature": sign(raw, "test-key")}).json()
    assert ok["ok"] and ok["reference"].startswith("RL-")
    board = client.get(f"/api/dashboard?visitor={v}").json()
    assert board["orders"][0]["source"] == "voice" and board["orders"][0]["yours"]
    cards = client.get(f"/chat/messages?visitor={v}").json()["messages"]
    assert cards[-1]["kind"] == "booked" and cards[-1]["data"]["ref"] == ok["reference"]


# ------------------------------------------------------------------ an OpenAI key in place of the Anthropic one

def test_the_same_chat_runs_on_an_openai_key(client, monkeypatch):
    from app import chat
    from app.db import session
    from app.openai_chat import OpenAIChat

    sent = []

    def post(body):
        sent.append(body)
        if len(sent) == 1:
            return {"choices": [{"message": {"content": None, "tool_calls": [
                {"id": "call_1", "type": "function", "function": {"name": "book_pickup", "arguments": json.dumps(booking())}}]}}]}
        return {"choices": [{"message": {"content": "Booked. See the card."}}]}

    v = visitor_of(client)["visitor"]
    with session() as db:
        new = chat.send(db, v, "Book a pickup", "basic", "en", client=OpenAIChat("sk-test", "gpt-4.1", post=post))
        assert [(m.role, m.kind) for m in new] == [("customer", "text"), ("ai", "text"), ("system", "booked")] and new[1].text == "Booked. See the card."
    first, second = sent
    assert first["model"] == "gpt-4.1" and first["messages"][0]["role"] == "system" and "AED 8" in first["messages"][0]["content"]
    assert first["tools"][0]["type"] == "function" and {t["function"]["name"] for t in first["tools"]} == {"quote", "pickup_slots", "book_pickup"}
    assert second["messages"][-2]["tool_calls"][0]["id"] == "call_1" and second["messages"][-1]["role"] == "tool"
    assert json.loads(second["messages"][-1]["content"])["ok"] is True
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert client.get("/api/config").json()["ai_on"] is True and isinstance(chat._client(), OpenAIChat)
