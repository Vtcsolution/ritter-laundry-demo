// The demo page: three packages as tabs, one chat shared by the WhatsApp-style window and the website widget.
const $ = (id) => document.getElementById(id);
const AR = window.AR || {};
const qs = new URLSearchParams(location.search);
const PLANS = ["basic", "standard", "premium"];
const RETELL_SDK = "https://cdn.jsdelivr.net/npm/retell-client-js-sdk@3.0.4/+esm";

let lang = (qs.get("lang") || localStorage.getItem("ritter-lang")) === "ar" ? "ar" : "en";
let plan = PLANS.includes(qs.get("tab")) ? qs.get("tab") : "basic";
let visitor = qs.get("v") || localStorage.getItem("ritter-visitor") || "";
let cfg = {}, intro = "", greeting = "", messages = [], state = null, busy = false, call = null, callTimer = null, wasLive = false;

const tr = (t) => (lang === "ar" && AR[t]) || t;
const STATUS = { booked: "Pickup booked", picked_up: "Picked up", washing: "Washing", ready: "Ready", out_for_delivery: "Out for delivery", delivered: "Delivered" };
const EXPRESS = { next_day: "Next-day express", same_day: "Same-day express" };
const TOOL_WORDS = { quote: "Working out the price", pickup_slots: "Checking pickup times", book_pickup: "Booking the pickup", commercial_lead: "Saving the business details" };
const ICON = {
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  ticks: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12.5l4 4L15 7.5M10 15.5l1 1L20 7.5"/></svg>',
  gift: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 11h16v9H4zM3 7h18v4H3zM12 7v13M12 7c-1.500-3.500-6-3.500-5 0M12 7c1.500-3.500 6-3.500 5 0"/></svg>',
  building: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 21V5l8-2v18M12 9l8 2v10M3 21h18M8 8v0M8 12v0M8 16v0M16 14v0M16 17v0"/></svg>',
};
const ABOUT = {
  basic: ["Basic package", "Basic", "An AI that answers customers on WhatsApp day and night.",
    ["Answers 24/7 in English and Arabic.", "Shares Ritter's real prices and pickup rules.", "Books a pickup: name, phone, area, address, time and items."]],
  standard: ["Standard package", "Standard", "Everything in Basic, plus order updates, loyalty and a dashboard.",
    ["Sends a chat message at every order step.", "Counts orders and gives the free AED 50 voucher on the 5th.", "A chat button for the website and an order dashboard for the team."]],
  premium: ["Premium package", "Premium", "Everything in Standard, plus a voice call and business clients.",
    ["Answers a voice call like the front desk and books by voice.", "Handles hotels and other businesses and saves them as leads.", "Includes everything in the Standard package."]],
};
const HOTEL = "Hello, I manage a hotel and need a regular laundry service.";
const CHIPS = {
  basic: ["How much is wash and fold?", "Book a pickup", "Is pickup free in Dubai Marina?", "Price for a 3-piece suit", "Do you have same-day service?"],
  standard: ["Book a pickup", "Where is my order?", "How much is wash and fold?", "Is pickup free in Dubai Marina?"],
  premium: ["I manage a hotel", "Book a pickup", "Where is my order?", "How much is wash and fold?"],
};

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined && text !== null) n.textContent = text;
  return n;
}
function icon(name) { const s = el("span"); s.innerHTML = ICON[name]; return s.firstChild; }
async function api(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || "error");
  return d;
}
function clock(iso) {
  const d = iso ? new Date(iso) : new Date();
  return isNaN(d) ? "" : d.toLocaleTimeString(lang === "ar" ? "ar-AE" : "en-GB", { hour: "2-digit", minute: "2-digit" });
}
function when(day, slot) {
  const d = new Date(`${day}T12:00:00`);
  const words = isNaN(d) ? day : d.toLocaleDateString(lang === "ar" ? "ar-AE" : "en-GB", { weekday: "short", day: "numeric", month: "short" });
  return `${words}, ${slot}`;
}
function lastId() { return messages.reduce((a, m) => (typeof m.id === "number" && m.id > a ? m.id : a), 0); }

