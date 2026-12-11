"""Генератор флагманской презентации UniPulse (12 слайдов, 16:9) для защиты на хакатоне ЧГУ / NeuroVision Lab."""

from __future__ import annotations

from pathlib import Path
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = PROJECT_ROOT / "docs"
SHOTS_DIR = DOCS_DIR / "screenshots"
OUT_PPTX = DOCS_DIR / "UniPulse_Presentation.pptx"

TOTAL_SLIDES = 12

# Фирменная палитра UniPulse (Swiss-Telemetry: Deep Petrol + Signal Mint + Warm Paper)
PETROL_DARK = RGBColor(0x07, 0x1A, 0x20)
PETROL = RGBColor(0x0B, 0x22, 0x29)
PETROL_CARD = RGBColor(0x11, 0x30, 0x3A)
PETROL_LINE = RGBColor(0x1E, 0x4E, 0x5B)
PAPER = RGBColor(0xF5, 0xF9, 0xF8)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
MINT_SOFT = RGBColor(0xE1, 0xF3, 0xEF)
MINT_BRIGHT = RGBColor(0x5E, 0xEA, 0xD4)
TEAL = RGBColor(0x0D, 0x7A, 0x6F)
INK = RGBColor(0x0D, 0x1B, 0x22)
INK_MUTED = RGBColor(0x47, 0x5A, 0x63)
INK_LIGHT = RGBColor(0xC6, 0xDF, 0xDA)
BORDER = RGBColor(0xCE, 0xDF, 0xDC)
AMBER_TXT = RGBColor(0x92, 0x40, 0x0E)
CORAL = RGBColor(0xC0, 0x39, 0x2B)

FONT = "Segoe UI"
FONT_MONO = "Consolas"


def set_bg(slide, color: RGBColor) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def add_box(
    slide,
    x: float,
    y: float,
    w: float,
    h: float,
    fill_color: RGBColor,
    line_color: RGBColor | None = None,
    line_width: float = 1.0,
    rounded: bool = True,
    radius: float = 0.04,
):
    stype = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(stype, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.shadow.inherit = False
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    if line_color is not None:
        shape.line.color.rgb = line_color
        shape.line.width = Pt(line_width)
    else:
        shape.line.fill.background()
    if rounded and shape.adjustments:
        shape.adjustments[0] = radius
    return shape


def add_accent_bar(slide, x: float, y: float, w: float, h: float, color: RGBColor) -> None:
    add_box(slide, x, y, w, h, color, rounded=False)


def add_text(
    slide,
    x: float,
    y: float,
    w: float,
    h: float,
    text: str,
    size: float = 14,
    bold: bool = False,
    color: RGBColor = INK,
    align: PP_ALIGN = PP_ALIGN.LEFT,
    valign: MSO_ANCHOR = MSO_ANCHOR.TOP,
    font_name: str = FONT,
    line_spacing: float | None = None,
):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0.04)
    tf.margin_right = Inches(0.04)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    lines = text.split("\n")
    for idx, line in enumerate(lines):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align
        if line_spacing is not None:
            p.line_spacing = line_spacing
        run = p.add_run()
        run.text = line
        run.font.name = font_name
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
    return tb


def add_pill(
    slide,
    x: float,
    y: float,
    w: float,
    h: float,
    text: str,
    bg: RGBColor,
    fg: RGBColor,
    size: float = 9.5,
    line_color: RGBColor | None = None,
    mono: bool = False,
) -> None:
    add_box(slide, x, y, w, h, bg, line_color=line_color, rounded=True, radius=0.45)
    add_text(
        slide, x, y, w, h, text,
        size=size, bold=True, color=fg,
        align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE,
        font_name=FONT_MONO if mono else FONT,
    )


def add_picture_fit(
    slide,
    img_path: Path,
    box_x: float,
    box_y: float,
    box_w: float,
    box_h: float,
    frame_bg: RGBColor | None = WHITE,
    frame_border: RGBColor | None = BORDER,
    pad: float = 0.06,
    browser_bar: bool = False,
    bar_title: str = "",
    dark_frame: bool = False,
    radius: float = 0.03,
) -> None:
    """Вписывает скриншот в прямоугольник строго без искажения пропорций и без выхода за границы."""
    if frame_bg is not None:
        add_box(slide, box_x, box_y, box_w, box_h, frame_bg, line_color=frame_border, line_width=1.1, rounded=True, radius=radius)

    top_offset = 0.0
    if browser_bar:
        bar_h = 0.28
        bar_bg = PETROL_CARD if dark_frame else RGBColor(0xEA, 0xF1, 0xEF)
        add_box(slide, box_x + 0.03, box_y + 0.03, box_w - 0.06, bar_h, bar_bg, rounded=False)
        dot_colors = [RGBColor(0xEF, 0x64, 0x61), RGBColor(0xF5, 0xB7, 0x4E), RGBColor(0x34, 0xD3, 0x99)]
        for i, dc in enumerate(dot_colors):
            d = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(box_x + 0.14 + i * 0.14), Inches(box_y + 0.12), Inches(0.085), Inches(0.085))
            d.shadow.inherit = False
            d.fill.solid()
            d.fill.fore_color.rgb = dc
            d.line.fill.background()
        if bar_title:
            add_text(
                slide, box_x + 0.60, box_y + 0.04, box_w - 0.72, 0.24, bar_title,
                size=8.8, color=INK_LIGHT if dark_frame else INK_MUTED, font_name=FONT_MONO, valign=MSO_ANCHOR.MIDDLE,
            )
        top_offset = bar_h + 0.03

    if not img_path.exists():
        add_text(slide, box_x + 0.2, box_y + box_h * 0.4, box_w - 0.4, 0.6, img_path.name, size=12, color=INK_MUTED, align=PP_ALIGN.CENTER)
        return

    with Image.open(img_path) as im:
        iw, ih = im.size
    avail_w = box_w - pad * 2
    avail_h = box_h - pad * 2 - top_offset
    aspect = iw / ih
    if avail_w / avail_h > aspect:
        pic_h = avail_h
        pic_w = pic_h * aspect
    else:
        pic_w = avail_w
        pic_h = pic_w / aspect
    px = box_x + (box_w - pic_w) / 2
    py = box_y + top_offset + pad + (avail_h - pic_h) / 2
    slide.shapes.add_picture(str(img_path), Inches(px), Inches(py), width=Inches(pic_w), height=Inches(pic_h))


