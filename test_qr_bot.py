import asyncio
import io
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from urllib.parse import urlsplit

from PIL import Image
from telegram import ReplyKeyboardMarkup

import qr_bot


class QRColourTests(unittest.TestCase):
    def test_transparent_background_keeps_alpha_channel(self):
        image_data = qr_bot.render("https://example.com", {
            **qr_bot.DEFAULTS, "bg": "transparent",
        })
        with Image.open(io.BytesIO(image_data)) as image:
            self.assertEqual(image.mode, "RGBA")
            self.assertEqual(image.getpixel((0, 0))[3], 0)
            self.assertEqual(image.getchannel("A").getextrema(), (0, 255))

    def test_background_menu_has_transparency_and_visual_picker(self):
        context = SimpleNamespace(user_data={
            "lang": "en", "style": dict(qr_bot.DEFAULTS),
        })
        with patch.dict(os.environ, {"WEBAPP_URL": "https://bot.example.com"}, clear=True):
            keyboard = qr_bot.option_keyboard(context, "bg")

        buttons = [button for row in keyboard.inline_keyboard for button in row]
        self.assertTrue(any(button.callback_data == "set:bg:transparent" for button in buttons))
        picker = next(button for button in buttons if button.callback_data == "picker:bg")
        self.assertIsNone(picker.web_app)

    def test_picker_callback_opens_supported_reply_keyboard_web_app(self):
        context = SimpleNamespace(user_data={
            "lang": "en", "data": "https://example.com", "style": dict(qr_bot.DEFAULTS),
        })
        message = SimpleNamespace(message_id=7, reply_text=AsyncMock())
        query = SimpleNamespace(
            data="picker:bg", message=message, answer=AsyncMock(),
        )
        with patch.dict(os.environ, {"WEBAPP_URL": "https://bot.example.com"}, clear=True):
            asyncio.run(qr_bot.on_button(
                SimpleNamespace(callback_query=query), context
            ))

        markup = message.reply_text.call_args.kwargs["reply_markup"]
        self.assertIsInstance(markup, ReplyKeyboardMarkup)
        button = markup.keyboard[0][0]
        self.assertEqual(urlsplit(button.web_app.url).path, "/color-picker")
        self.assertTrue(context.user_data["picker_keyboard"])

    def test_background_menu_falls_back_to_hex_without_public_url(self):
        context = SimpleNamespace(user_data={
            "lang": "en", "style": dict(qr_bot.DEFAULTS),
        })
        with patch.dict(os.environ, {}, clear=True):
            keyboard = qr_bot.option_keyboard(context, "bg")

        buttons = [button for row in keyboard.inline_keyboard for button in row]
        self.assertTrue(any(button.callback_data == "hex:bg" for button in buttons))
        self.assertFalse(any(button.web_app is not None for button in buttons))

    def test_web_app_colour_is_applied_and_preview_refreshed(self):
        context = SimpleNamespace(user_data={
            "lang": "en", "waiting": "fg", "data": "https://example.com",
            "style": dict(qr_bot.DEFAULTS),
        })
        message = SimpleNamespace(
            web_app_data=SimpleNamespace(data=json.dumps({"color": "#123456"})),
            reply_text=AsyncMock(),
        )
        with patch("qr_bot.show_preview", new=AsyncMock()) as preview:
            asyncio.run(qr_bot.on_web_app_data(
                SimpleNamespace(effective_message=message), context
            ))

        self.assertEqual(context.user_data["style"]["fg"], "#123456")
        self.assertNotIn("waiting", context.user_data)
        preview.assert_awaited_once()

    def test_low_contrast_custom_colour_is_allowed_with_warning(self):
        context = SimpleNamespace(user_data={
            "lang": "en", "waiting": "fg", "data": "https://example.com",
            "style": dict(qr_bot.DEFAULTS),
        })
        message = SimpleNamespace(
            web_app_data=SimpleNamespace(data=json.dumps({"color": "#FFFFFF"})),
            reply_text=AsyncMock(),
        )
        with patch("qr_bot.show_preview", new=AsyncMock()) as preview:
            asyncio.run(qr_bot.on_web_app_data(
                SimpleNamespace(effective_message=message), context
            ))

        self.assertEqual(context.user_data["style"]["fg"], "#FFFFFF")
        message.reply_text.assert_awaited_once()
        self.assertEqual(message.reply_text.await_args.args[0], qr_bot.TEXT["en"]["contrast"])
        preview.assert_awaited_once()

    def test_picker_route_serves_web_app_html(self):
        class Reader:
            async def readuntil(self, separator):
                assert separator == b"\r\n\r\n"
                return b"GET /color-picker HTTP/1.1\r\nHost: localhost\r\n\r\n"

        class Writer:
            def __init__(self):
                self.response = bytearray()

            def write(self, data):
                self.response.extend(data)

            async def drain(self):
                pass

            def close(self):
                pass

            async def wait_closed(self):
                pass

        writer = Writer()
        asyncio.run(qr_bot.health_request(Reader(), writer))
        self.assertIn(b"200 OK", writer.response)
        self.assertIn(b'type="color"', writer.response)
        self.assertIn(b"sendData", writer.response)


if __name__ == "__main__":
    unittest.main()