// ---------------------------------------------------------------- words on the page
function apply() {
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  for (const n of document.querySelectorAll("[data-t]")) n.textContent = tr(n.dataset.t);
  for (const n of document.querySelectorAll("[data-tp]")) { n.placeholder = tr(n.dataset.tp); n.setAttribute("aria-label", tr(n.dataset.tp)); }
  $("language").textContent = lang === "ar" ? "English" : "العربية";
  $("lines").dataset.empty = tr("The transcript appears here during the call.");
  if (call) $("call").textContent = tr("End the call");
  const wa = $("gd-wa"), g = cfg.greatodeal || {};
  wa.href = g.whatsapp ? `https://wa.me/${g.whatsapp}?text=${encodeURIComponent("Hello, I saw the Ritter Laundry AI demo.")}` : (g.url || "#");
  wa.lastElementChild.textContent = tr(g.whatsapp ? "WhatsApp Greatodeal" : "Visit Greatodeal");
  renderAbout(); renderChips(); renderChat(); renderState(); renderDashboard();
}
function renderAbout() {
  const [title, tag, lead, points] = ABOUT[plan];
  $("about-title").textContent = tr(title);
  $("about-tag").textContent = tr(tag);
  $("about-lead").textContent = tr(lead);
  $("about-points").replaceChildren(...points.map((p) => { const li = el("li"); li.append(icon("check"), el("span", "", tr(p))); return li; }));
}
function renderChips() {
  $("chips").replaceChildren(...CHIPS[plan].map((c) => {
    const b = el("button", "chip", tr(c));
    b.type = "button";
    b.addEventListener("click", () => send(tr(c === "I manage a hotel" ? HOTEL : c)));
    return b;
  }));
}

// ---------------------------------------------------------------- the chat
function rows(pairs) {
  const dl = el("dl");
  for (const [k, v] of pairs) if (v) dl.append(el("dt", "", tr(k)), el("dd", "", String(v)));
  return dl;
}
function fee(words) { return words === "free" || words === "on request" ? tr(words) : words; }
function draw(m) {
  const d = m.data || {};
  if (m.kind === "booked") {
    const c = el("div", "cardmsg"), h = el("div", "ch");
    h.append(icon("check"), el("span", "", tr("Pickup booked")), el("span", "ref", d.ref));
    c.append(h, rows([["Name", d.name], ["Area", d.area], ["Address", d.address], ["When", when(d.day, d.slot)], ["Items", d.items],
      ["Express", EXPRESS[d.express] && tr(EXPRESS[d.express])], ["Pickup", fee(d.pickup_fee)], ["Estimated total", `AED ${d.total}`]]),
      el("p", "foot", tr("The final total is confirmed when the items are weighed or counted.")));
    return c;
  }
  if (m.kind === "lead") {
    const c = el("div", "cardmsg lead"), h = el("div", "ch");
    h.append(icon("building"), el("span", "", tr("Commercial lead created")));
    c.append(h, rows([["Business", d.business], ["Type", d.business_type], ["Weekly volume", d.volume], ["Pickup days", d.pickup_days], ["Contact", d.contact], ["Area", d.area]]));
    return c;
  }
  if (m.kind === "voucher") {
    const c = el("div", "cardmsg voucher");
    c.append(el("span", "", tr("Free wash voucher")), el("b", "", `AED ${d.aed}`), el("span", "", m.text), el("br"), el("code", "", d.code));
    return c;
  }
  const b = el("div", `bubble ${m.from === "me" ? "me" : "them"}${m.kind === "notice" ? " notice" : ""}`);
  if (m.kind === "status" && d.status) {
    const dots = el("div", "dots"), at = Object.keys(STATUS).indexOf(d.status);
    for (let i = 1; i <= 5; i++) dots.append(el("i", i <= at ? "on" : ""));
    b.append(dots);
  }
  b.append(document.createTextNode(m.text));
  const meta = el("span", "meta", clock(m.at));
  if (m.from === "me") meta.append(icon("ticks"));
  b.append(meta);
  return b;
}
function renderChat() {
  for (const box of [$("msgs"), $("w-msgs")]) {
    const nodes = [el("div", "day", tr("Today"))];
    if (intro) nodes.push(draw({ from: "them", kind: "text", text: intro, at: "" }));
    if (greeting) nodes.push(draw({ from: "them", kind: "text", text: greeting, at: "" }));
    for (const m of messages) nodes.push(draw(m));
    if (busy) { const t = el("div", "bubble them typing"); t.append(el("i"), el("i"), el("i")); nodes.push(t); }
    box.replaceChildren(...nodes);
    box.scrollTop = box.scrollHeight;
  }
}
function take(d) {
  for (const m of d.messages || []) if (!messages.some((x) => x.id === m.id)) messages.push(m);
  if (d.state) state = d.state;
}
async function send(text) {
  text = (text || "").trim();
  if (!text || busy || !visitor) return;
  const mine = { id: "sending", from: "me", kind: "text", text, at: new Date().toISOString() };
  messages.push(mine);
  busy = true;
  renderChat();
  try {
    const d = await api("/chat/send", { visitor, text, plan, lang });
    messages = messages.filter((m) => m !== mine);
    if (!(d.messages || []).some((m) => m.from === "me")) messages.push({ ...mine, id: `local-${Date.now()}` });
    take(d);
  } catch {
    mine.id = `local-${Date.now()}`;
    messages.push({ id: `err-${Date.now()}`, from: "them", kind: "notice", text: tr("Could not send. Check your connection and try again."), at: new Date().toISOString() });
  }
  busy = false;
  renderChat(); renderState(); loadDashboard();
}
function wire(form, input) {
  form.addEventListener("submit", (e) => { e.preventDefault(); const t = input.value; input.value = ""; send(t); });
}
async function start() {
  const d = await api("/chat/start", { visitor, lang });
  visitor = d.visitor;
  localStorage.setItem("ritter-visitor", visitor);
  greeting = d.greeting;
  intro = d.intro || "";
  messages = [];
  take(d);
  renderChat(); renderState();
}

