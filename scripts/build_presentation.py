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

# Фирменная палитра UniPulse (согласована с кейсом NeuroVision Lab)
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
    add_text(slide, 0.6, 6.95, 8.5, 0.35, "UniPulse · ЧГУ им. А.А. Кадырова / NeuroVision Lab · 10–12 декабря 2026", size=10, color=color)
    add_text(slide, 11.7, 6.95, 1.0, 0.35, f"{slide_num:02d} / 10", size=10, bold=True, color=color, align=PP_ALIGN.RIGHT)


def add_header(slide, kicker: str, title: str) -> None:
    add_text(slide, 0.6, 0.42, 10.0, 0.3, kicker, size=11, bold=True, color=TEAL)
    add_text(slide, 0.6, 0.72, 12.1, 0.75, title, size=32, bold=True, color=PETROL)


def add_notes(slide, text: str) -> None:
    notes = slide.notes_slide
    notes.notes_text_frame.text = text


def build() -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # === СЛАЙД 1: ТИТУЛЬНЫЙ (Dark Petrol) ===
    s1 = prs.slides.add_slide(blank)
    set_bg(s1, PETROL)
    # Концентрический мотив «пульса» справа
    for radius, col in [(2.4, RGBColor(0x14, 0x3D, 0x48)), (1.75, RGBColor(0x1B, 0x4E, 0x5B)), (1.1, RGBColor(0x23, 0x62, 0x70))]:
        cx, cy = 10.3, 3.65
        oval = s1.shapes.add_shape(MSO_SHAPE.OVAL, Inches(cx - radius), Inches(cy - radius), Inches(radius * 2), Inches(radius * 2))
        oval.fill.background()
        oval.line.color.rgb = col
        oval.line.width = Pt(1.5)
    # Точка пульса в центре кругов
    dot = s1.shapes.add_shape(MSO_SHAPE.OVAL, Inches(10.12), Inches(3.47), Inches(0.36), Inches(0.36))
    dot.fill.solid()
    dot.fill.fore_color.rgb = MINT_BRIGHT
    dot.line.fill.background()

    badge = add_box(s1, 0.7, 0.9, 2.35, 0.44, TEAL, rounded=True)
    add_text(s1, 0.7, 0.94, 2.35, 0.36, "КЕЙС 02 · ХАКАТОН ПО ИИ", size=11, bold=True, color=WHITE, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
    add_text(s1, 0.7, 1.75, 7.6, 1.1, "UniPulse", size=58, bold=True, color=WHITE)
    add_text(s1, 0.7, 2.95, 7.6, 0.9, "Цифровой пульс университета", size=30, bold=True, color=MINT_BRIGHT)
    add_text(
        s1, 0.7, 4.0, 7.4, 1.1,
        "Гибридная ИИ-система выявления системных проблем ЧГУ по обращениям студентов и сотрудников — от разрозненных сообщений к проверяемым управленческим решениям",
        size=16, color=RGBColor(0xD8, 0xEC, 0xE8),
    )
    add_box(s1, 0.7, 5.45, 6.2, 0.62, PETROL_SOFT, line_color=TEAL, rounded=True)
    add_text(s1, 0.9, 5.56, 5.8, 0.42, "СИГНАЛЫ  →  ЩИТ ПДн  →  АНАЛИЗ ИИ  →  ДЕЙСТВИЯ", size=13, bold=True, color=MINT_BRIGHT, valign=MSO_ANCHOR.MIDDLE)
    add_footer(s1, 1, dark=True)
    add_notes(s1, "Добрый день! Представляю UniPulse — цифровой пульс университета. Это работающий ИИ-сервис, который превращает сотни разрозненных жалоб студентов и сотрудников в понятные карточки системных проблем для руководства ЧГУ.")

    # === СЛАЙД 2: ПРОБЛЕМА И АКТУАЛЬНОСТЬ ===
    s2 = prs.slides.add_slide(blank)
    set_bg(s2, BG_LIGHT)
    add_header(s2, "Проблема и актуальность", "Сигналы есть. Общей картины нет")

    left_cards = [
        ("Разрозненные каналы", "Обращения приходят в свободной форме: UComplex, деканат, чаты, таблицы Excel. Зачастую корпус и аудитория не заполнены."),
        ("Одна проблема — десятки формулировок", "«Не работает интернет в 305», «не открывается UComplex в каб. 305», «пропала сеть в компьютерном классе 305» — без ИИ это 3 разные строки."),
        ("Потеря времени и контекста", "На ручной разбор 350–400 обращений уходит 4–5 часов работы аналитика. Системные сбои замечают слишком поздно."),
    ]
    for i, (h, body) in enumerate(left_cards):
        y = 1.75 + i * 1.62
        add_box(s2, 0.6, y, 7.55, 1.42, WHITE, line_color=BORDER)
        add_text(s2, 0.85, y + 0.16, 7.0, 0.38, h, size=18, bold=True, color=PETROL)
        add_text(s2, 0.85, y + 0.56, 7.05, 0.75, body, size=14, color=TEXT_MUTED)

    add_box(s2, 8.5, 1.75, 4.2, 4.66, PETROL)
    add_text(s2, 8.85, 2.05, 3.5, 0.4, "Пример из практики вуза", size=13, bold=True, color=MINT_BRIGHT)
    add_text(s2, 8.85, 2.55, 3.5, 1.15, "345 сообщений\nза 2 недели", size=30, bold=True, color=WHITE)
    add_text(s2, 8.85, 3.85, 3.5, 1.3, "Среди них скрыты 20 системных инцидентов и 51 единичный сигнал. Руководству нужна не лента текста, а приоритетная карта действий.", size=14, color=RGBColor(0xCC, 0xE5, 0xE0))
    add_box(s2, 8.85, 5.45, 3.5, 0.65, PETROL_SOFT, line_color=TEAL)
    add_text(s2, 9.0, 5.56, 3.2, 0.42, "Цель: < 10 сек вместо 4+ часов", size=14, bold=True, color=MINT_BRIGHT, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
    add_footer(s2, 2)
    add_notes(s2, "Главная боль любого крупного вуза: сообщений сотни, но единой картины нет. Одну и ту же поломку студенты описывают совершенно разными словами, часто забывают указать корпус. Наш прототип решает эту задачу за секунды.")

    # === СЛАЙД 3: РЕШЕНИЕ (С РЕАЛЬНЫМ СКРИНШОТОМ ПРОДУКТА) ===
    s3 = prs.slides.add_slide(blank)
    set_bg(s3, BG_LIGHT)
    add_header(s3, "Решение", "UniPulse: сайт для руководства + Telegram-бот в реальном времени")

    pillars = [
        ("1. Понять", "Умный загрузчик CSV (UTF-8 / Windows-1251), Щит ПДн до анализа, извлечение корпуса, аудитории и сервиса из свободного текста, динамическая классификация по departments.csv."),
        ("2. Связать", "Двухуровневая кластеризация: локальные инциденты (аудитория) и системные сбои (корпус / весь вуз) с защитой от ложных склеек и ЭКГ-графиком аномалий."),
        ("3. Предложить и проверить", "Карточки проблем с исходными ID, панелью «Почему объединено?», кнопками проверки человеком (подтвердить / открепить / объединить) и экспортом CSV / JSON / PDF."),
    ]
    for i, (t, d) in enumerate(pillars):
        y = 1.75 + i * 1.62
        add_box(s3, 0.6, y, 7.6, 1.42, WHITE if i != 1 else MINT_TINT, line_color=BORDER)
        add_text(s3, 0.85, y + 0.14, 7.1, 0.36, t, size=18, bold=True, color=PETROL)
        add_text(s3, 0.85, y + 0.54, 7.1, 0.78, d, size=14, color=TEXT_DARK)

    # Правая часть — реальный скриншот работающего мобильного интерфейса!
    add_box(s3, 8.65, 1.68, 3.95, 5.05, PETROL, rounded=True)
    if SCREENSHOT_PATH.exists():
        s3.shapes.add_picture(str(SCREENSHOT_PATH), Inches(9.42), Inches(1.82), height=Inches(4.76))
    else:
        add_text(s3, 8.9, 3.7, 3.4, 0.8, "Адаптивный веб-дашборд\n+ Telegram-бот", size=16, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
    add_footer(s3, 3)
    add_notes(s3, "Вот как выглядит наш готовый продукт. Он адаптивен под телефон и ПК, плюс подключён живой Telegram-бот: любой студент или член жюри пишет жалобу боту — и через 2 секунды она скрывает ПДн, определяет службу и обновляет счётчик на сайте.")

    # === СЛАЙД 4: АРХИТЕКТУРА И ВЫБОР МЕТОДОВ ===
    s4 = prs.slides.add_slide(blank)
    set_bg(s4, BG_LIGHT)
    add_header(s4, "Техническая архитектура", "Почему гибридный ИИ, а не просто запрос в чат-бот")

    steps = [
        ("01", "Smart CSV + Щит ПДн", "Автоопределение cp1251/UTF-8 и колонок. Regex + русский NER скрывают ФИО, телефоны, email и зачётки ДО анализа."),
        ("02", "Признаки + pymorphy3", "Восстановление пропущенных корпуса и аудитории из текста («в 305-й» → room=305), выделение сервисов (UComplex, Wi-Fi)."),
        ("03", "Эмбеддинги + Классификация", "sergeyzh/rubert-mini-frida (129 МБ, быстрый CPU/GPU) + zero-shot классификация под любой departments.csv."),
        ("04", "Составная кластеризация", "Дистанция = смысл + штраф за конфликт аудиторий/корпусов/дат + бонус совпадения. Локальный и системный уровни."),
        ("05", "Переключатель LLM + Guard", "Облачный API / локальная Strata (Qwen4, 152-ФЗ) / автономный резерв без LLM. Жёсткая проверка реальных ID."),
    ]
    for idx, (num, title, desc) in enumerate(steps):
        x = 0.55 + idx * 2.48
        add_box(s4, x, 1.8, 2.32, 3.55, WHITE if idx % 2 == 0 else MINT_TINT, line_color=BORDER)
        circ = s4.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x + 0.16), Inches(1.98), Inches(0.46), Inches(0.46))
        circ.fill.solid()
        circ.fill.fore_color.rgb = PETROL
        circ.line.fill.background()
        add_text(s4, x + 0.16, Inches(0.0).inches + 2.02, 0.46, 0.36, num, size=12, bold=True, color=MINT_BRIGHT, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
        add_text(s4, x + 0.16, 2.55, 2.0, 0.6, title, size=14, bold=True, color=PETROL)
        add_text(s4, x + 0.16, 3.2, 2.0, 2.0, desc, size=12, color=TEXT_DARK)

    add_box(s4, 0.55, 5.65, 12.23, 0.95, AMBER_BG)
    add_text(
        s4, 0.8, 5.78, 11.75, 0.7,
        "Принцип надёжности: каждая карточка помечена как гипотеза ИИ с объяснением («Почему объединено?»). Если внешний API недоступен, система мгновенно переходит на локальную модель Strata или детерминированный фактологический режим без галлюцинаций.",
        size=13, bold=True, color=AMBER_TXT, valign=MSO_ANCHOR.MIDDLE,
    )
    add_footer(s4, 4)
    add_notes(s4, "Мы специально не стали просто отправлять CSV в LLM: это дорого, медленно и приводит к выдуманным фактам. Вместо этого ИИ выполняет содержательную работу: русские эмбеддинги, доменная матрица расстояний, защита от ложных склеек и пост-проверка ID.")

    # === СЛАЙД 5: СЦЕНАРИЙ ЖИВОЙ ДЕМОНСТРАЦИИ ===
    s5 = prs.slides.add_slide(blank)
    set_bg(s5, BG_LIGHT)
    add_header(s5, "Живая демонстрация", "Проверка на новых данных прямо сейчас")

    demo_steps = [
        ("Шаг 1 · Загрузка чужого CSV", "Загружаем незнакомый набор (в том числе Excel в кодировке Windows-1251 с разделителем «;» и другими названиями колонок)."),
        ("Шаг 2 · Пульс и карточка", "Смотрим красный пик на ЭКГ-графике, открываем карточку и панель «Почему объединено?» с подсветкой слов и исходными ID."),
        ("Шаг 3 · Живая жалоба из Telegram", "Отправляем обращение с вымышленным телефоном и ФИО → Щит ПДн скрывает их, бот отвечает службой и обновляет сайт."),
        ("Шаг 4 · Проверка оператором и PDF", "Подтверждаем карточку, открепляем спорное обращение и скачиваем готовый управленческий PDF-отчёт и CSV."),
    ]
    for i, (t, d) in enumerate(demo_steps):
        col = i % 2
        row = i // 2
        x = 0.6 + col * 6.2
        y = 1.85 + row * 2.25
        add_box(s5, x, y, 5.9, 1.95, WHITE, line_color=BORDER)
        add_text(s5, x + 0.25, y + 0.2, 5.4, 0.45, t, size=18, bold=True, color=TEAL)
        add_text(s5, x + 0.25, y + 0.72, 5.4, 1.05, d, size=14, color=TEXT_DARK)

    add_box(s5, 0.6, 6.25, 12.1, 0.5, PETROL)
    add_text(s5, 0.85, 6.32, 11.6, 0.36, "Готовы принять любой тестовый CSV от жюри прямо во время защиты!", size=14, bold=True, color=MINT_BRIGHT, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
    add_footer(s5, 5)
    add_notes(s5, "Сейчас переходим к живому показу с телефона (и при наличии — на проекторе): загрузим незнакомый набор, проверим Щит ПДн через Telegram-бота и выгрузим готовый PDF-отчёт.")

    # === СЛАЙД 6: КАЧЕСТВО И НАДЁЖНОСТЬ (РЕАЛЬНЫЕ ЦИФРЫ + ГРАФИК) ===
    s6 = prs.slides.add_slide(blank)
    set_bg(s6, BG_LIGHT)
    add_header(s6, "Качество и надёжность ИИ", "Проверено на 150 незнакомых обращениях (Holdout) и 4 стресс-тестах")

    # Нативный столбиковый график метрик слева
    chart_data = CategoryChartData()
    chart_data.categories = ["Точность служб", "Macro-F1", "Кластеры ARI", "V-measure", "Pairwise F1"]
    chart_data.add_series("Holdout (150 новых)", (94.0, 93.8, 94.8, 97.8, 95.1))
    chart_data.add_series("Demo (345 обращ.)", (91.6, 90.0, 90.5, 96.0, 90.8))

    chart_shape = s6.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.6), Inches(1.75), Inches(6.9), Inches(4.85), chart_data
    )
    chart = chart_shape.chart
    chart.has_legend = True
    chart.has_title = True
    chart.chart_title.text_frame.text = "Метрики качества UniPulse (%)"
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

    # Справа — 4 стресс-теста (100% пройдено!)
    tests = [
        ("Пропуски локации (пустые поля CSV)", "100.0%", "27/27 на Holdout и 96/96 на Demo восстановлены или корректно сгруппированы."),
        ("Защита от ложных совпадений", "94.7%", "False Merge Rate = 5.32% (порог ≤ 8%): разные аудитории не склеиваются."),
        ("Перефразирование без общих слов", "95.6%", "Pairwise Recall на Holdout — связывает разные описания одного сбоя."),
        ("Щит персональных данных (ПДн)", "100.0%", "0 утечек телефонов, email, зачёток и ФИО в карточки и экспорт."),
    ]
    for i, (name, score, desc) in enumerate(tests):
        y = 1.75 + i * 1.24
        add_box(s6, 7.8, y, 4.9, 1.1, WHITE, line_color=BORDER)
        add_text(s6, 8.0, y + 0.1, 3.55, 0.35, name, size=13, bold=True, color=PETROL)
        add_box(s6, 11.6, y + 0.1, 0.95, 0.36, MINT_TINT)
        add_text(s6, 11.6, y + 0.12, 0.95, 0.32, score, size=12, bold=True, color=TEAL, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
        add_text(s6, 8.0, y + 0.48, 4.5, 0.54, desc, size=11, color=TEXT_MUTED)
    add_footer(s6, 6)
    add_notes(s6, "Мы честно разделили данные на демо-набор и независимый holdout-набор из 150 новых обращений. На незнакомых данных точность маршрутизации 94%, качество кластеризации ARI 94.8%, доля ложных склеек всего 5.3%, и все 4 стресс-теста пройдены.")

    # === СЛАЙД 7: ЭФФЕКТ И ЭКОНОМИЯ ВРЕМЕНИ ===
    s7 = prs.slides.add_slide(blank)
    set_bg(s7, BG_LIGHT)
    add_header(s7, "Практический эффект", "Сравнение ручного разбора и UniPulse на одном наборе")

    kpis = [
        ("1.36 с", "вместо 112.5 мин", "Обработка 150 новых обращений (ускорение в 4 963 раза)"),
        ("10.1 с", "вместо 4.3 часа", "Полный разбор 345 обращений (консервативно 45 сек/шт. вручную)"),
        ("99.8%", "экономия времени", "Аналитик тратит время на проверку гипотез, а не чтение повторов"),
    ]
    for i, (big, sub, desc) in enumerate(kpis):
        x = 0.6 + i * 4.15
        bg_c = PETROL if i == 2 else WHITE
        txt_c = WHITE if i == 2 else PETROL
        sub_c = MINT_BRIGHT if i == 2 else TEAL
        desc_c = RGBColor(0xD2, 0xE8, 0xE4) if i == 2 else TEXT_MUTED
        add_box(s7, x, 1.85, 3.85, 2.85, bg_c, line_color=None if i == 2 else BORDER)
        add_text(s7, x + 0.25, 2.1, 3.35, 0.95, big, size=44, bold=True, color=txt_c)
        add_text(s7, x + 0.25, 3.1, 3.35, 0.42, sub, size=16, bold=True, color=sub_c)
        add_text(s7, x + 0.25, 3.6, 3.35, 0.95, desc, size=13, color=desc_c)

    add_box(s7, 0.6, 5.05, 12.1, 1.55, MINT_TINT, line_color=BORDER)
    add_text(s7, 0.85, 5.2, 11.6, 0.4, "Управленческая ценность для руководства ЧГУ", size=17, bold=True, color=PETROL)
    add_text(
        s7, 0.85, 5.65, 11.6, 0.8,
        "• Раннее обнаружение острых аварий (сеть, отопление, СКУД) по ЭКГ-всплескам в день их появления.\n• Прозрачный контроль SLA по подразделениям и готовый еженедельный PDF-отчёт проректору одной кнопкой.",
        size=14, color=TEXT_DARK,
    )
    add_footer(s7, 7)
    add_notes(s7, "При консервативной оценке 45 секунд на ручное чтение и сверку одного обращения, разбор 345 жалоб занимает больше 4 часов. UniPulse выполняет это за 10 секунд — аналитику остаётся только за 5 минут подтвердить приоритетные карточки.")

    # === СЛАЙД 8: ЧЕСТНЫЕ ОГРАНИЧЕНИЯ И ЭТИКА ===
    s8 = prs.slides.add_slide(blank)
    set_bg(s8, BG_LIGHT)
    add_header(s8, "Надёжность, этика и границы применимости", "Честный взгляд на ограничения и защиту данных")

    add_box(s8, 0.6, 1.8, 5.9, 4.75, WHITE, line_color=BORDER)
    add_text(s8, 0.85, 2.0, 5.4, 0.45, "Что мы гарантируем уже сейчас", size=19, bold=True, color=TEAL)
    guarantees = [
        "152-ФЗ и приватность: Щит ПДн маскирует ФИО, телефоны, email и зачётки до любого ИИ-анализа; поддерживается 100% локальный режим (Strata / GGUF).",
        "Никаких «чёрных ящиков»: каждая карточка хранит реальные ID обращений и математическое объяснение связи.",
        "Человек принимает решение: связь всегда помечена как гипотеза; оператор подтверждает, открепляет или объединяет карточки.",
        "Отказоустойчивость: при сбое облачного API система переходит на локальную модель или фактологический режим без LLM.",
    ]
    for idx, g in enumerate(guarantees):
        add_text(s8, 0.85, 2.58 + idx * 0.95, 5.4, 0.88, f"•  {g}", size=13, color=TEXT_DARK)

    add_box(s8, 6.8, 1.8, 5.9, 4.75, WHITE, line_color=BORDER)
    add_text(s8, 7.05, 2.0, 5.4, 0.45, "Честные ограничения прототипа", size=19, bold=True, color=CORAL)
    limits = [
        "Короткие и размытые жалобы без локации («всё плохо», «помогите») невозможно автоматически привязать к конкретной аудитории — они остаются в единичных сигналах.",
        "Сарказм и скрытый контекст (например, неофициальные прозвища корпусов) требуют пополнения словаря синонимов ЧГУ.",
        "Ложные склейки (5.3% на holdout) полностью не исключены при одинаковом тексте и пропущенной аудитории — поэтому обязательна проверка оператором.",
        "Для промышленной нагрузки >10 000 обращений в месяц потребуется переход с памяти на PostgreSQL + pgvector.",
    ]
    for idx, lim in enumerate(limits):
        add_text(s8, 7.05, 2.58 + idx * 0.95, 5.4, 0.88, f"•  {lim}", size=13, color=TEXT_DARK)
    add_footer(s8, 8)
    add_notes(s8, "Мы честно обозначаем границы системы: короткие бессодержательные жалобы без локации остаются единичными, чтобы не плодить ложные объединения. А переключатель на локальную модель решает вопрос соблюдения 152-ФЗ внутри контура ЧГУ.")

    # === СЛАЙД 9: ПЛАН ВНЕДРЕНИЯ В ЧГУ ===
    s9 = prs.slides.add_slide(blank)
    set_bg(s9, BG_LIGHT)
    add_header(s9, "Перспектива и внедрение", "Поэтапный план внедрения UniPulse в ЧГУ им. А.А. Кадырова")

    stages = [
        ("Этап 1 · Пилот (1 месяц)", "1–2 учебных корпуса", [
            "Еженедельный импорт CSV-выгрузок обращений и справочника служб ЧГУ.",
            "Настройка словаря корпусов, общежитий и сервисов университета.",
            "Обучение операторов ЦИТ и АХЧ работе с карточками и PDF-отчётами.",
        ]),
        ("Этап 2 · Живые каналы (2–3 мес.)", "Telegram + коннектор UComplex", [
            "Запуск официального Telegram-бота ЧГУ для приёма обращений студентов.",
            "Интеграция по REST API / вебхуку с порталом UComplex и почтой служб.",
            "Перенос локальной LLM на внутренний GPU-сервер вуза (полный 152-ФЗ).",
        ]),
        ("Этап 3 · Весь университет (4–6 мес.)", "Единый цифровой пульс ЧГУ", [
            "Автоматический контроль SLA и обратная связь студентам о статусе ремонта.",
            "Прогнозирование сезонных пиков (сессия, начало отопительного сезона).",
            "Аналитический кабинет ректората с историей динамики по корпусам.",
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
    add_notes(s9, "Внедрение в ЧГУ не требует дорогой перестройки ИТ-инфраструктуры: в первый месяц достаточно CSV-выгрузок, во второй подключаем уже готового Telegram-бота и API UComplex, а затем переводим ИИ на локальный сервер вуза.")

    # === СЛАЙД 10: ИТОГИ И ССЫЛКИ (Dark Petrol) ===
    s10 = prs.slides.add_slide(blank)
    set_bg(s10, PETROL)
    add_text(s10, 0.8, 1.0, 8.5, 0.4, "UNIPULSE · NEUROVISION LAB / ЧГУ ИМ. А.А. КАДЫРОВА", size=12, bold=True, color=MINT_BRIGHT)
    add_text(s10, 0.8, 1.65, 11.5, 1.4, "От сотен обращений —\nк единой картине решений", size=44, bold=True, color=WHITE)
    add_text(
        s10, 0.8, 3.45, 7.6, 1.2,
        "Работающий прототип (веб + Telegram-бот), проверенный на незнакомых данных (ARI 94.8%, 0% утечки ПДн), с гибким переключением Облачный API / Локальная модель / Автономный режим.",
        size=17, color=RGBColor(0xD4, 0xEC, 0xE7),
    )

    add_box(s10, 0.8, 4.95, 11.7, 1.45, PETROL_SOFT, line_color=TEAL)
    add_text(s10, 1.1, 5.15, 5.5, 0.4, "Исходный код и запуск за 3 команды (GitHub):", size=14, bold=True, color=MINT_BRIGHT)
    add_text(s10, 1.1, 5.62, 5.8, 0.5, "https://github.com/klasnas95/unipulse", size=15, color=WHITE)
    add_text(s10, 7.2, 5.15, 5.0, 0.4, "Стек и готовность:", size=14, bold=True, color=MINT_BRIGHT)
    add_text(s10, 7.2, 5.62, 5.0, 0.5, "FastAPI · React · aiogram 3 · rubert-mini-frida · Docker", size=14, color=WHITE)

    add_footer(s10, 10, dark=True)
    add_notes(s10, "Спасибо за внимание! Весь код, датасеты, автотесты и инструкция запуска лежат на GitHub. Буду рад ответить на ваши вопросы и прогнать ваш тестовый CSV прямо сейчас.")

    prs.save(str(OUT_PPTX))
    print(f"Saved presentation: {OUT_PPTX} ({len(prs.slides)} slides)")


if __name__ == "__main__":
    build()
