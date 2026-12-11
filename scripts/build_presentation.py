"""Генератор презентации UniPulse (10 слайдов, 16:9) для защиты на хакатоне ЧГУ / NeuroVision Lab."""

from __future__ import annotations

from pathlib import Path
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = PROJECT_ROOT / "docs"
SCREENSHOT_PATH = DOCS_DIR / "screenshots" / "mobile_ui.png"
OUT_PPTX = DOCS_DIR / "UniPulse_Presentation.pptx"

# Фирменная палитра UniPulse (Swiss-telemetry petrol + teal)
PETROL = RGBColor(0x0B, 0x22, 0x29)
PETROL_SOFT = RGBColor(0x13, 0x36, 0x41)
BG_LIGHT = RGBColor(0xF3, 0xF8, 0xF7)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
MINT_TINT = RGBColor(0xE2, 0xF1, 0xEE)
MINT_BRIGHT = RGBColor(0x7C, 0xE3, 0xD2)
TEAL = RGBColor(0x0F, 0x76, 0x6E)
TEXT_DARK = RGBColor(0x0F, 0x17, 0x2A)
TEXT_MUTED = RGBColor(0x47, 0x55, 0x69)
BORDER = RGBColor(0xCB, 0xDC, 0xD8)
AMBER_BG = RGBColor(0xFE, 0xF3, 0xC7)
AMBER_TXT = RGBColor(0x92, 0x40, 0x0E)
CORAL = RGBColor(0xD9, 0x48, 0x3B)

FONT = "Arial"


def set_bg(slide, color: RGBColor) -> None:
    bg = slide.background
    fill = bg.fill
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
    rounded: bool = True,
):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    if line_color is not None:
        shape.line.color.rgb = line_color
        shape.line.width = Pt(1.0)
    else:
        shape.line.fill.background()
    if rounded and shape.adjustments:
        shape.adjustments[0] = 0.08
    return shape


def add_text(
    slide,
    x: float,
    y: float,
    w: float,
    h: float,
    text: str,
    size: int = 15,
    bold: bool = False,
    color: RGBColor = TEXT_DARK,
    align: PP_ALIGN = PP_ALIGN.LEFT,
    valign: MSO_ANCHOR = MSO_ANCHOR.TOP,
):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0.05)
    tf.margin_right = Inches(0.05)
    tf.margin_top = Inches(0.03)
    tf.margin_bottom = Inches(0.03)
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    return tb


def add_footer(slide, slide_num: int, dark: bool = False) -> None:
    color = RGBColor(0x93, 0xB8, 0xB2) if dark else TEXT_MUTED
    add_text(slide, 0.6, 6.95, 8.8, 0.35, "UniPulse · ЧГУ им. А.А. Кадырова / NeuroVision Lab · 10–12 декабря 2026", size=10, color=color)
    add_text(slide, 11.7, 6.95, 1.0, 0.35, f"{slide_num:02d} / 10", size=10, bold=True, color=color, align=PP_ALIGN.RIGHT)


def add_header(slide, kicker: str, title: str) -> None:
    add_text(slide, 0.6, 0.42, 10.0, 0.3, kicker, size=11, bold=True, color=TEAL)
    add_text(slide, 0.6, 0.72, 12.1, 0.75, title, size=30, bold=True, color=PETROL)


def add_notes(slide, text: str) -> None:
    notes = slide.notes_slide
    notes.notes_text_frame.text = text


