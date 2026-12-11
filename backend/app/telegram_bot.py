"""Telegram-бот UniPulse (aiogram 3): живая ИИ-поддержка ЧГУ, приём сбоев и выделенное Mini App (/miniapp)."""

from __future__ import annotations

import asyncio
import html
import logging
import os
import re
import sys
from pathlib import Path

import httpx
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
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

# История диалога на пользователя (для контекстной ИИ-поддержки)
USER_CHAT_HISTORY: dict[int, list[dict[str, str]]] = {}

DEMO_EXAMPLES = {
    "demo_causal_305": "На паре в 3-21 корпуса на б-р Дудаева 17 не открывается UComplex и онлайн-тест! Мой тел +7 928 555-01-23",
    "demo_heat": "В 3-21 учебного корпуса на б-р Дудаева 17 совсем холодные радиаторы, студенты сидят в куртках",
}


def _miniapp_url(path: str = "/miniapp") -> str:
    return f"{PUBLIC_APP_URL}{path}"


def _main_keyboard() -> InlineKeyboardMarkup:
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
                text="🌐 Дашборд аналитика (сайт)",
                url=PUBLIC_APP_URL,
            )
        ])
    rows.append([InlineKeyboardButton(text="🤖 Спросить ИИ: что и где не так?", callback_data="ask_overview")])
    rows.append([InlineKeyboardButton(text="⚡ Тест сбоя: не открывается UComplex в 3-21", callback_data="demo_causal_305")])
    rows.append([InlineKeyboardButton(text="📄 PDF-отчёт (/report)", callback_data="get_report")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _format_markdown_to_html(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escaped)
    return escaped


async def _call_support_ai(user_id: int, text: str, user_name: str | None = None) -> dict:
    history = USER_CHAT_HISTORY.get(user_id, [])[-6:]
    async with httpx.AsyncClient(timeout=70.0) as client:
        resp = await client.post(
            f"{API_INTERNAL_URL}/api/bot/support",
            json={
                "message": text,
                "history": history,
                "channel": "telegram",
                "user_name": user_name,
            },
        )
        resp.raise_for_status()
        data = resp.json()

    hist = USER_CHAT_HISTORY.setdefault(user_id, [])
    hist.append({"role": "user", "content": text})
    hist.append({"role": "assistant", "content": data.get("reply", "")})
    USER_CHAT_HISTORY[user_id] = hist[-8:]
    return data


async def _submit_forced_appeal(text: str) -> dict:
    async with httpx.AsyncClient(timeout=25.0) as client:
        resp = await client.post(
            f"{API_INTERNAL_URL}/api/appeals/live",
            json={"text": text, "channel": "telegram"},
        )
        resp.raise_for_status()
        return resp.json()


def _format_support_reply(data: dict) -> str:
    parts = [_format_markdown_to_html(data.get("reply", ""))]
    status_notice = str(data.get("status_notice") or "").strip()

    if data.get("intent") == "incident_report":
        inc = data.get("matched_incident")
        appeal_id = data.get("created_appeal_id") or ""
        pii_cnt = int(data.get("pii_redacted_count") or 0)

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
async def cmd_start(message: Message) -> None:
    name = message.from_user.first_name if message.from_user else None
    hi = f"Привет, {html.escape(name)}!" if name else "Привет!"
    text = (
        f"<b>{hi} Я ИИ-поддержка UniPulse · ЧГУ</b>\n\n"
        "Пишите мне обычными сообщениями:\n"
        "• <b>Спросите про обстановку:</b> <i>«Что и где сейчас не так?»</i>, <i>«Что во 2 корпусе?»</i>\n"
        "• <b>Сообщите о сбое:</b> <i>«В 305 кабинете не открывается сайт»</i> — я скрою ПДн, свяжу с причиной "
        "и сразу подниму инцидент наверх ленты.\n"
        "• <b>Откройте Mini App</b> кнопкой ниже — там отдельный чат с ИИ, быстрая подача сбоя и кнопка «У меня тоже (+1)»."
    )
    await message.answer(text, parse_mode="HTML", reply_markup=_main_keyboard())


@router.message(Command("ask"))
async def cmd_ask(message: Message) -> None:
    raw = (message.text or "").partition(" ")[2].strip()
    uid = message.from_user.id if message.from_user else 0
    uname = message.from_user.first_name if message.from_user else None
    if not raw:
        await message.answer("Напишите ваш вопрос — например: <i>«Что и где сейчас не так в университете?»</i>", parse_mode="HTML")
        return
    wait_msg = await message.answer("🤖 ИИ-поддержка проверяет данные...")
    try:
        data = await _call_support_ai(uid, raw, uname)
        await wait_msg.edit_text(_format_support_reply(data), parse_mode="HTML", reply_markup=_main_keyboard())
    except Exception as exc:
        await wait_msg.edit_text(f"⚠️ Не удалось получить ответ ИИ: {exc}")


@router.message(Command("appeal"))
async def cmd_appeal(message: Message) -> None:
    raw = (message.text or "").partition(" ")[2].strip()
    if not raw:
        await message.answer("Напишите текст проблемы после /appeal или просто опишите её в чате с корпусом и аудиторией.")
        return
    try:
        data = await _submit_forced_appeal(raw)
        await message.answer(_format_forced_intake_reply(data), parse_mode="HTML", reply_markup=_main_keyboard())
    except Exception as exc:
        await message.answer(f"⚠️ Ошибка обработки обращения: {exc}")


@router.message(Command("status"))
async def cmd_status(message: Message) -> None:
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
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
        await message.answer(reply, parse_mode="HTML", reply_markup=_main_keyboard())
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
        await wait_msg.edit_text(_format_support_reply(data), parse_mode="HTML", reply_markup=_main_keyboard())
    except Exception as exc:
        await wait_msg.edit_text(f"⚠️ Ошибка ИИ-поддержки: {exc}")


@router.callback_query(F.data.in_(set(DEMO_EXAMPLES.keys())))
async def cb_demo_appeal(callback: CallbackQuery) -> None:
    key = callback.data or "demo_causal_305"
    sample_text = DEMO_EXAMPLES[key]
    await callback.answer("Отправляю тестовое сообщение...")
    if not callback.message:
        return
    await callback.message.answer(f"📨 <i>Тестовое сообщение:</i>\n«{html.escape(sample_text)}»", parse_mode="HTML")
    try:
        data = await _submit_forced_appeal(sample_text)
        await callback.message.answer(
            _format_forced_intake_reply(data),
            parse_mode="HTML",
            reply_markup=_main_keyboard(),
        )
    except Exception as exc:
        await callback.message.answer(f"⚠️ Ошибка связи с сервером UniPulse: {exc}")


@router.message(F.text)
async def handle_free_text(message: Message) -> None:
    text = (message.text or "").strip()
    if not text:
        return
    uid = message.from_user.id if message.from_user else 0
    uname = message.from_user.first_name if message.from_user else None

    wait_msg = await message.answer("🤖 ...")
    try:
        data = await _call_support_ai(uid, text, uname)
        await wait_msg.edit_text(_format_support_reply(data), parse_mode="HTML", reply_markup=_main_keyboard())
    except Exception as exc:
        await wait_msg.edit_text(f"⚠️ Не удалось связаться с ИИ-поддержкой: {exc}")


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
        try:
            if PUBLIC_APP_URL.startswith("https://"):
                await bot.set_chat_menu_button(
                    menu_button=MenuButtonWebApp(
                        text="UniPulse",
                        web_app=WebAppInfo(url=_miniapp_url("/miniapp")),
                    )
                )
                logger.info("Set Telegram WebApp Menu Button -> %s", _miniapp_url("/miniapp"))
            await dp.start_polling(bot)
            break
        except Exception as exc:
            logger.warning("Telegram connection error (%s). Retrying in 5s...", exc)
            await asyncio.sleep(5)
        finally:
            await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
