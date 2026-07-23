"""Веб-сервер Mini App: добавление аккаунта через веб-форму (ввод кода вне чата).

Почему так: если код входа ввести в переписке Telegram, Telegram считает его
«сообщённым» и блокирует вход. В Mini App код вводится в HTML-форму и уходит на
сервер напрямую — как в официальном веб-клиенте, поэтому блокировки нет.

Аутентификация запросов — по Telegram initData (подписан токеном бота), отсюда же
берётся владелец (owner_id). Логин ведёт Telethon через userbot.*.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from pathlib import Path
from urllib.parse import parse_qsl

from aiohttp import web

import db
import userbot
from config import APP_NAME, APP_TAGLINE, BOT_TOKEN, WEB_HOST, WEB_PORT
from keyboards import main_menu

log = logging.getLogger("aposting.web")

WEBAPP_DIR = Path(__file__).resolve().parent / "webapp"
_INDEX = WEBAPP_DIR / "index.html"


def _validate_init_data(init_data: str, max_age: int = 3600) -> dict | None:
    """Проверяет подпись Telegram initData. Возвращает объект user или None."""
    if not init_data:
        return None
    try:
        pairs = dict(parse_qsl(init_data, strict_parsing=True))
    except ValueError:
        return None
    received = pairs.pop("hash", None)
    if not received:
        return None
    check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc, received):
        return None
    try:
        if max_age and time.time() - int(pairs.get("auth_date", "0")) > max_age:
            return None
        return json.loads(pairs.get("user", "{}"))
    except (ValueError, json.JSONDecodeError):
        return None


async def _owner_from_request(request: web.Request) -> tuple[int | None, dict]:
    """Достаёт и проверяет initData из тела запроса. Возвращает (owner_id, body)."""
    try:
        body = await request.json()
    except Exception:
        return None, {}
    user = _validate_init_data(body.get("initData", ""))
    if not user or "id" not in user:
        return None, body
    return int(user["id"]), body


def _err(message: str, status: int = 400) -> web.Response:
    return web.json_response({"ok": False, "error": message}, status=status)


# ------------------------------------------------------------------ routes ---
async def index(request: web.Request) -> web.Response:
    html = _INDEX.read_text(encoding="utf-8")
    html = html.replace("{{APP_NAME}}", APP_NAME).replace("{{APP_TAGLINE}}", APP_TAGLINE)
    return web.Response(text=html, content_type="text/html")


async def api_start(request: web.Request) -> web.Response:
    owner_id, body = await _owner_from_request(request)
    if owner_id is None:
        return _err("Не удалось подтвердить Telegram-сессию.", 401)
    phone = (body.get("phone") or "").strip().replace(" ", "")
    if not phone.startswith("+") or not phone[1:].isdigit() or len(phone) < 7:
        return _err("Введите номер в формате +79991234567.")
    try:
        await userbot.start_login(owner_id, phone)
    except Exception as e:  # noqa: BLE001
        return _err(f"Не удалось запросить код: {type(e).__name__}")
    return web.json_response({"ok": True, "next": "code"})


async def api_code(request: web.Request) -> web.Response:
    owner_id, body = await _owner_from_request(request)
    if owner_id is None:
        return _err("Не удалось подтвердить Telegram-сессию.", 401)
    code = (body.get("code") or "").replace(" ", "").strip()
    if not code:
        return _err("Введите код.")
    result = await userbot.submit_code(owner_id, code)
    if result == "ok":
        return web.json_response({"ok": True, "next": "name"})
    if result == "password":
        return web.json_response({"ok": True, "next": "password"})
    return _err(result.split("error:", 1)[-1])


async def api_password(request: web.Request) -> web.Response:
    owner_id, body = await _owner_from_request(request)
    if owner_id is None:
        return _err("Не удалось подтвердить Telegram-сессию.", 401)
    password = body.get("password") or ""
    if not password:
        return _err("Введите пароль двухэтапной проверки.")
    result = await userbot.submit_password(owner_id, password)
    if result == "ok":
        return web.json_response({"ok": True, "next": "name"})
    return _err(result.split("error:", 1)[-1])


async def api_finish(request: web.Request) -> web.Response:
    owner_id, body = await _owner_from_request(request)
    if owner_id is None:
        return _err("Не удалось подтвердить Telegram-сессию.", 401)
    if not userbot.has_pending(owner_id):
        return _err("Сессия входа истекла, начните заново.", 409)
    try:
        session, phone, default_name = await userbot.finalize_login(owner_id)
    except Exception as e:  # noqa: BLE001
        return _err(f"Не удалось завершить вход: {type(e).__name__}")
    name = (body.get("name") or "").strip() or default_name or "Аккаунт"
    account_id = await db.add_account(owner_id, name, phone, session)

    # Подтверждаем в самом боте и показываем меню.
    bot = request.app["bot"]
    try:
        await bot.send_message(
            owner_id,
            f"✅ Аккаунт <b>{name}</b> (<code>{phone}</code>) добавлен и выбран активным.\n\n"
            "Теперь добавьте чаты и создайте сообщение для рассылки.",
            reply_markup=main_menu(True),
        )
    except Exception:  # noqa: BLE001
        pass
    return web.json_response({"ok": True, "name": name, "phone": phone, "id": account_id})


def build_app(bot) -> web.Application:
    app = web.Application()
    app["bot"] = bot
    app.router.add_get("/", index)
    app.router.add_post("/api/start", api_start)
    app.router.add_post("/api/code", api_code)
    app.router.add_post("/api/password", api_password)
    app.router.add_post("/api/finish", api_finish)
    if WEBAPP_DIR.exists():
        app.router.add_static("/static/", WEBAPP_DIR)
    return app


async def start_web(bot) -> web.AppRunner:
    """Поднимает веб-сервер Mini App. Возвращает runner для остановки."""
    app = build_app(bot)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, WEB_HOST, WEB_PORT)
    await site.start()
    log.info("Mini App веб-сервер слушает http://%s:%s", WEB_HOST, WEB_PORT)
    return runner
