"""Экспорт результатов анализа в CSV (для Excel), JSON и кириллический PDF-отчёт для руководства."""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import AnalysisResult, IncidentCard, OfficialMemoResponse

FONT_REGULAR = "UniPulseSans"
FONT_BOLD = "UniPulseSansBold"
_FONTS_REGISTERED = False


def _ensure_cyrillic_fonts() -> None:
    global _FONTS_REGISTERED
    if _FONTS_REGISTERED:
        return
    candidates_reg = [
        Path(r"C:\Windows\Fonts\arial.ttf"),
        Path(r"C:\Windows\Fonts\calibri.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    candidates_bold = [
        Path(r"C:\Windows\Fonts\arialbd.ttf"),
        Path(r"C:\Windows\Fonts\calibrib.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    reg_path = next((p for p in candidates_reg if p.exists()), None)
    bold_path = next((p for p in candidates_bold if p.exists()), reg_path)
    if reg_path is not None:
        pdfmetrics.registerFont(TTFont(FONT_REGULAR, str(reg_path)))
        pdfmetrics.registerFont(TTFont(FONT_BOLD, str(bold_path)))
        _FONTS_REGISTERED = True


def export_incidents_csv(result: AnalysisResult) -> bytes:
    """Возвращает UTF-8-SIG CSV карточек проблем (открывается в русском Excel без кракозябр)."""
    buf = io.StringIO()
    fields = [
        "incident_id",
        "scope",
        "severity",
        "priority_score",
        "status",
        "title",
        "department",
        "category",
        "building",
        "room",
        "appeals_count",
        "date_first",
        "date_last",
        "confidence",
        "appeal_ids",
        "summary",
        "recommended_action",
        "next_step",
        "evidence_explanation",
        "operator_note",
    ]
    writer = csv.DictWriter(buf, fieldnames=fields, delimiter=";")
    writer.writeheader()
    for c in result.incidents:
        writer.writerow(
            {
                "incident_id": c.incident_id,
                "scope": c.scope,
                "severity": c.severity,
                "priority_score": c.priority_score,
                "status": c.status,
                "title": c.title,
                "department": c.department,
                "category": c.category,
                "building": c.building or "",
                "room": c.room or "",
                "appeals_count": c.appeals_count,
                "date_first": c.date_first,
                "date_last": c.date_last,
                "confidence": c.confidence,
                "appeal_ids": ", ".join(c.appeal_ids),
                "summary": c.summary,
                "recommended_action": c.recommended_action,
                "next_step": c.next_step,
                "evidence_explanation": c.evidence.explanation_ru,
                "operator_note": c.operator_note,
            }
        )
    return buf.getvalue().encode("utf-8-sig")


def export_result_json(result: AnalysisResult) -> bytes:
    return result.model_dump_json(indent=2).encode("utf-8")


def _esc(text: str) -> str:
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _format_action_html(text: str) -> str:
    """Разбивает нумерованные шаги «1) ... 2) ...» / «1. ... 2. ...» на отдельные строки для PDF."""
    clean = (text or "").strip().replace("\r\n", "\n")
    clean = re.sub(r"(?:^|\s)(\d{1,2})\)\s+", lambda m: f"\n{m.group(1)}) ", clean)
    clean = re.sub(
        r"(^|[.!?]\s+)(\d{1,2})\.\s+(?=[А-ЯЁA-Z])",
        lambda m: f"{m.group(1)}\n{m.group(2)}. ",
        clean,
    )
    lines = [line.strip() for line in clean.split("\n") if line.strip()]
    return "<br/>".join(_esc(line) for line in lines)


def export_executive_pdf(result: AnalysisResult) -> bytes:
    """Формирует управленческий PDF-отчёт «Цифровой пульс университета» в стиле кейса."""
    _ensure_cyrillic_fonts()
    font_r = FONT_REGULAR if _FONTS_REGISTERED else "Helvetica"
    font_b = FONT_BOLD if _FONTS_REGISTERED else "Helvetica-Bold"

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title="UniPulse — Управленческий отчёт",
    )

    styles = getSampleStyleSheet()
    st_title = ParagraphStyle("UPTitle", parent=styles["Normal"], fontName=font_b, fontSize=17, leading=21, textColor=colors.white)
    st_sub = ParagraphStyle("UPSub", parent=styles["Normal"], fontName=font_r, fontSize=9.5, leading=13, textColor=colors.HexColor("#B7E4DB"))
    st_h2 = ParagraphStyle("UPH2", parent=styles["Normal"], fontName=font_b, fontSize=12.5, leading=16, textColor=colors.HexColor("#0B2229"), spaceBefore=8, spaceAfter=4)
    st_body = ParagraphStyle("UPBody", parent=styles["Normal"], fontName=font_r, fontSize=9.2, leading=13, textColor=colors.HexColor("#1E293B"))
    st_small = ParagraphStyle("UPSmall", parent=styles["Normal"], fontName=font_r, fontSize=8.2, leading=11.5, textColor=colors.HexColor("#475569"))
    st_card_title = ParagraphStyle("UPCardTitle", parent=styles["Normal"], fontName=font_b, fontSize=10.5, leading=14, textColor=colors.HexColor("#0B2229"))

    story = []

    # Шапка в фирменном тёмно-бирюзовом цвете UniPulse
    header_tbl = Table(
        [
            [Paragraph("UniPulse — Цифровой пульс университета", st_title)],
            [
                Paragraph(
                    f"Управленческая сводка по обращениям · Набор: {_esc(result.dataset_name)} · "
                    f"ЧГУ им. А.А. Кадырова / NeuroVision Lab",
                    st_sub,
                )
            ],
        ],
        colWidths=[178 * mm],
    )
    header_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#0B2229")),
                ("TOPPADDING", (0, 0), (-1, 0), 10),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
            ]
        )
    )
    story.append(header_tbl)
    story.append(Spacer(1, 5 * mm))

    # KPI-блок
    s = result.summary
    kpi_tbl = Table(
        [
            [
                Paragraph(f"<b>{s.total_appeals}</b><br/>Обращений", st_body),
                Paragraph(f"<b>{s.total_incidents}</b><br/>Групп проблем", st_body),
                Paragraph(f"<b>{s.largest_incident_size}</b><br/>Макс. инцидент", st_body),
                Paragraph(f"<b>{s.pii_total_redacted}</b><br/>Скрыто ПДн", st_body),
                Paragraph(f"<b>{s.processing_seconds} с</b><br/>вместо ~{s.manual_estimate_minutes} мин", st_body),
            ]
        ],
        colWidths=[35.6 * mm] * 5,
    )
    kpi_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#E7F3F0")),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#99D5C9")),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#B8E2DA")),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(kpi_tbl)
    story.append(Spacer(1, 3 * mm))
    story.append(
        Paragraph(
            "Важно: выявленные связи между обращениями являются ИИ-гипотезой и требуют подтверждения ответственным подразделением. Все персональные данные автоматически замаскированы до анализа.",
            st_small,
        )
    )
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("Приоритетные карточки проблем", st_h2))

    sev_ru = {"critical": "КРИТИЧЕСКИЙ", "high": "ВЫСОКИЙ", "medium": "СРЕДНИЙ", "low": "НИЗКИЙ"}
    status_ru = {
        "new": "На проверке",
        "confirmed": "Подтверждено",
        "routed": "Передано в службу",
        "in_progress": "Решается",
        "resolved": "Решена",
        "rejected": "Отклонено",
    }

    for c in result.incidents[:20]:
        loc = ", ".join(x for x in (c.building, f"ауд. {c.room}" if c.room else None) if x) or "Не указана / весь вуз"
        ids_preview = ", ".join(c.appeal_ids[:8]) + (f" (+ ещё {len(c.appeal_ids) - 8})" if len(c.appeal_ids) > 8 else "")
        rows = [
            [
                Paragraph(
                    f"[{_esc(c.incident_id)}] {_esc(c.title)} "
                    f"<font color='#0F766E'>({c.appeals_count} обращ. · {sev_ru.get(c.severity, c.severity)})</font>",
                    st_card_title,
                )
            ],
            [
                Paragraph(
                    f"<b>Подразделение:</b> {_esc(c.department)} · <b>Статус:</b> {status_ru.get(c.status, c.status)} · "
                    f"<b>Локация:</b> {_esc(loc)} · <b>Период:</b> {c.date_first}–{c.date_last}",
                    st_small,
                )
            ],
            [Paragraph(f"<b>Суть:</b> {_esc(c.summary)}", st_body)],
            [Paragraph(f"<b>Почему объединено:</b> {_esc(c.evidence.explanation_ru)}", st_small)],
            *(
                [[Paragraph(f"<b>Суд над проблемой:</b> {_esc(c.tribunal.judge_ru)}", st_small)]]
                if c.tribunal and c.tribunal.judge_ru
                else []
            ),
            [
                Paragraph(
                    f"<b>Следующий шаг:</b><br/>{_format_action_html(c.recommended_action)}",
                    st_body,
                )
            ],
            [Paragraph(f"<b>Исходные ID:</b> {_esc(ids_preview)}", st_small)],
        ]
        card_tbl = Table(rows, colWidths=[178 * mm])
        card_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                    ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#CBD5E1")),
                    ("LINEABOVE", (0, 0), (-1, 0), 2.2, colors.HexColor("#0F766E")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(card_tbl)
        story.append(Spacer(1, 3.5 * mm))

    doc.build(story)
    return buf.getvalue()


def export_official_memo_pdf(memo: OfficialMemoResponse, card: IncidentCard) -> bytes:
    """Генерирует официальную кириллическую PDF-форму «Служебная записка проректору ЧГУ»."""
    _ensure_cyrillic_fonts()
    reg_font = FONT_REGULAR if _FONTS_REGISTERED else "Helvetica"
    bold_font = FONT_BOLD if _FONTS_REGISTERED else "Helvetica-Bold"

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=22 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=f"Служебная записка {memo.memo_number}",
    )

    styles = getSampleStyleSheet()
    st_addr = ParagraphStyle(
        "MemoAddr",
        parent=styles["Normal"],
        fontName=reg_font,
        fontSize=10,
        leading=13.5,
        textColor=colors.HexColor("#0F172A"),
    )
    st_title = ParagraphStyle(
        "MemoTitle",
        parent=styles["Heading1"],
        fontName=bold_font,
        fontSize=14,
        leading=18,
        alignment=1,
        textColor=colors.HexColor("#071A20"),
        spaceBefore=12,
        spaceAfter=4,
    )
    st_meta = ParagraphStyle(
        "MemoMeta",
        parent=styles["Normal"],
        fontName=reg_font,
        fontSize=9.5,
        leading=13,
        alignment=1,
        textColor=colors.HexColor("#475569"),
        spaceAfter=12,
    )
    st_body = ParagraphStyle(
        "MemoBody",
        parent=styles["Normal"],
        fontName=reg_font,
        fontSize=10.5,
        leading=15,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=7,
    )
    st_small = ParagraphStyle(
        "MemoSmall",
        parent=styles["Normal"],
        fontName=reg_font,
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#475569"),
    )

    story = []

    # Шапка адресата справа (классический российский стандарт служебной записки)
    addr_html = (
        f"<b>{_esc(memo.addressee)}</b><br/>"
        f"ФГБОУ ВО «Чеченский государственный университет<br/>им. А.А. Кадырова»<br/><br/>"
        f"От: {_esc(memo.from_unit)}"
    )
    header_tbl = Table([[Paragraph("", st_addr), Paragraph(addr_html, st_addr)]], colWidths=[72 * mm, 98 * mm])
    header_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(header_tbl)
    story.append(Spacer(1, 6 * mm))

    story.append(Paragraph("СЛУЖЕБНАЯ ЗАПИСКА", st_title))
    story.append(Paragraph(f"№ {_esc(memo.memo_number)} от {_esc(memo.date)} · Тема: {_esc(memo.subject)}", st_meta))

    for para in memo.body.split("\n\n"):
        clean = para.strip()
        if not clean:
            continue
        story.append(Paragraph(_esc(clean).replace("\n", "<br/>"), st_body))

    # Таблица фактологической сводки
    loc = ", ".join(x for x in (card.building, f"ауд. {card.room}" if card.room else None) if x) or "Весь университет"
    ids_text = ", ".join(memo.cited_ids[:25]) + (f" и ещё {len(memo.cited_ids) - 25}" if len(memo.cited_ids) > 25 else "")
    fact_rows = [
        [Paragraph("<b>Инцидент / Приоритет</b>", st_small), Paragraph(f"{_esc(card.incident_id)} · {_esc(card.severity)} ({card.appeals_count} обращ.)", st_small)],
        [Paragraph("<b>Ответственная служба</b>", st_small), Paragraph(f"{_esc(memo.department)} (SLA: {memo.sla_hours} ч)", st_small)],
        [Paragraph("<b>Локация и период</b>", st_small), Paragraph(f"{_esc(loc)} · {_esc(card.date_first)} — {_esc(card.date_last)}", st_small)],
        [Paragraph("<b>Подтверждённые ID</b>", st_small), Paragraph(_esc(ids_text), st_small)],
    ]
    fact_tbl = Table(fact_rows, colWidths=[48 * mm, 122 * mm])
    fact_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(Spacer(1, 3 * mm))
    story.append(fact_tbl)
    story.append(Spacer(1, 8 * mm))

    sig_tbl = Table(
        [
            [
                Paragraph("Сформировано системой мониторинга <b>UniPulse · ЧГУ</b><br/><i>Персональные данные обезличены (152-ФЗ).</i>", st_small),
                Paragraph("Руководитель дежурной смены / службы<br/><br/>___________________ / ___________________", st_small),
            ]
        ],
        colWidths=[88 * mm, 82 * mm],
    )
    story.append(sig_tbl)

    doc.build(story)
    return buf.getvalue()