// ---------------------------------------------------------------- order status and loyalty
function renderState() {
  const o = state && state.order, steps = Object.keys(STATUS).slice(1), at = o ? steps.indexOf(o.status) : -1;
  $("steps").replaceChildren(...steps.map((s, i) => el("div", `step${o && i <= at ? " done" : ""}${o && i === at ? " now" : ""}`, tr(STATUS[s]))));
  const line = $("order-line");
  line.replaceChildren();
  if (o) {
    const b = el("b", "", `${tr("Order")} ${o.ref}`);
    line.append(b, el("span", "", o.area), el("span", "", when(o.day, o.slot)), el("span", "", `AED ${o.total}`), el("span", `pill ${o.status}`, tr(STATUS[o.status])));
  }
  const open = o && o.status !== "delivered";
  $("next").textContent = tr(open ? "Simulate next step" : "Create a sample order");
  $("next-hint").textContent = tr(open ? "Each press sends the next update to the chat." : o ? "Delivered. Create another sample order to see it again."
    : "No order yet. Book a pickup in the chat, or create a sample order.");
  const loy = (state && state.loyalty) || { stamps: 0, every: 5, vouchers: 0, done: 0 };
  const full = loy.stamps === 0 && loy.vouchers > 0, shown = full ? loy.every : loy.stamps;
  $("stamps").replaceChildren(...Array.from({ length: loy.every }, (_, i) => {
    const s = el("div", `stamp${i < shown ? " on" : i === loy.every - 1 ? " gift" : ""}`);
    s.append(icon(i < shown ? "check" : i === loy.every - 1 ? "gift" : "check"));
    return s;
  }));
  $("loyalty-text").textContent = `${shown} ${tr("of")} ${loy.every} ${tr("orders done")}`;
  const note = $("voucher-note");
  note.hidden = !(loy.vouchers > 0 || loy.stamps === loy.every - 1);
  note.textContent = loy.vouchers > 0 ? `${tr("Vouchers earned")}: ${loy.vouchers}` : tr("The next order earns the free AED 50 voucher.");
}
$("next").addEventListener("click", async () => {
  $("next").disabled = true;
  try { take(await api("/api/orders/next", { visitor, lang })); } catch { /* the limit: nothing to show */ }
  $("next").disabled = false;
  renderChat(); renderState(); loadDashboard();
});

