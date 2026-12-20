# Mr Taklife Telegram Bot

## Files
- `bot.py`: Telegram bot source
- `requirements.txt`: Python dependency

## Required environment variables
- `BOT_TOKEN`: token from @BotFather (keep secret)
- `ADMIN_ID`: your numeric Telegram user ID

Never commit your bot token or private user information to this repository.

## Run locally
```bash
python -m pip install -r requirements.txt
python bot.py
```

The bot creates a local SQLite database named `mr_taklife.sqlite3`.
For hosting, attach persistent storage for this database, or use a managed database.
