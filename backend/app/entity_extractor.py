"""Извлечение структурированных признаков из обращений (правила + pymorphy3)."""

from __future__ import annotations

import re
from functools import lru_cache

from .models import ExtractedEntities

try:
    import pymorphy3

    _MORPH = pymorphy3.MorphAnalyzer()
except Exception:  # pragma: no cover
    _MORPH = None

# Нормализация корпусов ЧГУ
BUILDING_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Главный корпус", re.compile(r"(?i)\b(?:главн\w*\s+корпус\w*|гук|гк)\b")),
    ("Общежитие №1", re.compile(r"(?i)\b(?:общежити\w*|общаг\w*)\s*(?:№|n|#)?\s*1\b|\b1[\-\s]*(?:е|м|го|ом)?\s*общежити\w*|\bперв\w*\s+общежити\w*")),
    ("Общежитие №2", re.compile(r"(?i)\b(?:общежити\w*|общаг\w*)\s*(?:№|n|#)?\s*2\b|\b2[\-\s]*(?:е|м|го|ом)?\s*общежити\w*|\bвтор\w*\s+общежити\w*")),
    ("Корпус 1", re.compile(r"(?i)\b(?:корпус\w*\s*(?:№|n|#)?\s*1|1[\-\s]*(?:й|го|м|ом)?\s*корпус\w*|перв\w*\s+корпус\w*|к1)\b")),
    ("Корпус 2", re.compile(r"(?i)\b(?:корпус\w*\s*(?:№|n|#)?\s*2|2[\-\s]*(?:й|го|м|ом)?\s*корпус\w*|втор\w*\s+корпус\w*|к2)\b")),
    ("Корпус 3", re.compile(r"(?i)\b(?:корпус\w*\s*(?:№|n|#)?\s*3|3[\-\s]*(?:й|го|м|ом)?\s*корпус\w*|треть\w*\s+корпус\w*|к3)\b")),
    ("Корпус 4", re.compile(r"(?i)\b(?:корпус\w*\s*(?:№|n|#)?\s*4|4[\-\s]*(?:й|го|м|ом)?\s*корпус\w*|четв[её]рт\w*\s+корпус\w*|к4)\b")),
]

# Извлечение аудитории / кабинета (устойчиво к формулировкам «305-й аудитории», «кабинете 305», «ауд. 305»)
ROOM_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"(?i)\b(?:аудитори\w*|ауд\.?|кабинет\w*|каб\.?|класс\w*|комнат\w*)\s*(?:№|n|#)?\s*(\d{3}[а-яa-z]?)\b"),
    re.compile(r"(?i)\b(\d{3}[а-яa-z]?)(?:[\-\s]*(?:й|я|ю|й|м|ом|ой|ую))?\s*(?:аудитори\w*|ауд\.?|кабинет\w*|каб\.?|компьютерн\w*\s+класс\w*|поточн\w*\s+аудитори\w*|класс\w*)\b"),
    re.compile(r"(?i)\bв\s+(\d{3})[\-\s]*(?:й|ю|м|ой)\b"),
    re.compile(r"(?i)\bзал\w*\s+(\d{3})\b"),
]

# Именованные локации (когда нет 3-значного номера аудитории)
NAMED_ROOMS: list[tuple[str, re.Pattern[str]]] = [
    ("Столовая", re.compile(r"(?i)\b(?:столов\w*|буфет\w*)\b")),
    ("Прачечная", re.compile(r"(?i)\b(?:прачечн\w*|стиральн\w*)\b")),
    ("Холл", re.compile(r"(?i)\b(?:холл\w*|центральн\w*\s+вход\w*|главн\w*\s+вход\w*|на\s+входе)\b")),
    ("Двор", re.compile(r"(?i)\b(?:двор\w*|парковк\w*|уличн\w*\s+фонар\w*|территори\w*)\b")),
    ("Калитка", re.compile(r"(?i)\b(?:калитк\w*|ворот\w*)\b")),
    ("Кухня", re.compile(r"(?i)\bкухн\w*\b")),
    ("Библиотека", re.compile(r"(?i)\b(?:библиотек\w*|читальн\w*\s+зал\w*)\b")),
]

PAIR_WORDS = {
    "перв": 1,
    "втор": 2,
    "трет": 3,
    "четверт": 4,
    "четвёрт": 4,
    "пят": 5,
    "шест": 6,
}

