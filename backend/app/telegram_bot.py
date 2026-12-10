"""Telegram-бот UniPulse (aiogram 3): ИИ-Аналитик (ответы на вопросы), живой приём обращений, Mini App и /report PDF."""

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

# Простая история чата на пользователя (для контекстного диалога с ИИ-Аналитиком)
USER_CHAT_HISTORY: dict[int, list[dict[str, str]]] = {}
# Явный режим пользователя: auto | ask | appeal
USER_MODE: dict[int, str] = {}

QUESTION_PATTERNS = re.compile(
    r"(?i)(?:^\s*(?:что|где|какие|какой|какая|сколько|почему|зачем|когда|кто|есть\s+ли|покажи|расскажи|подскажи|назови|перечисли|сводк|анализ|статус|объясни)\b|"
    r"\b(?:что\s+и\s+где|что\s+не\s+так|что\s+случилось|что\s+сломалось|какая\s+ситуация|самое\s+срочное|итоги|проблемы\s+в\s+корпусе)\b|\?\s*$)"
)

DEMO_EXAMPLES = {
    "demo_causal_305": "На четвёртой паре в кабинете 305 не открывается сайт университета и Google! Мой тел +7 928 555-01-23",
    "demo_heat": "В 412 аудитории Главного корпуса батареи совсем ледяные, студенты сидят в куртках",
}


