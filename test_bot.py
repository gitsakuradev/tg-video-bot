import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import bot
from bot import LINK_RE, _friendly_error, cobalt_instances, webhook_base_url


def extract(text: str) -> str | None:
    match = LINK_RE.search(text)
    return match.group(0).rstrip('.,;:!?)»"\'') if match else None


class LinkParsingTest(unittest.TestCase):
    def test_supported_links(self) -> None:
        cases = {
            "Смотри: https://youtube.com/shorts/dQw4w9WgXcQ?si=abc": "https://youtube.com/shorts/dQw4w9WgXcQ",
            "https://www.youtube.com/shorts/abc_DEF-1": "https://www.youtube.com/shorts/abc_DEF-1",
            "https://youtu.be/dQw4w9WgXcQ": "https://youtu.be/dQw4w9WgXcQ",
            "https://vm.tiktok.com/ZM123abc/).": "https://vm.tiktok.com/ZM123abc/",
            "https://vt.tiktok.com/ZS123abc/": "https://vt.tiktok.com/ZS123abc/",
            "https://www.tiktok.com/@user/video/123?lang=ru": "https://www.tiktok.com/@user/video/123?lang=ru",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(extract(text), expected)

    def test_ignored_text(self) -> None:
        for text in (
            "привет",
            "https://example.com/shorts/abc",
            "https://youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.tiktok.com.evil.example/abc",
        ):
            with self.subTest(text=text):
                self.assertIsNone(extract(text))


class FriendlyErrorTest(unittest.TestCase):
    def test_messages(self) -> None:
        self.assertIn("перегружены", _friendly_error("error.api.rate_limit.exceeded"))
        self.assertIn("недоступно", _friendly_error("error.api.content.video.unavailable"))
        self.assertIn("без входа", _friendly_error("error.api.youtube.login"))
        self.assertIn("ключ доступа", _friendly_error("error.api.auth.jwt.missing"))
        self.assertIn("Не получилось", _friendly_error(""))


class InstancesTest(unittest.TestCase):
    def test_env_goes_first_and_deduplicates(self) -> None:
        with patch.dict(os.environ, {"COBALT_API_URL": "https://own.example.com/, https://rue-cobalt.xenon.zone"}):
            urls = cobalt_instances()
        self.assertEqual(
            urls,
            ["https://own.example.com", "https://rue-cobalt.xenon.zone", "https://cobaltapi.cjs.nz"],
        )


def fake_message(text: str) -> tuple[MagicMock, MagicMock]:
    status = MagicMock()
    status.delete = AsyncMock()
    status.edit_text = AsyncMock()
    message = MagicMock()
    message.text = text
    message.chat.id = 42
    message.answer = AsyncMock(return_value=status)
    message.bot = MagicMock()
    message.bot.send_video = AsyncMock()
    return message, status


class HandlerTest(unittest.IsolatedAsyncioTestCase):
    async def test_success_sends_video_and_deletes_status(self) -> None:
        message, status = fake_message("вот https://youtu.be/abc")
        with patch.object(bot, "resolve_video", AsyncMock(return_value="https://cdn.example/video.mp4")):
            await bot.handle_message(message)
        message.answer.assert_awaited_once_with("⏳ Скачиваю видео...")
        message.bot.send_video.assert_awaited_once_with(chat_id=42, video="https://cdn.example/video.mp4")
        status.delete.assert_awaited_once()
        status.edit_text.assert_not_awaited()

    async def test_cobalt_error_keeps_status_as_error_message(self) -> None:
        message, status = fake_message("https://vm.tiktok.com/ZM123abc/")
        error = bot.CobaltError("Видео недоступно.")
        with patch.object(bot, "resolve_video", AsyncMock(side_effect=error)):
            await bot.handle_message(message)
        status.edit_text.assert_awaited_once_with("❌ Видео недоступно.")
        status.delete.assert_not_awaited()
        message.bot.send_video.assert_not_awaited()

    async def test_no_link_gets_hint(self) -> None:
        message, status = fake_message("просто текст")
        await bot.handle_message(message)
        message.answer.assert_awaited_once()
        self.assertIn("Не вижу ссылку", message.answer.call_args.args[0])
        message.bot.send_video.assert_not_awaited()


class WebhookUrlTest(unittest.TestCase):
    def test_env_sources(self) -> None:
        with patch.dict(os.environ, {"WEBHOOK_URL": "https://bot.example.com/"}, clear=True):
            self.assertEqual(webhook_base_url(), "https://bot.example.com")
        with patch.dict(os.environ, {"RENDER_EXTERNAL_URL": "https://r.onrender.com"}, clear=True):
            self.assertEqual(webhook_base_url(), "https://r.onrender.com")
        with patch.dict(os.environ, {"KOYEB_PUBLIC_DOMAIN": "bot-myorg.koyeb.app"}, clear=True):
            self.assertEqual(webhook_base_url(), "https://bot-myorg.koyeb.app")
        with patch.dict(os.environ, {"RAILWAY_PUBLIC_DOMAIN": "tg-video-bot-production.up.railway.app"}, clear=True):
            self.assertEqual(webhook_base_url(), "https://tg-video-bot-production.up.railway.app")
        with patch.dict(os.environ, {"KOYEB_PUBLIC_DOMAIN": "bot-myorg.koyeb.app", "RAILWAY_PUBLIC_DOMAIN": "bot.up.railway.app"}, clear=True):
            self.assertEqual(webhook_base_url(), "https://bot.up.railway.app")
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(SystemExit):
                webhook_base_url()


if __name__ == "__main__":
    unittest.main()