// ---------------------------------------------------------------- dashboard
let board = null;
async function loadDashboard() {
  if (plan === "basic") return;
  try { board = await api(`/api/dashboard?visitor=${encodeURIComponent(visitor)}`); renderDashboard(); } catch { /* keep the last one */ }
}
function renderDashboard() {
  if (!board) return;
  const s = board.stats;
  $("stats").replaceChildren(...[["Orders", s.orders], ["In progress", s.in_progress], ["Pickups waiting", s.pickups_waiting], ["Order value (AED)", s.revenue.toLocaleString("en")]]
    .map(([k, v]) => { const c = el("div", "stat"); c.append(el("b", "", String(v)), el("span", "", tr(k))); return c; }));
  $("orders").replaceChildren(...board.orders.map((o) => {
    const r = el("tr", o.yours ? "yours" : "");
    const ref = el("td", "c-ref", o.ref);
    if (o.yours) ref.append(" ", el("span", "tag", tr("Yours")));
    const cust = el("td", "c-cust", o.name);
    cust.append(el("span", "sub2", o.area));
    const items = el("td", "c-items", o.items);
    if (EXPRESS[o.express]) items.append(el("span", "sub2", tr(EXPRESS[o.express])));
    const pickup = el("td", "c-pickup", when(o.day, o.slot));
    if (o.source === "voice") pickup.append(el("span", "sub2", tr("by voice")));
    const loy = el("td", "c-loy"), dots = el("span", "loy");
    for (let i = 1; i <= board.every; i++) dots.append(el("i", i <= o.loyalty ? "on" : ""));
    dots.append(el("span", "", `${o.loyalty}/${board.every}`));
    loy.append(dots);
    const st = el("td", "c-status");
    st.append(el("span", `pill ${o.status}`, tr(STATUS[o.status] || o.status)));
    r.append(ref, cust, items, pickup, el("td", "c-total", `AED ${o.total}`), loy, st);
    return r;
  }));
  const leads = board.leads.map((x) => {
    const c = el("div", `lead-card${x.yours ? " yours" : ""}`);
    c.append(el("span", "tag", tr(x.kind === "call" ? "Call request" : x.yours ? "Yours" : "Sample lead")),
      el("b", "", x.kind === "call" ? x.contact : x.business || x.business_type),
      el("p", "", x.kind === "call" ? x.phone : [x.business_type, x.area].filter(Boolean).join(" · ")),
      el("p", "", x.kind === "call" ? x.note : [x.volume, x.pickup_days].filter(Boolean).join(" · ")));
    if (x.kind !== "call" && x.contact) c.append(el("p", "", x.contact));
    return c;
  });
  $("leads").replaceChildren(...(leads.length ? leads : [el("p", "small", tr("No leads yet."))]));
}
$("refresh").addEventListener("click", loadDashboard);

