"""Служебный Telegram-бот UniPulse для айтишников и служб ЧГУ (@UniPulseAdm_Bot):
- открывает выделенное Админ Mini App (/admin-miniapp) с кабинетами 111 и 222;
- позволяет войти в Кабинет 111 (admin111) или Кабинет 222 (admin222) прямо в чате;
- синхронизирует общий чат 111 <-> 222 между сайтом, Админ Mini App и Telegram;
- рассылает все новые жалобы и позволяет в 1 нажатие менять статус («Решается» / «Решена»)."""

from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllChatAdministrators,
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeDefault,
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonCommands,
    Message,
    WebAppInfo,
)
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env", override=False)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("unipulse.admin_bot")

API_INTERNAL_URL = os.getenv("UNIPULSE_API_URL", "http://127.0.0.1:8000").rstrip("/")
PUBLIC_APP_URL = os.getenv("PUBLIC_APP_URL", "http://localhost:8000").rstrip("/")
CHATS_STORE = PROJECT_ROOT / "data" / ".admin_bot_chats.json"

router = Router()

# Ожидание ввода своего ориентира / публичного ответа от инженера: user_id -> incident_id
PENDING_CUSTOM_INPUT: dict[int, str] = {}

STATUS_RU = {
    "new": "На проверке",
    "confirmed": "Подтверждена",
    "routed": "Передана в службу",
    "in_progress": "Решается",
    "resolved": "Решена",
    "rejected": "Отклонена",
}

CHANNEL_RU = {
    "telegram": "Telegram",
    "telegram_voice": "Telegram · голос 🎤",
    "telegram_photo": "Telegram · фото 📸",
    "miniapp": "Mini App",
    "web": "Сайт",
    "csv": "CSV",
    "admin_miniapp": "Админ Mini App",
    "admin_bot": "Telegram",
}


