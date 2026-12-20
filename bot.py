import os
import sqlite3
import logging
from pathlib import Path

from telegram import (
    Update, ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    ContextTypes, filters
)

# ---------------- Configuration ----------------
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID_RAW = os.getenv("ADMIN_ID", "").strip()
DB_PATH = os.getenv("DB_PATH", "mr_taklife.sqlite3")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable is missing.")
if not ADMIN_ID_RAW.isdigit():
    raise RuntimeError("ADMIN_ID must be your numeric Telegram user ID.")
ADMIN_ID = int(ADMIN_ID_RAW)

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO
)
logger = logging.getLogger("mr_taklife")

# Admin workflow state (broadcast/block/unblock prompt)
ADMIN_ACTION = {}

# ---------------- Database ----------------
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            first_name TEXT,
            username TEXT,
            phone TEXT,
            is_blocked INTEGER DEFAULT 0
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS message_map (
            admin_message_id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL
        )
    """)
    conn.commit()
    return conn

def save_user(user):
    with db() as conn:
        conn.execute("""
            INSERT INTO users(user_id, first_name, username)
            VALUES(?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                first_name=excluded.first_name,
                username=excluded.username
        """, (user.id, user.first_name or "", user.username or ""))

def save_phone(user_id, phone):
    with db() as conn:
        conn.execute("UPDATE users SET phone=? WHERE user_id=?", (phone, user_id))

def is_blocked(user_id):
    with db() as conn:
        row = conn.execute(
            "SELECT is_blocked FROM users WHERE user_id=?", (user_id,)
        ).fetchone()
    return bool(row and row[0])

def remember_admin_message(message_id, user_id):
    with db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO message_map(admin_message_id, user_id) VALUES(?, ?)",
            (message_id, user_id)
        )

def mapped_user(admin_message_id):
    with db() as conn:
        row = conn.execute(
            "SELECT user_id FROM message_map WHERE admin_message_id=?",
            (admin_message_id,)
        ).fetchone()
    return row[0] if row else None

# ---------------- Keyboards ----------------
def user_keyboard():
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton("💬 ارسال پیام به مدیر")],
            [KeyboardButton("📱 اشتراک‌گذاری شماره تلفن", request_contact=True)]
        ],
        resize_keyboard=True
    )

def admin_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 آمار کاربران", callback_data="stats")],
        [InlineKeyboardButton("📢 ارسال پیام همگانی", callback_data="broadcast")],
        [InlineKeyboardButton("🚫 مسدود کردن کاربر", callback_data="block")],
        [InlineKeyboardButton("✅ آزاد کردن کاربر", callback_data="unblock")],
        [InlineKeyboardButton("ℹ️ راهنما", callback_data="help")]
    ])

# ---------------- Commands ----------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    save_user(user)

    if user.id == ADMIN_ID:
        await update.message.reply_text(
            "سلام مدیر! به پنل مدیریت Mr Taklife خوش آمدی.",
            reply_markup=admin_keyboard()
        )
    else:
        await update.message.reply_text(
            "سلام! به ربات Mr Taklife خوش آمدی.\n\n"
            "پیام، عکس، ویدئو، ویس یا فایل خودت را بفرست تا برای مدیر ارسال شود.\n"
            "نام و شناسه تلگرام تو همراه پیام برای مدیر نمایش داده می‌شود. "
            "شماره تلفنت فقط در صورت انتخاب دکمه اشتراک‌گذاری شماره ارسال می‌شود.",
            reply_markup=user_keyboard()
        )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    await update.message.reply_text(
        "راهنمای مدیر:\n"
        "• برای پاسخ، روی پیام دریافتی کاربر Reply کن.\n"
        "• /block 123456789 برای مسدود کردن کاربر\n"
        "• /unblock 123456789 برای آزاد کردن کاربر\n"
        "• /panel برای نمایش پنل مدیریت\n"
        "• /stats برای آمار کاربران"
    )

async def panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id == ADMIN_ID:
        await update.message.reply_text("پنل مدیریت:", reply_markup=admin_keyboard())

async def stats_text():
    with db() as conn:
        total = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        blocked = conn.execute("SELECT COUNT(*) FROM users WHERE is_blocked=1").fetchone()[0]
        active = total - blocked
    return (
        "📊 آمار Mr Taklife\n\n"
        f"👥 کل کاربران ثبت‌شده: {total}\n"
        f"✅ کاربران فعال: {active}\n"
        f"🚫 کاربران مسدود: {blocked}"
    )

async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id == ADMIN_ID:
        await update.message.reply_text(await stats_text())

async def block_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text("روش استفاده: /block USER_ID")
        return
    target = int(context.args[0])
    with db() as conn:
        conn.execute(
            "INSERT INTO users(user_id, is_blocked) VALUES(?, 1) "
            "ON CONFLICT(user_id) DO UPDATE SET is_blocked=1", (target,)
        )
    await update.message.reply_text(f"کاربر {target} مسدود شد.")

async def unblock_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text("روش استفاده: /unblock USER_ID")
        return
    target = int(context.args[0])
    with db() as conn:
        conn.execute("UPDATE users SET is_blocked=0 WHERE user_id=?", (target,))
    await update.message.reply_text(f"کاربر {target} آزاد شد.")

# ---------------- Admin panel callbacks ----------------
async def admin_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.from_user.id != ADMIN_ID:
        return

    if query.data == "stats":
        await query.message.reply_text(await stats_text())
    elif query.data == "broadcast":
        ADMIN_ACTION[ADMIN_ID] = "broadcast"
        await query.message.reply_text(
            "پیام همگانی را در پیام بعدی بفرست. برای لغو /cancel را بزن."
        )
    elif query.data == "block":
        ADMIN_ACTION[ADMIN_ID] = "block"
        await query.message.reply_text("آیدی عددی کاربر را بفرست. برای لغو /cancel را بزن.")
    elif query.data == "unblock":
        ADMIN_ACTION[ADMIN_ID] = "unblock"
        await query.message.reply_text("آیدی عددی کاربر را بفرست. برای لغو /cancel را بزن.")
    elif query.data == "help":
        await query.message.reply_text(
            "برای پاسخ به کاربر، روی پیام دریافتی از او Reply کن.\n"
            "همچنین می‌توانی از دستورهای /block و /unblock استفاده کنی."
        )

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id == ADMIN_ID:
        ADMIN_ACTION.pop(ADMIN_ID, None)
        await update.message.reply_text("عملیات لغو شد.", reply_markup=admin_keyboard())

# ---------------- User messages and admin replies ----------------
async def handle_contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    contact = update.message.contact
    save_user(user)

    # Accept only the sender's own contact, not a third-party contact.
    if contact.user_id != user.id:
        await update.message.reply_text(
            "لطفاً فقط شماره تلفن خودت را با دکمه اشتراک‌گذاری ارسال کن."
        )
        return

    save_phone(user.id, contact.phone_number)
    if is_blocked(user.id):
        return

    username = f"@{user.username}" if user.username else "ندارد"
    notice = (
        "📱 شماره تلفن با رضایت کاربر به اشتراک گذاشته شد.\n"
        f"👤 نام: {user.full_name}\n"
        f"🆔 آیدی عددی: {user.id}\n"
        f"🔗 نام کاربری: {username}\n"
        f"📞 شماره: {contact.phone_number}"
    )
    sent = await context.bot.send_message(chat_id=ADMIN_ID, text=notice)
    remember_admin_message(sent.message_id, user.id)
    await update.message.reply_text("شماره تلفنت برای مدیر ارسال شد.")

async def handle_user_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    user = update.effective_user
    if not message or not user:
        return

    # Admin replies are handled separately.
    if user.id == ADMIN_ID:
        if message.reply_to_message:
            target = mapped_user(message.reply_to_message.message_id)
            if target:
                try:
                    await context.bot.copy_message(
                        chat_id=target,
                        from_chat_id=message.chat_id,
                        message_id=message.message_id
                    )
                    await message.reply_text("✅ پاسخ برای کاربر ارسال شد.")
                except Exception as exc:
                    logger.warning("Could not send admin reply: %s", exc)
                    await message.reply_text("ارسال پاسخ ناموفق بود؛ ممکن است کاربر ربات را مسدود کرده باشد.")
                return

        action = ADMIN_ACTION.get(ADMIN_ID)
        if action == "broadcast":
            ADMIN_ACTION.pop(ADMIN_ID, None)
            with db() as conn:
                rows = conn.execute(
                    "SELECT user_id FROM users WHERE is_blocked=0"
                ).fetchall()
            success = 0
            failed = 0
            for (target_id,) in rows:
                try:
                    await context.bot.copy_message(
                        chat_id=target_id,
                        from_chat_id=message.chat_id,
                        message_id=message.message_id
                    )
                    success += 1
                except Exception:
                    failed += 1
            await message.reply_text(
                f"ارسال همگانی تمام شد.\n✅ موفق: {success}\n⚠️ ناموفق: {failed}",
                reply_markup=admin_keyboard()
            )
            return
        elif action in ("block", "unblock"):
            ADMIN_ACTION.pop(ADMIN_ID, None)
            text = (message.text or "").strip()
            if not text.isdigit():
                await message.reply_text("آیدی باید فقط شامل عدد باشد. دوباره از پنل اقدام کن.")
                return
            target_id = int(text)
            if action == "block":
                with db() as conn:
                    conn.execute(
                        "INSERT INTO users(user_id, is_blocked) VALUES(?, 1) "
                        "ON CONFLICT(user_id) DO UPDATE SET is_blocked=1", (target_id,)
                    )
                await message.reply_text(f"کاربر {target_id} مسدود شد.", reply_markup=admin_keyboard())
            else:
                with db() as conn:
                    conn.execute("UPDATE users SET is_blocked=0 WHERE user_id=?", (target_id,))
                await message.reply_text(f"کاربر {target_id} آزاد شد.", reply_markup=admin_keyboard())
            return

        if message.text and message.text.startswith("/"):
            return
        await message.reply_text(
            "برای پاسخ به کاربر، روی پیام دریافتی او Reply کن.",
            reply_markup=admin_keyboard()
        )
        return

    save_user(user)
    if is_blocked(user.id):
        return

    if message.text and message.text.strip() == "💬 ارسال پیام به مدیر":
        await message.reply_text("پیامت را بفرست؛ برای مدیر ارسال می‌شود.")
        return

    username = f"@{user.username}" if user.username else "ندارد"
    header = (
        "📩 پیام جدید در Mr Taklife\n"
        f"👤 نام: {user.full_name}\n"
        f"🆔 آیدی عددی: {user.id}\n"
        f"🔗 نام کاربری: {username}"
    )
    if message.text:
        admin_message = await context.bot.send_message(
            chat_id=ADMIN_ID,
            text=f"{header}\n\n💬 پیام:\n{message.text}"
        )
        remember_admin_message(admin_message.message_id, user.id)
    else:
        await context.bot.send_message(chat_id=ADMIN_ID, text=header)
        copied = await context.bot.copy_message(
            chat_id=ADMIN_ID,
            from_chat_id=message.chat_id,
            message_id=message.message_id
        )
        remember_admin_message(copied.message_id, user.id)

    await message.reply_text("✅ پیامت برای مدیر ارسال شد.")

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.exception("Unhandled error: %s", context.error)

def main():
    db()  # Initialize database
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("panel", panel))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CommandHandler("block", block_command))
    app.add_handler(CommandHandler("unblock", unblock_command))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CallbackQueryHandler(admin_buttons))
    app.add_handler(MessageHandler(filters.CONTACT, handle_contact))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, handle_user_message))
    app.add_error_handler(error_handler)

    logger.info("Mr Taklife is starting...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
