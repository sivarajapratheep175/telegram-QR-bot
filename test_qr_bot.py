import asyncio
import io
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from urllib.parse import urlsplit

from PIL import Image
from telegram import ReplyKeyboardMarkup, ReplyKeyboardRemove

import qr_bot


class QRColourTests(unittest.TestCase):
    def test_first_start_asks_language_and_reset_remembers_it(self):
        context = SimpleNamespace(user_data={}, chat_data={})
        message = SimpleNamespace(reply_text=AsyncMock())
        update = SimpleNamespace(message=message)
        asyncio.run(qr_bot.start(update, context))

        self.assertEqual(message.reply_text.await_args.args[0], qr_bot.TEXT["en"]["lang"])
        self.assertEqual(context.user_data["lang"], "en")

        language_message = SimpleNamespace(edit_message_text=AsyncMock())
        query = SimpleNamespace(data="lang:ta", message=language_message, answer=AsyncMock(),
                                edit_message_text=AsyncMock())
        asyncio.run(qr_bot.on_button(SimpleNamespace(callback_query=query), context))
        self.assertEqual(context.user_data["lang"], "ta")

        asyncio.run(qr_bot.reset(update, context))
        self.assertEqual(context.user_data["lang"], "ta")
        self.assertEqual(message.reply_text.await_args.args[0], qr_bot.TEXT["ta"]["cancelled"])
        asyncio.run(qr_bot.start(update, context))
        self.assertEqual(message.reply_text.await_args.args[0], qr_bot.TEXT["ta"]["start"])

    def test_bot_commands_are_registered_without_skipping_health_startup(self):
        application = SimpleNamespace(
            bot=SimpleNamespace(set_my_commands=AsyncMock()), bot_data={}
        )
        asyncio.run(qr_bot.set_bot_commands(application))
        self.assertEqual(application.bot.set_my_commands.await_count, 2)
        self.assertEqual(application.bot.set_my_commands.await_args_list[0].kwargs, {})
        self.assertEqual(application.bot.set_my_commands.await_args_list[1].kwargs,
                         {"language_code": "ta"})

        with patch("qr_bot.start_health_server", new=AsyncMock()) as health, \
             patch("qr_bot.start_self_ping", new=AsyncMock()) as self_ping, \
             patch("qr_bot.set_bot_commands", new=AsyncMock()) as commands:
            asyncio.run(qr_bot.post_init(application))
        health.assert_awaited_once_with(application)
        self_ping.assert_awaited_once_with(application)
        commands.assert_awaited_once_with(application)

    def test_self_ping_uses_public_url_and_runs_in_a_worker_thread(self):
        with patch.dict(os.environ, {"RENDER_EXTERNAL_URL": "https://bot.example.com"},
                        clear=True):
            self.assertEqual(qr_bot.self_ping_url(), "https://bot.example.com/health")

        with patch("qr_bot._send_self_ping") as send, \
             patch("qr_bot.asyncio.to_thread", new=AsyncMock()) as to_thread:
            asyncio.run(qr_bot.send_self_ping("https://bot.example.com/health"))
        to_thread.assert_awaited_once_with(send, "https://bot.example.com/health")

    def test_self_ping_logs_network_errors_without_raising(self):
        with patch("qr_bot.asyncio.to_thread",
                   new=AsyncMock(side_effect=qr_bot.URLError("unavailable"))), \
             patch("qr_bot.logging.warning") as warning:
            asyncio.run(qr_bot.send_self_ping("https://bot.example.com/health"))
        warning.assert_called_once()

    def test_self_ping_repeats_after_ten_minutes(self):
        async def stop_after_second_interval(seconds):
            self.assertEqual(seconds, qr_bot.SELF_PING_INTERVAL_SECONDS)
            if sleep.await_count == 2:
                raise asyncio.CancelledError

        sleep = AsyncMock(side_effect=stop_after_second_interval)
        with patch("qr_bot.asyncio.sleep", new=sleep), \
             patch("qr_bot.send_self_ping", new=AsyncMock()) as send:
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(qr_bot.self_ping_loop("https://bot.example.com/health"))
        self.assertEqual(sleep.await_count, 2)
        send.assert_awaited_once_with("https://bot.example.com/health")

    def test_self_ping_task_is_cancelled_during_shutdown(self):
        async def run_lifecycle():
            application = SimpleNamespace(bot_data={})
            with patch.dict(os.environ, {"WEBAPP_URL": "https://bot.example.com"},
                            clear=True):
                await qr_bot.start_self_ping(application)
            task = application.bot_data["self_ping_task"]
            await qr_bot.stop_health_server(application)
            self.assertTrue(task.cancelled())
            self.assertNotIn("self_ping_task", application.bot_data)

        asyncio.run(run_lifecycle())

    def test_selected_options_are_marked_and_tamil_labels_are_used(self):
        context = SimpleNamespace(user_data={
            "lang": "ta",
            "style": {**qr_bot.DEFAULTS, "fg": "#0B3D91", "bg": "#E4FAEC",
                      "dot": "circle", "corner": "rounded"},
        })
        expected = {
            "fg": ("set:fg:#0B3D91", "✅ நீலம்"),
            "bg": ("set:bg:#E4FAEC", "✅ புதினா"),
            "dot": ("set:dot:circle", "✅ வட்டம்"),
            "corner": ("set:corner:rounded", "✅ வட்டமான"),
        }
        with patch.dict(os.environ, {}, clear=True):
            for kind, (callback, label) in expected.items():
                with self.subTest(kind=kind):
                    keyboard = qr_bot.option_keyboard(context, kind)
                    buttons = [button for row in keyboard.inline_keyboard for button in row]
                    selected = next(button for button in buttons
                                    if button.callback_data == callback)
                    self.assertEqual(selected.text, label)

    def test_unknown_commands_and_unsupported_messages_get_prompt(self):
        for handler in (qr_bot.unknown_command, qr_bot.unsupported_message):
            context = SimpleNamespace(user_data={
                "lang": "ta", "waiting": "bg", "picker_keyboard": True,
            })
            message = SimpleNamespace(reply_text=AsyncMock())
            with self.subTest(handler=handler.__name__):
                asyncio.run(handler(SimpleNamespace(message=message), context))
                self.assertEqual(message.reply_text.await_args.args[0],
                                 qr_bot.TEXT["ta"]["send_content"])
                self.assertNotIn("waiting", context.user_data)
                self.assertNotIn("picker_keyboard", context.user_data)

    def test_download_confirms_new_content_is_accepted(self):
        context = SimpleNamespace(user_data={
            "lang": "en", "data": "https://example.com", "style": dict(qr_bot.DEFAULTS),
        })
        message = SimpleNamespace(
            message_id=7, reply_document=AsyncMock(), reply_text=AsyncMock(),
        )
        query = SimpleNamespace(data="download", message=message, answer=AsyncMock())
        asyncio.run(qr_bot.on_button(SimpleNamespace(callback_query=query), context))
        self.assertEqual(message.reply_text.await_args.args[0], qr_bot.TEXT["en"]["downloaded"])

    def test_colour_menu_does_not_consume_text_or_hex_as_colour(self):
        context = SimpleNamespace(user_data={
            "lang": "en", "data": "old text", "style": dict(qr_bot.DEFAULTS),
        })
        message = SimpleNamespace(
            message_id=7, reply_text=AsyncMock(), edit_message_reply_markup=AsyncMock(),
        )
        query = SimpleNamespace(data="menu:fg", message=message, answer=AsyncMock(),
                                edit_message_reply_markup=AsyncMock())
        with patch.dict(os.environ, {}, clear=True):
            asyncio.run(qr_bot.on_button(SimpleNamespace(callback_query=query), context))

        self.assertNotIn("waiting", context.user_data)
        text_message = SimpleNamespace(text="#ABCDEF", reply_text=AsyncMock())
        with patch("qr_bot.show_preview", new=AsyncMock()):
            asyncio.run(qr_bot.on_text(SimpleNamespace(message=text_message), context))
        self.assertEqual(context.user_data["data"], "#ABCDEF")
        self.assertEqual(context.user_data["style"]["fg"], qr_bot.DEFAULTS["fg"])

    def test_non_hex_text_after_custom_colour_prompt_starts_new_qr(self):
        context = SimpleNamespace(user_data={
            "lang": "en", "data": "old text", "waiting": "bg",
            "picker_keyboard": True, "style": dict(qr_bot.DEFAULTS),
        })
        message = SimpleNamespace(text="https://new.example", reply_text=AsyncMock())
        with patch("qr_bot.show_preview", new=AsyncMock()):
            asyncio.run(qr_bot.on_text(SimpleNamespace(message=message), context))

        self.assertEqual(context.user_data["data"], "https://new.example")
        self.assertNotIn("waiting", context.user_data)
        self.assertNotIn("picker_keyboard", context.user_data)
        self.assertIsInstance(message.reply_text.call_args.kwargs["reply_markup"],
                              ReplyKeyboardRemove)

    def test_preset_back_and_new_menu_remove_picker_keyboard(self):
        for action in ("set:dot:circle", "back", "menu:dot"):
            with self.subTest(action=action):
                context = SimpleNamespace(user_data={
                    "lang": "en", "data": "text", "waiting": "fg",
                    "picker_keyboard": True, "style": dict(qr_bot.DEFAULTS),
                })
                message = SimpleNamespace(message_id=7, reply_text=AsyncMock())
                query = SimpleNamespace(
                    data=action, message=message, answer=AsyncMock(),
                    edit_message_reply_markup=AsyncMock(),
                )
                with patch("qr_bot.show_preview", new=AsyncMock()):
                    asyncio.run(qr_bot.on_button(
                        SimpleNamespace(callback_query=query), context
                    ))

                self.assertNotIn("waiting", context.user_data)
                self.assertNotIn("picker_keyboard", context.user_data)
                self.assertIsInstance(message.reply_text.call_args.kwargs["reply_markup"],
                                      ReplyKeyboardRemove)

    def test_low_contrast_preset_is_applied_with_warning(self):
        context = SimpleNamespace(user_data={
            "lang": "en", "data": "text",
            "style": {**qr_bot.DEFAULTS, "fg": "#FFFFFF", "bg": "#000000"},
        })
        message = SimpleNamespace(message_id=7, reply_text=AsyncMock())
        query = SimpleNamespace(data="set:fg:#000000", message=message, answer=AsyncMock())
        with patch("qr_bot.show_preview", new=AsyncMock()):
            asyncio.run(qr_bot.on_button(SimpleNamespace(callback_query=query), context))

        self.assertEqual(context.user_data["style"]["fg"], "#000000")
        query.answer.assert_awaited_once_with(qr_bot.TEXT["en"]["contrast"], show_alert=True)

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