def add_ecg_line(slide, x: float, y: float, w: float, color: RGBColor = MINT_BRIGHT) -> None:
    """Рисует минималистичную линию пульса (фирменный знак UniPulse)."""
    pts = [
        (0.00, 0.0), (0.28, 0.0), (0.34, -0.11), (0.39, 0.14),
        (0.45, -0.25), (0.51, 0.19), (0.56, 0.0), (0.72, 0.0),
        (0.76, -0.08), (0.80, 0.06), (0.84, 0.0), (1.00, 0.0),
    ]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        conn = slide.shapes.add_connector(1, Inches(x + x1 * w), Inches(y + y1), Inches(x + x2 * w), Inches(y + y2))
        conn.shadow.inherit = False
        conn.line.color.rgb = color
        conn.line.width = Pt(2.0)


def add_header(slide, kicker: str, title: str, dark: bool = False) -> None:
    """Строгий однострочный заголовок слайда (гарантированно без переноса и наездов)."""
    k_col = MINT_BRIGHT if dark else TEAL
    t_col = WHITE if dark else PETROL
    add_accent_bar(slide, 0.6, 0.42, 0.40, 0.055, k_col)
    add_text(slide, 1.10, 0.32, 10.5, 0.26, kicker.upper(), size=10, bold=True, color=k_col, font_name=FONT_MONO)
    add_text(slide, 0.6, 0.64, 12.15, 0.56, title, size=23, bold=True, color=t_col)


def add_footer(slide, slide_num: int, dark: bool = False) -> None:
    col = RGBColor(0x88, 0xAE, 0xA8) if dark else INK_MUTED
    line_col = PETROL_LINE if dark else BORDER
    add_accent_bar(slide, 0.6, 6.94, 12.13, 0.015, line_col)
    add_text(
        slide, 0.6, 7.00, 9.5, 0.34,
        "UniPulse · Цифровой пульс ЧГУ им. А.А. Кадырова · NeuroVision Lab · 10–12 декабря 2026",
        size=9.5, color=col,
    )
    add_text(
        slide, 11.4, 7.00, 1.33, 0.34,
        f"{slide_num:02d} / {TOTAL_SLIDES:02d}",
        size=10, bold=True, color=MINT_BRIGHT if dark else TEAL, align=PP_ALIGN.RIGHT, font_name=FONT_MONO,
    )


def add_notes(slide, text: str) -> None:
    slide.notes_slide.notes_text_frame.text = text


def _prepare_cropped_split_shot() -> Path:
    """Обрезает лишнее верхнее поле ввода на скриншоте модалки, чтобы фокус был на результате разделения 2 проблем."""
    src = SHOTS_DIR / "slide_split_modal.png"
    dst = SHOTS_DIR / "slide_split_focus.png"
    if src.exists():
        with Image.open(src) as im:
            w, h = im.size
            # Оставляем шапку модалки + нижний зелёный блок с 2 разделёнными проблемами (убираем пустую середину)
            top = im.crop((0, 0, w, int(h * 0.16)))
            bot = im.crop((0, int(h * 0.50), w, h))
            combined = Image.new("RGB", (w, top.height + bot.height), (255, 255, 255))
            combined.paste(top, (0, 0))
            combined.paste(bot, (0, top.height))
            combined.save(dst)
        return dst
    return src


