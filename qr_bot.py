"""QR code bot: colours, dot styles, corner styles and a centre image."""
import asyncio
import logging
import os
from io import BytesIO

import qrcode
from PIL import Image, ImageColor, ImageDraw, ImageOps
from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup, InputMediaPhoto, Update
from telegram.error import BadRequest
from telegram.ext import (ApplicationBuilder, CallbackQueryHandler, CommandHandler,
                          ContextTypes, MessageHandler, filters)

SIZE = 1200          # output pixels
BORDER = 4           # quiet zone, in modules
MAX_TEXT = 600
MAX_LOGO_BYTES = 5 * 1024 * 1024

COLOURS = {"Black": "#000000", "Blue": "#0B3D91", "Green": "#0B6B3A",
           "Red": "#9B111E", "Purple": "#4B1D7A", "Brown": "#5A3310"}
BACKGROUNDS = {"White": "#FFFFFF", "Cream": "#FFF6DC", "Sky": "#E3F2FF",
               "Mint": "#E4FAEC", "Pink": "#FFE8F0"}
DOTS = ["square", "rounded", "circle", "gapped", "vertical", "horizontal"]
CORNERS = ["square", "rounded", "circle"]
DEFAULTS = {"fg": "#000000", "bg": "#FFFFFF", "dot": "square", "corner": "square"}

TEXT = {
    "en": {"start": "Send a link or text to make a QR code.", "lang": "Choose a language:",
           "preview": "Change the style, then download.", "fg": "🎨 Colour", "bg": "⬜ Background",
           "dot": "⚫ Dots", "corner": "🔲 Corners", "logo": "🖼 Add image", "nologo": "❌ Remove image",
           "download": "✅ Download", "reset": "↩️ Reset", "back": "⬅️ Back", "hex": "✏️ Custom HEX",
           "ask_logo": "Send the image for the centre.", "ask_hex": "Send a colour like #1A2B3C.",
           "bad_hex": "That is not a colour. Send it like #1A2B3C.",
           "contrast": "Hard to scan. Use a dark colour on a light background.",
           "long": f"Too long. Send up to {MAX_TEXT} characters.",
           "bad_image": "Could not read that image. Send a JPG or PNG under 5 MB.",
           "expired": "Send your link or text again.",
           "help": "Send text or a link, customise the preview, then use Download.",
           "cancelled": "Customisation cancelled. Send a link or text to start again."},
    "ta": {"start": "QR code உருவாக்க link அல்லது text அனுப்புங்கள்.", "lang": "மொழியைத் தேர்ந்தெடுங்கள்:",
           "preview": "Style-ஐ மாற்றி, பிறகு download செய்யுங்கள்.", "fg": "🎨 நிறம்", "bg": "⬜ பின்னணி",
           "dot": "⚫ புள்ளிகள்", "corner": "🔲 மூலைகள்", "logo": "🖼 படம் சேர்", "nologo": "❌ படம் நீக்கு",
           "download": "✅ பதிவிறக்கு", "reset": "↩️ மீட்டமை", "back": "⬅️ பின்", "hex": "✏️ HEX நிறம்",
           "ask_logo": "நடுவில் வைக்க வேண்டிய படத்தை அனுப்புங்கள்.", "ask_hex": "#1A2B3C போல நிறத்தை அனுப்புங்கள்.",
           "bad_hex": "இது நிறம் அல்ல. #1A2B3C போல அனுப்புங்கள்.",
           "contrast": "Scan ஆகாது. வெளிர் பின்னணியில் அடர் நிறம் பயன்படுத்துங்கள்.",
           "long": f"மிக நீளம். {MAX_TEXT} எழுத்துகள் வரை அனுப்புங்கள்.",
           "bad_image": "படத்தைப் படிக்க முடியவில்லை. 5 MB-க்குள் JPG/PNG அனுப்புங்கள்.",
           "expired": "Link அல்லது text-ஐ மீண்டும் அனுப்புங்கள்.",
           "help": "Text அல்லது link அனுப்புங்கள், preview style மாற்றுங்கள், பிறகு Download செய்யுங்கள்.",
           "cancelled": "தேர்வு ரத்தானது. மீண்டும் link அல்லது text அனுப்புங்கள்."},
}


def luminance(colour):
    values = [c / 255 for c in ImageColor.getrgb(colour)[:3]]
    r, g, b = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in values]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def readable(fg, bg):
    """Dots must be clearly darker than the background."""
    return (luminance(bg) + 0.05) / (luminance(fg) + 0.05) >= 4.5