def build(out_path: Path = OUT_PPTX) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # === СЛАЙД 1: ТИТУЛЬНЫЙ (Dark Petrol) ===
    s1 = prs.slides.add_slide(blank)
    set_bg(s1, PETROL)
    for radius, col in [(2.4, RGBColor(0x14, 0x3D, 0x48)), (1.75, RGBColor(0x1B, 0x4E, 0x5B)), (1.1, RGBColor(0x23, 0x62, 0x70))]:
        cx, cy = 10.35, 3.65
        oval = s1.shapes.add_shape(MSO_SHAPE.OVAL, Inches(cx - radius), Inches(cy - radius), Inches(radius * 2), Inches(radius * 2))
        oval.fill.background()
        oval.line.color.rgb = col
        oval.line.width = Pt(1.5)
    dot = s1.shapes.add_shape(MSO_SHAPE.OVAL, Inches(10.17), Inches(3.47), Inches(0.36), Inches(0.36))
    dot.fill.solid()
    dot.fill.fore_color.rgb = MINT_BRIGHT
    dot.line.fill.background()

    add_box(s1, 0.7, 0.88, 2.55, 0.44, TEAL, rounded=True)
    add_text(s1, 0.7, 0.92, 2.55, 0.36, "КЕЙС 02 · ХАКАТОН ПО ИИ", size=11, bold=True, color=WHITE, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
    add_text(s1, 0.7, 1.72, 7.6, 1.1, "UniPulse", size=58, bold=True, color=WHITE)
    add_text(s1, 0.7, 2.92, 7.6, 0.85, "Цифровой пульс университета", size=30, bold=True, color=MINT_BRIGHT)
    add_text(
        s1, 0.7, 3.92, 7.4, 1.2,
        "Гибридная ИИ-система выявления системных проблем ЧГУ, маршрутизации в службы и оперативной обратной связи со студентами — веб-портал, 2 Telegram-бота и 2 Mini App",
        size=16, color=RGBColor(0xD8, 0xEC, 0xE8),
    )
    add_box(s1, 0.7, 5.42, 7.2, 0.62, PETROL_SOFT, line_color=TEAL, rounded=True)
    add_text(s1, 0.9, 5.53, 6.8, 0.42, "СИГНАЛЫ (ТЕКСТ/ГОЛОС/ФОТО)  →  ЩИТ ПДн  →  ИИ  →  СЛУЖБЫ  →  PUSH", size=12, bold=True, color=MINT_BRIGHT, valign=MSO_ANCHOR.MIDDLE)
    add_footer(s1, 1, dark=True)
    add_notes(s1, "Добрый день! Представляю UniPulse — цифровой пульс ЧГУ им. А.А. Кадырова. Это полностью работающая экосистема: сайт, отдельная Админ-панель, два Telegram-бота и два Mini App, которые превращают сотни разрозненных обращений в управляемые решения за секунды.")

    # === СЛАЙД 2: ПРОБЛЕМА И АКТУАЛЬНОСТЬ ===
    s2 = prs.slides.add_slide(blank)
    set_bg(s2, BG_LIGHT)
    add_header(s2, "Проблема и актуальность", "Сигналы есть — общей картины и обратной связи нет")

    left_cards = [
        ("Разрозненные каналы и пропуски", "Обращения приходят с опечатками и в свободной форме: чаты, деканат, таблицы Excel. Зачастую корпус и аудитория вообще не указаны."),
        ("Одна проблема — десятки формулировок", "«Не работает сеть в 3-21», «не открывается UComplex на Дудаева», «роутер мигает» — без семантического ИИ это разные строки без связи."),
        ("Потеря времени и лавина дублей", "На ручной разбор 500 обращений по 14 службам ЧГУ уходит больше 6 часов. А студенты не знают, чинят ли уже их проблему, и шлют повторные жалобы."),
    ]
    for i, (h, body) in enumerate(left_cards):
        y = 1.75 + i * 1.62
        add_box(s2, 0.6, y, 7.55, 1.42, WHITE, line_color=BORDER)
        add_text(s2, 0.85, y + 0.14, 7.05, 0.38, h, size=18, bold=True, color=PETROL)
        add_text(s2, 0.85, y + 0.54, 7.05, 0.78, body, size=14, color=TEXT_MUTED)

    add_box(s2, 8.5, 1.75, 4.2, 4.66, PETROL)
    add_text(s2, 8.85, 2.02, 3.5, 0.4, "Реальный масштаб ЧГУ", size=13, bold=True, color=MINT_BRIGHT)
    add_text(s2, 8.85, 2.48, 3.5, 1.15, "500 обращений\n14 служб ЧГУ", size=28, bold=True, color=WHITE)
    add_text(s2, 8.85, 3.8, 3.5, 1.4, "В официальном наборе ЧГУ скрыты десятки повторяющихся сбоев и системных очагов. Руководству нужна карта приоритетов, а студентам — понятный статус ремонта.", size=14, color=RGBColor(0xCC, 0xE5, 0xE0))
    add_box(s2, 8.85, 5.45, 3.5, 0.65, PETROL_SOFT, line_color=TEAL)
    add_text(s2, 9.0, 5.56, 3.2, 0.42, "Цель: ~11 сек вместо 6+ часов", size=14, bold=True, color=MINT_BRIGHT, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
    add_footer(s2, 2)
    add_notes(s2, "В нашем наборе 500 обращений и 14 проверенных подразделений ЧГУ. Разобрать их вручную — больше 6 часов работы. При этом студенты не знают, что ИТ-служба уже в пути, и продолжают засыпать поддержку дублями.")

    # === СЛАЙД 3: РЕШЕНИЕ (С АКТУАЛЬНЫМ СКРИНШОТОМ ПРОДУКТА) ===
    s3 = prs.slides.add_slide(blank)
    set_bg(s3, BG_LIGHT)
    add_header(s3, "Решение", "Единая экосистема: сайт, Админ-панель, 2 Telegram-бота и 2 Mini App")

    pillars = [
        ("1. Понять и защитить (152-ФЗ)", "Умный загрузчик CSV (UTF-8 / cp1251), Щит ПДн до анализа, нормализация опечаток, извлечение корпуса/аудитории из текста, голос (faster-whisper) и фото."),
        ("2. Связать в единый пульс", "Эмбеддинги rubert-mini-frida + доменная матрица расстояний с защитой от склейки разных аудиторий и служб. ЭКГ-график всплесков и карта 14 служб ЧГУ."),
        ("3. Замкнуть цикл со студентами", "Отдельная Админ-панель (111/222, чаты, PDF служебной записки) + Админ-бот. Статус «Решается (14:00)» сам шлёт Push студенту, а «Решена» — проверку 👍/👎."),
    ]
    for i, (t, d) in enumerate(pillars):
        y = 1.75 + i * 1.62
        add_box(s3, 0.6, y, 7.6, 1.42, WHITE if i != 1 else MINT_TINT, line_color=BORDER)
        add_text(s3, 0.85, y + 0.12, 7.1, 0.36, t, size=17, bold=True, color=PETROL)
        add_text(s3, 0.85, y + 0.52, 7.1, 0.82, d, size=13, color=TEXT_DARK)

    add_box(s3, 8.65, 1.68, 3.95, 5.05, PETROL, rounded=True)
    if SCREENSHOT_PATH.exists():
        s3.shapes.add_picture(str(SCREENSHOT_PATH), Inches(9.52), Inches(1.82), height=Inches(4.76))
    else:
        add_text(s3, 8.9, 3.7, 3.4, 0.8, "Адаптивный веб-дашборд\n+ 2 Telegram-бота", size=16, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
    add_footer(s3, 3)
    add_notes(s3, "Вот свежий экран работающего сайта с телефона: 500 обращений ЧГУ, главная работает строго на чтение, справа — уведомления и защищённый паролем вход в Админ-панель, плюс два Telegram-бота и два Mini App.")

    # === СЛАЙД 4: АРХИТЕКТУРА И ВЫБОР МЕТОДОВ ===
    s4 = prs.slides.add_slide(blank)
    set_bg(s4, BG_LIGHT)
    add_header(s4, "Техническая архитектура", "Гибридный Local-First ИИ — вместо ненадёжного чат-бота")

    steps = [
        ("01", "Каналы + Щит ПДн", "CSV (cp1251/UTF-8), сайт, 2 бота, голос (faster-whisper оффлайн) и фото. Regex + NER скрывают ПДн ДО анализа."),
        ("02", "Опечатки + Локации", "Фонетическая нормализация опечаток + pymorphy3 извлекают корпус, аудиторию и сервис прямо из свободного текста."),
        ("03", "Эмбеддинги + Службы", "sergeyzh/rubert-mini-frida (129 МБ) + zero-shot маршрутизация под любой departments.csv без переобучения."),
        ("04", "Составные кластеры", "Смысл + жёсткий штраф за конфликт аудиторий и служб + причинные связи («нет сети» ↔ «не открыт UComplex»)."),
        ("05", "Local-First LLM + Guard", "Приоритет: локальная Strata → быстрый авто-резерв Cloud API → автономный режим без LLM. Валидатор ID."),
    ]
    for idx, (num, title, desc) in enumerate(steps):
        x = 0.55 + idx * 2.48
        add_box(s4, x, 1.8, 2.32, 3.55, WHITE if idx % 2 == 0 else MINT_TINT, line_color=BORDER)
        circ = s4.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x + 0.16), Inches(1.98), Inches(0.46), Inches(0.46))
        circ.fill.solid()
        circ.fill.fore_color.rgb = PETROL
        circ.line.fill.background()
        add_text(s4, x + 0.16, 2.02, 0.46, 0.36, num, size=12, bold=True, color=MINT_BRIGHT, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
        add_text(s4, x + 0.16, 2.55, 2.0, 0.6, title, size=14, bold=True, color=PETROL)
        add_text(s4, x + 0.16, 3.2, 2.0, 2.0, desc, size=12, color=TEXT_DARK)

    add_box(s4, 0.55, 5.65, 12.23, 0.95, AMBER_BG)
    add_text(
        s4, 0.8, 5.76, 11.75, 0.74,
        "Принцип надёжности: группировку делает математика, а не LLM — галлюцинации ID исключены. Встроен таймер-предохранитель: если локальная модель перегружена, система автоматически переключается на резерв без зависаний. Покрыто 23 автотестами pytest.",
        size=13, bold=True, color=AMBER_TXT, valign=MSO_ANCHOR.MIDDLE,
    )
    add_footer(s4, 4)
    add_notes(s4, "Мы построили гибрид: сначала Щит ПДн и нормализация опечаток, затем русские эмбеддинги с защитой от склейки разных комнат и служб. В приоритете локальная модель и локальный Whisper (152-ФЗ), с мгновенным автопереключением на резерв при перегрузке.")

    # === СЛАЙД 5: КИЛЛЕР-ФИЧИ И СЦЕНАРИЙ ДЕМО ===
    s5 = prs.slides.add_slide(blank)
    set_bg(s5, BG_LIGHT)
    add_header(s5, "Киллер-фичи и живой показ", "Замкнутый цикл: от голосового студента до PDF проректору")

    demo_steps = [
        ("1. Голос 🎤, фото 📸 и умный диалог", "В @MegaMozgQ_bot студент диктует жалобу голосом или кидает фото поломки. Если спросить «можно прикрепить фото?» — ИИ привяжет снимок прямо к его заявке и отправит инженеру."),
        ("2. Админ-панель (111 / 222) и Админ Mini App", "Отдельный защищённый вход на сайте и в @UniPulseAdm_Bot (/admin-miniapp): статусы «Решается · 14:00» / «Решена», Telegram ID авторов, Общий и Личный чаты служб."),
        ("3. Обратный Push + проверка закрытия 👍/👎", "Нажал «Решается 14:00» — всем пострадавшим в Telegram сам пришёл ответ! Нажал «Решена» — студенту пришёл опрос 👍/👎 (если 👎, проблема сама переоткрывается)."),
        ("4. Служебная записка PDF + «Уведомления»", "В 1 клик генерируется официальная служебная записка проректору ЧГУ (PDF с SLA и проверенными ID). На сайте в «Уведомлениях» — живые статусы работ и чат пользователей."),
    ]
    for i, (t, d) in enumerate(demo_steps):
        col = i % 2
        row = i // 2
        x = 0.6 + col * 6.2
        y = 1.82 + row * 2.24
        add_box(s5, x, y, 5.9, 1.98, WHITE, line_color=BORDER)
        add_text(s5, x + 0.25, y + 0.16, 5.4, 0.44, t, size=16, bold=True, color=TEAL)
        add_text(s5, x + 0.25, y + 0.66, 5.4, 1.18, d, size=13, color=TEXT_DARK)

    add_box(s5, 0.6, 6.26, 12.1, 0.48, PETROL)
    add_text(s5, 0.85, 6.32, 11.6, 0.36, "Всё работает вживую прямо сейчас — готовы принять голосовое, фото или любой CSV жюри на сцене!", size=14, bold=True, color=MINT_BRIGHT, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
    add_footer(s5, 5)
    add_notes(s5, "Главное отличие UniPulse — это не просто таблица с ИИ, а замкнутый живой процесс: голос и фото в боте, два аккаунта служб с единым чатом на сайте и в Telegram, обратный Push студентам с проверкой «Да/Нет» и готовая служебная записка проректору в PDF.")

    # === СЛАЙД 6: КАЧЕСТВО И НАДЁЖНОСТЬ (РЕАЛЬНЫЕ ЦИФРЫ: 100 НОВЫХ И ВСЕ 495) ===
    s6 = prs.slides.add_slide(blank)
    set_bg(s6, BG_LIGHT)
    add_header(s6, "Качество и надёжность ИИ", "Честная проверка: 100 новых (Holdout) и все 495 размеченных обращений")

    chart_data = CategoryChartData()
    chart_data.categories = ["Точность служб", "Macro-F1", "Кластеры ARI", "V-measure", "Pairwise F1"]
    chart_data.add_series("100 новых (Holdout)", (96.0, 93.1, 93.5, 96.9, 94.2))
    chart_data.add_series("Все размеченные (495)", (92.9, 91.6, 91.2, 97.0, 91.4))

    chart_shape = s6.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.6), Inches(1.75), Inches(6.9), Inches(4.85), chart_data
    )
    chart = chart_shape.chart
    chart.has_legend = True
    chart.has_title = True
    chart.chart_title.text_frame.text = "Метрики качества ИИ-ядра без LLM (%)"
    chart.chart_title.text_frame.paragraphs[0].font.size = Pt(14)
    chart.chart_title.text_frame.paragraphs[0].font.bold = True
    chart.chart_title.text_frame.paragraphs[0].font.name = FONT
    chart.value_axis.minimum_scale = 75.0
    chart.value_axis.maximum_scale = 100.0
    chart.series[0].format.fill.solid()
    chart.series[0].format.fill.fore_color.rgb = TEAL
    chart.series[1].format.fill.solid()
    chart.series[1].format.fill.fore_color.rgb = PETROL
    for ser in chart.series:
        ser.has_data_labels = True
        ser.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
        ser.data_labels.font.size = Pt(10)
        ser.data_labels.font.name = FONT

    tests = [
        ("Пропуски локации (пустые поля CSV)", "100.0%", "20/20 на 100 новых и все пропуски на 495 корректно восстановлены из текста."),
        ("Защита от ложных склеек (FMR ≤ 8%)", "96.3%", "Всего 3.65% ложных склеек на 495 обращениях (6.02% на 100 новых)."),
        ("Перефразирование и опечатки", "94.4%", "Pairwise Recall 94.4% + 21/22 (95.5%) в стресс-тесте опечаток студентов."),
        ("Щит персональных данных (152-ФЗ)", "100.0%", "0 утечек телефонов, email, ФИО и зачёток в карточки, публичный чат и PDF."),
    ]
    for i, (name, score, desc) in enumerate(tests):
        y = 1.75 + i * 1.24
        add_box(s6, 7.8, y, 4.9, 1.1, WHITE, line_color=BORDER)
        add_text(s6, 8.0, y + 0.08, 3.55, 0.35, name, size=13, bold=True, color=PETROL)
        add_box(s6, 11.6, y + 0.08, 0.95, 0.36, MINT_TINT)
        add_text(s6, 11.6, y + 0.1, 0.95, 0.32, score, size=12, bold=True, color=TEAL, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
        add_text(s6, 8.0, y + 0.46, 4.5, 0.56, desc, size=11, color=TEXT_MUTED)
    add_footer(s6, 6)
    add_notes(s6, "Во вкладке «Качество ИИ» жюри может в 1 клик проверить метрики без участия LLM. На 100 новых обращениях точность служб 96.0%, ARI 93.5%, F1 94.2%; на всех 495 обращениях доля ложных склеек всего 3.65%, все 4 стресс-теста пройдены.")

    # === СЛАЙД 7: ЭФФЕКТ И ЭКОНОМИЯ ВРЕМЕНИ ===
    s7 = prs.slides.add_slide(blank)
    set_bg(s7, BG_LIGHT)
    add_header(s7, "Практический эффект", "Измеримая экономия для служб и руководства ЧГУ")

    kpis = [
        ("1.16 с", "вместо 75 мин", "Полная проверка 100 новых обращений (ускорение в 3 879 раз)"),
        ("~11 с", "вместо 6.3 часа", "Разбор 500 обращений ЧГУ по 14 службам (консервативно 45 с/шт.)"),
        ("99.5%", "экономия времени", "Плюс снижение повторных жалоб за счёт авто-уведомлений «Решается · 14:00»"),
    ]
    for i, (big, sub, desc) in enumerate(kpis):
        x = 0.6 + i * 4.15
        bg_c = PETROL if i == 2 else WHITE
        txt_c = WHITE if i == 2 else PETROL
        sub_c = MINT_BRIGHT if i == 2 else TEAL
        desc_c = RGBColor(0xD2, 0xE8, 0xE4) if i == 2 else TEXT_MUTED
        add_box(s7, x, 1.85, 3.85, 2.85, bg_c, line_color=None if i == 2 else BORDER)
        add_text(s7, x + 0.25, 2.08, 3.35, 0.95, big, size=44, bold=True, color=txt_c)
        add_text(s7, x + 0.25, 3.08, 3.35, 0.42, sub, size=16, bold=True, color=sub_c)
        add_text(s7, x + 0.25, 3.58, 3.35, 0.98, desc, size=13, color=desc_c)

    add_box(s7, 0.6, 5.05, 12.1, 1.55, MINT_TINT, line_color=BORDER)
    add_text(s7, 0.85, 5.18, 11.6, 0.4, "Управленческая ценность для ЧГУ им. А.А. Кадырова", size=17, bold=True, color=PETROL)
    add_text(
        s7, 0.85, 5.62, 11.6, 0.85,
        "• Раннее выявление аварий (сеть, UComplex, отопление, СКУД) по ЭКГ-всплескам в день появления.\n• Прозрачный контроль закрытия (студент подтверждает 👍/👎) + служебная записка проректору в PDF одной кнопкой.",
        size=14, color=TEXT_DARK,
    )
    add_footer(s7, 7)
    add_notes(s7, "При консервативной оценке 45 секунд на одно обращение, разбор 500 жалоб ЧГУ занимает 6.3 часа. UniPulse делает это за 11 секунд, а автоматический статус «Решается · 14:00» снимает поток повторных звонков и сообщений в поддержку.")

    # === СЛАЙД 8: ЧЕСТНЫЕ ОГРАНИЧЕНИЯ И ЭТИКА ===
    s8 = prs.slides.add_slide(blank)
    set_bg(s8, BG_LIGHT)
    add_header(s8, "Надёжность, безопасность и границы", "Честный взгляд на ограничения и 152-ФЗ")

    add_box(s8, 0.6, 1.8, 5.9, 4.75, WHITE, line_color=BORDER)
    add_text(s8, 0.85, 2.0, 5.4, 0.45, "Что гарантировано уже сейчас", size=19, bold=True, color=TEAL)
    guarantees = [
        "152-ФЗ: Щит ПДн скрывает ФИО, телефоны, email и зачётки до анализа; поддерживается локальная LLM и оффлайн-распознавание голоса (faster-whisper).",
        "Разделение прав: главная страница работает только на чтение; управление статусами и TG ID авторов — только в защищённой паролем Админ-панели.",
        "0 галлюцинаций ID: каждая карточка и служебная записка привязаны к реальным исходным обращениям и математическому объяснению.",
        "Отказоустойчивость: жёсткий лимит времени + автопереключение Local → Cloud → автономный режим без LLM.",
    ]
    for idx, g in enumerate(guarantees):
        add_text(s8, 0.85, 2.55 + idx * 0.96, 5.4, 0.9, f"•  {g}", size=13, color=TEXT_DARK)

    add_box(s8, 6.8, 1.8, 5.9, 4.75, WHITE, line_color=BORDER)
    add_text(s8, 7.05, 2.0, 5.4, 0.45, "Честные ограничения прототипа", size=19, bold=True, color=CORAL)
    limits = [
        "Короткие размытые жалобы без локации («всё плохо») намеренно остаются одиночными, чтобы не создавать ложных объединений.",
        "Сарказм и неофициальные прозвища корпусов требуют пополнения локального словаря синонимов ЧГУ.",
        "Доля ложных склеек (3.65%–6.02%) сведена ниже порога 8%, но финальное решение всегда остаётся за сотрудником службы.",
        "Для нагрузки >10 000 обращений/мес. потребуется переход с локального хранилища на PostgreSQL + pgvector и токен-авторизация API.",
    ]
    for idx, lim in enumerate(limits):
        add_text(s8, 7.05, 2.55 + idx * 0.96, 5.4, 0.9, f"•  {lim}", size=13, color=TEXT_DARK)
    add_footer(s8, 8)
    add_notes(s8, "Мы честно обозначаем границы прототипа и сразу закладываем защиту 152-ФЗ: главная страница открыта только на чтение, личные ID студентов скрыты от публики, а при переходе в прод достаточно заменить хранилище на PostgreSQL + pgvector.")

    # === СЛАЙД 9: ПЛАН ВНЕДРЕНИЯ В ЧГУ ===
    s9 = prs.slides.add_slide(blank)
    set_bg(s9, BG_LIGHT)
    add_header(s9, "Перспектива и внедрение", "Поэтапный план запуска UniPulse в ЧГУ им. А.А. Кадырова")

    stages = [
        ("Этап 1 · Пилот (1 месяц)", "1–2 учебных корпуса", [
            "Импорт реальных CSV-выгрузок обращений и справочника 14 служб ЧГУ.",
            "Настройка словаря корпусов, общежитий и ролей операторов в Админ-панели.",
            "Еженедельные PDF-отчёты и служебные записки для проректоров.",
        ]),
        ("Этап 2 · Живые каналы (2–3 мес.)", "Боты + коннектор UComplex", [
            "Подключение студенческого и служебного Telegram-ботов (голос, фото, Push).",
            "Интеграция по REST API / вебхуку с порталом UComplex и почтой служб.",
            "Перенос локальной LLM и Whisper на внутренний GPU-сервер ЧГУ (152-ФЗ).",
        ]),
        ("Этап 3 · Весь университет (4–6 мес.)", "Единый цифровой пульс ЧГУ", [
            "Автоматический контроль SLA и обратная проверка закрытия студентами.",
            "Прогнозирование сезонных пиков (сессия, начало отопительного сезона).",
            "Аналитический кабинет ректората на PostgreSQL + pgvector.",
        ]),
    ]
    for i, (stage, sub, bullets) in enumerate(stages):
        x = 0.6 + i * 4.15
        add_box(s9, x, 1.85, 3.85, 4.7, WHITE if i < 2 else MINT_TINT, line_color=BORDER)
        add_box(s9, x + 0.22, 2.08, 3.41, 0.48, PETROL if i == 2 else TEAL)
        add_text(s9, x + 0.28, 2.13, 3.3, 0.38, stage, size=14, bold=True, color=WHITE, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
        add_text(s9, x + 0.22, 2.7, 3.41, 0.4, sub, size=14, bold=True, color=PETROL)
        for j, b in enumerate(bullets):
            add_text(s9, x + 0.22, 3.22 + j * 1.05, 3.41, 0.95, f"•  {b}", size=13, color=TEXT_DARK)
    add_footer(s9, 9)
    add_notes(s9, "Внедрение в ЧГУ мягкое и поэтапное: сначала пилот на CSV-выгрузках, затем уже готовые Telegram-боты с интеграцией UComplex и перенос локальных моделей на сервер университета.")

    # === СЛАЙД 10: ИТОГИ И ССЫЛКИ (Dark Petrol) ===
    s10 = prs.slides.add_slide(blank)
    set_bg(s10, PETROL)
    add_text(s10, 0.8, 0.95, 8.8, 0.4, "UNIPULSE · NEUROVISION LAB / ЧГУ ИМ. А.А. КАДЫРОВА", size=12, bold=True, color=MINT_BRIGHT)
    add_text(s10, 0.8, 1.58, 11.5, 1.4, "От сотен обращений —\nк единой картине решений", size=44, bold=True, color=WHITE)
    add_text(
        s10, 0.8, 3.35, 9.6, 1.25,
        "Полностью работающая система: веб-дашборд, Админ-панель (111/222 + чаты + PDF-записки), 2 Telegram-бота и 2 Mini App с голосом, фото и обратным Push студентам. Проверено на 100 новых (96.0% точность, 93.5% ARI, 0% утечки ПДн) и 23 автотестах.",
        size=16, color=RGBColor(0xD4, 0xEC, 0xE7),
    )

    add_box(s10, 0.8, 4.92, 11.7, 1.5, PETROL_SOFT, line_color=TEAL)
    add_text(s10, 1.1, 5.12, 5.5, 0.38, "Репозиторий и запуск за 3 команды (GitHub):", size=14, bold=True, color=MINT_BRIGHT)
    add_text(s10, 1.1, 5.58, 5.8, 0.5, "https://github.com/klasnas95/UniPulse", size=16, bold=True, color=WHITE)
    add_text(s10, 7.0, 5.12, 5.2, 0.38, "Технологический стек:", size=14, bold=True, color=MINT_BRIGHT)
    add_text(s10, 7.0, 5.58, 5.2, 0.55, "FastAPI · React · aiogram 3 · rubert-mini-frida\nfaster-whisper · ReportLab · Docker · 23 pytest", size=13, color=WHITE)

    add_footer(s10, 10, dark=True)
    add_notes(s10, "Спасибо за внимание! Весь исходный код, датасеты, 23 автотеста, скринкаст и инструкция запуска уже на GitHub. Буду рад ответить на вопросы и показать живую работу системы прямо сейчас!")

    prs.save(str(out_path))
    print(f"Saved presentation: {out_path} ({len(prs.slides)} slides)")
    return out_path


if __name__ == "__main__":
    build()
