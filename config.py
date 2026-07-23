"""Загрузка конфигурации из окружения (.env)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
MEDIA_DIR = BASE_DIR / "media"
DB_PATH = DATA_DIR / "tgcaster.db"

load_dotenv(BASE_DIR / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
API_ID = int(os.getenv("API_ID", "0") or 0)
API_HASH = os.getenv("API_HASH", "").strip()

# Публичный бот: пользоваться может любой. ADMIN_IDS — необязательный список
# операторов бота (для будущей админ-статистики), НЕ ограничивает доступ.
ADMIN_IDS = {
    int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x
}

# Не пускать в бота из групп/каналов — работает только в личке (1 пользователь = 1 владелец).
PRIVATE_ONLY = (os.getenv("PRIVATE_ONLY", "1") or "1") == "1"

# --- Mini App (веб-форма добавления аккаунта) ---
# Публичный HTTPS-адрес Mini App (Telegram требует https). Например, домен за
# reverse-proxy или туннель (cloudflared/ngrok). Пусто — кнопка добавления скажет,
# что Mini App не настроен.
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip().rstrip("/")
# Локальный адрес, на котором слушает встроенный веб-сервер Mini App.
WEB_HOST = os.getenv("WEB_HOST", "0.0.0.0").strip()
WEB_PORT = int(os.getenv("WEB_PORT", "8080") or 8080)

# Название и слоган проекта (для UI и Mini App).
APP_NAME = "APosting"
APP_TAGLINE = "Умная рассылка в Telegram с ваших аккаунтов"

# Значения задержки по умолчанию (секунды) для нового аккаунта
DEFAULT_DELAY_MIN = 3.0
DEFAULT_DELAY_MAX = 8.0

# --- Параметры устойчивой массовой рассылки ---
# Сколько аккаунтов рассылают одновременно (каждый — свой воркер).
MAX_CONCURRENT_ACCOUNTS = int(os.getenv("MAX_CONCURRENT_ACCOUNTS", "5") or 5)
# Ретраи на временные сетевые/серверные ошибки одной отправки.
SEND_MAX_RETRIES = int(os.getenv("SEND_MAX_RETRIES", "3") or 3)
# База экспоненциальной паузы между ретраями (сек): 2, 4, 8, ...
RETRY_BACKOFF = float(os.getenv("RETRY_BACKOFF", "2.0") or 2.0)
# Верхняя граница ожидания FloodWait (сек): дольше — пропускаем чат, не висим.
MAX_FLOOD_WAIT = int(os.getenv("MAX_FLOOD_WAIT", "300") or 300)


def validate() -> None:
    """Проверяет обязательные параметры и понятно падает, если их нет."""
    missing = []
    if not BOT_TOKEN:
        missing.append("BOT_TOKEN")
    if not API_ID:
        missing.append("API_ID")
    if not API_HASH:
        missing.append("API_HASH")
    if missing:
        raise SystemExit(
            "Не заданы обязательные переменные окружения: "
            + ", ".join(missing)
            + "\nСкопируйте .env.example в .env и заполните значения."
        )

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
