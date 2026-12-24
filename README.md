# TG Video Bot — YouTube Shorts и TikTok без скачивания на диск

Telegram-бот на Python 3.11+, `aiogram` 3.x и `aiohttp`. Бот не скачивает файлы на диск и не использует `yt-dlp`/`ffmpeg`: он просит публичный API **Cobalt** дать ссылку на видео и передаёт её в `send_video()`, а Telegram сам забирает файл со своих серверов.

## Структура проекта

```
tg-video-bot/
├── bot.py            # весь бот: aiogram + вебхук + healthcheck + Cobalt
├── requirements.txt  # зависимости
├── Procfile          # команда запуска для Render/Koyeb (web: python bot.py)
├── test_bot.py       # 8 быстрых тестов без сети и токена
├── .env.example      # пример переменных окружения (не обязателен для деплоя)
├── .gitignore        # чтобы .env и __pycache__ не попали в GitHub
└── README.md         # эта инструкция
```

Как это работает:

1. Telegram присылает сообщение бота POST-запросом на `https://<твой-сервис>/webhook`.
2. Бот достаёт ссылку, проверяет её регуляркой и отвечает «⏳ Скачиваю видео...».
3. Бот делает `POST` на инстанс Cobalt (`Accept: application/json`, `Content-Type: application/json`, тело `{"url": ..., "videoQuality": "720", "alwaysProxy": true}`).
4. Из ответа (`status: tunnel/redirect` или `picker` с видео) берётся URL и передаётся в `bot.send_video(video=url)`.
5. После успешной отправки статус-сообщение удаляется; при ошибке — редактируется на вежливый текст ошибки.
6. `GET /` всегда отвечает `200 ok` — это healthcheck для Render/Koyeb и пинг для UptimeRobot.

## Переменные окружения

| Переменная | Обязательна | Назначение |
|---|---|---|
| `BOT_TOKEN` | да | Токен из @BotFather |
| `WEBHOOK_URL` | да* | Публичный HTTPS-адрес сервиса **без** `/webhook` и без `/` в конце, например `https://tg-video-bot.onrender.com` |
| `PORT` | нет | Порт HTTP-сервера. По умолчанию `8000`. Render сам подставляет свой `PORT` |
| `COBALT_API_URL` | нет | Свой инстанс Cobalt; можно несколько через запятую. Идёт первым, затем запасной список из `bot.py` |
| `COBALT_API_KEY` | нет | Ключ для инстанса, который пускает по `Authorization: Api-Key ...` |
| `WEBHOOK_SECRET` | нет | Секрет для проверки запросов от Telegram. По умолчанию вычисляется из `BOT_TOKEN` |

\* На Render и Koyeb `WEBHOOK_URL` можно не задавать: код возьмёт `RENDER_EXTERNAL_URL` или `KOYEB_PUBLIC_DOMAIN`, которые платформа подставляет сама. Но задать `WEBHOOK_URL` явно всё равно рекомендуется.

## Шаг 1. Создай бота в BotFather