def build(out_path: Path = OUT_PPTX) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    split_focus_img = _prepare_cropped_split_shot()

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # =========================================================================
    # СЛАЙД 1: ТИТУЛЬНЫЙ (Dark Petrol + живое превью дашборда + 3 KPI)
    # =========================================================================
    s1 = prs.slides.add_slide(blank)
    set_bg(s1, PETROL_DARK)
    for rad, col in [(2.6, RGBColor(0x0E, 0x2F, 0x38)), (1.9, RGBColor(0x14, 0x41, 0x4E))]:
        ov = s1.shapes.add_shape(MSO_SHAPE.OVAL, Inches(11.3 - rad), Inches(1.4 - rad), Inches(rad * 2), Inches(rad * 2))
        ov.shadow.inherit = False
        ov.fill.background()
        ov.line.color.rgb = col
        ov.line.width = Pt(1.2)

    add_pill(s1, 0.65, 0.65, 2.75, 0.38, "КЕЙС 02 · ХАКАТОН ПО ИИ", TEAL, WHITE, size=10, mono=True)
    add_text(s1, 0.65, 1.24, 5.9, 0.96, "UniPulse", size=54, bold=True, color=WHITE)
    add_text(s1, 0.65, 2.24, 5.9, 0.55, "Цифровой пульс университета", size=24, bold=True, color=MINT_BRIGHT)
    add_ecg_line(s1, 0.65, 3.04, 5.3, MINT_BRIGHT)
    add_text(
        s1, 0.65, 3.38, 5.85, 1.38,
        "Гибридная ИИ-экосистема выявления системных проблем ЧГУ им. А.А. Кадырова, умной маршрутизации по 14 службам и замкнутой обратной связи со студентами — веб-портал, Админ-панель, 2 Telegram-бота и 2 Mini App.",
        size=13.5, color=INK_LIGHT, line_spacing=1.28,
    )

    s1_kpis = [
        ("500 / 14", "обращений и служб ЧГУ"),
        ("96.0%", "точность на 100 новых"),
        ("0%", "утечки ПДн (152-ФЗ)"),
    ]
    for i, (val, lbl) in enumerate(s1_kpis):
        kx = 0.65 + i * 1.98
        add_box(s1, kx, 5.05, 1.84, 1.28, PETROL_CARD, line_color=PETROL_LINE, rounded=True, radius=0.06)
        add_text(s1, kx + 0.14, 5.18, 1.56, 0.50, val, size=23, bold=True, color=MINT_BRIGHT, font_name=FONT_MONO)
        add_text(s1, kx + 0.14, 5.74, 1.56, 0.50, lbl, size=10.5, color=INK_LIGHT)

    # Справа — точно подогнанная по 16:10 браузерная рамка + нижняя карточка каналов (0 пустых полос!)
    add_picture_fit(
        s1, SHOTS_DIR / "slide_pulse_top.png",
        6.72, 0.96, 6.02, 4.02,
        frame_bg=PETROL_CARD, frame_border=TEAL, pad=0.06,
        browser_bar=True, bar_title="unipulse · chgu-telemetry · live", dark_frame=True, radius=0.03,
    )
    add_box(s1, 6.72, 5.14, 6.02, 1.19, PETROL_CARD, line_color=PETROL_LINE, rounded=True, radius=0.06)
    add_text(s1, 6.94, 5.26, 5.60, 0.28, "ЖИВАЯ ЭКОСИСТЕМА · 24/24 АВТОТЕСТА PYTEST", size=9.5, bold=True, color=MINT_BRIGHT, font_name=FONT_MONO)
    add_text(
        s1, 6.94, 5.58, 5.60, 0.64,
        "Веб-портал + Админ-панель (111 / 222) · @UniPuls_Bot · @UniPulseAdm_Bot\nГолос оффлайн (faster-whisper) · Фото · Обратный Push · PDF проректору",
        size=11, color=INK_LIGHT, line_spacing=1.25,
    )
    add_footer(s1, 1, dark=True)
    add_notes(s1, "Добрый день! Представляю UniPulse — цифровой пульс ЧГУ им. А.А. Кадырова. Справа — живой экран работающей системы на 500 реальных обращениях и 14 подразделениях университета.")

    # =========================================================================
    # СЛАЙД 2: ПРОБЛЕМА И КОНТРАСТ «ХАОС → УПРАВЛЯЕМОСТЬ»
    # =========================================================================
    s2 = prs.slides.add_slide(blank)
    set_bg(s2, PAPER)
    add_header(s2, "01 · Проблема", "Сигналы приходят каждый день — общей картины и связи нет")

    add_text(s2, 0.6, 1.38, 6.4, 0.30, "Как жалобы выглядят сейчас (хаос и потери времени)", size=13.5, bold=True, color=PETROL)
    raw_examples = [
        ("Опечатки и пропуски локации", "«в каб. 3.21 на дудавеа не работает интренет и вай фай» — пустые поля «Корпус» и «Аудитория» в CSV, без ИИ теряются."),
        ("Одна авария — десятки разных фраз", "«Пропала сеть в 3-21», «не грузит UComplex», «компьютеры офлайн» — в таблице это разные несвязанные строки."),
        ("2 проблемы в одном тексте + 0 обратной связи", "«В 3-21 нет сети, а в столовой сломалась касса» — обычная форма шлёт всё в 1 отдел, а студент не знает, чинят ли уже."),
    ]
    for i, (h, body) in enumerate(raw_examples):
        y = 1.78 + i * 1.66
        add_box(s2, 0.6, y, 6.45, 1.48, WHITE, line_color=BORDER, radius=0.04)
        add_accent_bar(s2, 0.72, y + 0.18, 0.06, 1.12, CORAL if i == 2 else TEAL)
        add_text(s2, 0.94, y + 0.16, 5.92, 0.36, h, size=15, bold=True, color=PETROL)
        add_text(s2, 0.94, y + 0.56, 5.92, 0.80, body, size=12.5, color=INK_MUTED, line_spacing=1.22)

    add_box(s2, 7.35, 1.38, 5.38, 5.24, PETROL, radius=0.03)
    add_pill(s2, 7.66, 1.66, 2.45, 0.34, "РЕАЛЬНЫЙ МАСШТАБ ЧГУ", PETROL_CARD, MINT_BRIGHT, size=9.5, line_color=TEAL, mono=True)
    add_text(s2, 7.66, 2.14, 4.78, 0.60, "6.3 ч → ~11 с", size=34, bold=True, color=WHITE, font_name=FONT_MONO)
    add_text(s2, 7.66, 2.82, 4.78, 0.78, "Столько занимает ручной разбор 500 обращений по 14 службам ЧГУ (45 с/шт.) против автоматического ядра UniPulse.", size=12.5, color=INK_LIGHT, line_spacing=1.24)

    pains = [
        ("63 пустых локации", "восстанавливаются прямо из свободного текста жалоб"),
        ("Лавина дублей", "студенты шлют повторы, пока не видят статус «Решается · 14:00»"),
        ("Риск нарушения 152-ФЗ", "ФИО, телефоны и зачётки нельзя отправлять в сторонние облака"),
    ]
    for i, (k, v) in enumerate(pains):
        py = 3.80 + i * 0.86
        add_box(s2, 7.66, py, 4.76, 0.74, PETROL_CARD, line_color=PETROL_LINE, radius=0.06)
        add_text(s2, 7.84, py + 0.08, 4.42, 0.26, k, size=12.5, bold=True, color=MINT_BRIGHT)
        add_text(s2, 7.84, py + 0.36, 4.42, 0.32, v, size=11, color=INK_LIGHT)

    add_footer(s2, 2)
    add_notes(s2, "На официальном наборе ЧГУ из 500 обращений и 14 подразделений видны три главные боли: опечатки и пустые локации, скрытые связи между формулировками одной аварии и отсутствие обратной связи студентам.")

    # =========================================================================
    # СЛАЙД 3: ЖИВОЙ ПРОДУКТ — ЭКРАН «ПУЛЬС» (HD-СКРИНШОТ + 4 ВЫНОСКИ)
    # =========================================================================
    s3 = prs.slides.add_slide(blank)
    set_bg(s3, PAPER)
    add_header(s3, "02 · Продукт в действии", "Главный экран «Пульс»: вся обстановка ЧГУ на одном экране")

    add_picture_fit(
        s3, SHOTS_DIR / "slide_pulse_top.png",
        0.6, 1.38, 8.20, 5.26,
        frame_bg=WHITE, frame_border=BORDER, pad=0.05,
        browser_bar=True, bar_title="gorgeously-spruce-fieldmouse.cloudpub.ru · Пульс ЧГУ (только чтение)", radius=0.025,
    )

    callouts = [
        ("01", "ЭКГ-монитор всплесков", "Z-score находит аномальные дни (24.11, 01.12, 02.12) и сразу показывает главный очаг дня."),
        ("02", "Карта корпусов и 14 служб", "Клик по корпусу на б-р Дудаева, 17 или отделу ЧГУ мгновенно фильтрует ленту."),
        ("03", "Восстановление локаций", "63 адреса с пустыми полями CSV автоматически извлечены из текста обращений."),
        ("04", "Строго Read-Only + ПДн", "На главной нет кнопок смены статусов и личных ID — управление вынесено в Админ-панель."),
    ]
    for i, (num, h, desc) in enumerate(callouts):
        y = 1.38 + i * 1.34
        add_box(s3, 9.02, y, 3.71, 1.22, WHITE if i % 2 == 0 else MINT_SOFT, line_color=BORDER, radius=0.05)
        add_pill(s3, 9.18, y + 0.14, 0.44, 0.28, num, PETROL, MINT_BRIGHT, size=9.5, mono=True)
        add_text(s3, 9.72, y + 0.13, 2.88, 0.32, h, size=13.5, bold=True, color=PETROL)
        add_text(s3, 9.18, y + 0.49, 3.40, 0.66, desc, size=11, color=INK_MUTED, line_spacing=1.2)

    add_footer(s3, 3)
    add_notes(s3, "Вот так выглядит главный экран UniPulse прямо сейчас: 500 обращений свернулись в 42 понятные проблемы за 3 секунды, ЭКГ-график подсветил 3 дня всплесков, а справа — нагрузка по всем 14 реальным подразделениям ЧГУ.")

    # =========================================================================
    # СЛАЙД 4: ИИ, КОТОРЫЙ РЕАЛЬНО ДУМАЕТ (ОБЩАЯ ХАРАКТЕРИСТИКА + РАЗДЕЛЕНИЕ 2 ПРОБЛЕМ)
    # =========================================================================
    s4 = prs.slides.add_slide(blank)
    set_bg(s4, PAPER)
    add_header(s4, "03 · Интеллект системы", "ИИ не просто сортирует — он осмысляет и разделяет проблемы")

    add_pill(s4, 0.6, 1.34, 3.45, 0.30, "ЖИВАЯ «ОБЩАЯ ХАРАКТЕРИСТИКА ИИ»", PETROL, MINT_BRIGHT, size=9.2, mono=True)
    add_picture_fit(
        s4, SHOTS_DIR / "slide_pulse_card.png",
        0.6, 1.72, 7.82, 4.94,
        frame_bg=WHITE, frame_border=BORDER, pad=0.04, radius=0.025,
    )

    add_pill(s4, 8.62, 1.34, 4.10, 0.30, "УМНОЕ РАЗДЕЛЕНИЕ 2+ ПРОБЛЕМ В 1 ТЕКСТЕ", TEAL, WHITE, size=9.2, mono=True)
    add_picture_fit(
        s4, split_focus_img,
        8.62, 1.72, 4.11, 3.74,
        frame_bg=WHITE, frame_border=TEAL, pad=0.04, radius=0.03,
    )
    add_box(s4, 8.62, 5.56, 4.11, 1.10, PETROL, radius=0.05)
    add_text(
        s4, 8.78, 5.65, 3.80, 0.92,
        "Причину и следствие в 1 комнате («нет Wi-Fi + не грузит UComplex») ИИ держит ВМЕСТЕ, а 2 разные проблемы («Wi-Fi в 3-21 + касса в столовой») делит по разным службам!",
        size=10.8, bold=True, color=MINT_BRIGHT, line_spacing=1.22,
    )

    add_footer(s4, 4)
    add_notes(s4, "Главное отличие нашего ИИ: слева — вместо сухого списка строк система сама формулирует связную общую характеристику на русском и схему связывания формулировок. Справа — реальный пример: студент написал про Wi-Fi в 3-21 и кассу в столовой в одном сообщении, и ИИ разделил его на 2 заявки в 2 разные службы.")

    # =========================================================================
    # СЛАЙД 5: ТЕХНИЧЕСКАЯ АРХИТЕКТУРА И СТЕК (5 ШАГОВ КОНВЕЙЕРА)
    # =========================================================================
    s5 = prs.slides.add_slide(blank)
    set_bg(s5, PAPER)
    add_header(s5, "04 · Архитектура и алгоритмы", "Гибридный Local-First конвейер: математика + осмысление ИИ")

    steps = [
        ("01", "Каналы + Щит ПДн", "CSV (UTF-8 / cp1251), сайт, 2 бота, голос (faster-whisper) и фото.\n\nRegex + NER скрывают ФИО, тел., email и зачётки ДО анализа (белый список улиц ЧГУ)."),
        ("02", "Опечатки + Сплит", "Фонетическая коррекция (Левенштейн ≤ 2) + pymorphy3.\n\nИзвлекаем корпус, аудиторию (3.21 → 3-21), сервис и делим сложные жалобы на 2+ проблемы."),
        ("03", "Zero-Shot Маршрут", "Эмбеддинги sergeyzh/rubert-mini-frida (129 МБ).\n\nКосинусная близость к профилям departments.csv + доменные бусты. Работает на любом CSV."),
        ("04", "3-уровн. Кластеры", "1) Уровень вуза (UComplex)\n2) Уровень корпуса\n3) Локальные: Agglomerative + штрафы за разные ауд. (+0.85) и службы (+0.55) + причинные мосты (-0.22)."),
        ("05", "Local-First LLM", "Приоритет: локальная Strata (лимит 14 с) → авто-резерв Cloud API → автономный синтез.\n\nВалидатор отсекает 100% выдуманных ID."),
    ]
    for idx, (num, title, desc) in enumerate(steps):
        x = 0.55 + idx * 2.49
        is_dark = idx == 4
        bg = PETROL if is_dark else (WHITE if idx % 2 == 0 else MINT_SOFT)
        add_box(s5, x, 1.40, 2.30, 4.30, bg, line_color=TEAL if is_dark else BORDER, line_width=1.2, radius=0.04)
        add_pill(s5, x + 0.14, 1.56, 0.48, 0.30, num, TEAL if not is_dark else MINT_BRIGHT, WHITE if not is_dark else PETROL_DARK, size=10, mono=True)
        add_text(s5, x + 0.14, 1.98, 2.02, 0.42, title, size=13.5, bold=True, color=WHITE if is_dark else PETROL)
        add_text(s5, x + 0.14, 2.48, 2.02, 3.12, desc, size=11, color=INK_LIGHT if is_dark else INK, line_spacing=1.24)
        if idx < 4:
            arr = s5.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x + 2.33), Inches(3.40), Inches(0.14), Inches(0.24))
            arr.shadow.inherit = False
            arr.fill.solid()
            arr.fill.fore_color.rgb = TEAL
            arr.line.fill.background()

    add_box(s5, 0.55, 5.90, 12.23, 0.84, WHITE, line_color=BORDER, radius=0.04)
    add_accent_bar(s5, 0.68, 6.02, 0.06, 0.60, TEAL)
    add_text(s5, 0.88, 5.98, 11.7, 0.26, "ТЕХНОЛОГИЧЕСКИЙ СТЕК И ТЕСТИРОВАНИЕ", size=9.5, bold=True, color=TEAL, font_name=FONT_MONO)
    add_text(
        s5, 0.88, 6.26, 11.7, 0.40,
        "Python 3.12 · FastAPI · Pydantic v2 · React 18 · TypeScript · Tailwind · aiogram 3 · rubert-mini-frida · scikit-learn · pymorphy3 · faster-whisper · ReportLab · Docker · 24 pytest",
        size=11.2, bold=True, color=PETROL,
    )
    add_footer(s5, 5)
    add_notes(s5, "Почему мы не просто подключили ChatGPT? Группировку и маршрутизацию делает воспроизводимая математика на русских эмбеддингах со штрафами за разные аудитории и службы, а LLM работает поверх в режиме Local-First со строгим валидатором ID.")

    # =========================================================================
    # СЛАЙД 6: ЭКОСИСТЕМА 4-В-1 (МОБИЛЬНЫЙ MINI APP + 2 БОТА + САЙТ)
    # =========================================================================
    s6 = prs.slides.add_slide(blank)
    set_bg(s6, PETROL_DARK)
    add_header(s6, "05 · Омниканальная экосистема", "4 синхронизированных канала — единый пульс в реальном времени", dark=True)

    channels = [
        ("Веб-портал ЧГУ", "Пульс, ИИ-Аналитик, Загрузка CSV, Качество ИИ, «Уведомления» с чатом пользователей (Щит ПДн) и отдельный вход в Админ-панель.", "React + FastAPI"),
        ("Студенческий бот @UniPuls_Bot", "Принимает текст, голосовые (оффлайн faster-whisper), фото поломок, понимает «можно прикрепить фото?», разделяет 2+ проблемы.", "aiogram 3 + Whisper"),
        ("Студенческий Mini App (/miniapp)", "Нативное окно внутри Telegram: ИИ-чат с историей, быстрая подача сбоя и живой Пульс с кнопкой «У меня тоже (+1)».", "Telegram WebApp"),
        ("Служебный бот @UniPulseAdm_Bot + /admin-miniapp", "Мгновенные алерты с фото и TG ID автора, статусы «Решается · 14:00» / «Решена», PDF-записка и синхронные чаты операторов 111 ↔ 222.", "Dual Admin Ops"),
    ]
    for i, (t, d, tag) in enumerate(channels):
        y = 1.40 + i * 1.34
        add_box(s6, 0.6, y, 9.15, 1.20, PETROL_CARD, line_color=PETROL_LINE, radius=0.05)
        add_accent_bar(s6, 0.72, y + 0.16, 0.06, 0.88, MINT_BRIGHT)
        add_text(s6, 0.92, y + 0.12, 6.45, 0.34, t, size=14.5, bold=True, color=WHITE)
        add_pill(s6, 7.62, y + 0.14, 1.96, 0.28, tag, PETROL_DARK, MINT_BRIGHT, size=9, line_color=TEAL, mono=True)
        add_text(s6, 0.92, y + 0.49, 8.65, 0.64, d, size=11.5, color=INK_LIGHT, line_spacing=1.2)

    # Телефонная рамка строго по пропорции 390x844 (без пустых боковых полос!)
    add_picture_fit(
        s6, SHOTS_DIR / "slide_miniapp_pulse.png",
        10.02, 1.40, 2.70, 5.22,
        frame_bg=PETROL_CARD, frame_border=MINT_BRIGHT, pad=0.08, radius=0.06,
    )
    add_footer(s6, 6, dark=True)
    add_notes(s6, "UniPulse — это не одна веб-страница, а единая экосистема: сайт, два Telegram-бота и два Mini App. Все действия — новое голосовое, кнопка «У меня тоже», статус «Решается · 14:00» и чат служб — синхронизируются между собой за 2–4 секунды.")

    # =========================================================================
    # СЛАЙД 7: ЗАМКНУТЫЙ ЦИКЛ, АДМИН-ПАНЕЛЬ (111/222) И PDF ПРОРЕКТОРУ
    # =========================================================================
    s7 = prs.slides.add_slide(blank)
    set_bg(s7, PAPER)
    add_header(s7, "06 · Киллер-фичи и Админ-панель", "Замкнутый цикл: от жалобы студента до проверки и PDF проректору")

    loop_steps = [
        ("1. Приём сигнала", "Текст / голос / фото → TG ID виден только админу"),
        ("2. В работу (111/222)", "Служба ставит «Решается · 14:00» + чат служб"),
        ("3. Авто-Push", "Студенту в Telegram и в «Уведомления» летит статус"),
        ("4. Контроль Да/Нет", "«Решена» → опрос; при «Нет» возврат в «На проверке»"),
    ]
    for i, (h, d) in enumerate(loop_steps):
        lx = 0.6 + i * 3.08
        add_box(s7, lx, 1.36, 2.90, 0.98, PETROL if i == 3 else WHITE, line_color=TEAL if i == 3 else BORDER, radius=0.05)
        add_text(s7, lx + 0.14, 1.44, 2.62, 0.28, h, size=12.5, bold=True, color=MINT_BRIGHT if i == 3 else TEAL)
        add_text(s7, lx + 0.14, 1.75, 2.62, 0.54, d, size=10.5, color=INK_LIGHT if i == 3 else INK_MUTED, line_spacing=1.18)
        if i < 3:
            ar = s7.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(lx + 2.93), Inches(1.75), Inches(0.12), Inches(0.20))
            ar.shadow.inherit = False
            ar.fill.solid()
            ar.fill.fore_color.rgb = TEAL
            ar.line.fill.background()

    # Скриншот Админ-панели строго по пропорциям (16:9.65 → 7.05 x 4.24)
    add_picture_fit(
        s7, SHOTS_DIR / "slide_admin_panel.png",
        0.6, 2.50, 7.05, 4.22,
        frame_bg=WHITE, frame_border=BORDER, pad=0.04, radius=0.025,
    )

    admin_feats = [
        ("Два оператора (111 / 222)", "Раздельный вход по паролю, учёт личных действий и единые Общий + Личный чаты (111 ↔ 222) на сайте, в Mini App и @UniPulseAdm_Bot."),
        ("Служебная записка проректору (PDF)", "В 1 клик генерируется официальная служебная записка ЧГУ с номером, SLA, статистикой и проверенными ID — и на сайте, и в боте."),
        ("Честный возврат при «Не решена»", "Если студент нажал «Всё ещё не работает», задача не прыгает в «Решается», а возвращается в очередь «На проверке» со срочным алертом."),
    ]
    for i, (h, d) in enumerate(admin_feats):
        ay = 2.50 + i * 1.44
        add_box(s7, 7.85, ay, 4.88, 1.32, WHITE if i != 1 else MINT_SOFT, line_color=BORDER, radius=0.04)
        add_text(s7, 8.06, ay + 0.12, 4.48, 0.30, h, size=13.5, bold=True, color=PETROL)
        add_text(s7, 8.06, ay + 0.44, 4.48, 0.80, d, size=11, color=INK_MUTED, line_spacing=1.2)

    add_footer(s7, 7)
    add_notes(s7, "Вот реальный экран защищённой Админ-панели: два аккаунта 111 и 222 с едиными чатами, смена статуса с ориентиром 14:00 и автоматическим Push студентам, генератор служебной записки проректору в PDF и честная обратная проверка закрытия.")

    # =========================================================================
    # СЛАЙД 8: КАЧЕСТВО И НАДЁЖНОСТЬ ИИ (НАТИВНЫЙ ГРАФИК + РЕАЛЬНЫЙ СКРИНШОТ EVAL)
    # =========================================================================
    s8 = prs.slides.add_slide(blank)
    set_bg(s8, PAPER)
    add_header(s8, "07 · Качество и метрики ИИ", "Честная проверка в 1 клик: 100 новых (Holdout) и все 495")

    chart_data = CategoryChartData()
    chart_data.categories = ["Точность", "Macro-F1", "ARI", "V-meas.", "Pair F1"]
    chart_data.add_series("100 новых (Holdout)", (96.0, 93.1, 93.5, 96.9, 94.2))
    chart_data.add_series("Все размеченные (495)", (92.9, 91.6, 91.2, 97.0, 91.4))

    add_box(s8, 0.6, 1.38, 5.75, 5.30, WHITE, line_color=BORDER, radius=0.025)
    c_shape = s8.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.72), Inches(1.50), Inches(5.52), Inches(5.06), chart_data
    )
    ch = c_shape.chart
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    ch.legend.include_in_layout = False
    ch.legend.font.name = FONT
    ch.legend.font.size = Pt(10)
    ch.has_title = True
    ch.chart_title.text_frame.text = "Качество ИИ-ядра без участия LLM (%)"
    ch.chart_title.text_frame.paragraphs[0].font.name = FONT
    ch.chart_title.text_frame.paragraphs[0].font.size = Pt(13)
    ch.chart_title.text_frame.paragraphs[0].font.bold = True
    ch.category_axis.tick_labels.font.name = FONT
    ch.category_axis.tick_labels.font.size = Pt(10)
    ch.value_axis.minimum_scale = 80.0
    ch.value_axis.maximum_scale = 100.0
    ch.value_axis.major_unit = 5.0
    ch.value_axis.tick_labels.font.name = FONT_MONO
    ch.value_axis.tick_labels.font.size = Pt(9.5)
    ch.series[0].format.fill.solid()
    ch.series[0].format.fill.fore_color.rgb = TEAL
    ch.series[1].format.fill.solid()
    ch.series[1].format.fill.fore_color.rgb = PETROL
    for ser in ch.series:
        ser.has_data_labels = True
        ser.data_labels.show_value = True
        ser.data_labels.number_format = "0.0"
        ser.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
        ser.data_labels.font.name = FONT_MONO
        ser.data_labels.font.size = Pt(8.5)

    add_picture_fit(
        s8, SHOTS_DIR / "slide_eval_lab.png",
        6.55, 1.38, 6.18, 4.22,
        frame_bg=WHITE, frame_border=BORDER, pad=0.05, radius=0.025,
    )
    add_box(s8, 6.55, 5.74, 6.18, 0.94, MINT_SOFT, line_color=TEAL, radius=0.04)
    add_text(
        s8, 6.75, 5.83, 5.80, 0.78,
        "4/4 стресс-теста пройдены: 100% восстановление пустых локаций (20/20), всего 3.65% ложных склеек на 495 обр. (порог ≤ 8%), 95.5% устойчивость к опечаткам и 0% утечки ПДн.",
        size=11, bold=True, color=PETROL, line_spacing=1.22,
    )
    add_footer(s8, 8)
    add_notes(s8, "Мы измеряем качество честно, на отложенной выборке из 100 новых обращений и на всех 495 размеченных записях — без участия LLM. Справа живой экран вкладки «Качество ИИ», которую жюри может запустить в 1 клик за 1.2 секунды.")

    # =========================================================================
    # СЛАЙД 9: ПРАКТИЧЕСКИЙ ЭФФЕКТ ДЛЯ ЧГУ
    # =========================================================================
    s9 = prs.slides.add_slide(blank)
    set_bg(s9, PAPER)
    add_header(s9, "08 · Практический эффект", "Измеримая экономия времени и управляемость для служб ЧГУ")

    kpis = [
        ("1.2 с", "вместо 75 мин вручную", "Полный анализ и кластеризация 100 новых обращений — ускорение в 3 782 раза.", False),
        ("~3–11 с", "вместо 6.3 часов", "Разбор 500 обращений ЧГУ по 14 службам (при консервативной оценке 45 с на обращение).", False),
        ("99.5%", "экономия времени + ↓ дубли", "Плюс снижение повторных жалоб за счёт мгновенного Push «Решается · 14:00».", True),
    ]
    for i, (big, sub, desc, accent) in enumerate(kpis):
        x = 0.6 + i * 4.12
        add_box(s9, x, 1.44, 3.88, 2.86, PETROL if accent else WHITE, line_color=TEAL if accent else BORDER, line_width=1.2, radius=0.04)
        add_accent_bar(s9, x + 0.24, 1.66, 0.55, 0.05, MINT_BRIGHT if accent else TEAL)
        add_text(s9, x + 0.24, 1.82, 3.4, 0.82, big, size=40, bold=True, color=MINT_BRIGHT if accent else PETROL, font_name=FONT_MONO)
        add_text(s9, x + 0.24, 2.68, 3.4, 0.36, sub, size=14, bold=True, color=WHITE if accent else TEAL)
        add_text(s9, x + 0.24, 3.12, 3.4, 1.05, desc, size=12, color=INK_LIGHT if accent else INK_MUTED, line_spacing=1.24)

    values = [
        ("Для ректората и проректоров", "ЭКГ-карта системных аварий в день появления + официальная служебная записка в PDF в 1 клик с точными сроками SLA."),
        ("Для ИТ и хозяйственных служб", "Автоматическая сортировка по 14 подразделениям, разделение сложных жалоб, фото поломок с места и единый чат операторов 111 ↔ 222."),
        ("Для студентов и преподавателей", "Подача за 10 секунд (текст / голос / фото), защита персональных данных, статус «Решается · 14:00» и право подтвердить решение."),
    ]
    for i, (h, d) in enumerate(values):
        x = 0.6 + i * 4.12
        add_box(s9, x, 4.56, 3.88, 2.12, MINT_SOFT if i == 1 else WHITE, line_color=BORDER, radius=0.04)
        add_text(s9, x + 0.22, 4.74, 3.44, 0.38, h, size=14, bold=True, color=PETROL)
        add_text(s9, x + 0.22, 5.18, 3.44, 1.38, d, size=11.5, color=INK, line_spacing=1.24)

    add_footer(s9, 9)
    add_notes(s9, "При консервативной оценке 45 секунд на одно обращение, разбор 500 жалоб ЧГУ занимает 6.3 часа. UniPulse делает это за секунды и сразу приносит пользу всем трём сторонам: руководству, службам и студентам.")

    # =========================================================================
    # СЛАЙД 10: БЕЗОПАСНОСТЬ, 152-ФЗ И ЧЕСТНЫЕ ГРАНИЦЫ ПРОТОТИПА
    # =========================================================================
    s10 = prs.slides.add_slide(blank)
    set_bg(s10, PAPER)
    add_header(s10, "09 · Надёжность, 152-ФЗ и честные границы", "Безопасность 152-ФЗ и честные границы прототипа")

    add_box(s10, 0.6, 1.40, 5.95, 5.28, WHITE, line_color=TEAL, line_width=1.4, radius=0.03)
    add_accent_bar(s10, 0.85, 1.62, 0.60, 0.055, TEAL)
    add_text(s10, 0.85, 1.76, 5.45, 0.38, "Что гарантировано уже сейчас", size=17.5, bold=True, color=TEAL)
    left_pts = [
        ("Соответствие 152-ФЗ", "Щит ПДн вырезает ФИО, телефоны, email и зачётки ДО анализа. Поддерживаются локальная LLM (Strata) и оффлайн-распознавание голоса (faster-whisper)."),
        ("Разделение ролей и прав", "Главная страница работает строго на чтение. Статусы, служебные записки и Telegram ID авторов доступны только за паролем Админ-панели."),
        ("0% галлюцинаций ID", "Кластеризацию делает детерминированная математика, а валидатор проверяет каждый цитируемый [UP-...] ID от LLM."),
        ("Отказоустойчивость (24 pytest)", "Таймер-предохранитель 14 с + автопереключение Local → Cloud → автономный режим без LLM (работает даже без интернета)."),
    ]
    for i, (h, d) in enumerate(left_pts):
        y = 2.26 + i * 1.08
        add_text(s10, 0.85, y, 5.45, 0.28, f"✓  {h}", size=13, bold=True, color=PETROL)
        add_text(s10, 1.12, y + 0.29, 5.18, 0.72, d, size=11, color=INK_MUTED, line_spacing=1.2)

    add_box(s10, 6.78, 1.40, 5.95, 5.28, WHITE, line_color=BORDER, radius=0.03)
    add_accent_bar(s10, 7.03, 1.62, 0.60, 0.055, AMBER_TXT)
    add_text(s10, 7.03, 1.76, 5.45, 0.38, "Честные ограничения и пути решения", size=17.5, bold=True, color=AMBER_TXT)
    right_pts = [
        ("Размытые жалобы без контекста", "Короткие фразы вроде «всё сломалось» намеренно не склеиваются с другими, а ИИ-бот вежливо уточняет корпус и аудиторию."),
        ("Локальный сленг и прозвища ЧГУ", "Неофициальные названия корпусов требуют пополнения словаря синонимов ЧГУ (добавляется без переобучения модели)."),
        ("Контроль человеком (Human-in-the-Loop)", "Доля ложных склеек сведена к 3.65%–6.02% (порог ≤ 8%), но финальное закрытие и передачу всегда контролирует сотрудник."),
        ("Масштабирование > 10 000 обр./мес.", "Для высокой нагрузки в продакшене локальное хранилище заменяется на PostgreSQL + pgvector, а пароли — на SSO / JWT-токены ЧГУ."),
    ]
    for i, (h, d) in enumerate(right_pts):
        y = 2.26 + i * 1.08
        add_text(s10, 7.03, y, 5.45, 0.28, f"•  {h}", size=13, bold=True, color=PETROL)
        add_text(s10, 7.26, y + 0.29, 5.22, 0.72, d, size=11, color=INK_MUTED, line_spacing=1.2)

    add_footer(s10, 10)
    add_notes(s10, "Мы не скрываем границы хакатонного прототипа: честно называем, где нужен человек и что потребуется при росте нагрузки свыше 10 тысяч обращений в месяц, и уже сейчас гарантируем защиту 152-ФЗ, разделение прав и 0% галлюцинаций ID.")

    # =========================================================================
    # СЛАЙД 11: ПЛАН ВНЕДРЕНИЯ В ЧГУ (3-ЭТАПНЫЙ ROADMAP)
    # =========================================================================
    s11 = prs.slides.add_slide(blank)
    set_bg(s11, PAPER)
    add_header(s11, "10 · Перспектива внедрения", "Поэтапный запуск UniPulse в ЧГУ без ломки процессов")

    stages = [
        ("ЭТАП 1 · 1 МЕСЯЦ", "Пилот на 1–2 корпусах", "Быстрый старт без интеграций", [
            "Импорт реальных CSV-выгрузок и справочника 14 служб ЧГУ.",
            "Настройка словаря корпусов, общежитий и ролей операторов.",
            "Еженедельные PDF-отчёты и служебные записки для проректоров.",
            "Замер точности и SLA на живом потоке обращений.",
        ], False),
        ("ЭТАП 2 · 2–3 МЕСЯЦА", "Живые каналы и UComplex", "Единое окно студентов и служб", [
            "Запуск готовых ботов @UniPuls_Bot и @UniPulseAdm_Bot с голосом и фото.",
            "Интеграция по REST API / вебхуку с порталом UComplex и почтой служб.",
            "Развёртывание локальной LLM и Whisper на внутреннем GPU-сервере ЧГУ (152-ФЗ).",
            "Автоматические Push-уведомления и проверка закрытия студентами.",
        ], True),
        ("ЭТАП 3 · 4–6 МЕСЯЦЕВ", "Весь университет", "Проактивное управление кампусом", [
            "Переход на PostgreSQL + pgvector и единый вход (SSO ЧГУ).",
            "Кабинет ректората с рейтингом SLA по всем подразделениям.",
            "Прогнозирование сезонных пиков (сессия, отопительный сезон, заселение).",
            "Масштабирование модели на другие вузы региона.",
        ], False),
    ]
    for i, (tag, title, sub, items, hi) in enumerate(stages):
        x = 0.6 + i * 4.12
        bg = PETROL if hi else WHITE
        add_box(s11, x, 1.44, 3.86, 5.24, bg, line_color=TEAL if hi else BORDER, line_width=1.4 if hi else 1.0, radius=0.03)
        add_pill(s11, x + 0.22, 1.66, 1.98, 0.30, tag, MINT_BRIGHT if hi else MINT_SOFT, PETROL_DARK if hi else TEAL, size=9.5, mono=True)
        add_text(s11, x + 0.22, 2.08, 3.42, 0.40, title, size=17.5, bold=True, color=WHITE if hi else PETROL)
        add_text(s11, x + 0.22, 2.50, 3.42, 0.30, sub, size=11.5, bold=True, color=MINT_BRIGHT if hi else TEAL)
        add_accent_bar(s11, x + 0.22, 2.90, 3.42, 0.02, PETROL_LINE if hi else BORDER)
        for j, it in enumerate(items):
            add_text(s11, x + 0.22, 3.06 + j * 0.86, 3.42, 0.80, f"•  {it}", size=11.5, color=INK_LIGHT if hi else INK, line_spacing=1.22)
        if i < 2:
            ar = s11.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x + 3.91), Inches(3.92), Inches(0.16), Inches(0.30))
            ar.shadow.inherit = False
            ar.fill.solid()
            ar.fill.fore_color.rgb = TEAL
            ar.line.fill.background()

    add_footer(s11, 11)
    add_notes(s11, "Внедрение в ЧГУ мягкое и поэтапное: в первый месяц ничего не ломаем — работаем поверх CSV-выгрузок, затем включаем уже готовых Telegram-ботов, коннектор к UComplex и переносим локальные модели на сервер университета.")

    # =========================================================================
    # СЛАЙД 12: ФИНАЛ (Dark Petrol + GitHub + 2 КРУПНЫХ QR: САЙТ И @UniPuls_Bot)
    # =========================================================================
    s12 = prs.slides.add_slide(blank)
    set_bg(s12, PETROL_DARK)
    add_pill(s12, 0.65, 0.60, 4.15, 0.34, "UNIPULSE · ЧГУ ИМ. А.А. КАДЫРОВА · КЕЙС 02", TEAL, WHITE, size=9.2, mono=True)
    add_text(s12, 0.65, 1.14, 6.75, 1.28, "От сотен обращений —\nк единой картине решений", size=34, bold=True, color=WHITE, line_spacing=1.12)
    add_ecg_line(s12, 0.65, 2.74, 5.5, MINT_BRIGHT)
    add_text(
        s12, 0.65, 3.04, 6.65, 1.15,
        "Полностью работающая ИИ-экосистема: разделение сложных жалоб, живые характеристики, защищённая Админ-панель (111/222 + PDF проректору), 2 Telegram-бота и 2 Mini App с голосом, фото и обратным Push.",
        size=13, color=INK_LIGHT, line_spacing=1.28,
    )

    # Левые нижние карточки: GitHub + Доказанное качество
    left_cards_12 = [
        ("Репозиторий GitHub", "github.com/klasnas95/UniPulse", "Запуск за 3 команды · Docker · 24/24 pytest"),
        ("Качество и Админ-бот", "96.0% · 93.5% ARI · 1.2 с", "0% утечки ПДн · Админ-бот @UniPulseAdm_Bot"),
    ]
    for i, (h, main, sub) in enumerate(left_cards_12):
        cy = 4.34 + i * 1.18
        add_box(s12, 0.65, cy, 6.65, 1.04, PETROL_CARD, line_color=TEAL if i == 0 else PETROL_LINE, line_width=1.2, radius=0.05)
        add_text(s12, 0.85, cy + 0.10, 6.25, 0.24, h, size=10, bold=True, color=MINT_BRIGHT)
        add_text(s12, 0.85, cy + 0.36, 6.25, 0.34, main, size=13.5, bold=True, color=WHITE, font_name=FONT_MONO)
        add_text(s12, 0.85, cy + 0.72, 6.25, 0.26, sub, size=10, color=INK_LIGHT)

    # Правая панель: 2 КРУПНЫХ QR-КОДА (Веб-сайт и Telegram-бот @UniPuls_Bot)
    add_box(s12, 7.55, 0.60, 5.18, 5.96, PETROL_CARD, line_color=TEAL, line_width=1.4, radius=0.03)
    add_pill(s12, 8.15, 0.82, 3.98, 0.34, "ПРОТЕСТИРУЙТЕ ВЖИВУЮ ПРЯМО СЕЙЧАС", TEAL, WHITE, size=9.2, mono=True)

    # QR 1: Сайт UniPulse
    add_text(s12, 7.75, 1.32, 2.34, 0.30, "Веб-портал ЧГУ", size=12, bold=True, color=MINT_BRIGHT, align=PP_ALIGN.CENTER)
    add_picture_fit(
        s12, SHOTS_DIR / "qr_site.png",
        7.75, 1.66, 2.34, 3.05,
        frame_bg=WHITE, frame_border=MINT_BRIGHT, pad=0.05, radius=0.05,
    )
    add_text(s12, 7.75, 4.78, 2.34, 0.44, "Пульс · Качество ИИ\nУведомления · Админка", size=9.5, color=INK_LIGHT, align=PP_ALIGN.CENTER, line_spacing=1.18)

    # QR 2: Telegram-бот @UniPuls_Bot
    add_text(s12, 10.22, 1.32, 2.34, 0.30, "Бот @UniPuls_Bot", size=12, bold=True, color=MINT_BRIGHT, align=PP_ALIGN.CENTER)
    add_picture_fit(
        s12, SHOTS_DIR / "qr_bot.png",
        10.22, 1.66, 2.34, 3.05,
        frame_bg=WHITE, frame_border=MINT_BRIGHT, pad=0.08, radius=0.05,
    )
    add_text(s12, 10.22, 4.78, 2.34, 0.44, "Текст · Голос · Фото\nMini App · Обратный Push", size=9.5, color=INK_LIGHT, align=PP_ALIGN.CENTER, line_spacing=1.18)

    # Нижняя подсказка в правой панели
    add_box(s12, 7.75, 5.42, 4.80, 0.92, PETROL_DARK, line_color=PETROL_LINE, radius=0.06)
    add_text(
        s12, 7.90, 5.50, 4.50, 0.76,
        "Наведите камеру телефона: отправьте в @UniPuls_Bot голосовое, фото или 2 проблемы в одном сообщении — и сразу увидите их на дашборде!",
        size=10, color=INK_LIGHT, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, line_spacing=1.22,
    )

    add_footer(s12, 12, dark=True)
    add_notes(s12, "Спасибо за внимание! Справа два QR-кода — можно прямо сейчас навести камеру, открыть живой сайт или написать боту @UniPuls_Bot голосом, текстом или с фото. Весь код и 24 автотеста открыты на GitHub. Готов к вашим вопросам!")

    prs.save(str(out_path))
    print(f"Saved presentation: {out_path} ({len(prs.slides)} slides)")
    return out_path


if __name__ == "__main__":
    build()
