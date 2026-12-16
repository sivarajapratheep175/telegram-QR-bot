# Telegram QR Bot

A Telegram bot that creates downloadable QR codes with custom colours, transparent
backgrounds, dot styles, corner styles, and a JPG/PNG image at the centre.
Colour menus include presets and a visual picker; custom low-contrast colours are
allowed with a scanability warning.

## Setup

1. Install Python 3.10 or newer. `python-telegram-bot` 22.x is required for
   compatibility with Python 3.14's event-loop behavior.
2. Create and activate a virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
3. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
4. Copy `.env.example` to `.env` and set `QR_BOT_TOKEN` to your Telegram bot token.
5. Start the bot:
   ```powershell
   python qr_bot.py
   ```

When deploying, ensure the host installs the current `requirements.txt` rather
than a cached older `python-telegram-bot` version, then redeploy.

## Render keep-alive

The bot continues to receive Telegram updates using polling and also starts a
small HTTP health server on `0.0.0.0:$PORT` (`8080` locally). `GET /health`
returns `200 OK`; `/` is also accepted for host health checks.

For a Render Web Service, use `python qr_bot.py` as the start command. An
external uptime monitor can request `https://<your-service>.onrender.com/health`
at a cadence allowed by your plan. This may reduce idle sleep, but does not
bypass Render plan limits or guarantee uninterrupted uptime.

Set `WEBAPP_URL` in Render to the service's public HTTPS root URL (for example,
`https://your-service.onrender.com`) to enable the visual colour picker. The bot
serves its Telegram Web App at `/color-picker`; without this URL, custom colours
remain available through HEX entry. Telegram Web Apps require HTTPS.

## Commands

- `/start` - start a new QR code
- `/lang` - choose English or Tamil
- `/help` - show usage
- `/reset` or `/cancel` - clear the current customisation

Run the focused feature tests with `python -m unittest -v test_qr_bot`.
