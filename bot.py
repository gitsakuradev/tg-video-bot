"""Telegram-бот: YouTube Shorts и TikTok через Cobalt API. Без диска и без yt-dlp/ffmpeg."""

import asyncio
import hashlib
import logging
import os
import re

import aiohttp
from aiogram import Bot, Dispatcher, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import CommandStart
from aiogram.types import Message
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
PORT = int(os.getenv("PORT", "8000"))
WEBHOOK_PATH = "/webhook"

# Порядок важен: первый инстанс, который ответил ссылкой на видео, побеждает.
# Оба проверены 24.12.2026: работают без авторизации (YouTube и TikTok).
# Остальные публичные инстансы сейчас требуют Turnstile/JWT, поэтому в запасной
# список не входят. Актуальный список: https://cobalt.directory
FALLBACK_INSTANCES = (
    "https://rue-cobalt.xenon.zone",
    "https://cobaltapi.cjs.nz",
)
COBALT_API_KEY = os.getenv("COBALT_API_KEY", "").strip()
COBALT_TIMEOUT = aiohttp.ClientTimeout(total=45)

LINK_RE = re.compile(
    r"https?://(?:[\w-]+\.)*"
    r"(?:youtube\.com/shorts/[\w-]+|youtu\.be/[\w-]+|tiktok\.com/\S+)",
    re.IGNORECASE,
)

# Коды ошибок Cobalt, при которых нет смысла перебирать другие инстансы.
CONTENT_ERRORS = (
    "unavailable", "private", "not_found", "not found", "region", "age",
    "unsupported", "invalid", "missing", "too_long", "too_large",
)

router = Router()


class CobaltError(Exception):
    """Ошибка с текстом, который можно показать пользователю."""


def cobalt_instances() -> list[str]:
    """COBALT_API_URL из env (можно несколько через запятую) + запасной список."""
    env = [u.strip().rstrip("/") for u in os.getenv("COBALT_API_URL", "").split(",") if u.strip()]
    return list(dict.fromkeys(env + list(FALLBACK_INSTANCES)))


def _friendly_error(code: str) -> str:
    c = code.lower()
    if "rate_limit" in c:
        return "Серверы Cobalt перегружены. Попробуй ещё раз через минуту."
    if "too_long" in c or "too_large" in c:
        return "Видео слишком длинное или большое для отправки в Telegram."
    if "api.auth" in c:
        return "Публичные серверы Cobalt требуют ключ доступа. Укажи свой инстанс в COBALT_API_URL или ключ в COBALT_API_KEY."
    if "login" in c or "auth" in c or "turnstile" in c:
        return "YouTube не отдаёт видео серверу Cobalt без входа. Попробуй ещё раз через минуту или пришли другую ссылку."
    if any(x in c for x in CONTENT_ERRORS):
        return "Видео недоступно: возможно, оно приватное, удалённое или заблокировано в регионе."
    return "Не получилось скачать видео. Возможно, ссылка не поддерживается или серверы Cobalt недоступны."


async def resolve_video(link: str) -> str:
    """Просит Cobalt дать ссылку на видео, перебирая инстансы по очереди."""
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if COBALT_API_KEY:
        headers["Authorization"] = f"Api-Key {COBALT_API_KEY}"

    last_code = ""
    async with aiohttp.ClientSession(timeout=COBALT_TIMEOUT) as session:
        for base in cobalt_instances():
            try:
                async with session.post(
                    base,
                    # alwaysProxy: Telegram качает видео со своих серверов, а прямые
                    # ссылки YouTube/TikTok часто привязаны к IP инстанса Cobalt.
                    json={"url": link, "videoQuality": "720", "alwaysProxy": True},
                    headers=headers,
                ) as resp:
                    try:
                        data = await resp.json(content_type=None)
                    except ValueError:
                        last_code = f"http_{resp.status}"
                        logging.warning("Cobalt %s: ответ не JSON (HTTP %s)", base, resp.status)
                        continue
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                last_code = type(exc).__name__
                logging.warning("Cobalt %s недоступен: %r", base, exc)
                continue

            if not isinstance(data, dict):
                last_code = f"http_{resp.status}"
                continue

            status = data.get("status")
            if status in ("tunnel", "redirect") and data.get("url"):
                return data["url"]
            if status == "picker":
                videos = [
                    item.get("url")
                    for item in data.get("picker", [])
                    if item.get("type") == "video" and item.get("url")
                ]
                if videos:
                    return videos[0]
                raise CobaltError("Это не видео (например, слайдшоу из фото) — такие посты не поддерживаются.")

            code = str((data.get("error") or {}).get("code") or f"http_{resp.status}")
            logging.warning("Cobalt %s: %s", base, code)
            if status == "error" and any(x in code.lower() for x in CONTENT_ERRORS):
                raise CobaltError(_friendly_error(code))
            last_code = code

    raise CobaltError(_friendly_error(last_code))


