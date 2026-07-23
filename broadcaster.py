"""Устойчивый движок рассылки.

Ключевые свойства для массового использования:
* много аккаунтов рассылают параллельно (по воркеру на аккаунт, лимит concurrency);
* сбой одного чата/аккаунта изолирован — остальные продолжают;
* ошибки классифицируются: пропустить чат / повторить с backoff / аккаунт мёртв;
* соблюдение лимитов Telegram (задержка между отправками + обработка FloodWait);
* каждая отправка пишется в send_log (аудит и возобновление задания).
"""
from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Optional

from telethon.errors import FloodWaitError

import db
from config import (
    MAX_CONCURRENT_ACCOUNTS,
    MAX_FLOOD_WAIT,
    RETRY_BACKOFF,
    SEND_MAX_RETRIES,
)
from userbot import _normalize_ref, new_client

# Колбэк событий рассылки (для живого прогресса в UI). Не обязателен.
EventCb = Callable[["SendEvent"], Awaitable[None]]
ClientFactory = Callable[[str], Any]

# --- Классификация ошибок по имени класса исключения (устойчиво к версиям) ---
_ACCOUNT_DEAD = {
    "UserDeactivatedError", "UserDeactivatedBanError", "AuthKeyUnregisteredError",
    "AuthKeyError", "SessionRevokedError", "SessionExpiredError",
    "PhoneNumberBannedError", "UnauthorizedError", "AuthKeyDuplicatedError",
}
_CHAT_SKIP = {
    "ChatWriteForbiddenError", "ChannelPrivateError", "UsernameNotOccupiedError",
    "UsernameInvalidError", "PeerIdInvalidError", "ChatAdminRequiredError",
    "UserBannedInChannelError", "ChatRestrictedError", "InviteHashInvalidError",
    "InviteHashExpiredError", "ChannelInvalidError", "MsgIdInvalidError",
    "UserIsBlockedError", "ForbiddenError", "SlowModeWaitError",
}
_TRANSIENT = {
    "ServerError", "RpcCallFailError", "TimedOutError", "TimeoutError",
    "ConnectionError", "OSError", "RpcMcgetFailError",
}


def classify_error(exc: BaseException) -> str:
    """Возвращает 'flood' | 'account_dead' | 'transient' | 'chat_skip'."""
    if isinstance(exc, FloodWaitError):
        return "flood"
    name = type(exc).__name__
    if name in _ACCOUNT_DEAD:
        return "account_dead"
    if name in _TRANSIENT or isinstance(exc, (asyncio.TimeoutError, ConnectionError, OSError)):
        return "transient"
    return "chat_skip"


@dataclass
class SendEvent:
    account_id: int
    account_name: str
    status: str            # ok | failed | skipped | flood | account_dead | start | done
    title: str = ""
    detail: str = ""


@dataclass
class AccountResult:
    account_id: int
    account_name: str
    total: int = 0
    sent: int = 0
    failed: int = 0
    skipped: int = 0
    status: str = "done"   # done | account_dead | no_chats | no_template
    detail: str = ""
    errors: list[str] = field(default_factory=list)


@dataclass
class AccountPlan:
    account: dict[str, Any]
    template: dict[str, Any]
    chats: list[dict[str, Any]]
    settings: dict[str, Any]


async def _emit(cb: Optional[EventCb], event: SendEvent) -> None:
    if cb is None:
        return
    try:
        await cb(event)
    except Exception:  # noqa: BLE001 — прогресс никогда не должен ронять рассылку
        pass


async def _send_one(client: Any, target: Any, template: dict[str, Any], link_preview: bool) -> None:
    """Одна фактическая отправка. Бросает исключение при неудаче."""
    html = template["html"] or ""
    media_path = template["media_path"]
    if media_path:
        await client.send_file(target, media_path, caption=html or None, parse_mode="html")
    else:
        await client.send_message(target, html, parse_mode="html", link_preview=link_preview)