def render(data, style, logo=None):
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_H, border=0)
    qr.add_data(data)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    n = len(matrix)
    cell = SIZE * 2 // (n + 2 * BORDER)          # draw at 2x for smooth edges
    side = cell * (n + 2 * BORDER)
    fg, bg = style["fg"], style["bg"]
    image = Image.new("RGB", (side, side), bg)
    draw = ImageDraw.Draw(image)
    eyes = [(0, 0), (0, n - 7), (n - 7, 0)]      # (row, column)

    def box(row, col, width=1, inset=0.0):
        x, y = (col + BORDER) * cell, (row + BORDER) * cell
        gap = inset * cell
        return [x + gap, y + gap, x + width * cell - gap - 1, y + width * cell - gap - 1]

    def dark(row, col):
        if not (0 <= row < n and 0 <= col < n) or not matrix[row][col]:
            return False
        return not any(r <= row < r + 7 and c <= col < c + 7 for r, c in eyes)

    for row in range(n):
        for col in range(n):
            if not dark(row, col):
                continue
            kind = style["dot"]
            if kind == "square":
                draw.rectangle(box(row, col), fill=fg)
            elif kind == "gapped":
                draw.rectangle(box(row, col, inset=0.08), fill=fg)
            elif kind == "circle":
                draw.ellipse(box(row, col, inset=0.05), fill=fg)
            elif kind == "rounded":
                draw.rounded_rectangle(box(row, col), radius=cell * 0.4, fill=fg)
            else:                                 # vertical or horizontal bars
                down = kind == "vertical"
                x0, y0, x1, y1 = box(row, col)
                gap = cell * 0.1
                if down:
                    x0, x1 = x0 + gap, x1 - gap
                else:
                    y0, y1 = y0 + gap, y1 - gap
                draw.rounded_rectangle([x0, y0, x1, y1], radius=cell * 0.4, fill=fg)
                # join with the next module to make a bar
                if (down and dark(row + 1, col)) or (not down and dark(row, col + 1)):
                    if down:
                        draw.rectangle([x0, y0 + cell / 2, x1, y1 + cell / 2], fill=fg)
                    else:
                        draw.rectangle([x0 + cell / 2, y0, x1 + cell / 2, y1], fill=fg)

    for row, col in eyes:
        for offset, width, colour in ((0, 7, fg), (1, 5, bg), (2, 3, fg)):
            area = box(row + offset, col + offset, width)
            if style["corner"] == "circle":
                draw.ellipse(area, fill=colour)
            elif style["corner"] == "rounded":
                draw.rounded_rectangle(area, radius=width * cell * 0.25, fill=colour)
            else:
                draw.rectangle(area, fill=colour)

    if logo:
        try:
            with Image.open(BytesIO(logo)) as opened:
                mark = ImageOps.exif_transpose(opened).convert("RGBA")
            limit = int(n * cell * 0.2)               # 20% of the code width
            mark = ImageOps.contain(mark, (limit, limit))
            pad = cell // 2
            x, y = (side - mark.width) // 2, (side - mark.height) // 2
            draw.rounded_rectangle([x - pad, y - pad, x + mark.width + pad, y + mark.height + pad],
                                   radius=cell, fill="white")
            image.paste(mark, (x, y), mark)
        except (OSError, ValueError, Image.DecompressionBombError):
            pass

    output = BytesIO()
    image.resize((SIZE, SIZE), Image.LANCZOS).save(output, "PNG")
    return output.getvalue()


def t(context, key):
    return TEXT[context.user_data.get("lang", "en")][key]


def style_of(context):
    return context.user_data.setdefault("style", dict(DEFAULTS))


def main_keyboard(context):
    def b(key, action):
        return Btn(t(context, key), callback_data=action)

    image_button = b("nologo", "nologo") if context.user_data.get("logo") else b("logo", "logo")
    return InlineKeyboardMarkup([
        [b("fg", "menu:fg"), b("bg", "menu:bg")],
        [b("dot", "menu:dot"), b("corner", "menu:corner")],
        [image_button, b("reset", "reset")],
        [b("download", "download")],
    ])


def option_keyboard(context, kind):
    if kind in ("fg", "bg"):
        palette = COLOURS if kind == "fg" else BACKGROUNDS
        buttons = [Btn(name, callback_data=f"set:{kind}:{value}") for name, value in palette.items()]
        buttons.append(Btn(t(context, "hex"), callback_data=f"hex:{kind}"))
    else:
        names = DOTS if kind == "dot" else CORNERS
        buttons = [Btn(name.title(), callback_data=f"set:{kind}:{name}") for name in names]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    rows.append([Btn(t(context, "back"), callback_data="back")])
    return InlineKeyboardMarkup(rows)


async def show_preview(update: Update, context: ContextTypes.DEFAULT_TYPE, new=False):
    png = await asyncio.to_thread(render, context.user_data["data"], style_of(context),
                                  context.user_data.get("logo"))
    chat_id = update.effective_chat.id
    old = context.user_data.get("preview")
    if old and not new:
        try:
            await context.bot.edit_message_media(
                InputMediaPhoto(png, caption=t(context, "preview")),
                chat_id=chat_id, message_id=old, reply_markup=main_keyboard(context))
        except BadRequest as error:
            if "not modified" in str(error).lower():
                return
            context.user_data.pop("preview", None)
            sent = await context.bot.send_photo(chat_id, png, caption=t(context, "preview"),
                                                reply_markup=main_keyboard(context))
            context.user_data["preview"] = sent.message_id
        return
    if old:                                       # remove buttons from the old preview
        try:
            await context.bot.edit_message_reply_markup(chat_id=chat_id, message_id=old)
        except BadRequest:
            pass
    sent = await context.bot.send_photo(chat_id, png, caption=t(context, "preview"),
                                        reply_markup=main_keyboard(context))
    context.user_data["preview"] = sent.message_id


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = context.user_data.get("lang", "en")
    context.user_data.clear()
    context.user_data["lang"] = lang
    context.chat_data.pop("qr_job", None)
    await update.message.reply_text(t(context, "start"))


