"""Telegram-бот UniPulse (aiogram 3): живая ИИ-поддержка ЧГУ, приём сбоев и выделенное Mini App (/miniapp)."""

from __future__ import annotations

import asyncio
import html
import io
import logging
import os
import re
import sys
from pathlib import Path

import httpx
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllChatAdministrators,
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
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
logger = logging.getLogger("unipulse.telegram")

API_INTERNAL_URL = os.getenv("UNIPULSE_API_URL", "http://127.0.0.1:8000").rstrip("/")
PUBLIC_APP_URL = os.getenv("PUBLIC_APP_URL", "http://localhost:8000").rstrip("/")

router = Router()

# История диалога, последняя заявка пользователя и ожидание доприкрепления фото
USER_CHAT_HISTORY: dict[int, list[dict[str, str]]] = {}
USER_LAST_INCIDENT: dict[int, str] = {}
USER_PENDING_PHOTO: dict[int, str] = {}
CLEANED_CHATS: set[int] = set()


async def _ensure_chat_commands_clean(bot: Bot, chat_id: int | None) -> None:
    """На первый контакт с чатом удаляет возможные старые per-chat команды от прошлых ботов."""
    if not chat_id or chat_id in CLEANED_CHATS:
        return
    CLEANED_CHATS.add(chat_id)
    for lang in (None, "ru", "en"):
        try:
            await bot.delete_my_commands(scope=BotCommandScopeChat(chat_id=chat_id), language_code=lang)
        except Exception:
            pass

DEMO_EXAMPLES = {
    "demo_causal_305": "На паре в 3-21 корпуса на б-р Дудаева 17 не открывается UComplex и онлайн-тест! Мой тел +7 928 555-01-23",
    "demo_heat": "В 3-21 учебного корпуса на б-р Дудаева 17 совсем холодные радиаторы, студенты сидят в куртках",
}


def _miniapp_url(path: str = "/miniapp") -> str:
    return f"{PUBLIC_APP_URL}{path}"


