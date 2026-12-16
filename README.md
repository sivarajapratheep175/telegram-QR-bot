# Telegram QR Bot

A Telegram bot that creates downloadable QR codes with custom colours, dot styles,
corner styles, and a JPG/PNG image at the centre.

## Setup

1. Install Python 3.10 or newer. `python-telegram-bot` 22.x is required for
   compatibility with Python 3.14's event-loop behavior.
2. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and set `QR_BOT_TOKEN` to your Telegram bot token.
4. Start the bot:
   ```powershell
   python qr_bot.py
   ```

When deploying, ensure the host installs the current `requirements.txt` rather
than a cached older `python-telegram-bot` version, then redeploy.

## Commands

- `/start` - start a new QR code
- `/lang` - choose English or Tamil
- `/help` - show usage
- `/reset` or `/cancel` - clear the current customisation