def _load_chat_bindings() -> dict[int, str]:
    """Возвращает {chat_id: '111' | '222' | ''} с поддержкой старого формата списка."""
    if not CHATS_STORE.exists():
        return {}
    try:
        data = json.loads(CHATS_STORE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {int(k): str(v) for k, v in data.items()}
        if isinstance(data, list):
            return {int(x): "" for x in data}
    except Exception:
        pass
    return {}


def _save_chat_bindings(bindings: dict[int, str]) -> None:
    try:
        CHATS_STORE.parent.mkdir(parents=True, exist_ok=True)
        payload = {str(k): v for k, v in sorted(bindings.items())}
        CHATS_STORE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:
        logger.warning("Failed to persist admin subscribers: %s", exc)


CHAT_BINDINGS: dict[int, str] = _load_chat_bindings()


def _register_chat(chat_id: int, cabinet: str | None = None) -> None:
    changed = False
    if chat_id not in CHAT_BINDINGS:
        CHAT_BINDINGS[chat_id] = cabinet or ""
        changed = True
    elif cabinet is not None and CHAT_BINDINGS[chat_id] != cabinet:
        CHAT_BINDINGS[chat_id] = cabinet
        changed = True
    if changed:
        _save_chat_bindings(CHAT_BINDINGS)


def _get_cabinet(chat_id: int | None) -> str:
    if chat_id is None:
        return ""
    return CHAT_BINDINGS.get(chat_id, "")


def _admin_miniapp_url() -> str:
    return f"{PUBLIC_APP_URL}/admin-miniapp"


def _compute_eta_clock(hours: int) -> str:
    target = datetime.now() + timedelta(hours=hours)
    rem = target.minute % 5
    if rem:
        target = target + timedelta(minutes=(5 - rem))
    return target.strftime("%H:%M")


ADMIN_BOT_COMMANDS = [
    BotCommand(command="start", description="Админ-бот UniPulse · ЧГУ"),
    BotCommand(command="menu", description="Открыть Админ Mini App и меню"),
    BotCommand(command="list", description="Актуальные проблемы (ТОП-6)"),
    BotCommand(command="active", description="Проблемы в работе (Решается)"),
    BotCommand(command="resolved", description="Решённые проблемы"),
    BotCommand(command="chat", description="Последние сообщения чатов"),
    BotCommand(command="dm", description="Личное сообщение (111 ↔ 222)"),
    BotCommand(command="logout", description="Выйти / сменить аккаунт"),
]


def _main_menu_keyboard() -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if PUBLIC_APP_URL.startswith("https://"):
        rows.append(
            [
                InlineKeyboardButton(
                    text="📱 Открыть Админ Mini App (111 / 222)",
                    web_app=WebAppInfo(url=_admin_miniapp_url()),
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="📋 Актуальные проблемы (ТОП-6)", callback_data="adm:list")])
    rows.append(
        [
            InlineKeyboardButton(text="🛠️ Сейчас решаются", callback_data="adm:active"),
            InlineKeyboardButton(text="✅ Решённые", callback_data="adm:resolved"),
        ]
    )
    rows.append([InlineKeyboardButton(text="💬 Чат кабинетов (111 ↔ 222)", callback_data="adm:chat")])
    if PUBLIC_APP_URL.startswith("https://"):
        rows.append([InlineKeyboardButton(text="🌐 Админ-панель на сайте", url=f"{PUBLIC_APP_URL}/?tab=admin")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _incident_keyboard(incident_id: str, status: str) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if status != "in_progress":
        rows.append(
            [
                InlineKeyboardButton(text="🔧 Решается (+1 ч)", callback_data=f"adm:ip:{incident_id}:1h"),
                InlineKeyboardButton(text="🔧 Решается (+2 ч)", callback_data=f"adm:ip:{incident_id}:2h"),
            ]
        )
    else:
        rows.append(
            [
                InlineKeyboardButton(text="⏱️ +1 час", callback_data=f"adm:ip:{incident_id}:1h"),
                InlineKeyboardButton(text="⏱️ +2 часа", callback_data=f"adm:ip:{incident_id}:2h"),
            ]
        )

    second_row: list[InlineKeyboardButton] = []
    if status != "resolved":
        second_row.append(InlineKeyboardButton(text="✅ Решена", callback_data=f"adm:res:{incident_id}"))
    else:
        second_row.append(InlineKeyboardButton(text="🔧 Вернуть в работу", callback_data=f"adm:ip:{incident_id}:1h"))
    second_row.append(
        InlineKeyboardButton(text="✏️ Свой ориентир / ответ", callback_data=f"adm:custom:{incident_id}")
    )
    rows.append(second_row)
    rows.append(
        [InlineKeyboardButton(text="📄 Служебная записка (PDF)", callback_data=f"adm:memo:{incident_id}")]
    )

    if PUBLIC_APP_URL.startswith("https://"):
        rows.append(
            [
                InlineKeyboardButton(
                    text="📱 Админ Mini App",
                    web_app=WebAppInfo(url=_admin_miniapp_url()),
                ),
                InlineKeyboardButton(text="🌐 Сайт", url=f"{PUBLIC_APP_URL}/?tab=admin"),
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _format_incident_card(inc: dict[str, Any], header: str = "") -> str:
    st = str(inc.get("status", "new"))
    st_label = STATUS_RU.get(st, st)
    eta = str(inc.get("resolution_eta") or "").strip()
    if st == "in_progress" and eta:
        st_label += f" (ориентир — {eta})"

    loc_bits = [
        x
        for x in (
            inc.get("building"),
            f"ауд. {inc['room']}" if inc.get("room") and str(inc["room"])[0].isdigit() else inc.get("room"),
        )
        if x
    ]
    loc_str = ", ".join(loc_bits) if loc_bits else "Весь университет"

    lines = []
    if header:
        lines.append(header)
    lines.append(f"📌 <b>[{html.escape(inc['incident_id'])}]</b> {html.escape(inc['title'])}")
    lines.append(f"🏢 <b>Служба:</b> {html.escape(inc['department'])}")
    lines.append(f"📍 <b>Локация:</b> {html.escape(loc_str)}")
    meta_line = f"📊 <b>Обращений:</b> {inc['appeals_count']} · <b>Статус:</b> {html.escape(st_label)}"
    if inc.get("updated_by"):
        meta_line += f" · <b>Каб. {html.escape(str(inc['updated_by']))}</b>"
    lines.append(meta_line)
    pub_msg = str(inc.get("public_status_message") or "").strip()
    if st == "in_progress":
        preview = pub_msg or (
            f"Знаем про «{inc['title']}» — «{inc['department']}» уже на месте и устраняет проблему"
            + (f", ориентир восстановления — {eta}." if eta else ".")
        )
        lines.append(f"📣 <i>Ответ студентам:</i> «{html.escape(preview)}»")
    return "\n".join(lines)


async def _fetch_analysis() -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=15.0, trust_env=False) as client:
        resp = await client.get(f"{API_INTERNAL_URL}/api/analysis")
        resp.raise_for_status()
        return resp.json()


async def _patch_incident(incident_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=15.0, trust_env=False) as client:
        resp = await client.patch(f"{API_INTERNAL_URL}/api/incidents/{incident_id}", json=payload)
        resp.raise_for_status()
        return resp.json()


async def _try_admin_login(password: str) -> dict[str, Any] | None:
    async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
        resp = await client.post(f"{API_INTERNAL_URL}/api/admin/login", json={"password": password})
        if resp.status_code == 200:
            return resp.json()
        return None


async def _fetch_admin_chat(limit: int = 10) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
        resp = await client.get(f"{API_INTERNAL_URL}/api/admin/chat", params={"limit": limit})
        resp.raise_for_status()
        return list(resp.json().get("messages", []))


async def _post_admin_chat(sender: str, text: str, room: str = "general") -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
        resp = await client.post(
            f"{API_INTERNAL_URL}/api/admin/chat",
            json={"room": room, "sender": sender, "text": text, "source": "admin_bot"},
        )
        resp.raise_for_status()
        return resp.json()


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    chat_id = message.chat.id if message.chat else 0
    if chat_id:
        _register_chat(chat_id)
    cab = _get_cabinet(chat_id)
    cab_line = (
        f"✅ Активный кабинет: <b>Кабинет {html.escape(cab)}</b> (любое сообщение сюда уйдёт в чат 111 ↔ 222).\n"
        if cab
        else "🔐 Чтобы писать в общий чат кабинетов (111 ↔ 222) прямо из Telegram, отправьте пароль своего кабинета (или откройте <b>Админ Mini App</b> ниже).\n"
    )
    text = (
        "<b>🛠️ Админ-бот UniPulse · ЧГУ</b>\n\n"
        f"{cab_line}\n"
        "• Все новые жалобы с сайта и студенческого бота приходят сюда автоматически.\n"
        "• Нажмите <b>«🔧 Решается»</b> — статус сразу обновится на сайте и в Mini App, а студенты увидят ориентир восстановления.\n"
        "• Нажмите <b>«📱 Открыть Админ Mini App»</b> — полноценный кабинет 111 / 222 с общим чатом прямо внутри Telegram.\n\n"
        "Команды: /list · /active · /resolved · /chat · /logout"
    )
    await message.answer(text, parse_mode="HTML", reply_markup=_main_menu_keyboard())


async def _send_incidents_list(target: Message, mode: str) -> None:
    try:
        data = await _fetch_analysis()
    except Exception as exc:
        await target.answer(f"⚠️ Сервер UniPulse недоступен: {exc}")
        return

    incidents: list[dict[str, Any]] = data.get("incidents", [])
    if mode == "active":
        picked = [c for c in incidents if c.get("status") == "in_progress"]
        if not picked:
            await target.answer("Сейчас нет проблем со статусом «Решается».", reply_markup=_main_menu_keyboard())
            return
    elif mode == "resolved":
        picked = [c for c in incidents if c.get("status") == "resolved"]
        if not picked:
            await target.answer("Пока нет проблем со статусом «Решена».", reply_markup=_main_menu_keyboard())
            return
    else:
        picked = [c for c in incidents if c.get("status") != "resolved"][:6]

    for inc in picked[:8]:
        await target.answer(
            _format_incident_card(inc),
            parse_mode="HTML",
            reply_markup=_incident_keyboard(inc["incident_id"], str(inc.get("status", "new"))),
        )


async def _send_chat_history(target: Message, chat_id: int) -> None:
    cab = _get_cabinet(chat_id)
    try:
        msgs = await _fetch_admin_chat(limit=10)
    except Exception as exc:
        await target.answer(f"⚠️ Не удалось загрузить чат: {exc}")
        return

    if not msgs:
        hint = (
            f"Вы в <b>Кабинете {html.escape(cab)}</b> — просто напишите сообщение сюда."
            if cab
            else "Отправьте пароль кабинета, чтобы начать переписку, или откройте Админ Mini App."
        )
        await target.answer(f"💬 <b>Чат кабинетов 111 ↔ 222</b> пока пуст.\n{hint}", parse_mode="HTML", reply_markup=_main_menu_keyboard())
        return

    lines = ["💬 <b>Чаты (последние сообщения):</b>\n"]
    for m in msgs:
        src = CHANNEL_RU.get(str(m.get("source", "")), str(m.get("source", "")))
        room_tag = "📢 Общий" if m.get("room") == "general" else "💬 Личный"
        inc_tag = f" [{html.escape(str(m['incident_id']))}]" if m.get("incident_id") else ""
        lines.append(
            f"{room_tag} · <b>{html.escape(str(m.get('sender', '')))}</b> ({html.escape(src)}){inc_tag}:\n"
            f"{html.escape(str(m.get('text', '')))}"
        )
    if cab:
        partner = "222" if cab == "111" else "111"
        lines.append(
            f"\n<i>Вы: {html.escape(cab)}. Обычное сообщение уйдёт в Общий чат, "
            f"а <code>/dm текст</code> — лично {partner}.</i>"
        )
    else:
        lines.append("\n<i>Чтобы отвечать прямо из Telegram, отправьте пароль своего кабинета.</i>")
    await target.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("menu"))
async def cmd_menu(message: Message) -> None:
    if message.chat:
        _register_chat(message.chat.id)
    await message.answer(
        "<b>Меню Админ-бота UniPulse</b>\nОткройте Админ Mini App или выберите команду в панели <b>«≡»</b>:",
        parse_mode="HTML",
        reply_markup=_main_menu_keyboard(),
    )


@router.message(Command("list"))
async def cmd_list(message: Message) -> None:
    if message.chat:
        _register_chat(message.chat.id)
    await _send_incidents_list(message, "all")


@router.message(Command("active"))
async def cmd_active(message: Message) -> None:
    if message.chat:
        _register_chat(message.chat.id)
    await _send_incidents_list(message, "active")


@router.message(Command("resolved"))
async def cmd_resolved(message: Message) -> None:
    if message.chat:
        _register_chat(message.chat.id)
    await _send_incidents_list(message, "resolved")


@router.message(Command("chat"))
async def cmd_chat(message: Message) -> None:
    chat_id = message.chat.id if message.chat else 0
    if chat_id:
        _register_chat(chat_id)
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) == 2 and parts[1].strip():
        cab = _get_cabinet(chat_id)
        if not cab:
            await message.answer("🔐 Сначала войдите в кабинет (отправьте пароль кабинета).")
            return
        try:
            await _post_admin_chat(cab, parts[1].strip(), room="general")
            await message.answer(f"📢 Отправлено в Общий чат от <b>Кабинета {html.escape(cab)}</b>.", parse_mode="HTML")
        except Exception as exc:
            await message.answer(f"⚠️ Ошибка отправки: {exc}")
        return
    await _send_chat_history(message, chat_id)


@router.message(Command("dm"))
async def cmd_dm(message: Message) -> None:
    chat_id = message.chat.id if message.chat else 0
    if chat_id:
        _register_chat(chat_id)
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer("Использование: <code>/dm ваше сообщение</code> (отправка в личный чат 111 ↔ 222)", parse_mode="HTML")
        return
    cab = _get_cabinet(chat_id)
    if not cab:
        await message.answer("🔐 Сначала войдите в кабинет (отправьте пароль кабинета).")
        return
    try:
        await _post_admin_chat(cab, parts[1].strip(), room="dm")
        await message.answer(f"💬 Отправлено в личный чат от <b>Кабинета {html.escape(cab)}</b>.", parse_mode="HTML")
    except Exception as exc:
        await message.answer(f"⚠️ Ошибка отправки: {exc}")


@router.message(Command("login"))
async def cmd_login(message: Message) -> None:
    chat_id = message.chat.id if message.chat else 0
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer("Использование: <code>/login &lt;пароль_кабинета&gt;</code>", parse_mode="HTML")
        return
    acc = await _try_admin_login(parts[1].strip())
    if not acc:
        await message.answer("❌ Неверный пароль кабинета.")
        return
    cab = str(acc["admin_id"])
    _register_chat(chat_id, cabinet=cab)
    partner = "222" if cab == "111" else "111"
    await message.answer(
        f"✅ Вы вошли в <b>Кабинет {html.escape(cab)}</b>.\n"
        f"Любое обычное сообщение сюда сразу попадёт в общий чат с <b>Кабинетом {partner}</b> (сайт + Mini App + Telegram).",
        parse_mode="HTML",
        reply_markup=_main_menu_keyboard(),
    )


@router.message(Command("logout"))
async def cmd_logout(message: Message) -> None:
    chat_id = message.chat.id if message.chat else 0
    if chat_id:
        _register_chat(chat_id, cabinet="")
    await message.answer(
        "🔓 Вы вышли из кабинета. Отправьте пароль другого кабинета, чтобы переключиться.",
        reply_markup=_main_menu_keyboard(),
    )


@router.callback_query(F.data.in_({"adm:list", "adm:active", "adm:resolved", "adm:chat"}))
async def cb_menu_lists(callback: CallbackQuery) -> None:
    chat_id = callback.message.chat.id if (callback.message and callback.message.chat) else 0
    if chat_id:
        _register_chat(chat_id)
    mode = (callback.data or "adm:list").split(":")[1]
    await callback.answer("Загружаю...")
    if callback.message:
        if mode == "chat":
            await _send_chat_history(callback.message, chat_id)  # type: ignore[arg-type]
        else:
            await _send_incidents_list(callback.message, "all" if mode == "list" else mode)  # type: ignore[arg-type]


@router.callback_query(F.data.startswith("adm:ip:"))
async def cb_in_progress(callback: CallbackQuery) -> None:
    parts = (callback.data or "").split(":")
    if len(parts) < 4:
        await callback.answer("Некорректная кнопка")
        return
    inc_id, slot = parts[2], parts[3]
    eta = _compute_eta_clock(1 if slot == "1h" else 2) if slot in {"1h", "2h"} else slot
    chat_id = callback.message.chat.id if (callback.message and callback.message.chat) else 0
    cab = _get_cabinet(chat_id)

    payload: dict[str, Any] = {"status": "in_progress", "resolution_eta": eta, "public_status_message": ""}
    if cab:
        payload["updated_by"] = cab

    try:
        updated = await _patch_incident(inc_id, payload)
    except Exception as exc:
        await callback.answer(f"Ошибка: {exc}", show_alert=True)
        return

    await callback.answer(f"Статус обновлён: Решается (до {eta})")
    if callback.message:
        await callback.message.edit_text(  # type: ignore[union-attr]
            _format_incident_card(updated, header=f"🛠️ <b>Взято в работу (ориентир — {html.escape(eta)})</b>"),
            parse_mode="HTML",
            reply_markup=_incident_keyboard(inc_id, "in_progress"),
        )


@router.callback_query(F.data.startswith("adm:res:"))
async def cb_resolved(callback: CallbackQuery) -> None:
    parts = (callback.data or "").split(":")
    if len(parts) < 3:
        await callback.answer("Некорректная кнопка")
        return
    inc_id = parts[2]
    chat_id = callback.message.chat.id if (callback.message and callback.message.chat) else 0
    cab = _get_cabinet(chat_id)
    payload: dict[str, Any] = {"status": "resolved", "public_status_message": ""}
    if cab:
        payload["updated_by"] = cab

    try:
        updated = await _patch_incident(inc_id, payload)
    except Exception as exc:
        await callback.answer(f"Ошибка: {exc}", show_alert=True)
        return

    await callback.answer("Проблема отмечена как решённая ✅")
    if callback.message:
        await callback.message.edit_text(  # type: ignore[union-attr]
            _format_incident_card(updated, header="✅ <b>Проблема решена</b>"),
            parse_mode="HTML",
            reply_markup=_incident_keyboard(inc_id, "resolved"),
        )


@router.callback_query(F.data.startswith("adm:memo:"))
async def cb_memo_pdf(callback: CallbackQuery) -> None:
    parts = (callback.data or "").split(":")
    if len(parts) < 3:
        await callback.answer("Некорректная кнопка")
        return
    inc_id = parts[2]
    await callback.answer("Формирую служебную записку PDF...")
    if not callback.message:
        return
    try:
        async with httpx.AsyncClient(timeout=35.0, trust_env=False) as client:
            resp = await client.get(f"{API_INTERNAL_URL}/api/incidents/{inc_id}/memo/pdf")
            resp.raise_for_status()
        doc_file = BufferedInputFile(resp.content, filename=f"Служебная_записка_{inc_id}.pdf")
        await callback.message.answer_document(
            doc_file,
            caption=f"📄 Служебная записка проректору по инциденту [{inc_id}]",
        )
    except Exception as exc:
        await callback.message.answer(f"⚠️ Не удалось сформировать PDF: {exc}")


@router.callback_query(F.data.startswith("adm:custom:"))
async def cb_custom_prompt(callback: CallbackQuery) -> None:
    parts = (callback.data or "").split(":")
    if len(parts) < 3 or not callback.from_user:
        await callback.answer("Некорректная кнопка")
        return
    inc_id = parts[2]
    PENDING_CUSTOM_INPUT[callback.from_user.id] = inc_id
    await callback.answer("Жду ваш текст...")
    if callback.message:
        await callback.message.answer(
            f"✏️ Напишите для <b>[{html.escape(inc_id)}]</b> время восстановления (например: <code>14:00</code>) "
            f"или готовый текст ответа студентам (например: <i>«Знаем про сбой сети в 3-21, ИТ-служба уже на месте, ориентир восстановления — 14:00»</i>).",
            parse_mode="HTML",
        )


@router.message(F.text)
async def handle_admin_text(message: Message) -> None:
    chat_id = message.chat.id if message.chat else 0
    if chat_id:
        _register_chat(chat_id)
    uid = message.from_user.id if message.from_user else 0
    txt = (message.text or "").strip()
    if not txt:
        return

    # 1. Если ждём свой ориентир / ответ студентам для конкретного инцидента
    inc_id = PENDING_CUSTOM_INPUT.pop(uid, None)
    if inc_id:
        cab = _get_cabinet(chat_id)
        time_match = re.search(r"\b(\d{1,2}[:.]\d{2})\b", txt)
        if len(txt) <= 28:
            payload: dict[str, Any] = {"status": "in_progress", "resolution_eta": txt, "public_status_message": ""}
        else:
            payload = {
                "status": "in_progress",
                "resolution_eta": time_match.group(1).replace(".", ":") if time_match else "",
                "public_status_message": txt,
            }
        if cab:
            payload["updated_by"] = cab
        try:
            updated = await _patch_incident(inc_id, payload)
            await message.answer(
                _format_incident_card(updated, header="🛠️ <b>Статус и ответ студентам обновлены</b>"),
                parse_mode="HTML",
                reply_markup=_incident_keyboard(inc_id, "in_progress"),
            )
        except Exception as exc:
            await message.answer(f"⚠️ Не удалось обновить [{inc_id}]: {exc}")
        return

    # 2. Если инженер ввёл пароль кабинета (admin111 / admin222) — сразу входим или переключаем кабинет
    if len(txt) <= 32 and " " not in txt:
        try:
            acc = await _try_admin_login(txt)
        except Exception:
            acc = None
        if acc:
            cab = str(acc["admin_id"])
            _register_chat(chat_id, cabinet=cab)
            partner = "222" if cab == "111" else "111"
            await message.answer(
                f"✅ Вы вошли в <b>Кабинет {html.escape(cab)}</b>.\n"
                f"Теперь ваши сообщения здесь идут в общий чат с <b>Кабинетом {partner}</b> (сайт + Админ Mini App + Telegram).",
                parse_mode="HTML",
                reply_markup=_main_menu_keyboard(),
            )
            return

    # 3. Если чат привязан к кабинету 111 или 222 — отправляем сообщение в общий чат служб
    cab = _get_cabinet(chat_id)
    if cab in {"111", "222"}:
        try:
            await _post_admin_chat(cab, txt)
            await message.answer(
                f"✉️ Отправлено в общий чат от <b>Кабинета {html.escape(cab)}</b>.",
                parse_mode="HTML",
            )
        except Exception as exc:
            await message.answer(f"⚠️ Не удалось отправить в чат: {exc}")
        return

    await message.answer(
        "🔐 Отправьте пароль своего кабинета (чтобы войти в 111 или 222 и писать в общий чат) или откройте Админ Mini App ниже.",
        reply_markup=_main_menu_keyboard(),
    )


async def _poll_live_complaints(bot: Bot) -> None:
    """Фоновая рассылка всех новых жалоб и сообщений чата 111 <-> 222 (каждые 2 секунды)."""
    last_id = 0
    initialized = False
    async with httpx.AsyncClient(timeout=8.0, trust_env=False) as client:
        while True:
            try:
                resp = await client.get(f"{API_INTERNAL_URL}/api/admin-bot/events", params={"after": last_id})
                if resp.status_code == 200:
                    payload = resp.json()
                    latest_id = int(payload.get("latest_id", 0))
                    if not initialized:
                        last_id = latest_id
                        initialized = True
                    else:
                        events = payload.get("events", [])
                        for ev in events:
                            last_id = max(last_id, int(ev.get("event_id", last_id)))
                            if not CHAT_BINDINGS:
                                continue

                            ev_type = str(ev.get("event_type", ""))
                            if ev_type == "admin_chat":
                                sender = str(ev.get("sender", ""))
                                room = str(ev.get("room", "dm"))
                                room_label = "📢 Общий чат" if room == "general" else "💬 Личный чат"
                                src = str(ev.get("channel", "web"))
                                src_ru = CHANNEL_RU.get(src, src)
                                inc_tag = f" · <code>{html.escape(str(ev['incident_id']))}</code>" if ev.get("incident_id") else ""
                                msg_html = (
                                    f"{room_label} · <b>{html.escape(sender)}</b> ({html.escape(src_ru)}){inc_tag}:\n"
                                    f"{html.escape(str(ev.get('text_masked', ''))[:1000])}"
                                )
                                for chat_id, bound_cab in list(CHAT_BINDINGS.items()):
                                    # Не дублируем сообщение обратно отправителю, если он сам написал из Telegram
                                    if src == "admin_bot" and bound_cab == sender:
                                        continue
                                    try:
                                        await bot.send_message(chat_id, msg_html, parse_mode="HTML")
                                    except Exception as send_exc:
                                        logger.warning("Failed to relay admin chat to %s: %s", chat_id, send_exc)
                                continue

                            inc = ev.get("incident")
                            ch = CHANNEL_RU.get(str(ev.get("channel", "")), str(ev.get("channel", "")))
                            if ev_type == "me_too":
                                badge = "👍 Подтверждение (+1)"
                            elif ev_type == "student_reopen":
                                badge = "🔄 ПЕРЕОТКРЫТО СТУДЕНТОМ"
                            elif ev_type == "student_verified":
                                badge = "👍 Подтверждение решения"
                            elif ev_type == "incident_photo":
                                badge = "📸 Доп. фото к заявке"
                            else:
                                badge = "🚨 Новая жалоба"

                            rep = ev.get("reporter") or {}
                            rep_bits = []
                            if rep.get("username"):
                                rep_bits.append(f"@{rep['username']}")
                            if rep.get("name"):
                                rep_bits.append(str(rep["name"]))
                            if rep.get("tg_id"):
                                rep_bits.append(f"ID: {rep['tg_id']}")
                            rep_line = f"👤 <b>Автор:</b> {html.escape(' · '.join(rep_bits))}" if rep_bits else ""

                            text_lines = [
                                f"{badge} <b>[{html.escape(str(ev.get('appeal_id', '')))}]</b> · {html.escape(ch)}",
                                f"💬 «{html.escape(str(ev.get('text_masked', ''))[:320])}»",
                            ]
                            if rep_line:
                                text_lines.append(rep_line)
                            kb = _main_menu_keyboard()
                            if inc:
                                text_lines.append("")
                                text_lines.append(_format_incident_card(inc))
                                kb = _incident_keyboard(inc["incident_id"], str(inc.get("status", "new")))
                            msg_html = "\n".join(text_lines)

                            photo_bytes: bytes | None = None
                            photo_url = str(ev.get("photo_url") or "").strip()
                            if photo_url:
                                candidate = PROJECT_ROOT / "data" / "uploads" / Path(photo_url).name
                                if candidate.exists() and candidate.is_file():
                                    try:
                                        photo_bytes = candidate.read_bytes()
                                    except Exception:
                                        photo_bytes = None

                            for chat_id in list(CHAT_BINDINGS.keys()):
                                try:
                                    if photo_bytes and len(msg_html) <= 1020:
                                        await bot.send_photo(
                                            chat_id,
                                            BufferedInputFile(photo_bytes, filename="incident.jpg"),
                                            caption=msg_html,
                                            parse_mode="HTML",
                                            reply_markup=kb,
                                        )
                                    else:
                                        await bot.send_message(chat_id, msg_html, parse_mode="HTML", reply_markup=kb)
                                except Exception as send_exc:
                                    logger.warning("Failed to notify admin chat %s: %s", chat_id, send_exc)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.debug("Admin event poll hiccup: %s", exc)
            await asyncio.sleep(2.0)


async def main() -> None:
    token = os.getenv("ADMIN_BOT_TOKEN", "").strip()
    if not token:
        logger.error("ADMIN_BOT_TOKEN не задан в .env — админ-бот не запущен.")
        sys.exit(1)

    dp = Dispatcher()
    dp.include_router(router)
    logger.info(
        "UniPulse Admin Bot starting (API=%s, MINIAPP=%s, subscribers=%d)",
        API_INTERNAL_URL,
        _admin_miniapp_url(),
        len(CHAT_BINDINGS),
    )

    while True:
        bot = Bot(token=token)
        poller: asyncio.Task[None] | None = None
        try:
            me = await bot.get_me()
            logger.info("Admin Bot connected: @%s (%s)", me.username, me.full_name)
            for sc in (
                BotCommandScopeDefault(),
                BotCommandScopeAllPrivateChats(),
                BotCommandScopeAllGroupChats(),
                BotCommandScopeAllChatAdministrators(),
            ):
                for lang in (None, "ru", "en"):
                    await bot.delete_my_commands(scope=sc, language_code=lang)
            for sc in (BotCommandScopeDefault(), BotCommandScopeAllPrivateChats()):
                for lang in (None, "ru"):
                    await bot.set_my_commands(ADMIN_BOT_COMMANDS, scope=sc, language_code=lang)
            await bot.set_chat_menu_button(menu_button=MenuButtonCommands())
            logger.info("Set Admin Bot clean Russian commands menu (%d commands)", len(ADMIN_BOT_COMMANDS))
            poller = asyncio.create_task(_poll_live_complaints(bot))
            await dp.start_polling(bot)
            break
        except Exception as exc:
            logger.warning("Admin bot connection error (%s). Retrying in 5s...", exc)
            await asyncio.sleep(5)
        finally:
            if poller:
                poller.cancel()
            await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