RE_PAIR_NUM = re.compile(r"(?i)\b([1-6])[\-\s]*(?:й|я|ой)?\s*пар[аеуы]\b")
RE_PAIR_WORD = re.compile(r"(?i)\b(перв|втор|трет|четв[её]рт|пят|шест)\w*\s+пар[аеуы]\b")
RE_FLOOR = re.compile(r"(?i)\b([1-9])[\-\s]*(?:м|ом|го|й)?\s*этаж\w*")

# Университетские сервисы и ключевые домены (для объяснимости, системного слоя и причинно-следственных связей)
SERVICE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("UComplex / ЭИОС", re.compile(r"(?i)\b(?:ucomplex|юкомплекс|эиос|личн\w*\s+кабинет\w*|портал\w*|bad\s+gateway|502|504)\b")),
    ("Веб-ресурсы / Сайт", re.compile(r"(?i)\b(?:сайт\w*|страниц\w*|браузер\w*|гугл\w*|google|яндекс\w*|yandex|moodle|мудл|github|zoom|teams|youtube|ютуб|почт\w*|онлайн[\-\s]?тест\w*|не\s+(?:открыва\w*|грузит\w*|загружа\w*|заходит\w*)|бесконечн\w*\s+загрузк\w*|ошибк\w*\s+соединен\w*|нет\s+доступа)\b")),
    ("Wi-Fi", re.compile(r"(?i)\b(?:wi[\-\s]?fi|вай[\-\s]?фай\w*|беспроводн\w*\s+сет\w*|точк\w*\s+доступа)\b")),
    ("Интернет / Сеть", re.compile(r"(?i)\b(?:интернет\w*|сет[ьи]\w*|локальн\w*\s+сет\w*|офлайн|онлайн|dns|ip[\-\s]?адрес|подключени\w*\s+к\s+сети|кабел\w*|роутер\w*|коммутатор\w*|связ[ьи])\b")),
    ("Проектор", re.compile(r"(?i)\b(?:проектор\w*|hdmi|нет\s+сигнала|проекционн\w*|слайд\w*|не\s+выводит\w*\s+картинк\w*|экран\w*)\b")),
    ("Компьютеры", re.compile(r"(?i)\b(?:компьютер\w*|пк\b|монитор\w*|системн\w*\s+блок\w*|рабоч\w*\s+станц\w*|синий\s+экран|не\s+включа\w*\s+(?:компьютер|пк|монитор))\b")),
    ("Отопление", re.compile(r"(?i)\b(?:отоплени\w*|батаре\w*|радиатор\w*|холодн\w*|холодин\w*|замерза\w*|обогрев\w*|ледян\w*\s+батаре\w*|куртк\w*|пуховик\w*|пальто|руки\s+кочене\w*|мороз\w*|тепл[ао]|сквозняк\w*|дует\s+из\s+ок\w*|окн[оа]\s+не\s+закрыв\w*)\b")),
    ("Электричество / Свет", re.compile(r"(?i)\b(?:электрич\w*|свет\w*|ламп\w*|светильник\w*|розетк\w*|обесточ\w*|напряжени\w*|щитк\w*|электропитани\w*|темн[оа]|полумрак\w*|выбил\w*\s+автомат\w*|нет\s+питан\w*|искр\w*|коротк\w*\s+замыкан\w*)\b")),
    ("Протечка / Кровля", re.compile(r"(?i)\b(?:протек\w*|капает|теч[её]т\s+потолок|крыш\w*|заливает|сырост\w*|штукатурк\w*|луж[аеу]\s+на\s+полу|мокр\w*\s+(?:парт|потолок))\b")),
    ("Водоснабжение / Санузел", re.compile(r"(?i)\b(?:нет\s+вод\w*|отключил\w*\s+вод\w*|туалет\w*|санузл\w*|раковин\w*|бач[ое]к\w*|не\s+смыва\w*)\b")),
    ("Мебель", re.compile(r"(?i)\b(?:парт\w*|стул\w*|кресл\w*|скаме\w*|столешниц\w*|мебел\w*|сидень\w*)\b")),
    ("Расписание", re.compile(r"(?i)\b(?:расписани\w*|накладк\w*|пересечени\w*|две\s+групп\w*|перенос\w*|сесси\w*|экзамен\w*|выгнали\s+из|кабинет\s+занят)\b")),
    ("Справки / Документы", re.compile(r"(?i)\b(?:справк\w*|студбилет\w*|студенческ\w*\s+билет\w*|зач[её]тк\w*|деканат\w*|военкомат\w*)\b")),
    ("Турникеты / Пропуска", re.compile(r"(?i)\b(?:турникет\w*|пропуск\w*|скуд|считывател\w*|калитк\w*|магнитн\w*\s+замок\w*|охрана|давк\w*\s+у\s+вход\w*|пробк\w*\s+(?:утром|на\s+входе)|очеред\w*\s+на\s+входе)\b")),
    ("Уличное освещение", re.compile(r"(?i)\b(?:фонар\w*|уличн\w*\s+(?:свет|освещ|светильник)|темно\w*\s+(?:идти|во\s+дворе|у\s+выхода|на\s+территории))\b")),
    ("Горячая вода", re.compile(r"(?i)\b(?:горяч\w*\s+вод\w*|водоснабжени\w*|душ\w*|бойлер\w*|ледян\w*\s+вод\w*)\b")),
    ("Прачечная / Стирка", re.compile(r"(?i)\b(?:стиральн\w*|прачечн\w*|стиралк\w*|отжим\w*)\b")),
    ("Вентиляция / Вытяжка", re.compile(r"(?i)\b(?:вытяжк\w*|вентиляци\w*|душн\w*|дым\w*|запах\w*\s+гари)\b")),
    ("Стипендия / Выплаты", re.compile(r"(?i)\b(?:стипенди\w*|соцстипенди\w*|матпомощ\w*|материальн\w*\s+помощ\w*|выплат\w*|квитанци\w*|оплат\w*\s+обучени\w*)\b")),
    ("Столовая / Оплата", re.compile(r"(?i)\b(?:столов\w*|буфет\w*|терминал\w*|безнал\w*|эквайринг\w*|оплат\w*\s+карт\w*|касс\w*)\b")),
    ("Питьевые кулеры", re.compile(r"(?i)\b(?:кулер\w*|питьев\w*\s+вод\w*|бутыл\w*)\b")),
]

