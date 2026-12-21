Mr Taklife — Render Webhook edition

Render settings:
- Service: Web Service
- Runtime: Python 3
- Build Command: pip install -r requirements.txt
- Start Command: python bot.py

Environment variables in Render:
- BOT_TOKEN = token from @BotFather (keep secret)
- ADMIN_ID = your numeric Telegram user ID
- WEBHOOK_SECRET = private random string, at least 32 characters, letters/numbers/_/-
- RENDER_EXTERNAL_URL = provided automatically by Render

Notes:
- This edition uses webhooks, not polling.
- Free Render services may sleep; delivery can be delayed while waking.
- SQLite on a free service may be lost on restart/redeploy. Use for testing only until persistent storage is arranged.
- The bot forwards user messages and Telegram name/ID to the admin. Phone numbers are forwarded only when users deliberately share their own contact.
- Tell users clearly how their messages and contact details are handled.
Never publish BOT_TOKEN or WEBHOOK_SECRET in GitHub.
