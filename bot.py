import os
import sqlite3
import logging
import asyncio
import hmac
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.error import BadRequest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route
import uvicorn
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters

BOT_TOKEN = os.environ["BOT_TOKEN"].strip()
ADMIN_ID = int(os.environ["ADMIN_ID"])
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"].strip()
DB_PATH = os.getenv("DB_PATH", "mr_taklife.sqlite3")

if len(WEBHOOK_SECRET) < 32:
    raise RuntimeError("WEBHOOK_SECRET must be at least 32 characters.")

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("mr_taklife")
admin_action = {}
application = None

def connect_db():
    con = sqlite3.connect(DB_PATH)
    con.execute("""CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY, first_name TEXT, username TEXT,
        phone TEXT, blocked INTEGER NOT NULL DEFAULT 0)""")
    con.execute("""CREATE TABLE IF NOT EXISTS message_map (
        admin_message_id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL)""")
    con.commit()
    return con

def save_user(user):
    with connect_db() as con:
        con.execute("""INSERT INTO users(user_id, first_name, username)
        VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET
        first_name=excluded.first_name, username=excluded.username""",
        (user.id, user.full_name or "", user.username or ""))

def blocked(user_id):
    with connect_db() as con:
        row = con.execute("SELECT blocked FROM users WHERE user_id=?", (user_id,)).fetchone()
    return bool(row and row[0])

def map_message(message_id, user_id):
    with connect_db() as con:
        con.execute("INSERT OR REPLACE INTO message_map VALUES(?,?)", (message_id, user_id))

def find_user(message_id):
    with connect_db() as con:
        row = con.execute("SELECT user_id FROM message_map WHERE admin_message_id=?", (message_id,)).fetchone()
    return row[0] if row else None

def user_keys():
    return ReplyKeyboardMarkup(
        [[KeyboardButton("💬 ارسال پیام به مدیر")],
         [KeyboardButton("📱 اشتراک‌گذاری شماره تلفن", request_contact=True)]],
        resize_keyboard=True
    )

def admin_keys():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 آمار کاربران", callback_data="stats")],
        [InlineKeyboardButton("📢 پیام همگانی", callback_data="broadcast")],
        [InlineKeyboardButton("🚫 مسدود کردن کاربر", callback_data="block")],
        [InlineKeyboardButton("✅ آزاد کردن کاربر", callback_data="unblock")],
    ])

async def stats():
    with connect_db() as con:
        total = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        banned = con.execute("SELECT COUNT(*) FROM users WHERE blocked=1").fetchone()[0]
    return f"📊 آمار ربات\n👥 کل کاربران: {total}\n✅ فعال: {total-banned}\n🚫 مسدود: {banned}"

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    save_user(u)
    if u.id == ADMIN_ID:
        await update.message.reply_text("پنل مدیریت Mr Taklife", reply_markup=admin_keys())
    else:
        await update.message.reply_text(
            "سلام! پیام‌ها و فایل‌هایی که برای این ربات می‌فرستی برای مدیر ربات ارسال می‌شوند. "
            "نام و شناسه تلگرامت نیز همراه پیام نمایش داده می‌شود. شماره تلفن فقط در صورت "
            "انتخاب دکمه اشتراک‌گذاری شماره برای مدیر فرستاده می‌شود.",
            reply_markup=user_keys()
        )

async def panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id == ADMIN_ID:
        await update.message.reply_text("پنل مدیریت:", reply_markup=admin_keys())

async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id == ADMIN_ID:
        await update.message.reply_text(await stats())

async def admin_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    try:
        await q.answer()
    except BadRequest as exc:
        # Old Telegram button presses can no longer be answered after their timeout.
        if "Query is too old" in str(exc) or "query id is invalid" in str(exc):
            log.info("Ignoring expired callback query.")
            return
        raise
    if q.from_user.id != ADMIN_ID:
        return
    if q.data == "stats":
        await q.message.reply_text(await stats())
    elif q.data in ("broadcast", "block", "unblock"):
        admin_action[ADMIN_ID] = q.data
        prompt = {"broadcast": "پیام همگانی را بفرست. برای لغو /cancel",
                  "block": "آیدی عددی کاربر را بفرست. برای لغو /cancel",
                  "unblock": "آیدی عددی کاربر را بفرست. برای لغو /cancel"}[q.data]
        await q.message.reply_text(prompt)

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id == ADMIN_ID:
        admin_action.pop(ADMIN_ID, None)
        await update.message.reply_text("لغو شد.", reply_markup=admin_keys())

async def contact_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    c = update.message.contact
    save_user(u)
    if c.user_id != u.id:
        await update.message.reply_text("لطفاً فقط شماره خودت را با دکمه اشتراک‌گذاری بفرست.")
        return
    with connect_db() as con:
        con.execute("UPDATE users SET phone=? WHERE user_id=?", (c.phone_number, u.id))
    if blocked(u.id):
        return
    uname = "@" + u.username if u.username else "ندارد"
    sent = await context.bot.send_message(
        ADMIN_ID, f"📱 شماره با رضایت کاربر به اشتراک گذاشته شد\n"
        f"👤 {u.full_name}\n🆔 {u.id}\n🔗 {uname}\n📞 {c.phone_number}"
    )
    map_message(sent.message_id, u.id)
    await update.message.reply_text("شماره برای مدیر ارسال شد.")