# Карта причинно-следственных доменов: какие симптомы и причины относятся к одному корневому инциденту
SERVICE_TO_CAUSAL_DOMAIN: dict[str, str] = {
    "Интернет / Сеть": "NET_CONNECTIVITY",
    "Wi-Fi": "NET_CONNECTIVITY",
    "UComplex / ЭИОС": "NET_CONNECTIVITY",
    "Веб-ресурсы / Сайт": "NET_CONNECTIVITY",
    "Электричество / Свет": "POWER_SUPPLY",
    "Отопление": "HEATING_CLIMATE",
    "Протечка / Кровля": "WATER_LEAK",
    "Водоснабжение / Санузел": "WATER_SUPPLY",
    "Вентиляция / Вытяжка": "VENTILATION_CLIMATE",
    "Турникеты / Пропуска": "ACCESS_CONTROL",
    "Расписание": "CLASSROOM_SCHEDULE",
    "Горячая вода": "DORM_HOT_WATER",
    "Столовая / Оплата": "FOOD_PAYMENT",
}

RE_POWER_SYMPTOM = re.compile(r"(?i)\b(?:не\s+включа\w*|потух\w*|вырубил\w*|обесточ\w*|нет\s+питан\w*|темно|розетк\w*)\b")

STOPWORDS_RU = {
    "и", "в", "во", "не", "что", "он", "на", "я", "с", "со", "как", "а", "то", "все",
    "она", "так", "его", "но", "да", "ты", "к", "у", "же", "вы", "за", "бы", "по",
    "только", "ее", "мне", "было", "вот", "от", "меня", "еще", "нет", "о", "из", "ему",
    "теперь", "когда", "даже", "ну", "вдруг", "ли", "если", "уже", "или", "ни", "быть",
    "был", "него", "до", "вас", "нибудь", "опять", "уж", "вам", "ведь", "там", "потом",
    "себя", "ничего", "ей", "может", "они", "тут", "где", "есть", "надо", "ней", "для",
    "мы", "тебя", "их", "чем", "была", "сам", "чтоб", "без", "будто", "чего", "раз",
    "тоже", "себе", "под", "будет", "ж", "тогда", "кто", "этот", "того", "потому", "этого",
    "какой", "совсем", "ним", "здесь", "этом", "один", "почти", "мой", "тем", "чтобы",
    "нее", "сейчас", "были", "куда", "зачем", "всех", "никогда", "можно", "при", "наконец",
    "два", "об", "другой", "хоть", "после", "над", "больше", "тот", "через", "эти", "нас",
    "про", "всего", "них", "какая", "много", "разве", "три", "эту", "моя", "впрочем",
    "хорошо", "свою", "этой", "перед", "иногда", "лучше", "чуть", "том", "нельзя", "такой",
    "им", "более", "всегда", "конечно", "всю", "между", "пожалуйста", "просим", "прошу",
    "снова", "сегодня", "вчера", "день", "дня", "дней", "очень", "просто", "вообще",
    "корпус", "аудитория", "кабинет", "класс", "этаж", "студент", "студенты", "группа",
    "фио", "телефон", "email", "документ", "контакт",
}