1. Открой в Telegram [@BotFather](https://t.me/BotFather) → `/newbot`.
2. Придумай имя и username (должен заканчиваться на `bot`, например `my_shorts_saver_bot`).
3. Скопируй токен вида `123456789:AAH...` — это `BOT_TOKEN`. Никуда не публикуй его.

## Шаг 2. Загрузи файлы на GitHub через браузер

1. Зайди на [github.com](https://github.com) и войди (или зарегистрируйся).
2. Нажми **+** → **New repository**. Имя: `tg-video-bot`. Тип: **Public** (можно и Private, Render попросит доступ к репозиторию). Нажми **Create repository**.
3. На странице пустого репозитория нажми ссылку **uploading an existing file**.
4. Перетащи в окно браузера файлы из этой папки: `bot.py`, `requirements.txt`, `Procfile`, `test_bot.py`, `.gitignore`, `.env.example`, `README.md`. Файл `.env` (с токеном) не создавай и не загружай.
5. Нажми **Commit changes**.

Если удобнее создавать файлы вручную: **Add file** → **Create new file** → введи имя (`bot.py`) → вставь код → **Commit changes**. Важно: `bot.py`, `requirements.txt` и `Procfile` должны лежать в **корне** репозитория, а не внутри вложенной папки.

## Шаг 3. Деплой на Render (бесплатно, основной путь)

1. Зайди на [render.com](https://render.com) → **Get Started** / **Sign Up** → войди через GitHub.
2. В дашборде нажми **New +** → **Web Service**.
3. Подключи репозиторий: **Connect GitHub** → установи Render GitHub App (можно выбрать **Only select repositories** → `tg-video-bot`) → выбери репозиторий → **Connect**.
4. Заполни форму:

| Поле Render | Значение |
|---|---|
| Name | `tg-video-bot` (URL будет `https://<имя>.onrender.com`; если имя занято, Render добавит суффикс) |
| Region | Frankfurt (EU Central) — ближе всего к пользователям из РФ/Европы |
| Branch | `main` |
| Root Directory | оставь пустым |
| Runtime | Python 3 |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `python bot.py` |
| Instance Type | **Free** |
| Environment Variables | `BOT_TOKEN` = токен из BotFather. `WEBHOOK_URL` на первом деплое можно не указывать (см. ниже) |
| Advanced → Health Check Path | `/` |

5. Нажми **Create Web Service** (кнопка может называться **Deploy Web Service**) и подожди 2–4 минуты, пока статус станет **Live**.
6. Открой сервис и скопируй его точный URL сверху, например `https://tg-video-bot.onrender.com`. Проверь, что он открывается в браузере и показывает `ok`.
7. Добавь переменную `WEBHOOK_URL` с этим URL: вкладка **Environment** → **Edit** → **Add Environment Variable** → `WEBHOOK_URL` = `https://<точный-url-сервиса>` (без `/webhook` и без слэша в конце) → **Save Changes**. Render перезапустит сервис (если нет — **Manual Deploy** → **Deploy latest commit**).

Почему `WEBHOOK_URL` можно было не указывать сразу: при старте код проверяет `WEBHOOK_URL`, а если её нет — берёт `RENDER_EXTERNAL_URL`, которую Render подставляет автоматически. Так первый деплой не упадёт из-за неизвестного заранее URL.

## Шаг 4. Проверь, что вебхук привязался к Telegram

1. Открой `https://<твой-url>/` — должно быть `ok`.
2. Открой в браузере (лучше в приватном окне, чтобы токен не остался в истории):
   `https://api.telegram.org/bot<BOT_TOKEN>/getWebhookInfo`
   Должен прийти JSON вида:

```json
{
  "ok": true,
  "result": {
    "url": "https://tg-video-bot.onrender.com/webhook",
    "has_custom_certificate": false,
    "pending_update_count": 0,
    "allowed_updates": ["message"]
  }
}
```

Что проверить:

- `"url"` — точный адрес твоего сервиса плюс `/webhook`;
- `"pending_update_count"` — 0 (или маленькое число, если бот как раз спит);
- нет поля `"last_error_message"` (если оно есть — там причина, например `Wrong response from the webhook: 502 Bad Gateway` во время холодного старта).

3. Проверь бота в Telegram:
   - `/start` → приветствие и инструкция;
   - пришли ссылку `https://www.youtube.com/shorts/...` или `https://vm.tiktok.com/...` → «⏳ Скачиваю видео...» → приходит видео, статус-сообщение исчезает;
   - пришли обычный текст → «🤔 Не вижу ссылку...».

## Шаг 5. Чтобы бесплатный Render не засыпал

Бесплатный веб-сервис Render засыпает после 15 минут без входящего HTTP-трафика; пробуждение занимает около минуты. В месяц даётся 750 бесплатных часов инстанса (31 день = 744 часа, то есть один сервис 24/7 в лимит укладывается; второй бесплатный сервис в том же workspace — уже нет).

Чтобы бот не спал, зарегистрируй бесплатный монитор:

1. [UptimeRobot](https://uptimerobot.com/) (или [cron-job.org](https://cron-job.org/)) → регистрация.
2. **Add New Monitor**: тип **HTTP(s)**, URL `https://<твой-url>/`, интервал **5 минут**.
3. Сохрани. Теперь Render получает входящий запрос каждые 5 минут и не засыпает.

Можно монитор и не ставить: Telegram сам разбудит сервис, когда кто-то напишет боту, но первый ответ после сна придёт с задержкой (иногда Telegram успевает сделать несколько повторных попыток).

## Обновление кода

- Открой файл в GitHub → **Edit this file** (карандаш) → измени → **Commit changes**. Render сам пересоберёт и задеплоит сервис (вкладка **Events** / **Logs**).
- После изменения переменных окружения нажми **Save Changes**; если сервис не перезапустился сам — **Manual Deploy** → **Deploy latest commit**.

## Альтернатива: Koyeb

На 24.12.2026 на странице тарифов Koyeb бесплатного плана нет (минимальный — Pro, $29/мес). Если у тебя всё же есть бесплатный тариф или триал, порядок такой:

1. [app.koyeb.com](https://app.koyeb.com/auth/signup) → регистрация через GitHub.
2. **Create Service** → **Web Service** → **GitHub** → установи Koyeb GitHub App и дай доступ к репозиторию `tg-video-bot` → выбери его.
3. Настройки сервиса:
   - Builder: **Buildpack**;
   - Build command: оставь пустым (зависимости из `requirements.txt` установятся сами);
   - Run command: `python bot.py`;
   - Instance type: бесплатный, если доступен.
4. **Exposed ports / Ports**: порт `8000`, протокол `HTTP`, путь `/`. Health check: путь `/`, порт `8000`. Явно добавь переменную `PORT=8000`, чтобы порт приложения и порт healthcheck совпадали.
5. **Environment variables**: `BOT_TOKEN`, `PORT=8000`, `WEBHOOK_URL=https://<публичный-адрес>.koyeb.app` (точный адрес появится после создания сервиса; без `WEBHOOK_URL` код возьмёт `KOYEB_PUBLIC_DOMAIN`).
6. Выбери регион (ближайший EU/US), имя приложения и нажми **Deploy**.
7. После деплоя открой `https://<адрес>.koyeb.app/` → должно быть `ok`. Проверь `getWebhookInfo` так же, как в шаге 4 для Render. Если добавлял `WEBHOOK_URL` после первого деплоя — сделай **Redeploy**.

## Частые проблемы

| Симптом | Что делать |
|---|---|
| В логах `Не задан BOT_TOKEN...` | Добавь `BOT_TOKEN` в Environment и перезапусти деплой |
| В логах `Не задан WEBHOOK_URL...` | Добавь `WEBHOOK_URL` вида `https://...` без `/webhook` в конце |
| Деплой прошёл, но бот молчит | Открой `getWebhookInfo`: `url` должен быть `https://<сервис>/webhook`, `last_error_message` — пусто. Смотри **Logs** сервиса |
| `TelegramUnauthorizedError` / 401 в логах | Неверный `BOT_TOKEN`: скопируй токен из BotFather заново |
| В `getWebhookInfo` ошибка 502 / таймаут | Сервис спал или стартовал: подожди минуту, открой `/`, поставь UptimeRobot |
| «❌ Не удалось отправить видео в Telegram...» | Чаще всего видео больше 50 МБ (лимит Bot API при отправке по URL) или ссылка Cobalt уже истекла. Можно уменьшить качество в `resolve_video`: `"videoQuality": "480"` вместо `"720"` |
| «❌ Сервер Cobalt сейчас не может получить видео (нужна авторизация)» | Публичный инстанс требует JWT/Turnstile или YouTube не отдаёт ему видео. Повтори позже, укажи другой инстанс в `COBALT_API_URL` (можно несколько через запятую) или свой Cobalt с `COBALT_API_KEY` |
| «❌ Не получилось скачать видео...» | Все инстансы не ответили или не смогли получить видео. Проверь логи (там видны коды Cobalt), попробуй позже, добавь рабочий инстанс в `COBALT_API_URL` |
| `Conflict: terminated by other getUpdates request` | С тем же токеном запущен второй экземпляр бота (например, старый сервис или polling на ПК). Останови его |
| Render: сервис приостановлен из-за лимита | Израсходованы 750 бесплатных часов инстанса за месяц; подожди следующий месяц или убери лишние бесплатные сервисы |

## Локальный запуск и тесты (по желанию)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m unittest -v test_bot.py   # 8 тестов, токен и сеть не нужны
```

Для локального запуска самого бота Telegram требует HTTPS, поэтому понадобится туннель (cloudflared/ngrok) на порт `8000`, а `WEBHOOK_URL` должен быть равен адресу туннеля. На Windows код сам переключает event loop на `SelectorEventLoop` (иначе `aiohttp`/`aiodns` падает).

## Безопасность и ограничения

- Токен и URL — только в переменных окружения хостинга. Если токен утёк: BotFather → `/revoke` → новый токен в `BOT_TOKEN` → перезапуск.
- Запросы к `/webhook` защищены заголовком `X-Telegram-Bot-Api-Secret-Token`; секрет по умолчанию — первые 32 символа SHA-256 от токена бота, его можно переопределить через `WEBHOOK_SECRET`.
- Публичные инстансы Cobalt общие: они перегружаются, включают Turnstile и часто не могут скачать YouTube с серверных IP. На 24.12.2026 из четырёх инстансов в `FALLBACK_INSTANCES` без авторизации отвечали два, и оба вернули `error.api.youtube.login`. Для стабильной работы нужен свой инстанс Cobalt или доступ к инстансу по API-ключу (`COBALT_API_URL` + `COBALT_API_KEY`). Актуальные инстансы: [instances.cobalt.best](https://instances.cobalt.best), [cobalt.directory](https://cobalt.directory).
- Скачивай только тот контент, на который у тебя есть права, и соблюдай правила YouTube/TikTok.