def _main_keyboard() -> InlineKeyboardMarkup:
    """Компактное меню ссылок — показывается ТОЛЬКО по /start и /menu, не под каждым ответом ИИ."""
    rows: list[list[InlineKeyboardButton]] = []
    if PUBLIC_APP_URL.startswith("https://"):
        rows.append([
            InlineKeyboardButton(
                text="📱 Открыть приложение UniPulse",
                web_app=WebAppInfo(url=_miniapp_url("/miniapp")),
            )
        ])
        rows.append([
            InlineKeyboardButton(
                text="🌐 Открыть сайт UniPulse",
                url=PUBLIC_APP_URL,
            )
        ])
    rows.append([InlineKeyboardButton(text="📄 Скачать PDF-отчёт", callback_data="get_report")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


BOT_COMMANDS = [
    BotCommand(command="start", description="Начать работу с UniPulse"),
    BotCommand(command="menu", description="Открыть Mini App и сайт"),
    BotCommand(command="status", description="Ситуация в университете сейчас"),
    BotCommand(command="report", description="Скачать PDF-отчёт"),
    BotCommand(command="new", description="Начать новый диалог"),
    BotCommand(command="help", description="Что умеет бот"),
]


def _format_markdown_to_html(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escaped)
    return escaped


async def _call_support_ai(
    user_id: int,
    text: str,
    user_name: str | None = None,
    username: str | None = None,
) -> dict:
    history = USER_CHAT_HISTORY.get(user_id, [])[-6:]
    last_inc = USER_LAST_INCIDENT.get(user_id)
    async with httpx.AsyncClient(timeout=45.0, trust_env=False) as client:
        resp = await client.post(
            f"{API_INTERNAL_URL}/api/bot/support",
            json={
                "message": text,
                "history": history,
                "channel": "telegram",
                "user_name": user_name,
                "reporter_tg_id": user_id or None,
                "reporter_username": username,
                "last_incident_id": last_inc,
            },
        )
        resp.raise_for_status()
        data = resp.json()

    hist = USER_CHAT_HISTORY.setdefault(user_id, [])
    hist.append({"role": "user", "content": text})
    hist.append({"role": "assistant", "content": data.get("reply", "")})
    USER_CHAT_HISTORY[user_id] = hist[-8:]

    inc = data.get("matched_incident")
    if inc and inc.get("incident_id"):
        USER_LAST_INCIDENT[user_id] = str(inc["incident_id"])
    if data.get("intent") == "attach_photo":
        target = data.get("target_incident_id") or USER_LAST_INCIDENT.get(user_id)
        if target:
            USER_PENDING_PHOTO[user_id] = str(target)
    return data


async def _submit_forced_appeal(
    text: str,
    user_id: int | None = None,
    username: str | None = None,
    user_name: str | None = None,
) -> dict:
    async with httpx.AsyncClient(timeout=25.0, trust_env=False) as client:
        resp = await client.post(
            f"{API_INTERNAL_URL}/api/appeals/live",
            json={
                "text": text,
                "channel": "telegram",
                "reporter_tg_id": user_id or None,
                "reporter_username": username,
                "reporter_name": user_name,
            },
        )
        resp.raise_for_status()
        return resp.json()


def _format_support_reply(data: dict) -> str:
    parts = [_format_markdown_to_html(data.get("reply", ""))]
    status_notice = str(data.get("status_notice") or "").strip()

    if data.get("intent") == "incident_report":
        items = data.get("created_items") or []
        pii_cnt = int(data.get("pii_redacted_count") or 0)

        if len(items) >= 2:
            meta_lines = [f"\n🧠 <b>Сообщение разделено на {len(items)} отдельные заявки:</b>"]
            if pii_cnt > 0:
                meta_lines.append(f"🛡️ <b>Щит ПДн:</b> автоматически скрыто {pii_cnt} перс. данных")
            for idx, it in enumerate(items, start=1):
                st_lbl = ""
                if it.get("status") == "in_progress":
                    eta = f" (до {it['resolution_eta']})" if it.get("resolution_eta") else ""
                    st_lbl = f" · 🛠️ <b>решается{html.escape(eta)}</b>"
                elif it.get("status") == "resolved":
                    st_lbl = " · ✅ <b>решена</b>"
                inc_id = str(it.get("incident_id") or "")
                inc_title = str(it.get("incident_title") or "")
                dept = str(it.get("department") or "")
                aid = str(it.get("appeal_id") or "")
                cnt = int(it.get("appeals_count") or 1)
                meta_lines.append(
                    f"{idx}. <b>[{html.escape(inc_id)}]</b> {html.escape(inc_title)} "
                    f"(<code>{html.escape(aid)}</code>, <b>{cnt}</b> обращ. → {html.escape(dept)}{st_lbl})"
                )
                if it.get("status_notice"):
                    meta_lines.append(f"   🛠️ <i>{html.escape(str(it['status_notice']))}</i>")
            meta_lines.append("⬆️ <i>Все карточки подняты наверх живой ленты на сайте UniPulse.</i>")
            parts.append("\n".join(meta_lines))
        else:
            inc = data.get("matched_incident")
            appeal_id = data.get("created_appeal_id") or ""
            meta_lines = [f"\n✅ <b>Зафиксировано в системе ({html.escape(appeal_id)})</b>"]
            if status_notice and status_notice not in (data.get("reply") or ""):
                meta_lines.append(f"🛠️ <b>Статус:</b> {html.escape(status_notice)}")
            if pii_cnt > 0:
                meta_lines.append(f"🛡️ <b>Щит ПДн:</b> автоматически скрыто {pii_cnt} перс. данных")
            if inc:
                st_lbl = ""
                if inc.get("status") == "in_progress":
                    eta = f" (ориентир — {inc['resolution_eta']})" if inc.get("resolution_eta") else ""
                    st_lbl = f" · 🛠️ <b>решается{html.escape(eta)}</b>"
                elif inc.get("status") == "resolved":
                    st_lbl = " · ✅ <b>решена</b>"
                meta_lines.append(
                    f"📌 <b>Карточка [{html.escape(inc['incident_id'])}]:</b> {html.escape(inc['title'])} "
                    f"(<b>{inc['appeals_count']}</b> обращ. → {html.escape(inc['department'])}{st_lbl})"
                )
                causal = inc.get("evidence", {}).get("causal_link_ru")
                if causal:
                    meta_lines.append(f"🧠 <i>{html.escape(causal)}</i>")
                meta_lines.append("⬆️ <i>Поднято наверх живой ленты на сайте UniPulse.</i>")
            parts.append("\n".join(meta_lines))
    elif status_notice and status_notice not in (data.get("reply") or ""):
        parts.append(f"\n🛠️ <b>Актуальный статус:</b> {html.escape(status_notice)}")

    return "\n".join(parts)[:4000]


def _format_forced_intake_reply(data: dict) -> str:
    items = data.get("items") or []
    if len(items) >= 2:
        lines = [f"🧠 <b>Сообщение разделено на {len(items)} разные проблемы и направлено в службы:</b>"]
        total_pii = sum(int(it.get("pii_count") or 0) for it in items)
        if total_pii > 0:
            lines.append(f"🛡️ <b>Щит ПДн:</b> скрыто {total_pii} перс. данных до анализа")
        for idx, it in enumerate(items, start=1):
            lines.append(
                f"{idx}. <b>[{html.escape(str(it.get('incident_id') or ''))}]</b> "
                f"{html.escape(str(it.get('incident_title') or ''))} → "
                f"<i>{html.escape(str(it.get('department') or ''))}</i> "
                f"(<code>{html.escape(str(it.get('appeal_id') or ''))}</code>, "
                f"<b>{int(it.get('appeals_count') or 1)}</b> обращ.)"
            )
            if it.get("status_notice"):
                lines.append(f"   🛠️ {html.escape(str(it['status_notice']))}")
        lines.append("⬆️ <i>Все карточки подняты наверх ленты на сайте.</i>")
        return "\n".join(lines)

    appeal = data["appeal"]
    inc = data.get("matched_incident")
    status_notice = str(data.get("status_notice") or "").strip()
    pii_cnt = appeal.get("pii_count", 0)
    lines = [
        f"✅ <b>Сообщение о сбое принято ({html.escape(appeal['id'])})</b>",
        f"🏢 <b>Служба:</b> {html.escape(appeal['department'])}",
    ]
    if status_notice:
        lines.append(f"🛠️ <b>Уже в работе:</b> {html.escape(status_notice)}")
    if pii_cnt > 0:
        lines.append(f"🛡️ <b>Щит ПДн:</b> скрыто {pii_cnt} перс. данных до анализа")
    if inc:
        lines.append(
            f"🔗 <b>Карточка [{html.escape(inc['incident_id'])}]:</b> «{html.escape(inc['title'])}» — "
            f"теперь <b>{inc['appeals_count']}</b> обращ."
        )
        causal = inc.get("evidence", {}).get("causal_link_ru")
        if causal:
            lines.append(f"🧠 <i>{html.escape(causal)}</i>")
        lines.append("⬆️ <i>Появилось первым в списке на сайте.</i>")
    return "\n".join(lines)


@router.message(CommandStart())
async def cmd_start(message: Message, bot: Bot) -> None:
    if message.chat:
        await _ensure_chat_commands_clean(bot, message.chat.id)
    name = message.from_user.first_name if message.from_user else None
    hi = f"Привет, {html.escape(name)}!" if name else "Привет!"
    text = (
        f"<b>{hi} Я ИИ-поддержка UniPulse · ЧГУ</b>\n\n"
        "Пишите, отправляйте <b>голосовые 🎤</b> или <b>фото поломки 📸</b> прямо в чат:\n"
        "• Спросите про обстановку: <i>«Что и где сейчас не так?»</i>\n"
        "• Сообщите о проблеме — я скрою ПДн, передам службе и сам пришлю уведомление, когда её возьмут в работу и починят.\n"
        "• Хотите добавить фото к уже отправленной жалобе? Просто напишите об этом или скиньте снимок сюда.\n\n"
        "Все команды доступны в меню <b>«≡»</b> слева от поля ввода."
    )
    await message.answer(text, parse_mode="HTML", reply_markup=_main_keyboard())


@router.message(Command("menu"))
async def cmd_menu(message: Message, bot: Bot) -> None:
    if message.chat:
        await _ensure_chat_commands_clean(bot, message.chat.id)
    await message.answer(
        "<b>Меню UniPulse · ЧГУ</b>\nОткройте Mini App, сайт или выберите команду в панели <b>«≡»</b>:",
        parse_mode="HTML",
        reply_markup=_main_keyboard(),
    )


@router.message(Command("help"))
async def cmd_help(message: Message, bot: Bot) -> None:
    if message.chat:
        await _ensure_chat_commands_clean(bot, message.chat.id)
    text = (
        "<b>Помощь · UniPulse ЧГУ</b>\n\n"
        "• <b>Текст:</b> спросите про обстановку в корпусах или опишите сбой (укажите корпус и аудиторию).\n"
        "• <b>Голос 🎤:</b> можно и задать вопрос, и продиктовать жалобу.\n"
        "• <b>Фото 📸:</b> можно отправить сразу с подписью или доприкрепить к уже созданной заявке.\n"
        "• <b>Уведомления:</b> как только служба нажмёт «Решается» или «Решена», я сам напишу вам сюда.\n\n"
        "Команды: /menu · /status · /report · /new"
    )
    await message.answer(text, parse_mode="HTML")


@router.message(Command("new", "clear"))
async def cmd_new(message: Message, bot: Bot) -> None:
    if message.chat:
        await _ensure_chat_commands_clean(bot, message.chat.id)
    uid = message.from_user.id if message.from_user else 0
    USER_CHAT_HISTORY.pop(uid, None)
    USER_LAST_INCIDENT.pop(uid, None)
    USER_PENDING_PHOTO.pop(uid, None)
    await message.answer("🧹 Диалог сброшен. Напишите новый вопрос или опишите проблему.")


@router.message(Command("ask"))
async def cmd_ask(message: Message) -> None:
    raw = (message.text or "").partition(" ")[2].strip()
    uid = message.from_user.id if message.from_user else 0
    uname = message.from_user.first_name if message.from_user else None
    uhandle = message.from_user.username if message.from_user else None
    if not raw:
        await message.answer("Напишите ваш вопрос — например: <i>«Что и где сейчас не так в университете?»</i>", parse_mode="HTML")
        return
    wait_msg = await message.answer("🤖 ИИ-поддержка проверяет данные...")
    try:
        data = await _call_support_ai(uid, raw, uname, uhandle)
        await wait_msg.edit_text(_format_support_reply(data), parse_mode="HTML")
    except Exception as exc:
        await wait_msg.edit_text(f"⚠️ Не удалось получить ответ ИИ: {exc}")


@router.message(Command("appeal"))
async def cmd_appeal(message: Message) -> None:
    raw = (message.text or "").partition(" ")[2].strip()
    if not raw:
        await message.answer("Напишите текст проблемы после /appeal или просто опишите её в чате с корпусом и аудиторией.")
        return
    uid = message.from_user.id if message.from_user else None
    uname = message.from_user.first_name if message.from_user else None
    uhandle = message.from_user.username if message.from_user else None
    try:
        data = await _submit_forced_appeal(raw, uid, uhandle, uname)
        await message.answer(_format_forced_intake_reply(data), parse_mode="HTML")
    except Exception as exc:
        await message.answer(f"⚠️ Ошибка обработки обращения: {exc}")


@router.message(Command("status"))
async def cmd_status(message: Message) -> None:
    try:
        async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
            resp = await client.get(f"{API_INTERNAL_URL}/api/analysis")
            resp.raise_for_status()
            data = resp.json()
        s = data["summary"]
        top = data["incidents"][:3]
        top_lines = "\n".join(
            f"• <b>[{html.escape(c['incident_id'])}]</b> {html.escape(c['title'])} ({c['appeals_count']} обращ.)"
            for c in top
        )
        reply = (
            f"📊 <b>Пульс университета сейчас</b>\n"
            f"• Обращений: <b>{s['total_appeals']}</b> · Проблем: <b>{s['total_incidents']}</b> · "
            f"🛡️ ПДн скрыто: <b>{s['pii_total_redacted']}</b>\n\n"
            f"<b>Верхние очаги:</b>\n{top_lines}"
        )
        await message.answer(reply, parse_mode="HTML")
    except Exception as exc:
        await message.answer(f"⚠️ Сервер UniPulse временно недоступен: {exc}")


async def _send_report(target_message: Message) -> None:
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            ana_resp = await client.get(f"{API_INTERNAL_URL}/api/analysis")
            ana_resp.raise_for_status()
            ana = ana_resp.json()
            pdf_resp = await client.get(f"{API_INTERNAL_URL}/api/export/pdf")
            pdf_resp.raise_for_status()

        s = ana["summary"]
        top_lines = [
            f"{idx}. <b>{html.escape(inc['title'])}</b> — {inc['appeals_count']} обращ. → {html.escape(inc['department'])}"
            for idx, inc in enumerate(ana["incidents"][:5], start=1)
        ]
        caption = (
            f"<b>Сводка UniPulse</b> ({s['total_appeals']} обращ. → {s['total_incidents']} проблем)\n\n"
            f"<b>ТОП-5 очагов:</b>\n" + "\n".join(top_lines)
        )
        await target_message.answer(caption, parse_mode="HTML")
        pdf_file = BufferedInputFile(pdf_resp.content, filename="UniPulse_Report.pdf")
        await target_message.answer_document(pdf_file, caption="📄 Управленческий PDF-отчёт UniPulse")
    except Exception as exc:
        await target_message.answer(f"⚠️ Не удалось сформировать отчёт: {exc}")


@router.message(Command("report"))
async def cmd_report(message: Message) -> None:
    await _send_report(message)


@router.callback_query(F.data == "get_report")
async def cb_report(callback: CallbackQuery) -> None:
    await callback.answer("Формирую PDF-отчёт...")
    if callback.message:
        await _send_report(callback.message)  # type: ignore[arg-type]


@router.callback_query(F.data == "ask_overview")
async def cb_ask_overview(callback: CallbackQuery) -> None:
    await callback.answer("Спрашиваю ИИ-поддержку...")
    if not callback.message:
        return
    uid = callback.from_user.id if callback.from_user else 0
    uname = callback.from_user.first_name if callback.from_user else None
    wait_msg = await callback.message.answer("🤖 ИИ-поддержка готовит сводку...")
    try:
        data = await _call_support_ai(
            uid,
            "Кратко и по делу расскажи, что и где сейчас не так в университете: 4 главные проблемы, корпуса и службы.",
            uname,
        )
        await wait_msg.edit_text(_format_support_reply(data), parse_mode="HTML")
    except Exception as exc:
        await wait_msg.edit_text(f"⚠️ Ошибка ИИ-поддержки: {exc}")


@router.callback_query(F.data.in_(set(DEMO_EXAMPLES.keys())))
async def cb_demo_appeal(callback: CallbackQuery) -> None:
    key = callback.data or "demo_causal_305"
    sample_text = DEMO_EXAMPLES[key]
    await callback.answer("Отправляю тестовое сообщение...")
    if not callback.message:
        return
    uid = callback.from_user.id if callback.from_user else None
    uname = callback.from_user.first_name if callback.from_user else None
    uhandle = callback.from_user.username if callback.from_user else None
    await callback.message.answer(f"📨 <i>Тестовое сообщение:</i>\n«{html.escape(sample_text)}»", parse_mode="HTML")
    try:
        data = await _submit_forced_appeal(sample_text, uid, uhandle, uname)
        await callback.message.answer(
            _format_forced_intake_reply(data),
            parse_mode="HTML",
        )
    except Exception as exc:
        await callback.message.answer(f"⚠️ Ошибка связи с сервером UniPulse: {exc}")


@router.callback_query(F.data.startswith("verify:"))
async def cb_verify_resolution(callback: CallbackQuery) -> None:
    parts = (callback.data or "").split(":")
    if len(parts) < 3:
        await callback.answer("Некорректная кнопка")
        return
    action, inc_id = parts[1], parts[2]
    is_ok = action == "ok"
    uid = callback.from_user.id if callback.from_user else None
    uname = callback.from_user.first_name if callback.from_user else None
    uhandle = callback.from_user.username if callback.from_user else None
    try:
        async with httpx.AsyncClient(timeout=15.0, trust_env=False) as client:
            resp = await client.post(
                f"{API_INTERNAL_URL}/api/incidents/{inc_id}/verify",
                json={
                    "ok": is_ok,
                    "reporter_tg_id": uid,
                    "reporter_username": uhandle,
                    "reporter_name": uname,
                },
            )
            resp.raise_for_status()
    except Exception as exc:
        await callback.answer(f"Ошибка: {exc}", show_alert=True)
        return

    if is_ok:
        await callback.answer("Спасибо за подтверждение! 👍")
        if callback.message:
            await callback.message.edit_text(  # type: ignore[union-attr]
                f"👍 <b>Спасибо!</b> Вы подтвердили, что проблема <b>[{html.escape(inc_id)}]</b> действительно устранена.",
                parse_mode="HTML",
            )
    else:
        await callback.answer("Проблема возвращена в очередь службы!")
        if callback.message:
            await callback.message.edit_text(  # type: ignore[union-attr]
                f"🔄 <b>Принято!</b> Проблема <b>[{html.escape(inc_id)}]</b> возвращена в очередь службы (статус «На проверке»). Дежурные уже получили срочное уведомление.",
                parse_mode="HTML",
            )


@router.message(F.voice | F.audio)
async def handle_voice_message(message: Message, bot: Bot) -> None:
    if message.chat:
        await _ensure_chat_commands_clean(bot, message.chat.id)
    media = message.voice or message.audio
    if not media:
        return
    uid = message.from_user.id if message.from_user else 0
    uname = message.from_user.first_name if message.from_user else None
    uhandle = message.from_user.username if message.from_user else None
    wait_msg = await message.answer("🎤 Расшифровываю голосовое...")
    try:
        tg_file = await bot.get_file(media.file_id)
        buf = io.BytesIO()
        await bot.download_file(tg_file.file_path, destination=buf)  # type: ignore[arg-type]
        fname = Path(tg_file.file_path or "voice.ogg").name
        last_inc = USER_LAST_INCIDENT.get(uid)
        async with httpx.AsyncClient(timeout=90.0, trust_env=False) as client:
            resp = await client.post(
                f"{API_INTERNAL_URL}/api/appeals/voice",
                files={"audio_file": (fname, buf.getvalue(), "audio/ogg")},
                data={
                    "channel": "telegram_voice",
                    **({"reporter_tg_id": str(uid)} if uid else {}),
                    **({"reporter_username": uhandle} if uhandle else {}),
                    **({"reporter_name": uname} if uname else {}),
                    **({"last_incident_id": last_inc} if last_inc else {}),
                },
            )
            if resp.status_code != 200:
                try:
                    detail = resp.json().get("detail", f"HTTP {resp.status_code}")
                except Exception:
                    detail = f"Ошибка сервера ({resp.status_code})"
                await wait_msg.edit_text(f"⚠️ {html.escape(str(detail))}", parse_mode="HTML")
                return
            data = resp.json()

        transcript = data.get("transcript", "")
        if uid:
            hist = USER_CHAT_HISTORY.setdefault(uid, [])
            hist.append({"role": "user", "content": transcript})
            hist.append({"role": "assistant", "content": data.get("reply", "")})
            USER_CHAT_HISTORY[uid] = hist[-8:]
            inc = data.get("matched_incident")
            if inc and inc.get("incident_id"):
                USER_LAST_INCIDENT[uid] = str(inc["incident_id"])
            if data.get("intent") == "attach_photo":
                target = data.get("target_incident_id") or USER_LAST_INCIDENT.get(uid)
                if target:
                    USER_PENDING_PHOTO[uid] = str(target)

        reply = f"🎤 <i>«{html.escape(transcript)}»</i>\n\n" + _format_support_reply(data)
        await wait_msg.edit_text(reply[:4000], parse_mode="HTML")
    except Exception as exc:
        err_txt = str(exc).strip() or type(exc).__name__
        await wait_msg.edit_text(f"⚠️ Не удалось обработать голосовое ({html.escape(err_txt)}).")


@router.message(F.photo)
async def handle_photo_message(message: Message, bot: Bot) -> None:
    if message.chat:
        await _ensure_chat_commands_clean(bot, message.chat.id)
    if not message.photo:
        return
    best = message.photo[-1]
    caption = (message.caption or "").strip()
    uid = message.from_user.id if message.from_user else 0
    uname = message.from_user.first_name if message.from_user else None
    uhandle = message.from_user.username if message.from_user else None

    # Если пользователь попросил прикрепить фото к последней заявке ИЛИ прислал фото без подписи сразу после заявки — привязываем к ней!
    pending_inc = USER_PENDING_PHOTO.pop(uid, None)
    attach_target = pending_inc or (
        USER_LAST_INCIDENT.get(uid)
        if (not caption or any(k in caption.lower() for k in ("вот фото", "к заявке", "к нему", "к ней", "фото")))
        else None
    )

    wait_msg = await message.answer(
        f"📸 Прикрепляю фото к заявке [{attach_target}]..." if attach_target else "📸 Принимаю фото поломки..."
    )
    try:
        tg_file = await bot.get_file(best.file_id)
        buf = io.BytesIO()
        await bot.download_file(tg_file.file_path, destination=buf)  # type: ignore[arg-type]
        async with httpx.AsyncClient(timeout=40.0, trust_env=False) as client:
            if attach_target:
                resp = await client.post(
                    f"{API_INTERNAL_URL}/api/incidents/{attach_target}/photo",
                    files={"photo_file": ("photo.jpg", buf.getvalue(), "image/jpeg")},
                    data={
                        "caption": caption,
                        **({"reporter_tg_id": str(uid)} if uid else {}),
                        **({"reporter_username": uhandle} if uhandle else {}),
                        **({"reporter_name": uname} if uname else {}),
                    },
                )
                if resp.status_code == 200:
                    data = resp.json()
                    inc = data.get("incident", {})
                    vision_bit = (
                        f"\n👁️ <i>По фото:</i> {html.escape(data['vision_description'])}"
                        if data.get("vision_description")
                        else ""
                    )
                    reply = (
                        f"📸 <b>Фото прикреплено к заявке [{html.escape(attach_target)}]</b> «{html.escape(str(inc.get('title', '')))}»\n"
                        f"🏢 Снимок сразу отправлен в «{html.escape(str(inc.get('department', '')))}» и появился в карточке на сайте.{vision_bit}"
                    )
                    await wait_msg.edit_text(reply, parse_mode="HTML")
                    return

            resp = await client.post(
                f"{API_INTERNAL_URL}/api/appeals/photo",
                files={"photo_file": ("photo.jpg", buf.getvalue(), "image/jpeg")},
                data={
                    "caption": caption,
                    "channel": "telegram_photo",
                    **({"reporter_tg_id": str(uid)} if uid else {}),
                    **({"reporter_username": uhandle} if uhandle else {}),
                    **({"reporter_name": uname} if uname else {}),
                },
            )
            resp.raise_for_status()
            data = resp.json()

        inc = data.get("matched_incident")
        if uid and inc and inc.get("incident_id"):
            USER_LAST_INCIDENT[uid] = str(inc["incident_id"])
        vision_bit = (
            f"👁️ <i>Описание по фото:</i> {html.escape(data['vision_description'])}\n\n"
            if data.get("vision_description")
            else ""
        )
        reply = (
            f"📸 <b>Фото поломки прикреплено и отправлено службе</b>\n"
            f"{vision_bit}"
            + _format_forced_intake_reply(data)
        )
        await wait_msg.edit_text(reply, parse_mode="HTML")
    except Exception as exc:
        err_txt = str(exc).strip() or type(exc).__name__
        await wait_msg.edit_text(f"⚠️ Не удалось принять фото ({html.escape(err_txt)}).")


@router.message(F.text.startswith("/"))
async def handle_unknown_command(message: Message, bot: Bot) -> None:
    if message.chat:
        await _ensure_chat_commands_clean(bot, message.chat.id)
    await message.answer(
        "Команда не найдена. Откройте меню команд <b>«≡»</b> слева от поля ввода или напишите сообщение обычным текстом.",
        parse_mode="HTML",
    )


@router.message(F.text)
async def handle_free_text(message: Message, bot: Bot) -> None:
    if message.chat:
        await _ensure_chat_commands_clean(bot, message.chat.id)
    text = (message.text or "").strip()
    if not text:
        return
    uid = message.from_user.id if message.from_user else 0
    uname = message.from_user.first_name if message.from_user else None
    uhandle = message.from_user.username if message.from_user else None

    wait_msg = await message.answer("🤖 ...")
    try:
        data = await _call_support_ai(uid, text, uname, uhandle)
        await wait_msg.edit_text(_format_support_reply(data), parse_mode="HTML")
    except Exception as exc:
        err_txt = str(exc).strip() or type(exc).__name__
        await wait_msg.edit_text(f"⚠️ Временная задержка ответа ИИ ({html.escape(err_txt)}). Попробуйте повторить через пару секунд.")


async def _poll_student_notifications(bot: Bot) -> None:
    """Фоновая рассылка проактивных Push-уведомлений студентам при смене статуса на «Решается» / «Решена»."""
    last_id = 0
    initialized = False
    async with httpx.AsyncClient(timeout=8.0, trust_env=False) as client:
        while True:
            try:
                resp = await client.get(f"{API_INTERNAL_URL}/api/student-bot/events", params={"after": last_id})
                if resp.status_code == 200:
                    payload = resp.json()
                    latest_id = int(payload.get("latest_id", 0))
                    if not initialized:
                        last_id = latest_id
                        initialized = True
                    else:
                        for ev in payload.get("events", []):
                            last_id = max(last_id, int(ev.get("event_id", last_id)))
                            tg_ids = ev.get("tg_ids") or []
                            inc_id = str(ev.get("incident_id", ""))
                            title = str(ev.get("title", ""))
                            dept = str(ev.get("department", ""))
                            notice = str(ev.get("notice", ""))
                            ev_type = str(ev.get("event_type", ""))

                            if ev_type == "student_notify":
                                text_html = (
                                    f"🛠️ <b>Обновление по вашей заявке [{html.escape(inc_id)}]</b>\n\n"
                                    f"{html.escape(notice)}"
                                )
                                kb = None
                            elif ev_type == "student_verify":
                                text_html = (
                                    f"✅ <b>Проблема [{html.escape(inc_id)}] отмечена как решённая</b>\n"
                                    f"📌 {html.escape(title)}\n"
                                    f"🏢 Служба: {html.escape(dept)}\n\n"
                                    f"Подскажите, всё действительно заработало?"
                                )
                                kb = InlineKeyboardMarkup(
                                    inline_keyboard=[
                                        [
                                            InlineKeyboardButton(
                                                text="👍 Да, починили",
                                                callback_data=f"verify:ok:{inc_id}",
                                            ),
                                            InlineKeyboardButton(
                                                text="👎 Всё ещё не работает",
                                                callback_data=f"verify:reopen:{inc_id}",
                                            ),
                                        ]
                                    ]
                                )
                            else:
                                continue

                            for chat_id in tg_ids:
                                try:
                                    await bot.send_message(chat_id, text_html, parse_mode="HTML", reply_markup=kb)
                                except Exception as send_exc:
                                    logger.warning("Failed to push student notification to %s: %s", chat_id, send_exc)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.debug("Student notification poll hiccup: %s", exc)
            await asyncio.sleep(2.0)


async def main() -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        logger.error("TELEGRAM_BOT_TOKEN не задан в .env — бот не запущен.")
        sys.exit(1)

    dp = Dispatcher()
    dp.include_router(router)
    logger.info("UniPulse Telegram bot starting (API=%s, MINIAPP=%s)", API_INTERNAL_URL, _miniapp_url("/miniapp"))

    while True:
        bot = Bot(token=token)
        poller: asyncio.Task[None] | None = None
        try:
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
                    await bot.set_my_commands(BOT_COMMANDS, scope=sc, language_code=lang)
            await bot.set_chat_menu_button(menu_button=MenuButtonCommands())
            logger.info("Set Student Bot clean Russian commands menu (%d commands)", len(BOT_COMMANDS))
            poller = asyncio.create_task(_poll_student_notifications(bot))
            await dp.start_polling(bot)
            break
        except Exception as exc:
            logger.warning("Telegram connection error (%s). Retrying in 5s...", exc)
            await asyncio.sleep(5)
        finally:
            if poller:
                poller.cancel()
            await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