RE_WORD = re.compile(r"[а-яёa-z0-9\-]{3,}", re.IGNORECASE)


@lru_cache(maxsize=8192)
def lemmatize_token(token: str) -> str:
    low = token.lower().strip("-")
    if not low or low.isdigit():
        return low
    if _MORPH is not None and re.match(r"^[а-яё]+$", low):
        try:
            return _MORPH.parse(low)[0].normal_form
        except Exception:
            return low
    return low


def normalize_building(raw: str | None) -> str | None:
    if not raw or not raw.strip():
        return None
    val = raw.strip()
    for canonical, pat in BUILDING_PATTERNS:
        if pat.search(val):
            return canonical
    return val


def normalize_room(raw: str | None) -> str | None:
    if not raw or not raw.strip():
        return None
    val = raw.strip()
    m = re.search(r"\b(\d{3}[а-яa-z]?)\b", val, re.IGNORECASE)
    if m:
        return m.group(1).upper()
    for canonical, pat in NAMED_ROOMS:
        if pat.search(val):
            return canonical
    return val


def extract_entities(
    text_masked: str,
    csv_building: str | None = None,
    csv_room: str | None = None,
) -> ExtractedEntities:
    """Извлекает корпус, аудиторию, этаж, пару, сервисы и ключевые леммы."""
    # 1. Корпус (сначала CSV, если пусто — восстанавливаем из текста!)
    building = normalize_building(csv_building)
    building_source = "csv" if building else "none"
    if not building:
        for canonical, pat in BUILDING_PATTERNS:
            if pat.search(text_masked):
                building = canonical
                building_source = "text"
                break

    # 2. Аудитория (сначала CSV, если пусто — восстанавливаем из текста!)
    room = normalize_room(csv_room)
    room_source = "csv" if room else "none"
    if not room:
        for pat in ROOM_PATTERNS:
            m = pat.search(text_masked)
            if m:
                room = m.group(1).upper()
                room_source = "text"
                break
    if not room:
        for canonical, pat in NAMED_ROOMS:
            if pat.search(text_masked):
                room = canonical
                room_source = "text"
                break

    # 3. Этаж
    floor: int | None = None
    m_floor = RE_FLOOR.search(text_masked)
    if m_floor:
        floor = int(m_floor.group(1))
    elif room and len(room) >= 3 and room[0].isdigit():
        floor = int(room[0])

    # 4. Номер пары
    pair_number: int | None = None
    m_pair = RE_PAIR_NUM.search(text_masked)
    if m_pair:
        pair_number = int(m_pair.group(1))
    else:
        m_pair_w = RE_PAIR_WORD.search(text_masked)
        if m_pair_w:
            stem = m_pair_w.group(1).lower().replace("ё", "е")
            pair_number = PAIR_WORDS.get(stem)

    # 5. Сервисы и причинно-следственные домены
    services: list[str] = []
    for svc_name, pat in SERVICE_PATTERNS:
        if pat.search(text_masked):
            services.append(svc_name)

    causal_domains: list[str] = []
    for svc in services:
        dom = SERVICE_TO_CAUSAL_DOMAIN.get(svc)
        if dom and dom not in causal_domains:
            causal_domains.append(dom)
    # Если техника (ПК/проектор) «не включается / обесточена», добавляем возможный домен питания
    if ("Компьютеры" in services or "Проектор" in services) and RE_POWER_SYMPTOM.search(text_masked):
        if "POWER_SUPPLY" not in causal_domains:
            causal_domains.append("POWER_SUPPLY")

    # 6. Значимые леммы (для объяснимости «Почему объединено?»)
    cleaned = re.sub(r"\[[А-ЯA-Z0-9_]+\]", " ", text_masked)
    raw_tokens = RE_WORD.findall(cleaned)
    lemmas: list[str] = []
    seen: set[str] = set()
    for tok in raw_tokens:
        lem = lemmatize_token(tok)
        if len(lem) < 3 or lem in STOPWORDS_RU or lem.isdigit():
            continue
        if lem not in seen:
            seen.add(lem)
            lemmas.append(lem)

    return ExtractedEntities(
        building=building,
        building_source=building_source,  # type: ignore[arg-type]
        room=room,
        room_source=room_source,  # type: ignore[arg-type]
        floor=floor,
        pair_number=pair_number,
        services=services,
        causal_domains=causal_domains,
        keywords=lemmas[:15],
    )