async def _edit_or_ignore(message: Message, text: str) -> None:
    try:
        await message.edit_text(text)
    except TelegramAPIError:
        pass


async def _delete_or_ignore(message: Message) -> None:
    try:
        await message.delete()
    except TelegramAPIError:
        pass


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    await message.answer(
        "👋 Привет! Пришли ссылку на YouTube Shorts или TikTok — скачаю видео и отправлю его сюда.\n\n"
        "Подойдут ссылки вида:\n"
        "• https://youtube.com/shorts/…\n"
        "• https://youtu.be/…\n"
        "• https://vm.tiktok.com/…\n"
        "• https://www.tiktok.com/@user/video/…"
    )


@router.message()
async def handle_message(message: Message) -> None:
    match = LINK_RE.search(message.text or "")
    if not match:
        await message.answer("🤔 Не вижу ссылку на YouTube Shorts или TikTok. Пришли ссылку на видео.")
        return

    link = match.group(0).rstrip('.,;:!?)»"\'')
    status = await message.answer("⏳ Скачиваю видео...")
    try:
        video_url = await resolve_video(link)
        await message.bot.send_video(chat_id=message.chat.id, video=video_url)
    except CobaltError as exc:
        logging.warning("Не удалось получить видео %s: %s", link, exc)
        await _edit_or_ignore(status, f"❌ {exc}")
    except TelegramAPIError:
        logging.exception("Telegram не принял видео по ссылке %s", link)
        await _edit_or_ignore(
            status,
            "❌ Не удалось отправить видео в Telegram. Возможно, файл слишком большой "
            "или ссылка устарела — попробуй ещё раз.",
        )
    except Exception:
        logging.exception("Непредвиденная ошибка для ссылки %s", link)
        await _edit_or_ignore(status, "❌ Что-то пошло не так. Попробуй ещё раз чуть позже.")
    else:
        await _delete_or_ignore(status)


async def health(_: web.Request) -> web.Response:
    return web.Response(text="ok")


def webhook_base_url() -> str:
    """WEBHOOK_URL из env; на Render/Railway/Koyeb — подстановка их собственных env-переменных."""
    raw = (
        os.getenv("WEBHOOK_URL", "").strip()
        or os.getenv("RENDER_EXTERNAL_URL", "").strip()
        or os.getenv("RAILWAY_PUBLIC_DOMAIN", "").strip()
        or os.getenv("KOYEB_PUBLIC_DOMAIN", "").strip()
    ).rstrip("/")
    if raw and "://" not in raw:
        raw = f"https://{raw}"
    if not raw.startswith("https://"):
        raise SystemExit("Не задан WEBHOOK_URL. Пример: https://my-bot.up.railway.app")
    return raw


def webhook_secret() -> str:
    # Секрет для заголовка X-Telegram-Bot-Api-Secret-Token; по умолчанию выводится из токена бота.
    return os.getenv("WEBHOOK_SECRET") or hashlib.sha256(BOT_TOKEN.encode()).hexdigest()[:32]


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if os.name == "nt" and hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
        # Локальный запуск на Windows: иначе aiohttp/aiodns падает на Proactor-цикле.
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    if not BOT_TOKEN:
        raise SystemExit("Не задан BOT_TOKEN в переменных окружения.")

    base_url = webhook_base_url()
    secret = webhook_secret()

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)

    async def on_startup() -> None:
        # drop_pending_updates не ставим: на бесплатном хостинге бот спит,
        # и сообщения, отправленные во время сна, не должны теряться.
        await bot.set_webhook(
            f"{base_url}{WEBHOOK_PATH}",
            secret_token=secret,
            allowed_updates=["message"],
        )
        logging.info("Вебхук установлен: %s%s", base_url, WEBHOOK_PATH)

    dp.startup.register(on_startup)

    app = web.Application()
    app.router.add_get("/", health)
    SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=secret).register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)

    logging.info("Сервер слушает 0.0.0.0:%s, вебхук: %s%s", PORT, base_url, WEBHOOK_PATH)
    web.run_app(app, host="0.0.0.0", port=PORT)


if __name__ == "__main__":
    main()