def _main_keyboard() -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if PUBLIC_APP_URL.startswith("https://"):
        rows.append([
            InlineKeyboardButton(
                text="📊 Открыть UniPulse (Mini App)",
                web_app=WebAppInfo(url=PUBLIC_APP_URL),
            )
        ])
        rows.append([
            InlineKeyboardButton(
                text="🤖 Открыть ИИ-Аналитика (Mini App)",
                web_app=WebAppInfo(url=f"{PUBLIC_APP_URL}/?tab=analyst"),
            )
        ])
        rows.append([InlineKeyboardButton(text="🌐 Открыть сайт в браузере", url=PUBLIC_APP_URL)])
    rows.append([InlineKeyboardButton(text="💬 Спросить ИИ в чате: что и где не так?", callback_data="ask_overview")])
    rows.append([InlineKeyboardButton(text="⚡ Тест связи: не открывается сайт в ауд. 305", callback_data="demo_causal_305")])
    rows.append([InlineKeyboardButton(text="📄 Скачать PDF-отчёт (/report)", callback_data="get_report")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _is_question(text: str) -> bool:
    return bool(QUESTION_PATTERNS.search(text.strip()))


def _format_markdown_to_html(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escaped)
    return escaped


async def _ask_ai_analyst(user_id: int, question: str) -> dict:
    history = USER_CHAT_HISTORY.get(user_id, [])[-6:]
    async with httpx.AsyncClient(timeout=70.0) as client:
        resp = await client.post(
            f"{API_INTERNAL_URL}/api/analyst/chat",
            json={"question": question, "history": history},
        )
        resp.raise_for_status()
        data = resp.json()

    hist = USER_CHAT_HISTORY.setdefault(user_id, [])
    hist.append({"role": "user", "content": question})
    hist.append({"role": "assistant", "content": data.get("answer", "")})
    USER_CHAT_HISTORY[user_id] = hist[-8:]
    return data


async def _submit_appeal_to_api(text: str) -> dict:
    async with httpx.AsyncClient(timeout=25.0) as client:
        resp = await client.post(
            f"{API_INTERNAL_URL}/api/appeals/live",
            json={"text": text, "channel": "telegram"},
        )
        resp.raise_for_status()
        return resp.json()


def _format_intake_reply(data: dict) -> str:
    appeal = data["appeal"]
    inc = data.get("matched_incident")
    created = data.get("created_new_incident", False)
    pii_cnt = appeal.get("pii_count", 0)
    conf_pct = int(round(appeal.get("classification_confidence", 0.0) * 100))

    lines = [
        f"✅ <b>Обращение принято ({html.escape(appeal['id'])})</b>",
        f"🏢 <b>Подразделение:</b> {html.escape(appeal['department'])} ({conf_pct}%)",
    ]

    loc_bits = []
    ent = appeal.get("entities", {})
    if ent.get("building"):
        loc_bits.append(ent["building"])
    if ent.get("room"):
        loc_bits.append(f"ауд. {ent['room']}")
    if loc_bits:
        lines.append(f"📍 <b>Локация:</b> {html.escape(', '.join(loc_bits))}")

    if pii_cnt > 0:
        lines.append(f"🛡️ <b>Щит ПДн:</b> автоматически скрыто {pii_cnt} перс. данных до анализа")

    if inc:
        if created:
            lines.append(
                f"\n🆕 <b>Сформирован новый инцидент [{html.escape(inc['incident_id'])}]:</b>\n"
                f"«{html.escape(inc['title'])}» ({inc['appeals_count']} обращ.)"
            )
        else:
            lines.append(
                f"\n🔗 <b>Привязано к инциденту [{html.escape(inc['incident_id'])}]:</b>\n"
                f"«{html.escape(inc['title'])}» — теперь <b>{inc['appeals_count']}</b> обращений"
            )
        causal = inc.get("evidence", {}).get("causal_link_ru")
        if causal:
            lines.append(f"🧠 <i>{html.escape(causal)}</i>")
        else:
            lines.append("<i>Связь — гипотеза ИИ, подтверждается сотрудником на дашборде.</i>")
    else:
        lines.append("\n📌 Записано как <b>единичный сигнал</b> (похожих системных проблем пока нет).")

    return "\n".join(lines)


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    if message.from_user:
        USER_MODE[message.from_user.id] = "auto"
    text = (
        "<b>UniPulse · ЧГУ им. А.А. Кадырова</b>\n\n"
        "Я работаю сразу в двух режимах:\n"
        "1. <b>🤖 ИИ-Аналитик (вопросы)</b> — спросите что угодно: <i>«Что и где не так?»</i>, "
        "<i>«Какие проблемы во 2 корпусе?»</i>, <i>«Что самое срочное?»</i> — отвечу строго по реальным данным.\n"
        "2. <b>📝 Приём обращений</b> — напишите жалобу (например, <i>«В 305 кабинете не открывается сайт»</i>), "
        "и я скрою ПДн, определю службу и свяжу её с причиной (например, сбоем интернета) на живом дашборде.\n\n"
        "Команды: /ask — задать вопрос ИИ · /appeal — подать жалобу · /status · /report"
    )
    await message.answer(text, parse_mode="HTML", reply_markup=_main_keyboard())


@router.message(Command("ask"))
async def cmd_ask(message: Message) -> None:
    raw = (message.text or "").partition(" ")[2].strip()
    uid = message.from_user.id if message.from_user else 0
    if not raw:
        USER_MODE[uid] = "ask"
        await message.answer("🤖 Режим <b>ИИ-Аналитика</b> включён. Напишите ваш вопрос — например: <i>«Что и где сейчас не так в университете?»</i>", parse_mode="HTML")
        return
    wait_msg = await message.answer("🤖 ИИ-Аналитик изучает обращения...")
    try:
        data = await _ask_ai_analyst(uid, raw)
        reply = (
            f"{_format_markdown_to_html(data['answer'])}\n\n"
            f"<i>Источник: {html.escape(data.get('provider_used', 'AI'))}</i>"
        )
        await wait_msg.edit_text(reply[:4000], parse_mode="HTML", reply_markup=_main_keyboard())
    except Exception as exc:
        await wait_msg.edit_text(f"⚠️ Не удалось получить ответ ИИ: {exc}")


@router.message(Command("appeal"))
async def cmd_appeal(message: Message) -> None:
    raw = (message.text or "").partition(" ")[2].strip()
    uid = message.from_user.id if message.from_user else 0
    if not raw:
        USER_MODE[uid] = "appeal"
        await message.answer("📝 Режим <b>приёма обращений</b> включён. Напишите текст проблемы — я скрою ПДн и добавлю её на дашборд.", parse_mode="HTML")
        return
    try:
        data = await _submit_appeal_to_api(raw)
        await message.answer(_format_intake_reply(data), parse_mode="HTML", reply_markup=_main_keyboard())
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
        reply = (
            f"📊 <b>Текущий пульс UniPulse</b>\n"
            f"Набор: <code>{html.escape(data['dataset_name'])}</code>\n"
            f"• Обращений: <b>{s['total_appeals']}</b>\n"
            f"• Групп проблем: <b>{s['total_incidents']}</b> (системных: {s['systemic_incidents']})\n"
            f"• Крупнейший очаг: <b>{s['largest_incident_size']}</b> сигналов\n"
            f"• 🛡️ Скрыто ПДн: <b>{s['pii_total_redacted']}</b>"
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
            f"<b>ТОП-5 приоритетных очагов:</b>\n" + "\n".join(top_lines)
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
    await callback.answer("Спрашиваю ИИ-Аналитика...")
    if not callback.message:
        return
    uid = callback.from_user.id if callback.from_user else 0
    wait_msg = await callback.message.answer("🤖 ИИ-Аналитик готовит сводку: что и где сейчас не так...")
    try:
        data = await _ask_ai_analyst(
            uid,
            "Кратко и чётко расскажи, что и где сейчас не так в университете: назови 4 самые важные проблемы, корпуса/аудитории и ответственные службы.",
        )
        reply = (
            f"{_format_markdown_to_html(data['answer'])}\n\n"
            f"<i>Источник: {html.escape(data.get('provider_used', 'AI'))} · "
            f"Вы можете задать любой уточняющий вопрос прямо в чат.</i>"
        )
        await wait_msg.edit_text(reply[:4000], parse_mode="HTML", reply_markup=_main_keyboard())
    except Exception as exc:
        await wait_msg.edit_text(f"⚠️ Ошибка ИИ-Аналитика: {exc}")


@router.callback_query(F.data.in_(set(DEMO_EXAMPLES.keys())))
async def cb_demo_appeal(callback: CallbackQuery) -> None:
    key = callback.data or "demo_causal_305"
    sample_text = DEMO_EXAMPLES[key]
    await callback.answer("Отправляю тестовое обращение...")
    if not callback.message:
        return
    await callback.message.answer(f"📨 <i>Тестовое обращение:</i>\n«{html.escape(sample_text)}»", parse_mode="HTML")
    try:
        data = await _submit_appeal_to_api(sample_text)
        await callback.message.answer(
            _format_intake_reply(data),
            parse_mode="HTML",
            reply_markup=_main_keyboard(),
        )
    except Exception as exc:
        await callback.message.answer(f"⚠️ Ошибка связи с сервером UniPulse: {exc}")


@router.message(F.text)
async def handle_free_text(message: Message) -> None:
    text = (message.text or "").strip()
    if len(text) < 3:
        await message.answer("Напишите вопрос к ИИ (например: «Что и где не так?») или текст обращения.")
        return

    uid = message.from_user.id if message.from_user else 0
    mode = USER_MODE.get(uid, "auto")
    treat_as_question = (mode == "ask") or (mode == "auto" and _is_question(text))

    if treat_as_question:
        wait_msg = await message.answer("🤖 ИИ-Аналитик проверяет данные...")
        try:
            data = await _ask_ai_analyst(uid, text)
            reply = (
                f"{_format_markdown_to_html(data['answer'])}\n\n"
                f"<i>{html.escape(data.get('provider_used', 'AI'))} · "
                f"Чтобы отправить жалобу, напишите её как факт или через /appeal</i>"
            )
            await wait_msg.edit_text(reply[:4000], parse_mode="HTML", reply_markup=_main_keyboard())
        except Exception as exc:
            await wait_msg.edit_text(f"⚠️ Ошибка ИИ-Аналитика: {exc}")
    else:
        try:
            data = await _submit_appeal_to_api(text)
            await message.answer(
                _format_intake_reply(data),
                parse_mode="HTML",
                reply_markup=_main_keyboard(),
            )
        except Exception as exc:
            await message.answer(f"⚠️ Ошибка обработки обращения: {exc}")


async def main() -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        logger.error("TELEGRAM_BOT_TOKEN не задан в .env — бот не запущен.")
        sys.exit(1)

    bot = Bot(token=token)
    if PUBLIC_APP_URL.startswith("https://"):
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="UniPulse",
                    web_app=WebAppInfo(url=PUBLIC_APP_URL),
                )
            )
            logger.info("Set Telegram WebApp Menu Button -> %s", PUBLIC_APP_URL)
        except Exception as exc:
            logger.warning("Could not set WebApp menu button: %s", exc)
    dp = Dispatcher()
    dp.include_router(router)
    logger.info("UniPulse Telegram bot started (API=%s, PUBLIC=%s)", API_INTERNAL_URL, PUBLIC_APP_URL)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