async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    m, u = update.effective_message, update.effective_user
    if not m or not u:
        return

    if u.id == ADMIN_ID:
        if m.reply_to_message:
            target = find_user(m.reply_to_message.message_id)
            if target:
                try:
                    await context.bot.copy_message(target, m.chat_id, m.message_id)
                    await m.reply_text("✅ پاسخ ارسال شد.")
                except Exception:
                    await m.reply_text("ارسال نشد؛ ممکن است کاربر ربات را مسدود کرده باشد.")
                return

        action = admin_action.get(ADMIN_ID)
        if action:
            admin_action.pop(ADMIN_ID, None)
            if action == "broadcast":
                with connect_db() as con:
                    ids = [r[0] for r in con.execute("SELECT user_id FROM users WHERE blocked=0")]
                ok = fail = 0
                for target in ids:
                    try:
                        await context.bot.copy_message(target, m.chat_id, m.message_id)
                        ok += 1
                    except Exception:
                        fail += 1
                await m.reply_text(f"تمام شد.\nموفق: {ok}\nناموفق: {fail}", reply_markup=admin_keys())
            else:
                value = (m.text or "").strip()
                if not value.isdigit():
                    await m.reply_text("آیدی باید عددی باشد. دوباره از پنل شروع کن.", reply_markup=admin_keys())
                    return
                target = int(value)
                with connect_db() as con:
                    if action == "block":
                        con.execute("INSERT INTO users(user_id,blocked) VALUES(?,1) ON CONFLICT(user_id) DO UPDATE SET blocked=1", (target,))
                        reply = f"کاربر {target} مسدود شد."
                    else:
                        con.execute("UPDATE users SET blocked=0 WHERE user_id=?", (target,))
                        reply = f"کاربر {target} آزاد شد."
                await m.reply_text(reply, reply_markup=admin_keys())
            return
        await m.reply_text("برای پاسخ به پیام کاربر، روی پیام او Reply کن.", reply_markup=admin_keys())
        return

    save_user(u)
    if blocked(u.id):
        return
    if m.text and m.text == "💬 ارسال پیام به مدیر":
        await m.reply_text("پیامت را بفرست.")
        return

    uname = "@" + u.username if u.username else "ندارد"
    header = f"📩 پیام جدید\n👤 نام: {u.full_name}\n🆔 آیدی: {u.id}\n🔗 نام کاربری: {uname}"
    if m.text:
        sent = await context.bot.send_message(ADMIN_ID, header + "\n\n💬 " + m.text)
        map_message(sent.message_id, u.id)
    else:
        await context.bot.send_message(ADMIN_ID, header)
        copied = await context.bot.copy_message(ADMIN_ID, m.chat_id, m.message_id)
        map_message(copied.message_id, u.id)
    await m.reply_text("✅ پیامت برای مدیر ارسال شد.")

async def error_handler(update, context):
    log.exception("Unhandled bot error: %s", context.error)

async def health_handler(request: Request):
    # UptimeRobot can use GET or HEAD; both receive HTTP 200.
    return PlainTextResponse("OK", status_code=200)


async def telegram_webhook_handler(request: Request):
    # Accept Telegram updates only when the configured secret header matches.
    received_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(received_secret, WEBHOOK_SECRET):
        return PlainTextResponse("Forbidden", status_code=403)

    try:
        data = await request.json()
        update = Update.de_json(data, application.bot)
        await application.update_queue.put(update)
    except Exception:
        log.exception("Could not process incoming Telegram webhook request.")
        return PlainTextResponse("Bad Request", status_code=400)

    return Response(status_code=200)


def build_application():
    app = Application.builder().token(BOT_TOKEN).updater(None).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("panel", panel))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CallbackQueryHandler(admin_buttons))
    app.add_handler(MessageHandler(filters.CONTACT, contact_handler))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, message_handler))
    app.add_error_handler(error_handler)
    return app


async def run():
    global application
    application = build_application()
    connect_db().close()

    base_url = os.environ["RENDER_EXTERNAL_URL"].rstrip("/")
    port = int(os.getenv("PORT", "10000"))

    web_app = Starlette(routes=[
        Route("/health", health_handler, methods=["GET", "HEAD"]),
        Route(f"/{WEBHOOK_SECRET}", telegram_webhook_handler, methods=["POST"]),
    ])

    server = uvicorn.Server(
        uvicorn.Config(
            app=web_app,
            host="0.0.0.0",
            port=port,
            log_level="info",
        )
    )

    async with application:
        await application.start()
        try:
            await application.bot.set_webhook(
                url=f"{base_url}/{WEBHOOK_SECRET}",
                secret_token=WEBHOOK_SECRET,
                allowed_updates=Update.ALL_TYPES,
            )
            log.info("Webhook configured; health endpoint is /health.")
            await server.serve()
        finally:
            await application.stop()


if __name__ == "__main__":
    asyncio.run(run())
