# Ritter Laundry: AI assistant demo

A client demo for Yasin Ritter Laundry (ritterlaundry.com, Jebel Ali, Dubai). One page, three tabs,
one per package. Demo data only. Nothing here is connected to Ritter's real website or systems.

| Tab | What the client can try |
|---|---|
| Basic | A WhatsApp-style chat. The AI answers with Ritter's real prices, in English or Arabic, and books a pickup. |
| Standard | Basic, plus order status messages, the loyalty counter, a website chat widget preview and an order dashboard. |
| Premium | Standard, plus an AI voice call in the browser and the hotel / business client flow. |

Built from the Greatodeal CRM code (`HealthClinic AI Voice Agent`, branch `crm`): the chat loop and tools,
the rate limiter, the voice platform signature check and agent setup, the English/Arabic `tr()` idea and the deploy files.

## Where things are

- `app/laundry.py` is the "laundry" business type: prices, areas, pickup and express rules. Change a price here only.
- `app/prompts.py` is what the chat agent and the voice agent are told.
- `app/tools.py` is what they can do: `quote`, `pickup_slots`, `book_pickup`, `order_status`, `commercial_lead`.
- `app/orders.py` is the status steps, the loyalty counter and the dashboard. `app/seed.py` is the 18 sample orders.
- `app/voice.py` is the voice agent and the call limit (1 call per visitor per day, 2 minutes).
- `app/web/assets/colors.css` is Ritter's palette in one file. `demo.css`, `demo.js`, `i18n.js` are the page.

## Run it on your computer

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt      (Linux: .venv/bin/pip)
.venv\Scripts\python -m pytest -q
.venv\Scripts\uvicorn app.main:app --port 8410
```

Open http://localhost:8410. Without keys the page, the order steps, the loyalty counter and the dashboard all work;
the chat says the AI is not switched on. Links: `?tab=standard`, `?tab=premium`, `?lang=ar`.

## Put it live (one time)

1. DNS: an `A` record, name `ritter-demo`, value the server's IP address.
2. On the server, as root:
   ```
   git clone <the repo> /var/www/ritter-demo
   bash /var/www/ritter-demo/deploy/setup.sh
   certbot --nginx -d ritter-demo.greatodeal.tech
   ```
3. Keys: `nano /var/www/ritter-demo/.env` and fill `ANTHROPIC_API_KEY`, `RETELL_API_KEY`, `RETELL_PUBLIC_KEY`
   (and `GREATODEAL_WHATSAPP`). Then `systemctl restart ritter-demo`.
4. Voice agent (after the keys and https are in place):
   ```
   cd /var/www/ritter-demo && sudo -u www-data .venv/bin/python -m app.voice
   ```
   Run it again after changing prices or prompts.

Later updates: `bash /var/www/ritter-demo/deploy/update.sh`.

## Limits that protect the bill

- Chat: 20 messages per visitor per 10 minutes, 120 per internet address per hour, `AI_REPLIES_PER_DAY` for the whole demo.
- Voice: 1 call per visitor per day, `VOICE_CALLS_PER_ADDRESS_PER_DAY` per internet address, every call ends at 2 minutes.
  When the limit is reached the page shows a "Request a call" form.
- Voice tools only accept requests signed by the voice platform.
