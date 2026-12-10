"""Telegram-бот UniPulse (aiogram 3): живой приём обращений, сводка /report с PDF и кнопка дашборда."""

from __future__ import annotations

import asyncio
import logging
import os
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

DEMO_EXAMPLES = {
    "demo_305": "На четвёртой паре в кабинете 305 снова пропал интернет и не открывается UComplex! Мой тел +7 928 555-01-23",
    "demo_heat": "В 412 аудитории Главного корпуса батареи совсем ледяные, студенты сидят в куртках",
    "demo_turnstile": "На входе в Главный корпус сломаны три турникета, огромная очередь перед первой парой",
}


def _main_keyboard() -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if PUBLIC_APP_URL.startswith("https://"):
        rows.append([
            InlineKeyboardButton(
                text="📊 Открыть UniPulse внутри Telegram",
                web_app=WebAppInfo(url=PUBLIC_APP_URL),
            )
        ])
        rows.append([InlineKeyboardButton(text="🌐 Открыть сайт в браузере", url=PUBLIC_APP_URL)])
    rows.append([InlineKeyboardButton(text="⚡ Тест: сбой сети в ауд. 305 (+ПДн)", callback_data="demo_305")])
    rows.append([InlineKeyboardButton(text="❄️ Тест: холод в ауд. 412", callback_data="demo_heat")])
    rows.append([InlineKeyboardButton(text="📄 Получить PDF-отчёт (/report)", callback_data="get_report")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _submit_appeal_to_api(text: str) -> dict:
    async with httpx.AsyncClient(timeout=20.0) as client:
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
        f"✅ <b>Обращение принято ({appeal['id']})</b>",
        f"🏢 <b>Подразделение:</b> {appeal['department']} ({conf_pct}%)",
        f"🏷 <b>Категория:</b> {appeal['category']}",
    ]

    loc_bits = []
    ent = appeal.get("entities", {})
    if ent.get("building"):
        loc_bits.append(ent["building"])
    if ent.get("room"):
        loc_bits.append(f"ауд. {ent['room']}")
    if loc_bits:
        lines.append(f"📍 <b>Локация (извлечена):</b> {', '.join(loc_bits)}")

    if pii_cnt > 0:
        lines.append(f"🛡️ <b>Щит ПДн:</b> автоматически скрыто {pii_cnt} перс. данных до анализа")
    else:
        lines.append("🛡️ <b>Щит ПДн:</b> персональные данные не обнаружены")

    if inc:
        if created:
            lines.append(
                f"\n🆕 <b>Сформирован новый инцидент [{inc['incident_id']}]:</b>\n"
                f"«{inc['title']}» ({inc['appeals_count']} связанных обращений)"
            )
        else:
            lines.append(
                f"\n🔗 <b>Привязано к инциденту [{inc['incident_id']}]:</b>\n"
                f"«{inc['title']}» — теперь <b>{inc['appeals_count']}</b> сигналов!"
            )
        lines.append("<i>Важно: связь — гипотеза ИИ, подтверждается сотрудником на дашборде.</i>")
    else:
        lines.append("\n📌 Записано как <b>единичный сигнал</b> (похожих массовых проблем пока нет).")

    lines.append(f"\n🌐 Дашборд обновлён в реальном времени.")
    return "\n".join(lines)


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    text = (
        "👋 <b>UniPulse — Цифровой пульс университета (ЧГУ им. А.А. Кадырова)</b>\n\n"
        "Напишите любое обращение или проблему в свободной форме — например:\n"
        "<i>«В 305-й аудитории снова не работает интернет»</i>\n\n"
        "Я автоматически:\n"
        "1. 🛡️ Скрою персональные данные (ФИО, телефоны, email)\n"
        "2. 🏢 Определю ответственное подразделение и локацию\n"
        "3. 🔗 Свяжу с похожими сигналами на живом дашборде\n\n"
        "Команды: /report — PDF-отчёт и пульс · /status — сводка"
    )
    await message.answer(text, parse_mode="HTML", reply_markup=_main_keyboard())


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
            f"Набор данных: <code>{data['dataset_name']}</code>\n"
            f"• Обращений: <b>{s['total_appeals']}</b>\n"
            f"• Выявлено групп проблем: <b>{s['total_incidents']}</b> (системных: {s['systemic_incidents']})\n"
            f"• Крупнейший инцидент: <b>{s['largest_incident_size']}</b> сигналов\n"
            f"• 🛡️ Скрыто ПДн: <b>{s['pii_total_redacted']}</b>\n"
            f"• ⚙️ Режим ИИ: <code>{s['llm_mode_used']}</code>"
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
        top_lines = []
        for idx, inc in enumerate(ana["incidents"][:5], start=1):
            top_lines.append(
                f"{idx}. <b>{inc['title']}</b> — {inc['appeals_count']} обращ. → {inc['department']}"
            )
        caption = (
            f"🫀 <b>Сводка UniPulse</b> ({s['total_appeals']} обращ. → {s['total_incidents']} проблем)\n\n"
            f"<b>ТОП-5 приоритетных инцидентов:</b>\n" + "\n".join(top_lines)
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


@router.callback_query(F.data.in_(set(DEMO_EXAMPLES.keys())))
async def cb_demo_appeal(callback: CallbackQuery) -> None:
    key = callback.data or "demo_305"
    sample_text = DEMO_EXAMPLES[key]
    await callback.answer("Отправляю тестовое обращение...")
    if not callback.message:
        return
    await callback.message.answer(f"📨 <i>Тестовое обращение:</i>\n«{sample_text}»", parse_mode="HTML")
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
    if len(text) < 4:
        await message.answer("Пожалуйста, опишите проблему чуть подробнее (от 4 символов).")
        return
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