// ---------------------------------------------------------------- the voice call
const button = $("call"), callState = $("call-state"), lines = $("lines");
function sayCall(text, bad = false) { callState.replaceChildren(); callState.textContent = tr(text); callState.classList.toggle("bad", bad); }
function showForm(reason) {
  $("call-form-area").hidden = false;
  $("call-form-why").textContent = tr(reason === "off" ? "The voice call is not switched on yet. Leave your number and the team will call you."
    : "You have used today's demo call. Leave your number and the team will call you.");
  button.hidden = true;
  if (reason === "off") $("call-area").hidden = true;
}
function transcript(items) {
  const keep = (items || []).filter((i) => ((i.role === "agent" || i.role === "user") && i.content) || (i.role === "tool_call_invocation" && TOOL_WORDS[i.name]));
  if (!keep.length) return;
  lines.replaceChildren(...keep.map((i) => el("p", i.role === "tool_call_invocation" ? "tool" : i.role, i.role === "tool_call_invocation" ? tr(TOOL_WORDS[i.name]) : i.content)));
  lines.scrollTop = lines.scrollHeight;
}
async function ended() {
  clearTimeout(callTimer);
  call = null;
  button.classList.remove("end");
  button.disabled = false;
  button.textContent = tr("Start the call");
  if (!wasLive) {   // it never connected: not counted, the button stays
    try { await api("/voice/failed", { visitor }); } catch { /* the limit check below decides */ }
    if (!callState.classList.contains("bad")) sayCall("The call could not start. Check the microphone and try again.", true);
    return checkVoice();
  }
  wasLive = false;
  if (!callState.classList.contains("bad")) sayCall("Call ended. Thank you.");
  checkVoice();
  await new Promise((r) => setTimeout(r, 1500));   // a booking made on the call shows in the chat and the dashboard
  try { take(await api(`/chat/messages?visitor=${encodeURIComponent(visitor)}&after=${lastId()}`)); } catch { /* next refresh */ }
  renderChat(); renderState(); loadDashboard();
}
async function startCall() {
  button.disabled = true;
  sayCall("Connecting... allow the microphone if your browser asks.");
  let c;
  try { c = await api("/voice/start", { visitor }); } catch { c = { ok: false, reason: "error" }; }
  if (!c.ok) {
    button.disabled = false;
    sayCall("");
    if (c.reason === "error") return sayCall("The call could not start. Check the microphone and try again.", true);
    return showForm(c.reason);
  }
  wasLive = false;
  try {
    const { RetellClient } = await import(RETELL_SDK);
    const client = new RetellClient({ key: c.public_key });
    call = client.createWebCall({
      agent_id: c.agent_id,
      retell_llm_dynamic_variables: c.variables,
      metadata: c.metadata,
      transcript: true,
      hooks: {
        onStatus: (s) => {
          if (s !== "live") return;
          wasLive = true;
          button.classList.add("end"); button.textContent = tr("End the call"); button.disabled = false;
          callState.replaceChildren(el("i", "pulse"), document.createTextNode(` ${tr("You are on the call. Just talk.")}`));
        },
        onTranscript: transcript,
        onError: (e) => sayCall((e && e.message) || "The call could not start. Check the microphone and try again.", true),
        onEnd: ended,
      },
    });
    callTimer = setTimeout(() => { if (call) call.end().catch(ended); }, (c.max_seconds + 5) * 1000);
  } catch (e) {
    sayCall((e && e.message) || "The call could not start. Check the microphone and try again.", true);
    ended();
  }
}
button.addEventListener("click", async () => {
  if (!call) return startCall();
  button.disabled = true;
  try { await call.end(); } catch { ended(); }
});
async function checkVoice() {
  if (call) return;
  try {
    const v = await api(`/voice/allowed?visitor=${encodeURIComponent(visitor)}`);
    if (!v.on) showForm("off"); else if (!v.allowed) showForm("limit");
  } catch { /* the button will say why */ }
}
$("call-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target), done = $("call-form-done");
  try {
    await api("/api/call-request", { visitor, name: f.get("name"), phone: f.get("phone"), when: f.get("when") || "" });
    e.target.hidden = true;
    done.textContent = tr("Thank you. The team will call you.");
    loadDashboard();
  } catch { done.textContent = tr("Could not send the request. Try again."); }
});
$("hotel").addEventListener("click", () => {
  $("chat-col").scrollIntoView({ behavior: "smooth", block: "start" });
  send(tr(HOTEL));
});

// ---------------------------------------------------------------- tabs, widget, language
function setPlan(p, first = false) {
  plan = p;
  document.body.dataset.plan = p;
  for (const t of document.querySelectorAll(".tab")) t.setAttribute("aria-selected", String(t.dataset.plan === p));
  if (!first) { const u = new URL(location.href); u.searchParams.set("tab", p); history.replaceState(null, "", u); }
  renderAbout(); renderChips(); loadDashboard();
  if (p === "premium" && visitor) checkVoice();
  for (const box of [$("msgs"), $("w-msgs")]) box.scrollTop = box.scrollHeight;
}
for (const t of document.querySelectorAll(".tab")) t.addEventListener("click", () => setPlan(t.dataset.plan));
$("w-open").addEventListener("click", () => { const p = $("w-panel"); p.hidden = !p.hidden; if (!p.hidden) { $("w-msgs").scrollTop = $("w-msgs").scrollHeight; } });
$("w-close").addEventListener("click", () => { $("w-panel").hidden = true; });
$("language").addEventListener("click", async () => {
  lang = lang === "ar" ? "en" : "ar";
  localStorage.setItem("ritter-lang", lang);
  apply();
  try { await start(); } catch { /* the old greeting stays */ }
});
wire($("say"), $("text"));
wire($("w-say"), $("w-text"));

(async function boot() {
  setPlan(plan, true);
  apply();
  try { cfg = await api("/api/config"); } catch { cfg = {}; }
  for (const id of ["logo", "logo2"]) {
    const img = $(id);
    img.addEventListener("load", () => { img.hidden = false; if (id === "logo") $("logo-text").hidden = true; });
    img.addEventListener("error", () => { img.hidden = true; });
    if (cfg.logo) img.src = cfg.logo;
  }
  apply();
  try { await start(); } catch { greeting = ""; }
  loadDashboard();
  if (plan === "premium") checkVoice();
  if (qs.get("widget") === "open") { $("w-panel").hidden = false; $("w-msgs").scrollTop = $("w-msgs").scrollHeight; }
})();