async def language(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("waiting", None)
    keyboard = [[Btn("தமிழ்", callback_data="lang:ta"), Btn("English", callback_data="lang:en")]]
    await update.message.reply_text(t(context, "lang"), reply_markup=InlineKeyboardMarkup(keyboard))


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(t(context, "help"))


async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = context.user_data.get("lang", "en")
    context.user_data.clear()
    context.user_data["lang"] = lang
    await update.message.reply_text(t(context, "cancelled"))


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    waiting = context.user_data.get("waiting")
    if waiting in ("fg", "bg"):
        if not text.startswith("#"):
            await update.message.reply_text(t(context, "bad_hex"))
            return
        try:
            if len(text) != 7:
                raise ValueError
            ImageColor.getrgb(text.upper())
        except ValueError:
            await update.message.reply_text(t(context, "bad_hex"))
            return
        candidate = {**style_of(context), waiting: text.upper()}
        if not readable(candidate["fg"], candidate["bg"]):
            await update.message.reply_text(t(context, "contrast"))
            return
        context.user_data["style"] = candidate
    else:
        if len(text) > MAX_TEXT:
            await update.message.reply_text(t(context, "long"))
            return
        context.user_data["data"] = text
    context.user_data.pop("waiting", None)
    if "data" not in context.user_data:
        await update.message.reply_text(t(context, "expired"))
        return
    await show_preview(update, context, new=True)


async def on_image(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if "data" not in context.user_data:
        await update.message.reply_text(t(context, "start"))
        return
    message = update.message
    source = message.photo[-1] if message.photo else message.document
    if (source.file_size or 0) > MAX_LOGO_BYTES:
        await message.reply_text(t(context, "bad_image"))
        return
    data = bytes(await (await source.get_file()).download_as_bytearray())
    try:
        with Image.open(BytesIO(data)) as check:
            if check.width * check.height > 20_000_000:
                raise ValueError("too many pixels")
            if check.format not in ("JPEG", "PNG"):
                raise ValueError("unsupported format")
            check.load()
    except (OSError, ValueError, Image.DecompressionBombError):
        await message.reply_text(t(context, "bad_image"))
        return
    context.user_data["logo"] = data
    context.user_data.pop("waiting", None)
    await show_preview(update, context, new=True)


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    action, _, value = query.data.partition(":")
    if action == "lang":
        context.user_data["lang"] = value
        await query.answer()
        await query.edit_message_text(t(context, "start"))
        return
    if "data" not in context.user_data:
        await query.answer(t(context, "expired"), show_alert=True)
        return
    context.user_data["preview"] = query.message.message_id
    style = style_of(context)
    if action == "set":
        kind, _, choice = value.partition(":")
        valid = (
            kind == "fg" and choice in COLOURS.values()
        ) or (
            kind == "bg" and choice in BACKGROUNDS.values()
        ) or (
            kind == "dot" and choice in DOTS
        ) or (
            kind == "corner" and choice in CORNERS
        )
        if not valid:
            await query.answer(t(context, "expired"), show_alert=True)
            return
        candidate = {**style, kind: choice}
        if not readable(candidate["fg"], candidate["bg"]):
            await query.answer(t(context, "contrast"), show_alert=True)
            return
        context.user_data["style"] = candidate
    await query.answer()
    context.user_data.pop("waiting", None)
    if action == "menu":
        await query.edit_message_reply_markup(option_keyboard(context, value))
    elif action == "hex":
        context.user_data["waiting"] = value
        await query.message.reply_text(t(context, "ask_hex"))
    elif action == "logo":
        await query.message.reply_text(t(context, "ask_logo"))
    elif action == "back":
        await query.edit_message_reply_markup(main_keyboard(context))
    elif action == "download":
        png = await asyncio.to_thread(render, context.user_data["data"], style,
                                      context.user_data.get("logo"))
        await query.message.reply_document(png, filename="qr_code.png")
    else:
        if action == "reset":
            context.user_data["style"] = dict(DEFAULTS)
            context.user_data.pop("logo", None)
        elif action == "nologo":
            context.user_data.pop("logo", None)
        await show_preview(update, context)


def main():
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    token = os.getenv("QR_BOT_TOKEN")
    if not token:
        raise SystemExit("Set QR_BOT_TOKEN in .env")
    app = ApplicationBuilder().token(token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("lang", language))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("reset", reset))
    app.add_handler(CommandHandler("cancel", reset))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.IMAGE, on_image))
    app.add_handler(CallbackQueryHandler(on_button))
    app.run_polling()


if __name__ == "__main__":
    main()