async def _deliver(
    client: Any,
    chat: dict[str, Any],
    template: dict[str, Any],
    link_preview: bool,
) -> tuple[str, str]:
    """Доставка в один чат с ретраями/флудвейтом.

    Возвращает ('ok'|'skipped'|'failed'|'account_dead', detail).
    """
    target = _normalize_ref(chat["ref"])
    attempt = 0
    flood_used = 0
    while True:
        try:
            await _send_one(client, target, template, link_preview)
            return "ok", ""
        except BaseException as exc:  # noqa: BLE001
            kind = classify_error(exc)
            if kind == "account_dead":
                return "account_dead", f"{type(exc).__name__}: {exc}"
            if kind == "flood":
                seconds = int(getattr(exc, "seconds", 0)) + 1
                if flood_used or seconds > MAX_FLOOD_WAIT:
                    return "skipped", f"FloodWait {seconds}s (пропущен)"
                flood_used = 1
                await asyncio.sleep(seconds)
                continue
            if kind == "transient" and attempt < SEND_MAX_RETRIES:
                attempt += 1
                await asyncio.sleep(RETRY_BACKOFF ** attempt)
                continue
            # chat_skip или исчерпаны ретраи
            status = "skipped" if kind == "chat_skip" else "failed"
            return status, f"{type(exc).__name__}: {exc}"


async def run_account(
    plan: AccountPlan,
    job_id: str,
    on_event: Optional[EventCb] = None,
    client_factory: ClientFactory = new_client,
) -> AccountResult:
    """Рассылка одного аккаунта по своим чатам. Никогда не бросает исключение."""
    account = plan.account
    res = AccountResult(account_id=account["id"], account_name=account["name"], total=len(plan.chats))

    if not plan.template:
        res.status = "no_template"
        return res
    if not plan.chats:
        res.status = "no_chats"
        return res

    delay_min = float(plan.settings["delay_min"])
    delay_max = max(delay_min, float(plan.settings["delay_max"]))
    link_preview = bool(plan.settings["link_preview"])

    await _emit(on_event, SendEvent(account["id"], account["name"], "start"))
    client = client_factory(account["session"])
    try:
        await client.connect()
        if not await client.is_user_authorized():
            res.status = "account_dead"
            res.detail = "Сессия недействительна — добавьте аккаунт заново."
            await _emit(on_event, SendEvent(account["id"], account["name"], "account_dead", detail=res.detail))
            return res

        for index, chat in enumerate(plan.chats):
            title = chat.get("title") or chat["ref"]

            # Возобновление: пропускаем уже успешно отправленные в этом задании.
            if await db.already_sent(job_id, account["id"], chat["ref"]):
                res.skipped += 1
                continue

            status, detail = await _deliver(client, chat, plan.template, link_preview)

            if status == "account_dead":
                res.status = "account_dead"
                res.detail = detail
                res.errors.append(f"{title}: {detail}")
                await db.record_send(job_id, account["id"], chat["ref"], "failed", detail)
                await _emit(on_event, SendEvent(account["id"], account["name"], "account_dead", title, detail))
                return res  # дальше этим аккаунтом слать бессмысленно

            await db.record_send(job_id, account["id"], chat["ref"], status, detail)
            if status == "ok":
                res.sent += 1
            elif status == "skipped":
                res.skipped += 1
                res.errors.append(f"{title}: {detail}")
            else:
                res.failed += 1
                res.errors.append(f"{title}: {detail}")

            await _emit(on_event, SendEvent(account["id"], account["name"], status, title, detail))

            if index < len(plan.chats) - 1:
                await asyncio.sleep(random.uniform(delay_min, delay_max))
    except BaseException as exc:  # noqa: BLE001 — на всякий случай изолируем весь воркер
        res.status = "account_dead" if classify_error(exc) == "account_dead" else res.status
        res.detail = f"{type(exc).__name__}: {exc}"
        res.errors.append(res.detail)
    finally:
        try:
            await client.disconnect()
        except Exception:  # noqa: BLE001
            pass

    await _emit(on_event, SendEvent(account["id"], account["name"], "done"))
    return res


async def run_campaign(
    plans: list[AccountPlan],
    job_id: str,
    on_event: Optional[EventCb] = None,
    client_factory: ClientFactory = new_client,
    concurrency: int = MAX_CONCURRENT_ACCOUNTS,
) -> list[AccountResult]:
    """Параллельная рассылка по многим аккаунтам с ограничением concurrency."""
    sem = asyncio.Semaphore(max(1, concurrency))

    async def _guarded(plan: AccountPlan) -> AccountResult:
        async with sem:
            return await run_account(plan, job_id, on_event, client_factory)

    # gather с return_exceptions=True — даже неожиданный сбой воркера не валит всё.
    raw = await asyncio.gather(*(_guarded(p) for p in plans), return_exceptions=True)
    results: list[AccountResult] = []
    for plan, item in zip(plans, raw):
        if isinstance(item, AccountResult):
            results.append(item)
        else:
            r = AccountResult(plan.account["id"], plan.account["name"], len(plan.chats))
            r.status = "account_dead"
            r.detail = f"{type(item).__name__}: {item}"
            results.append(r)
    return results
