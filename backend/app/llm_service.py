"""Единый переключатель LLM (Cloud API / Strata Local / Embedded GGUF / Extractive Fallback)
с анти-галлюцинационным валидатором ID и ИИ-Аналитиком ЧГУ."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import logging
import re
import time
from typing import Any

import httpx
from pydantic import BaseModel, Field

from .clusterer import IncidentClusterer
from .config import LLMProviderType, LLMSettings
from .entity_extractor import extract_entities, normalize_text_for_matching
from .models import (
    AnalysisResult,
    AnalystChatMessage,
    AnalystChatResponse,
    AppealRecord,
    ClusterEvidence,
    Department,
    IncidentCard,
    ProblemTribunal,
)

logger = logging.getLogger(__name__)


class LLMCardPayload(BaseModel):
    title: str = Field(..., min_length=4, max_length=240)
    summary: str = Field(..., min_length=10, max_length=2000)
    recommended_action: str = Field(..., min_length=8, max_length=1500)
    next_step: str = Field(..., min_length=5, max_length=400)
    severity: str = Field(default="medium")
    cited_ids: list[str] = Field(default_factory=list)


SEVERITY_CRITICAL_HINTS = (
    "протекает", "замык", "удар током", "опасн", "давка", "обесточ", "лежит по всему вузу",
    "bad gateway", "502", "нет горячей воды", "ледяные батареи", "холод", "срываются занятия",
    "стипендия", "темнота", "фонар",
)


def _normalize_base_url(url: str) -> str:
    clean = (url or "").strip().rstrip("/")
    if not clean:
        return ""
    if not clean.endswith("/v1"):
        clean = clean + "/v1"
    return clean


def _is_local_url(url: str) -> bool:
    low = (url or "").lower()
    return any(host in low for host in ("127.0.0.1", "localhost", "::1"))


def _extract_chat_content(resp: httpx.Response) -> str:
    """Читает ответ как обычный JSON или как SSE-поток (если прокси игнорирует stream=false)."""
    ctype = (resp.headers.get("content-type") or "").lower()
    raw = resp.text.strip()
    if "text/event-stream" in ctype or raw.startswith("data:"):
        chunks: list[str] = []
        for line in raw.splitlines():
            line = line.strip()
            if not line.startswith("data:"):
                continue
            body = line[5:].strip()
            if not body or body == "[DONE]":
                continue
            try:
                obj = json.loads(body)
                delta = obj.get("choices", [{}])[0].get("delta", {})
                if delta.get("content"):
                    chunks.append(delta["content"])
                else:
                    msg = obj.get("choices", [{}])[0].get("message", {})
                    if msg.get("content"):
                        chunks.append(msg["content"])
            except Exception:
                continue
        return "".join(chunks)

    data = resp.json()
    return str(data["choices"][0]["message"]["content"])


def _compute_severity_and_priority(
    appeals: list[AppealRecord],
    scope: str,
    evidence: ClusterEvidence,
) -> tuple[str, float]:
    count = len(appeals)
    combined_low = " ".join(a.text_masked.lower() for a in appeals[:15])
    crit_hits = sum(1 for kw in SEVERITY_CRITICAL_HINTS if kw in combined_low)

    scope_weight = {"campus_systemic": 1.45, "building_systemic": 1.25, "local": 1.0}.get(scope, 1.0)
    raw_score = min(100.0, (count * 3.1 + crit_hits * 8.0) * scope_weight)

    if scope == "campus_systemic" or raw_score >= 72 or (count >= 18 and crit_hits >= 1):
        sev = "critical"
    elif raw_score >= 46 or count >= 12 or crit_hits >= 2:
        sev = "high"
    elif raw_score >= 22 or count >= 5:
        sev = "medium"
    else:
        sev = "low"
    return sev, round(raw_score, 1)


_SERVICE_TO_SPLIT_TOPIC: dict[str, str] = {
    "Интернет / Сеть": "NET",
    "Wi-Fi": "NET",
    "UComplex / ЭИОС": "NET",
    "Веб-ресурсы / Сайт": "NET",
    "Электричество / Свет": "POWER",
    "Отопление / Окна": "HEAT",
    "Протечка / Кровля": "LEAK",
    "Водоснабжение / Санузел": "WATER",
    "Горячая вода": "WATER",
    "Проектор": "AV_PC",
    "ПО / Компьютеры": "AV_PC",
    "Столовая / Оплата": "FOOD",
    "Питьевые кулеры": "FOOD",
    "Справки": "DOCS",
    "Перевод между направлениями": "DOCS",
    "Академический отпуск": "DOCS",
    "Расписание": "SCHED",
    "Учебные материалы": "SCHED",
    "Стипендия / Выплаты": "MONEY",
    "Материальная помощь": "MONEY",
    "Турникеты / Пропуска": "ACCESS",
    "Уборка / Благоустройство": "CLEAN",
    "Мебель": "FURN",
    "Двери / Ступени": "FURN",
    "Вентиляция / Вытяжка": "VENT",
    "Прачечная / Стирка": "LAUNDRY",
    "Библиотека / Книги": "LIB",
    "Научные конкурсы / Сроки": "SCIENCE",
    "Научные конференции": "SCIENCE",
    "Научные семинары": "SCIENCE",
    "Инициативы / Среда": "INIT",
    "Уличное освещение": "STREET",
}

# Причинно-связанные пары в одной аудитории/корпусе (их НЕЛЬЗЯ разделять на 2 разных обращения)
_CAUSAL_SAME_LOC_PAIRS: set[frozenset[str]] = {
    frozenset({"POWER", "AV_PC"}),
    frozenset({"POWER", "NET"}),
    frozenset({"WATER", "LAUNDRY"}),
}

_NON_ISSUE_SIGNALS = (
    "мой тел", "мой номер", "телефон", "звонит", "пишите на", "почта", "email",
    "проверьте пожалуйста", "разберитесь", "помогите пожалуйста", "заранее спасибо",
    "спасибо", "благодарю", "примите меры", "срочно",
)

_PROBLEM_VERB_HINTS = (
    "не работает", "не открыва", "не грузит", "не загружа", "не подключа", "не ловит",
    "не гре", "не горит", "не горят", "не включа", "не выда", "не готов", "не приход",
    "не присл", "не смыва", "не закрыв", "нет интернета", "нет сети", "нет вайф",
    "нет wi-fi", "нет света", "нет воды", "нет горячей", "нет отопл", "нет сигнал",
    "сломал", "сломан", "пропал", "протек", "течет", "течёт", "капает", "залива",
    "холод", "ледян", "душн", "темн", "очеред", "давк", "искр", "морга", "мига",
    "выбил", "обесточ", "переполнен", "мусор", "накладк", "пересечен", "задерж",
    "ошибк", "сбой", "лег ", "лёг ", "упал", "висит", "завис", "занят", "трещин",
    "плохо", "перегорел", "сквозняк", "дует", "предлагаю", "не хватает", "замерз",
    "сломана", "нельзя", "невозможно", "отключ", "вырубил", "перестал", "срываются",
)

_RE_STRONG_SPLIT = re.compile(
    r"(?i)"
    r"(?:\n+)"
    r"|(?:\s*;\s*)"
    r"|(?:(?:^|[\s,.;!?]+)[1-4][).]\s+)"
    r"|(?:,?\s+(?:а\s+ещ[её]|и\s+ещ[её]|а\s+также|кроме\s+того|плюс\s+(?:к\s+этому|ещ[её]|к\s+тому\s+же)?|вдобавок|помимо\s+этого)\s+)"
    r"|(?:,?\s+(?:ещ[её]\s+(?:и\s+)?|также\s+)(?=(?:в\b|на\b|у\s+нас|у\s+меня|сломал|сломан|не\s+|пропал|протек|теч[её]т|холод|нет\s+|очеред|задерж|проблем|в\s+столов|в\s+общаг|в\s+общежит|в\s+деканат|в\s+библиотек|невозможно)))"
    r"|(?:,?\s+а\s+(?=(?:в\s+(?:\d|ауд|каб|корп|столов|общаг|общежит|библиотек|холл|туалет|санузл|деканат|дудаев|шерипов|яшин|главн)|на\s+(?:дудаев|шерипов|яшин|входе|этаж|лестниц|парковк|двор))))"
)

_RE_LEADING_CONJ = re.compile(
    r"(?i)^(?:(?:а\s+ещ[её]|и\s+ещ[её]|а\s+также|кроме\s+того|плюс\s+(?:к\s+этому|ещ[её])?|ещ[её]\s+и|ещ[её]|также|плюс|а|и|но|да\s+и)\s*,?\s*)+"
)

_NAMED_PLACE_RE = re.compile(
    r"(?i)\b(?:столов\w*|пищеблок\w*|буфет\w*|общежити\w*|общаг\w*|библиотек\w*|деканат\w*|бухгалтери\w*|при[её]мн\w*|холл\w*|двор\w*|парковк\w*|прачечн\w*|калитк\w*|вход\w*)\b"
)


def _fragment_topics(frag: str) -> tuple[set[str], Any]:
    ent = extract_entities(frag)
    topics: set[str] = set()
    for svc in ent.services:
        t = _SERVICE_TO_SPLIT_TOPIC.get(svc)
        if t:
            topics.add(t)
    low = normalize_text_for_matching(frag).lower()
    if not topics:
        if any(k in low for k in ("вайфай", "wi-fi", "интернет", "сеть", "сети", "роутер", "ucomplex", "сайт")):
            topics.add("NET")
        if any(k in low for k in ("свет", "ламп", "розетк", "электрич", "обесточ")):
            topics.add("POWER")
        if any(k in low for k in ("батаре", "радиатор", "отоплен", "холод", "окн", "дует")):
            topics.add("HEAT")
        if any(k in low for k in ("протек", "капает", "течет", "течёт", "крыш", "потолок")):
            topics.add("LEAK")
        if any(k in low for k in ("горяч", "вода", "воды", "туалет", "сануз", "кран", "раковин")):
            topics.add("WATER")
        if any(k in low for k in ("проектор", "компьютер", "экран", "принтер")):
            topics.add("AV_PC")
        if any(k in low for k in ("столов", "касс", "терминал", "обед", "буфет", "еда", "очеред")):
            topics.add("FOOD")
        if any(k in low for k in ("справк", "деканат", "зачетк", "зачётк", "военкомат", "перевод")):
            topics.add("DOCS")
        if any(k in low for k in ("расписан", "накладк", "две групп", "перенос")):
            topics.add("SCHED")
        if any(k in low for k in ("стипенд", "выплат", "матпомощ")):
            topics.add("MONEY")
        if any(k in low for k in ("турникет", "пропуск", "охран", "скуд")):
            topics.add("ACCESS")
        if any(k in low for k in ("мусор", "урн", "уборк", "гряз")):
            topics.add("CLEAN")
        if any(k in low for k in ("парт", "стул", "двер", "ручк", "ступень")):
            topics.add("FURN")
    return topics, ent


def _is_actionable_issue_fragment(frag: str, topics: set[str], ent: Any) -> bool:
    clean = frag.strip(" \t\r\n,.;:!?-—")
    if len(clean) < 10 or len(clean.split()) < 2:
        return False
    low = normalize_text_for_matching(clean).lower()
    # Отсекаем чистые подписи/контакты (например «Мой тел [ТЕЛЕФОН], [ФИО]»)
    stripped_tags = re.sub(r"\[[А-ЯЁA-Z_]+\]", "", clean).strip(" ,.;:!?-—")
    if len(stripped_tags) < 8:
        return False
    if any(s in low for s in _NON_ISSUE_SIGNALS) and not topics and not any(v in low for v in _PROBLEM_VERB_HINTS):
        return False
    return bool(topics or any(v in low for v in _PROBLEM_VERB_HINTS) or (ent.room and len(clean.split()) >= 3))


def _are_fragments_distinct(
    f1: tuple[str, set[str], Any],
    f2: tuple[str, set[str], Any],
) -> bool:
    _, t1, e1 = f1
    _, t2, e2 = f2

    # 1. Явно разные аудитории или разные корпуса — всегда раздельные проблемы
    if e1.room and e2.room and e1.room.lower() != e2.room.lower():
        return True
    if e1.building and e2.building and e1.building != e2.building:
        return True

    # 2. Разные непересекающиеся домены (например интернет vs столовая, свет vs батареи, проектор vs справка)
    if t1 and t2 and not (t1 & t2):
        # Защита причинно-следственных связок в одной комнате (например «нет света и не включаются ПК в 210»)
        same_room_or_inherited = (
            (e1.room and e2.room and e1.room.lower() == e2.room.lower())
            or not e1.room
            or not e2.room
        )
        if same_room_or_inherited:
            for a in t1:
                for b in t2:
                    if frozenset({a, b}) in _CAUSAL_SAME_LOC_PAIRS:
                        return False
        return True

    return False


def split_compound_message_heuristic(
    text: str,
    default_building: str | None = None,
    default_room: str | None = None,
) -> list[dict[str, str | None]]:
    """Аккуратно выделяет 2..4 независимые проблемы из одного сложного сообщения, не ломая причинно-следственные пары."""
    raw = (text or "").strip()
    single = [{"text": raw, "building": default_building, "room": default_room}]
    if len(raw) < 22:
        return single

    # 1. Пробуем сильные маркеры перечисления / второго пункта
    parts = [p.strip(" \t\r\n,.;:-—") for p in _RE_STRONG_SPLIT.split(raw) if p and p.strip(" \t\r\n,.;:-—")]

    # 2. Если сильных маркеров не хватило — пробуем предложения [.!?]+
    if len(parts) < 2:
        sent_parts = [p.strip(" \t\r\n,.;:-—") for p in re.split(r"[.!?]+\s+", raw) if p.strip()]
        if len(sent_parts) >= 2:
            parts = sent_parts

    # 3. Если всё ещё 1 кусок — проверяем «, а » / «, но » / « и » только при разных доменах/комнатах
    if len(parts) < 2:
        soft_parts = [
            p.strip(" \t\r\n,.;:-—")
            for p in re.split(r"(?i)(?:,\s*(?:а|но|и)\s+|\s+и\s+)", raw)
            if p and p.strip(" \t\r\n,.;:-—")
        ]
        if len(soft_parts) >= 2:
            parts = soft_parts

    if len(parts) < 2:
        return single

    # Очищаем каждый фрагмент и оцениваем, является ли он самостоятельной проблемой
    analyzed: list[tuple[str, set[str], Any, bool]] = []
    for p in parts:
        cleaned = _RE_LEADING_CONJ.sub("", p).strip(" \t\r\n,.;:-—")
        if not cleaned:
            continue
        topics, ent = _fragment_topics(cleaned)
        actionable = _is_actionable_issue_fragment(cleaned, topics, ent)
        analyzed.append((cleaned, topics, ent, actionable))

    if len(analyzed) < 2:
        return single

    # Склеиваем обратно соседние части, которые относятся к одной проблеме (или несамостоятельные хвосты)
    merged: list[tuple[str, set[str], Any]] = []
    for text_p, topics_p, ent_p, actionable_p in analyzed:
        if not merged:
            merged.append((text_p, topics_p, ent_p))
            continue
        prev_txt, prev_topics, prev_ent = merged[-1]
        prev_actionable = _is_actionable_issue_fragment(prev_txt, prev_topics, prev_ent)
        if actionable_p and prev_actionable and _are_fragments_distinct(
            (prev_txt, prev_topics, prev_ent), (text_p, topics_p, ent_p)
        ):
            merged.append((text_p, topics_p, ent_p))
        else:
            comb = f"{prev_txt}, {text_p}"
            comb_topics, comb_ent = _fragment_topics(comb)
            merged[-1] = (comb, comb_topics, comb_ent)

    if len(merged) < 2:
        return single

    # Ограничиваем до 4 проблем и аккуратно наследуем локацию (только если во 2-м фрагменте нет своего места/здания)
    first_ent = merged[0][2]
    inherited_bldg = first_ent.building or default_building
    inherited_room = first_ent.room or default_room

    out: list[dict[str, str | None]] = []
    for idx, (frag_txt, _topics, ent) in enumerate(merged[:4]):
        pretty = frag_txt[0].upper() + frag_txt[1:] if len(frag_txt) > 1 else frag_txt.upper()
        has_own_place = bool(ent.building or ent.room or _NAMED_PLACE_RE.search(frag_txt))
        bldg = ent.building or (default_building if not has_own_place else None)
        rm = ent.room or (default_room if not has_own_place else None)

        # Если во второй части явно «там же» или вообще нет места, и 1-я часть была в конкретном корпусе/комнате —
        # наследуем локацию 1-й части, но только если во 2-й нет общевузовской темы (справки/стипендия/расписание)
        is_campus_topic = bool(_topics & {"DOCS", "MONEY", "SCHED", "SCIENCE"})
        if idx > 0 and not has_own_place and not is_campus_topic:
            if not bldg and inherited_bldg:
                bldg = inherited_bldg
            if not rm and inherited_room and inherited_room[0].isdigit():
                rm = inherited_room

        out.append({"text": pretty, "building": bldg, "room": rm})
    return out


def _plural_ru_prepositional(n: int) -> str:
    """«1 обращении» / «2 обращениях» / «35 обращениях»."""
    mod100 = n % 100
    mod10 = n % 10
    if mod10 == 1 and mod100 != 11:
        return f"{n} обращении"
    return f"{n} обращениях"


def _format_location_phrase(building: str | None, room: str | None, scope: str) -> str:
    """Строит естественную русскую фразу локации для общей характеристики проблемы."""
    if scope == "campus_systemic" and not room and not building:
        return "На уровне всего университета"

    bldg_phrase = ""
    if building:
        b = building.strip()
        b_low = b.lower()
        if "столов" in b_low:
            addr = b.split(",", 1)[1].strip() if "," in b else ""
            bldg_phrase = f"в столовой ({addr})" if addr else "в столовой"
        elif "пищеблок" in b_low:
            addr = b.split(",", 1)[1].strip() if "," in b else ""
            bldg_phrase = f"в пищеблоке ({addr})" if addr else "в пищеблоке"
        elif "библиотек" in b_low:
            addr = b.split(",", 1)[1].strip() if "," in b else ""
            bldg_phrase = f"в библиотеке ({addr})" if addr else "в библиотеке"
        elif "общежити" in b_low:
            addr = b.split(",", 1)[1].strip() if "," in b else ""
            bldg_phrase = f"в общежитии ({addr})" if addr else f"в {b}"
        elif b_low.startswith("учебный корпус"):
            rest = b[len("Учебный корпус"):].strip(" ,")
            bldg_phrase = f"в учебном корпусе ({rest})" if rest else "в учебном корпусе"
        elif b_low.startswith("главный корпус"):
            bldg_phrase = "в Главном корпусе"
        elif b_low.startswith("корпус"):
            bldg_phrase = f"в Корпусе{b[len('Корпус'):]}"
        else:
            bldg_phrase = f"в локации «{b}»"

    room_phrase = ""
    if room:
        r = room.strip()
        r_low = r.lower()
        # Не дублируем «в столовой, в столовой»
        if not (building and not r[0].isdigit() and r_low in building.lower()):
            if r[0].isdigit():
                if building and "общежити" in building.lower():
                    room_phrase = f"в комнате {r}"
                else:
                    room_phrase = f"в аудитории {r}"
            else:
                named_map = {
                    "столовая": "в столовой",
                    "прачечная": "в прачечной",
                    "холл": "в холле",
                    "двор": "во дворе и на территории",
                    "калитка": "у входа и калитки",
                    "кухня": "на кухне",
                    "библиотека": "в библиотеке",
                }
                room_phrase = named_map.get(r_low, f"в зоне «{r}»")

    if bldg_phrase and room_phrase:
        raw = f"{bldg_phrase}, {room_phrase}"
    elif bldg_phrase:
        raw = f"по всему зданию ({bldg_phrase})" if scope == "building_systemic" else bldg_phrase
    elif room_phrase:
        raw = room_phrase
    elif scope == "campus_systemic":
        raw = "на уровне всего университета"
    else:
        raw = "в университете"
    return raw[0].upper() + raw[1:]


# Словарь проверяемых симптомов по доменам (фраза попадает в характеристику ТОЛЬКО при реальном совпадении в текстах!)
_DOMAIN_SUMMARY_PROFILES: dict[str, dict[str, Any]] = {
    "NET": {
        "headline": "отсутствует стабильный доступ в интернет и к учебным сервисам",
        "headline_single": "сообщается о сбое доступа в интернет",
        "symptoms": [
            (r"интернет|инет|выход\w*\s+в\s+сет|выйти\s+в\s+сет|нет\s+сети|пропал\w*\s+сет|офлайн|подключени", "невозможно выйти в сеть и обрывается подключение"),
            (r"wi[\-\s]?fi|вай[\-\s]?фай|точк\w*\s+доступа|беспроводн", "не работает или не подключается Wi-Fi"),
            (r"ucomplex|юкомплекс|укомплекс|эиос|личн\w*\s+кабинет|портал|502|504|авторизац", "не открывается личный кабинет UComplex / ЭИОС"),
            (r"сайт|страниц|браузер|тест|гугл|google|яндекс|moodle", "не загружаются учебные сайты и онлайн-тесты"),
            (r"роутер|коммутатор|кабел", "фиксируется сбой сетевого оборудования"),
        ],
        "hypothesis": "Вероятнее всего, неисправна точка доступа, сетевой узел или канал связи — требуется проверка ИТ-службы.",
    },
    "POWER": {
        "headline": "возникли неполадки с освещением и электропитанием",
        "headline_single": "сообщается о неисправности освещения или электропитания",
        "symptoms": [
            (r"ламп|светильник|перегорел|не\s+гор|темн|полумрак", "не горят светильники и не хватает освещения"),
            (r"мига|морга", "мигают лампы, что мешает проведению занятий"),
            (r"розетк|питани|обесточ|напряжен|щитк|автомат|выбил", "отсутствует питание в розетках или выбивает автомат"),
            (r"искр|замыкан", "есть признаки небезопасного замыкания"),
        ],
        "hypothesis": "Вероятная причина — перегоревшие светильники, неисправность линии электропитания или автомата в щитке.",
    },
    "HEAT": {
        "headline": "зафиксированы жалобы на холод и работу системы отопления",
        "headline_single": "сообщается о холоде и проблемах с отоплением",
        "symptoms": [
            (r"батаре|радиатор|отоплен|ледян", "батареи остаются холодными и отопление не справляется"),
            (r"холод|замерз|куртк|пуховик|кочене", "в помещении слишком низкая температура, заниматься приходится в верхней одежде"),
            (r"окн|сквозняк|дует|створк|ручк", "дует из окон или неисправна оконная фурнитура"),
        ],
        "hypothesis": "Требуется проверка стояка отопления, регулировка радиаторов и герметичности окон.",
    },
    "LEAK": {
        "headline": "выявлена протечка и следы сырости",
        "headline_single": "сообщается о протечке и сырости",
        "symptoms": [
            (r"протек|капает|теч[её]т|залива", "вода протекает с потолка или кровли"),
            (r"луж|мокр|сырост|штукатурк", "образуются лужи и повреждается отделка помещения"),
        ],
        "hypothesis": "Вероятная причина — повреждение кровли или инженерных коммуникаций над помещением.",
    },
    "WATER": {
        "headline": "наблюдаются перебои с водоснабжением и работой сантехники",
        "headline_single": "сообщается о проблеме с водой или сантехникой",
        "symptoms": [
            (r"горяч\w*\s+вод|душ|бойлер|ледян\w*\s+вод", "отсутствует горячая вода"),
            (r"нет\s+вод|пропала\s+вод|отключил\w*\s+вод|кран", "отсутствует подача воды в кранах"),
            (r"туалет|санузл|раковин|бач[ое]к|не\s+смыва", "неисправно сантехническое оборудование"),
        ],
        "hypothesis": "Требуется оперативный осмотр водопроводного узла, бойлера или сантехники.",
    },
    "AV_PC": {
        "headline": "выявлена неисправность учебного и компьютерного оборудования",
        "headline_single": "сообщается о неисправности проектора или компьютеров",
        "symptoms": [
            (r"проектор|hdmi|нет\s+сигнала|слайд|презентац|синий\s+экран", "проектор не выводит изображение или выдаёт «Нет сигнала»"),
            (r"компьютер|пк\b|монитор|не\s+включа|рабоч\w*\s+станц", "компьютеры не включаются или работают со сбоями"),
            (r"среда\s+разработ|программ|ide|редактор|принтер|сканер|клавиатур", "недостаёт нужного ПО или неисправна периферия"),
        ],
        "hypothesis": "Необходима диагностика проекционного кабеля, рабочих станций и программной среды на месте.",
    },
    "FOOD": {
        "headline": "зафиксированы сбои в обслуживании столовой и очереди",
        "headline_single": "сообщается о проблеме в столовой",
        "symptoms": [
            (r"терминал|безнал|карт|оплат|касс|эквайринг", "не проходит безналичная оплата или не работает кассовый терминал"),
            (r"очеред|не\s+успева|долго|до\s+входа", "на переменах скапливаются большие очереди и студенты не успевают пообедать"),
            (r"кулер|питьев", "пустуют или не работают питьевые кулеры"),
        ],
        "hypothesis": "Рекомендуется проверить кассовый терминал и оптимизировать поток выдачи в часы пик.",
    },
    "DOCS": {
        "headline": "наблюдаются задержки оформления и выдачи студенческих документов",
        "headline_single": "сообщается о задержке оформления справок или документов",
        "symptoms": [
            (r"справк|обучени|военкомат", "заказанные справки не готовы в срок или отсутствуют при обращении"),
            (r"ucomplex|личн\w*\s+кабинет|заявк", "заявки через личный кабинет долго остаются без ответа"),
            (r"перевод|академ|студбилет|зач[её]тк", "неясен статус оформления перевода, академотпуска или студбилета"),
        ],
        "hypothesis": "Вероятно накопилась очередь обработки заявок между личным кабинетом и отделом кадров.",
    },
    "SCHED": {
        "headline": "выявлены накладки и расхождения в расписании занятий",
        "headline_single": "сообщается о накладке в расписании занятий",
        "symptoms": [
            (r"две\s+групп|накладк|пересечен|занят|выгнали", "в одну аудиторию одновременно назначены разные группы"),
            (r"стенд|сайт|перенос|другом\s+кабинет|разное\s+время", "данные на сайте, стенде и в кабинете расходятся"),
            (r"задани|методичк|материал|лаборатор", "отсутствуют или не открываются учебные материалы"),
        ],
        "hypothesis": "Требуется сверка актуального расписания и синхронизация изменений на сайте и стендах.",
    },
    "MONEY": {
        "headline": "зафиксированы массовые вопросы по начислению стипендий и выплат",
        "headline_single": "сообщается о задержке или вопросе по выплатам",
        "symptoms": [
            (r"стипенди|выплат|перечислен|нет\s+поступлен", "не поступили ожидаемые выплаты стипендии"),
            (r"матпомощ|материальн|соцстипенд", "студенты уточняют сроки и статус заявлений на материальную помощь"),
            (r"квитанц|оплат\w*\s+обуч", "есть вопросы по квитанциям и оплате обучения"),
        ],
        "hypothesis": "Целесообразно проверить реестр начислений и опубликовать единое разъяснение по срокам выплат.",
    },
    "ACCESS": {
        "headline": "зафиксированы сбои пропускной системы и турникетов",
        "headline_single": "сообщается о сбое турникета или пропуска",
        "symptoms": [
            (r"турникет|считывател|пропуск|скуд|магнитн", "не срабатывают пропуска или неисправен турникет"),
            (r"давк|пробк|очеред\w*\s+на\s+входе|калитк", "у входа образуется затор перед началом занятий"),
        ],
        "hypothesis": "Требуется проверка считывателей СКУД и настройка пропускного режима в утренний пик.",
    },
    "INIT": {
        "headline": "собраны схожие предложения студентов по улучшению кампусной среды",
        "headline_single": "поступило предложение по улучшению университетской среды",
        "symptoms": [
            (r"заряд|розетк.*студент|телефон|ноутбук", "предлагается установить дополнительные точки зарядки для гаджетов"),
            (r"календар|мероприят|событи|каталог", "нужен единый календарь университетских мероприятий"),
            (r"тихие\s+места|самостоятельн|столов|зону|велопарковк", "не хватает оборудованных зон для самостоятельной работы и отдыха"),
        ],
        "hypothesis": "Запрос носит устойчивый системный характер и может быть включён в план развития инфраструктуры ЧГУ.",
    },
}


def _detect_summary_domain(evidence: ClusterEvidence, category: str, combined_low: str) -> str:
    for svc in evidence.shared_services:
        t = _SERVICE_TO_SPLIT_TOPIC.get(svc)
        if t and t in _DOMAIN_SUMMARY_PROFILES:
            return t
    for svc, t in _SERVICE_TO_SPLIT_TOPIC.items():
        if t in _DOMAIN_SUMMARY_PROFILES and svc.lower() in category.lower():
            return t
    # Проверяем по тексту на случай, если shared_services пустой (например 1 живое обращение)
    for dom, prof in _DOMAIN_SUMMARY_PROFILES.items():
        for pat, _desc in prof["symptoms"]:
            if re.search(pat, combined_low, flags=re.IGNORECASE):
                return dom
    return ""


def synthesize_cluster_summary(
    appeals: list[AppealRecord],
    evidence: ClusterEvidence,
    scope: str,
    department: str,
    category: str,
) -> str:
    """Строит живую, осмысленную общую характеристику проблемы на естественном русском (0 выдуманных фактов)."""
    if not appeals:
        return f"Зафиксирована проблема по направлению «{category}» для проверки подразделением «{department}»."

    dates = sorted(a.date for a in appeals if a.date)
    date_first = dates[0] if dates else "2026-12-10"
    date_last = dates[-1] if dates else date_first
    loc_phrase = _format_location_phrase(evidence.matched_building, evidence.matched_room, scope)
    combined_low = normalize_text_for_matching(" ".join(a.text_masked for a in appeals[:25])).lower()
    dom = _detect_summary_domain(evidence, category, combined_low)
    n = len(appeals)
    n_prep = _plural_ru_prepositional(n)
    main_svc = evidence.shared_services[0] if evidence.shared_services else category

    if dom and dom in _DOMAIN_SUMMARY_PROFILES:
        prof = _DOMAIN_SUMMARY_PROFILES[dom]
        matched_symptoms: list[str] = []
        for pat, desc in prof["symptoms"]:
            if re.search(pat, combined_low, flags=re.IGNORECASE):
                matched_symptoms.append(desc)
            if len(matched_symptoms) >= 3:
                break

        if matched_symptoms:
            if len(matched_symptoms) == 1:
                symp_str = matched_symptoms[0]
            else:
                symp_str = ", ".join(matched_symptoms[:-1]) + f" и {matched_symptoms[-1]}"
        else:
            clean_first = appeals[0].text_masked.strip().rstrip(".!?")
            symp_str = f"возникла ситуация: «{clean_first[:140]}»"

        if n == 1:
            return (
                f"{loc_phrase} {prof['headline_single']}. "
                f"В сообщении говорится, что {symp_str}. "
                f"{prof['hypothesis']}"
            )

        period_bit = (
            f"Сигналы поступают с {date_first} по {date_last}."
            if date_first != date_last
            else f"Все сигналы поступили {date_first}."
        )
        return (
            f"{loc_phrase} {prof['headline']}. "
            f"В {n_prep} говорится, что {symp_str}. "
            f"{prof['hypothesis']} {period_bit}"
        )

    # Универсальный осмысленный синтез для любых других тем (мебель, библиотека, конференции, прачечная и т.д.)
    def _clean_snippet(t: str) -> str:
        s = re.sub(r"\s+", " ", t).strip().rstrip(".!?")
        return s[:135] + ("…" if len(s) > 135 else "")

    if n == 1:
        snippet = _clean_snippet(appeals[0].text_masked)
        return (
            f"{loc_phrase} зафиксировано обращение по теме «{main_svc}». "
            f"Автор сообщает: «{snippet}». "
            f"Сигнал направлен в «{department}» для проверки и принятия мер."
        )

    s1 = _clean_snippet(appeals[0].text_masked)
    s2 = _clean_snippet(appeals[1].text_masked) if len(appeals) > 1 else ""
    terms_bit = ""
    if evidence.shared_terms:
        top_t = ", ".join(evidence.shared_terms[:4])
        terms_bit = f" Основные упоминания касаются темы: {top_t}."
    period_bit = f"за период {date_first}–{date_last}" if date_first != date_last else f"за {date_first}"
    second_bit = f", а также отмечается: «{s2}»" if s2 and s2.lower() != s1.lower() else ""
    return (
        f"{loc_phrase} выявлена повторяющаяся проблема по направлению «{main_svc}» ({period_bit}). "
        f"В {n_prep} пользователи указывают на схожую ситуацию — в частности: «{s1}»{second_bit}.{terms_bit} "
        f"Обращения объединены для комплексного решения подразделением «{department}»."
    )


def build_extractive_card(
    incident_id: str,
    appeals: list[AppealRecord],
    evidence: ClusterEvidence,
    scope: str,
    department: str,
    category: str,
    dept_obj: Department | None,
    mode_label: str = "extractive_fallback",
    sub_sim: Any = None,
) -> IncidentCard:
    """Детерминированный 100% фактологический генератор карточки с живой характеристикой (без LLM, 0 галлюцинаций)."""
    severity, priority = _compute_severity_and_priority(appeals, scope, evidence)
    dates = sorted(a.date for a in appeals if a.date)
    date_first = dates[0] if dates else "2026-12-10"
    date_last = dates[-1] if dates else date_first

    main_svc = evidence.shared_services[0] if evidence.shared_services else category
    if scope == "campus_systemic":
        title = f"Системный сбой: {main_svc} (уровень университета)"
    elif scope == "building_systemic" and evidence.matched_building:
        title = f"Системная проблема: {main_svc} ({evidence.matched_building})"
    else:
        loc_parts = []
        if evidence.matched_building:
            loc_parts.append(evidence.matched_building)
        if evidence.matched_room:
            if not (
                evidence.matched_building
                and not evidence.matched_room[0].isdigit()
                and evidence.matched_room.lower() in evidence.matched_building.lower()
            ):
                room_label = (
                    f"ауд. {evidence.matched_room}"
                    if evidence.matched_room[0].isdigit()
                    else evidence.matched_room
                )
                loc_parts.append(room_label)
        loc_str = f" — {', '.join(loc_parts)}" if loc_parts else ""
        title = f"{main_svc}{loc_str}"

    sample = appeals[:3]
    sample_ids = [a.id for a in sample]
    summary = synthesize_cluster_summary(
        appeals=appeals,
        evidence=evidence,
        scope=scope,
        department=department,
        category=category,
    )

    sla_text = f" (ориентир SLA: {dept_obj.sla_hours} ч.)" if dept_obj else ""
    if scope == "campus_systemic":
        rec = (
            f"Провести срочную диагностику общеуниверситетского сервиса «{main_svc}», "
            f"опубликовать уведомление для студентов и сотрудников и подтвердить устранение{sla_text}."
        )
    else:
        loc_hint = ", ".join(x for x in (evidence.matched_building, evidence.matched_room) if x)
        loc_clause = f" по локации ({loc_hint})" if loc_hint else ""
        rec = (
            f"Направить специалиста подразделения «{department}» для проверки{loc_clause}, "
            f"подтвердить или опровергнуть гипотезу связи и зафиксировать срок устранения{sla_text}."
        )

    next_step = f"Передать на проверку в «{department}»"
    tribunal, conf = IncidentClusterer.build_tribunal(
        appeals=appeals,
        sub_sim=sub_sim,
        scope=scope,  # type: ignore[arg-type]
        evidence=evidence,
    )

    return IncidentCard(
        incident_id=incident_id,
        scope=scope,  # type: ignore[arg-type]
        title=title,
        summary=summary,
        severity=severity,  # type: ignore[arg-type]
        priority_score=priority,
        confidence=conf,
        department=department,
        category=category,
        recommended_action=rec,
        next_step=next_step,
        building=evidence.matched_building,
        room=evidence.matched_room,
        date_first=date_first,
        date_last=date_last,
        updated_at=f"{date_last}T12:00:00",
        is_live_updated=False,
        appeal_ids=[a.id for a in appeals],
        cited_ids=sample_ids,
        appeals_count=len(appeals),
        evidence=evidence,
        tribunal=tribunal,
        generation_mode=mode_label,
        hallucination_check_passed=True,
        pii_redacted_in_cluster=sum(a.pii_count for a in appeals),
    )


class LLMService:
    """Управляет переключением Cloud API / Strata Local / Embedded GGUF / Extractive Fallback."""

    def __init__(self, settings: LLMSettings) -> None:
        self.settings = settings
        self._embedded_llm: Any = None
        self._strata_probe_ts: float = 0.0
        self._strata_probe_ok: bool = False
        self._strata_loaded_model: str = ""
        self._strata_cooldown_until: float = 0.0

    def update_settings(self, settings: LLMSettings) -> None:
        self.settings = settings
        self._strata_probe_ts = 0.0
        self._strata_probe_ok = False
        self._strata_loaded_model = ""
        self._strata_cooldown_until = 0.0

    def _probe_strata_ready(self) -> tuple[bool, str]:
        """Быстро проверяет, запущена ли локальная Strata и включена ли в ней модель (кэш 15 с + cooldown при зависаниях)."""
        now = time.monotonic()
        if now < self._strata_cooldown_until:
            return False, ""
        if self._strata_probe_ts and (now - self._strata_probe_ts) < 15.0:
            return self._strata_probe_ok, self._strata_loaded_model

        base_url, api_key, model = self._resolve_endpoint("strata_local")
        if not base_url:
            self._strata_probe_ts = now
            self._strata_probe_ok = False
            self._strata_loaded_model = ""
            return False, ""

        headers = {"User-Agent": "UniPulse/1.0"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        try:
            with httpx.Client(timeout=2.0, trust_env=not _is_local_url(base_url)) as client:
                resp = client.get(f"{base_url}/models", headers=headers)
                if resp.status_code == 200:
                    raw_models = [m for m in resp.json().get("data", []) if isinstance(m, dict)]
                    ids = [str(m.get("id", "")).strip() for m in raw_models if m.get("id")]
                    if ids:
                        chosen = model if model in ids else ids[0]
                        self._strata_probe_ts = now
                        self._strata_probe_ok = True
                        self._strata_loaded_model = chosen
                        return True, chosen
        except Exception as exc:
            logger.info("Local Strata unavailable (%s), falling back to next provider.", exc)

        self._strata_probe_ts = now
        self._strata_probe_ok = False
        self._strata_loaded_model = ""
        return False, ""

    def test_connection(self, provider: LLMProviderType | None = None) -> dict[str, Any]:
        """Проверяет соединение и возвращает список доступных онлайн-моделей + задержку."""
        t0 = time.perf_counter()
        target = provider or self.settings.provider
        if target == "strata_local":
            self._strata_cooldown_until = 0.0
            self._strata_probe_ts = 0.0
        if target == "extractive_fallback":
            return {
                "ok": True,
                "provider": target,
                "latency_ms": 1,
                "message": "Автономный фактологический режим готов (работает локально без внешней LLM).",
                "models": [],
            }
        if target == "embedded_local":
            path = self.settings.embedded_gguf_path.strip()
            if not path:
                return {
                    "ok": False,
                    "provider": target,
                    "latency_ms": 1,
                    "message": "Не указан путь к файлу .gguf (EMBEDDED_GGUF_PATH). Используйте профиль Full или переключитесь на Облачный API / Strata.",
                    "models": [],
                }
            return {
                "ok": True,
                "provider": target,
                "latency_ms": 1,
                "message": f"Указан встроенный GGUF-файл: {path}",
                "models": [path],
            }

        base_url, api_key, model = self._resolve_endpoint(target)
        if not base_url:
            return {"ok": False, "provider": target, "latency_ms": 0, "message": "Не указан Base URL.", "models": []}
        if target == "cloud_api" and not api_key:
            return {"ok": False, "provider": target, "latency_ms": 0, "message": "Не указан API-ключ.", "models": []}

        headers = {"User-Agent": "UniPulse/1.0"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        if target == "strata_local":
            self._strata_probe_ts = 0.0

        try:
            with httpx.Client(timeout=12.0, trust_env=not _is_local_url(base_url)) as client:
                resp = client.get(f"{base_url}/models", headers=headers)
                latency_ms = int((time.perf_counter() - t0) * 1000)
                if resp.status_code == 200:
                    payload = resp.json()
                    raw_models = [m for m in payload.get("data", []) if isinstance(m, dict)]
                    online = [
                        m.get("id", "")
                        for m in raw_models
                        if m.get("id") and m.get("uptime_status", "ok") == "ok"
                    ]
                    all_ids = [m.get("id", "") for m in raw_models if m.get("id")]
                    shown = online if online else all_ids

                    if target == "strata_local" and not all_ids:
                        return {
                            "ok": False,
                            "provider": target,
                            "latency_ms": latency_ms,
                            "message": f"Strata отвечает ({base_url}, {latency_ms} мс), но модель сейчас выключена. Включите модель в Strata.",
                            "active_model": model,
                            "models": [],
                        }

                    return {
                        "ok": True,
                        "provider": target,
                        "latency_ms": latency_ms,
                        "message": f"Подключено ({base_url}, {latency_ms} мс). Онлайн-моделей: {len(shown)}. Активная: {model}.",
                        "active_model": model,
                        "models": shown[:50],
                    }
                return {
                    "ok": False,
                    "provider": target,
                    "latency_ms": latency_ms,
                    "message": f"Сервер ответил кодом {resp.status_code}: {resp.text[:160]}",
                    "models": [],
                }
        except Exception as exc:
            return {
                "ok": False,
                "provider": target,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "message": f"Не удалось подключиться к {base_url}: {exc}",
                "models": [],
            }

    def generate_card(
        self,
        incident_id: str,
        appeals: list[AppealRecord],
        evidence: ClusterEvidence,
        scope: str,
        department: str,
        category: str,
        dept_obj: Department | None,
        sub_sim: Any = None,
    ) -> IncidentCard:
        """Генерирует карточку проблемы выбранным провайдером с авто-резервом и проверкой ID."""
        base_card = build_extractive_card(
            incident_id=incident_id,
            appeals=appeals,
            evidence=evidence,
            scope=scope,
            department=department,
            category=category,
            dept_obj=dept_obj,
            mode_label="extractive_fallback",
            sub_sim=sub_sim,
        )

        order = self._provider_fallback_order()
        for provider in order:
            if provider == "extractive_fallback":
                return base_card
            try:
                sys_p, usr_p = self._build_card_prompts(appeals, evidence, scope, department, category)
                raw_json = self._chat_complete(provider, sys_p, usr_p, max_tokens=550)
                if not raw_json:
                    continue
                parsed = self._parse_and_validate_payload(raw_json, appeals)
                if parsed is None:
                    continue
                sev = parsed.severity.lower().strip()
                if sev not in {"critical", "high", "medium", "low"}:
                    sev = base_card.severity
                formatted_action = re.sub(
                    r"(?:^|\s)(\d{1,2})\)\s+",
                    lambda m: f"\n{m.group(1)}) ",
                    parsed.recommended_action.strip(),
                )
                formatted_action = re.sub(
                    r"(^|[.!?]\s+)(\d{1,2})\.\s+(?=[А-ЯЁA-Z])",
                    lambda m: f"{m.group(1)}\n{m.group(2)}. ",
                    formatted_action,
                ).strip()
                return base_card.model_copy(
                    update={
                        "title": parsed.title.strip(),
                        "summary": parsed.summary.strip(),
                        "recommended_action": formatted_action,
                        "next_step": parsed.next_step.strip(),
                        "severity": sev,
                        "cited_ids": parsed.cited_ids or base_card.cited_ids,
                        "generation_mode": f"{provider}:{self._active_model_name(provider)}",
                        "hallucination_check_passed": True,
                    }
                )
            except Exception as exc:
                logger.warning("LLM provider %s failed for %s: %s", provider, incident_id, exc)
                if not self.settings.auto_fallback:
                    break
        return base_card

    def answer_analyst_question(
        self,
        question: str,
        result: AnalysisResult,
        history: list[AnalystChatMessage] | None = None,
    ) -> AnalystChatResponse:
        """ИИ-Аналитик ЧГУ: отвечает на вопросы руководства строго по загруженным данным."""
        t0 = time.perf_counter()
        valid_inc_ids = {c.incident_id for c in result.incidents}

        # Строим компактный фактологический контекст
        status_ru_map = {
            "new": "на проверке",
            "confirmed": "подтверждена",
            "routed": "передана в службу",
            "in_progress": "РЕШАЕТСЯ СЕЙЧАС",
            "resolved": "РЕШЕНА",
            "rejected": "отклонена",
        }
        inc_lines = []
        for c in result.incidents[:25]:
            loc = ", ".join(x for x in (c.building, f"ауд. {c.room}" if c.room else None) if x) or "весь вуз / не указана"
            st_lbl = status_ru_map.get(c.status, c.status)
            if c.status == "in_progress" and c.resolution_eta:
                st_lbl += f" (ориентир: {c.resolution_eta})"
            if c.public_status_message:
                st_lbl += f" — {c.public_status_message}"
            inc_lines.append(
                f"- [{c.incident_id}] ({c.severity}, {c.appeals_count} обращ., {c.scope}) "
                f"{c.title} | Служба: {c.department} | Локация: {loc} | Даты: {c.date_first}–{c.date_last} | Статус: {st_lbl}"
            )

        b_lines = [
            f"- {b.building}: {b.appeals_count} обращ., {b.incidents_count} проблем (крит.: {b.critical_count})"
            for b in result.building_stats[:10]
        ]

        sys_prompt = (
            "Ты ИИ-аналитик UniPulse (ЧГУ им. А.А. Кадырова). "
            "Отвечай строго по фактам из сводки пользователя, без выдумок, коротко на русском, указывая ID вида [INC-01]."
        )
        context_block = (
            f"Набор: {result.dataset_name} | Обращений: {result.summary.total_appeals}, "
            f"проблем: {result.summary.total_incidents}, одиночных: {result.summary.singleton_appeals_count}, "
            f"скрыто ПДн: {result.summary.pii_total_redacted}.\n"
            f"Корпуса:\n" + ("\n".join(b_lines[:8]) or "Нет данных") + "\n"
            f"Проблемы:\n" + ("\n".join(inc_lines[:18]) or "Нет инцидентов")
        )

        messages: list[dict[str, str]] = [
            {"role": "system", "content": sys_prompt}
        ]
        for msg in (history or [])[-4:]:
            messages.append({"role": msg.role, "content": msg.content})
        messages.append({
            "role": "user",
            "content": f"СВОДКА ДАННЫХ:\n{context_block}\n\nВОПРОС ПОЛЬЗОВАТЕЛЯ: {question}",
        })

        for provider in self._provider_fallback_order():
            if provider == "extractive_fallback":
                break
            try:
                answer = self._chat_messages(provider, messages, max_tokens=700)
                if answer:
                    cleaned = re.sub(r"<think>.*?</think>", "", answer, flags=re.DOTALL).strip()
                    cited = [
                        cid
                        for cid in dict.fromkeys(re.findall(r"INC-\d{2,3}", cleaned))
                        if cid in valid_inc_ids
                    ]
                    return AnalystChatResponse(
                        answer=cleaned,
                        cited_incident_ids=cited,
                        provider_used=f"{provider}:{self._active_model_name(provider)}",
                        latency_ms=int((time.perf_counter() - t0) * 1000),
                    )
            except Exception as exc:
                logger.warning("Analyst chat failed on %s: %s", provider, exc)
                if not self.settings.auto_fallback:
                    break

        # Мгновенный автономный ответ без LLM (поиск по карточкам)
        fallback_text, cited = self._local_analyst_answer(question, result)
        return AnalystChatResponse(
            answer=fallback_text,
            cited_incident_ids=cited,
            provider_used="extractive_fallback",
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )

    @staticmethod
    def _is_photo_attach_request(text: str) -> bool:
        low = text.lower().strip()
        photo_words = ("фото", "фотк", "снимок", "снимк", "картинк", "скрин", "изображен")
        ask_words = (
            "прикреп", "добав", "прилож", "скин", "отправ", "загруз", "присла",
            "можно", "можешь", "умеешь", "есть фото", "еще фото", "ещё фото", "к нему", "к ней", "к заявк",
        )
        if any(p in low for p in photo_words) and (any(a in low for a in ask_words) or "?" in low or len(low.split()) <= 5):
            return True
        return False

    def classify_and_reply_support(
        self,
        message: str,
        result: AnalysisResult,
        history: list[AnalystChatMessage] | None = None,
        user_name: str | None = None,
        last_incident_id: str | None = None,
    ) -> dict[str, Any]:
        """Умная ИИ-поддержка UniPulse: живой контекстный диалог, доприкрепление фото, уточнения и фиксация сбоев."""
        t0 = time.perf_counter()
        last_card = (
            next((c for c in result.incidents if c.incident_id == last_incident_id), None)
            if last_incident_id
            else None
        )

        # 1. Мгновенный обработчик просьбы прикрепить фото к последней заявке (или новой)
        if self._is_photo_attach_request(message):
            if last_card is not None:
                return {
                    "intent": "attach_photo",
                    "reply": (
                        f"Конечно! Отправьте фото прямо сюда в чат — я сразу прикреплю его к вашей заявке "
                        f"[{last_card.incident_id}] «{last_card.title}» и перешлю в «{last_card.department}»."
                    ),
                    "building": last_card.building,
                    "room": last_card.room,
                    "target_incident_id": last_card.incident_id,
                    "merged_issue": None,
                    "cited_incident_ids": [last_card.incident_id],
                    "provider_used": "dialog_skill:attach_photo",
                    "latency_ms": int((time.perf_counter() - t0) * 1000),
                }
            return {
                "intent": "attach_photo",
                "reply": (
                    "Конечно! Отправьте фото прямо сюда (можно с короткой подписью, где и что случилось) — "
                    "я сразу оформлю заявку и перешлю снимок дежурной службе."
                ),
                "building": None,
                "room": None,
                "target_incident_id": None,
                "merged_issue": None,
                "cited_incident_ids": [],
                "provider_used": "dialog_skill:attach_photo",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
            }

        if self._is_smalltalk_or_greeting(message):
            return self._local_support_fallback(message, result, user_name, t0, last_card=last_card, history=history)

        valid_inc_ids = {c.incident_id for c in result.incidents}

        status_ru_map = {
            "new": "на проверке",
            "confirmed": "подтверждена",
            "routed": "передана",
            "in_progress": "РЕШАЕТСЯ СЕЙЧАС",
            "resolved": "РЕШЕНА",
            "rejected": "отклонена",
        }
        inc_lines = []
        prioritized = sorted(
            result.incidents,
            key=lambda x: (1 if x.status == "in_progress" else 0, x.priority_score, x.appeals_count),
            reverse=True,
        )[:12]
        for c in prioritized:
            loc = ", ".join(x for x in (c.building, f"ауд. {c.room}" if c.room else None) if x) or "весь вуз"
            st_lbl = status_ru_map.get(c.status, c.status)
            if c.status == "in_progress" and c.resolution_eta:
                st_lbl += f", ориентир: {c.resolution_eta}"
            if c.public_status_message:
                st_lbl += f" ({c.public_status_message})"
            inc_lines.append(
                f"- [{c.incident_id}] ({c.severity}, {c.appeals_count} обр., статус: {st_lbl}) {c.title} | {c.department} | {loc}"
            )
        b_lines = [
            f"- {b.building}: {b.appeals_count} обр., {b.incidents_count} пробл."
            for b in result.building_stats[:8]
        ]

        last_card_block = ""
        if last_card is not None:
            lc_status = status_ru_map.get(last_card.status, last_card.status)
            if last_card.status == "in_progress" and last_card.resolution_eta:
                lc_status += f" (ориентир: {last_card.resolution_eta})"
            last_card_block = (
                f"\nПОСЛЕДНЯЯ ЗАЯВКА ЭТОГО ПОЛЬЗОВАТЕЛЯ: [{last_card.incident_id}] «{last_card.title}» | "
                f"служба: {last_card.department} | статус: {lc_status} | фото: {len(last_card.photo_urls)}\n"
            )

        sys_prompt = (
            "Ты умная, вдумчивая и вежливая ИИ-поддержка UniPulse (ЧГУ им. А.А. Кадырова). "
            "Не просто сортируй слова — осмысляй, что именно описал пользователь. "
            "Отвечай строго на русском языке в формате JSON без markdown."
        )
        name_hint = f"Имя пользователя: {user_name}\n" if user_name else ""
        user_prompt = (
            f"{name_hint}"
            "Внимательно обдумай сообщение пользователя с учётом ИСТОРИИ ДИАЛОГА, определи намерение (intent) и ответь живо и по-человечески:\n"
            '1. "chat" — приветствие, благодарность, вопрос о боте, вопрос о статусе его последней заявки или вопрос о текущей ситуации в вузе. Отвечай ТОЛЬКО по фактам сводки ниже с [INC-xx].\n'
            '2. "clarify" — пользователь сообщил о проблеме, но НЕ указал что именно или где (корпус/аудитория). Вежливо и коротко уточни недостающую деталь.\n'
            '3. "incident_report" — пользователь сообщает о конкретной поломке/сбое ИЛИ в ответ на твоё уточнение прислал корпус/аудиторию (в этом случае объедини прошлую жалобу и новую локацию в поле issues!).\n'
            "   ВАЖНО ДЛЯ РАЗДЕЛЕНИЯ ПРОБЛЕМ (поле issues):\n"
            "   • Если в сообщении описана ОДНА проблема ИЛИ причина и её прямое следствие в одном месте (например: «в 3-21 нет Wi-Fi и не открывается UComplex» или «в 210 нет света и не включаются ПК») — верни 1 элемент в массиве issues.\n"
            "   • Если пользователь в одном сообщении указал ДВЕ или БОЛЕЕ независимые разные проблемы (например: разные поломки для разных служб — интернет и столовая/батареи/справки/проектор, ЛИБО разные аудитории/корпуса) — ОБЯЗАТЕЛЬНО раздели их на отдельные самодостаточные элементы в массиве issues (от 2 до 4), сохранив локацию для каждой, и в reply прямо скажи, что увидел несколько разных проблем и направил каждую в свою службу!\n"
            "   • Если похожая проблема уже имеет статус РЕШАЕТСЯ СЕЙЧАС — сразу напиши, что служба уже на месте, и укажи ориентир восстановления.\n"
            '4. "attach_photo" — пользователь хочет прикрепить/добавить фото или скриншот к своей заявке. Попроси отправить фото прямо сюда в чат.\n'
            f"{last_card_block}\n"
            f"ТЕКУЩАЯ СВОДКА ({result.summary.total_appeals} обр., {result.summary.total_incidents} пробл., ПДн скрыто: {result.summary.pii_total_redacted}):\n"
            + "\n".join(b_lines)
            + "\nПРОБЛЕМЫ:\n"
            + "\n".join(inc_lines)
            + f"\n\nСООБЩЕНИЕ ПОЛЬЗОВАТЕЛЯ: {message}\n\n"
            'Верни строго JSON: {"intent": "chat|clarify|incident_report|attach_photo", "reply": "...", "building": null, "room": null, "merged_issue": null, "issues": [{"text": "...", "building": null, "room": null}]}'
        )

        messages: list[dict[str, str]] = [{"role": "system", "content": sys_prompt}]
        for h in (history or [])[-6:]:
            messages.append({"role": h.role, "content": h.content})
        messages.append({"role": "user", "content": user_prompt})

        for provider in self._provider_fallback_order():
            if provider == "extractive_fallback":
                break
            try:
                raw = self._chat_messages(provider, messages, max_tokens=520)
                if not raw:
                    continue
                cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
                m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
                if not m:
                    continue
                parsed = json.loads(m.group(0))
                intent = str(parsed.get("intent", "chat")).strip()
                if intent not in {"chat", "clarify", "incident_report", "attach_photo"}:
                    intent = "chat"
                reply = str(parsed.get("reply", "")).strip()
                if not reply:
                    continue
                if self._is_smalltalk_or_greeting(message):
                    intent = "chat"
                cited = [
                    cid
                    for cid in dict.fromkeys(re.findall(r"INC-\d{2,3}", reply))
                    if cid in valid_inc_ids
                ]
                parsed_issues: list[dict[str, str | None]] = []
                if intent == "incident_report":
                    raw_issues = parsed.get("issues")
                    if isinstance(raw_issues, list):
                        for item in raw_issues[:4]:
                            if isinstance(item, dict):
                                itxt = str(item.get("text") or "").strip()
                                if len(itxt) >= 6:
                                    parsed_issues.append(
                                        {
                                            "text": itxt,
                                            "building": str(item.get("building") or "").strip() or None,
                                            "room": str(item.get("room") or "").strip() or None,
                                        }
                                    )
                    base_txt = str(parsed.get("merged_issue") or "").strip() or message
                    b_def = str(parsed.get("building") or "").strip() or None
                    r_def = str(parsed.get("room") or "").strip() or None
                    if not parsed_issues:
                        parsed_issues = split_compound_message_heuristic(base_txt, b_def, r_def)
                    elif len(parsed_issues) == 1:
                        # Страховка: если LLM пропустил 2 явно несвязанных проблемы, эвристика аккуратно разделит
                        h_check = split_compound_message_heuristic(base_txt, b_def, r_def)
                        if len(h_check) >= 2:
                            parsed_issues = h_check
                return {
                    "intent": intent,
                    "reply": reply,
                    "building": parsed.get("building") or None,
                    "room": parsed.get("room") or None,
                    "merged_issue": str(parsed.get("merged_issue") or "").strip() or None,
                    "issues": parsed_issues,
                    "target_incident_id": last_card.incident_id if (intent == "attach_photo" and last_card) else None,
                    "cited_incident_ids": cited,
                    "provider_used": f"{provider}:{self._active_model_name(provider)}",
                    "latency_ms": int((time.perf_counter() - t0) * 1000),
                }
            except Exception as exc:
                logger.warning("Support AI failed on %s: %s", provider, exc)
                if not self.settings.auto_fallback:
                    break

        return self._local_support_fallback(message, result, user_name, t0, last_card=last_card, history=history)

    @staticmethod
    def _is_smalltalk_or_greeting(text: str) -> bool:
        collapsed = re.sub(r"([а-яёa-z])\1{2,}", r"\1", text.lower())
        low = re.sub(r"[^\wа-яё\s]", " ", collapsed).strip()
        words = low.split()
        if not words:
            return True
        greetings = {
            "привет", "приветик", "здравствуй", "здравствуйте", "добрый", "доброе", "доброго",
            "салам", "ассаламу", "алейкум", "хай", "ку", "хелло", "hello", "hi", "спасибо",
            "спс", "благодарю", "пока", "досвидания", "ок", "окей", "хорошо", "понял", "понятно",
            "тест", "проверка", "как", "дела", "ты", "кто", "что", "умеешь",
        }
        if len(words) <= 4 and all(w in greetings for w in words):
            return True
        return False

    def _local_support_fallback(
        self,
        message: str,
        result: AnalysisResult,
        user_name: str | None,
        t0: float,
        last_card: IncidentCard | None = None,
        history: list[AnalystChatMessage] | None = None,
    ) -> dict[str, Any]:
        low = message.lower().strip()
        if self._is_smalltalk_or_greeting(message):
            hi = f"Привет, {user_name}!" if user_name else "Привет!"
            return {
                "intent": "chat",
                "reply": (
                    f"{hi} Я ИИ-поддержка UniPulse ЧГУ. Можете спросить, что сейчас происходит в университете, "
                    "или описать поломку текстом, голосом 🎤 или с фото 📸 — сразу передам в нужную службу."
                ),
                "building": None,
                "room": None,
                "merged_issue": None,
                "target_incident_id": None,
                "cited_incident_ids": [],
                "provider_used": "extractive_fallback",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
            }

        # Вопрос о статусе своей последней заявки
        if last_card is not None and any(
            k in low for k in ("моей заявк", "моя заявк", "моей жалоб", "когда почин", "статус", "решили", "починили")
        ):
            st_map = {
                "new": "на проверке у службы",
                "confirmed": "подтверждена",
                "routed": "передана в работу",
                "in_progress": f"решается сейчас{f' (ориентир — {last_card.resolution_eta})' if last_card.resolution_eta else ''}",
                "resolved": "отмечена как решённая",
                "rejected": "отклонена",
            }
            return {
                "intent": "chat",
                "reply": (
                    f"По вашей заявке [{last_card.incident_id}] «{last_card.title}»: статус — {st_map.get(last_card.status, last_card.status)}. "
                    f"Ответственная служба: «{last_card.department}». Как только статус обновится, я сразу пришлю уведомление."
                ),
                "building": last_card.building,
                "room": last_card.room,
                "merged_issue": None,
                "target_incident_id": None,
                "cited_incident_ids": [last_card.incident_id],
                "provider_used": "extractive_fallback",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
            }

        # Склейка уточнения локации с предыдущим сообщением пользователя
        if history and len(history) >= 2 and history[-1].role == "assistant":
            last_bot = history[-1].content.lower()
            prev_user = next((h.content for h in reversed(history[:-1]) if h.role == "user"), "")
            if prev_user and any(k in last_bot for k in ("корпус", "аудитор", "подробнее", "уточн")):
                if any(k in low for k in ("ауд", "каб", "корп", "дудаев", "шерипов", "яшин", "общаг", "столов", "библиот")) or bool(re.search(r"\b\d{1,3}(?:-\d{1,2})?\b", low)):
                    return {
                        "intent": "incident_report",
                        "reply": "Спасибо за уточнение! Фиксирую обращение и передаю в профильную службу.",
                        "building": None,
                        "room": None,
                        "merged_issue": f"{prev_user}. Локация: {message}",
                        "target_incident_id": None,
                        "cited_incident_ids": [],
                        "provider_used": "extractive_fallback",
                        "latency_ms": int((time.perf_counter() - t0) * 1000),
                    }

        is_question = "?" in low or bool(
            re.match(r"^(?:что|где|какие|какой|сколько|почему|когда|покажи|расскажи|подскажи|статус|сводк)\b", low)
        )
        if is_question:
            ans, cited = self._local_analyst_answer(message, result)
            return {
                "intent": "chat",
                "reply": ans,
                "building": None,
                "room": None,
                "merged_issue": None,
                "target_incident_id": None,
                "cited_incident_ids": cited,
                "provider_used": "extractive_fallback",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
            }

        problem_hints = (
            "не работает", "не открыва", "не грузит", "сломал", "пропал", "холод", "батаре",
            "интернет", "wi-fi", "вайфай", "сайт", "проектор", "компьютер", "свет", "розетк",
            "протек", "течет", "течёт", "турникет", "очеред", "вод", "расписан", "стипенд",
            "ауд", "каб", "корпус", "общежит", "общаг", "столов", "душно",
        )
        if any(h in low for h in problem_hints) and len(low) >= 10:
            split_issues = split_compound_message_heuristic(message)
            if len(split_issues) >= 2:
                reply_txt = (
                    f"Внимательно разобрал ваше сообщение — в нём описаны {len(split_issues)} разные проблемы. "
                    "Разделил их и направил каждую в нужную профильную службу!"
                )
            else:
                reply_txt = (
                    "Понял вас — фиксирую обращение и передаю в профильную службу. "
                    "Если нужно, можете следом прислать фото."
                )
            return {
                "intent": "incident_report",
                "reply": reply_txt,
                "building": None,
                "room": None,
                "merged_issue": None,
                "issues": split_issues,
                "target_incident_id": None,
                "cited_incident_ids": [],
                "provider_used": "extractive_fallback",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
            }

        return {
            "intent": "clarify",
            "reply": (
                "Подскажите чуть подробнее: хотите узнать обстановку в вузе или сообщить о поломке? "
                "Если о поломке — напишите, что случилось и в каком корпусе/аудитории."
            ),
            "building": None,
            "room": None,
            "merged_issue": None,
            "issues": [],
            "target_incident_id": None,
            "cited_incident_ids": [],
            "provider_used": "extractive_fallback",
            "latency_ms": int((time.perf_counter() - t0) * 1000),
        }

    def analyze_and_split_live_appeal(
        self,
        masked_text: str,
        building: str | None = None,
        room: str | None = None,
    ) -> list[dict[str, str | None]]:
        """Осмысляет входящее сообщение (уже без ПДн!) и разделяет его на 2..4 отдельные проблемы, если они независимы."""
        clean = (masked_text or "").strip()
        h_issues = split_compound_message_heuristic(clean, building, room)

        # Если активен автономный режим или текст совсем короткий — мгновенно возвращаем эвристический разбор
        if self.settings.provider == "extractive_fallback" or len(clean) < 26:
            return h_issues

        # Зовём LLM только если в сообщении потенциально есть 2+ мысли (союзы, перечисления, несколько предложений)
        has_multi_clue = (
            len(h_issues) >= 2
            or bool(
                re.search(
                    r"(?i)(?:,|\.|;|\n|\s+и\s+|\s+а\s+|также|ещ[её]|плюс|кроме\s+того)",
                    clean,
                )
            )
        )
        if not has_multi_clue:
            return h_issues

        sys_prompt = (
            "Ты аналитик обращений UniPulse (ЧГУ). Внимательно обдумай сообщение и определи, "
            "сколько НЕЗАВИСИМЫХ проблем в нём указано (от 1 до 4). Отвечай строго валидным JSON без markdown."
        )
        loc_hint = f" (указанные поля: корпус={building or 'нет'}, ауд.={room or 'нет'})" if (building or room) else ""
        user_prompt = (
            "Правила разбора:\n"
            "1. Если описана ОДНА проблема ИЛИ причина + её прямое следствие в одном месте "
            "(например: «в 3-21 нет Wi-Fi и не грузится UComplex», «в 210 нет света и не включаются ПК», «в 3-21 холодно и батареи ледяные») — верни РОВНО 1 элемент.\n"
            "2. Если описаны 2 или более РАЗНЫЕ независимые проблемы (для разных служб — например интернет + столовая / батареи / справки / проектор, "
            "или в разных аудиториях/корпусах) — раздели их на отдельные самодостаточные короткие формулировки (2..4 элемента), "
            "сохранив реальный корпус/аудиторию для каждой (ничего не выдумывай!).\n\n"
            f"СООБЩЕНИЕ{loc_hint}:\n{clean}\n\n"
            'Верни строго JSON: {"issues": [{"text": "...", "building": null, "room": null}]}'
        )

        for provider in self._provider_fallback_order():
            if provider == "extractive_fallback":
                break
            try:
                raw = self._chat_complete(provider, sys_prompt, user_prompt, max_tokens=360)
                if not raw:
                    continue
                cleaned_raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
                m = re.search(r"\{.*\}", cleaned_raw, flags=re.DOTALL)
                if not m:
                    continue
                parsed = json.loads(m.group(0))
                raw_items = parsed.get("issues")
                if not isinstance(raw_items, list):
                    continue
                valid_items: list[dict[str, str | None]] = []
                for item in raw_items[:4]:
                    if not isinstance(item, dict):
                        continue
                    itxt = str(item.get("text") or "").strip()
                    if len(itxt) < 6:
                        continue
                    ib = str(item.get("building") or "").strip() or None
                    ir = str(item.get("room") or "").strip() or None
                    valid_items.append({"text": itxt, "building": ib, "room": ir})
                if len(valid_items) >= 2:
                    return valid_items
                if len(valid_items) == 1:
                    # Если эвристика явно нашла 2 разные несовместимые проблемы, доверяем разделению
                    return h_issues if len(h_issues) >= 2 else [{"text": clean, "building": building, "room": room}]
            except Exception as exc:
                logger.warning("Live appeal split LLM failed on %s: %s", provider, exc)
                if not self.settings.auto_fallback:
                    break

        return h_issues

    def discover_causal_links(self, result: AnalysisResult) -> dict[str, Any]:
        """Глубокий ИИ-поиск скрытых причинно-следственных связей среди кандидатов одной локации."""
        t0 = time.perf_counter()
        # Отбираем ТОЛЬКО компактные пары-кандидаты в одном корпусе/аудитории (до 12 пар -> быстрый ответ ИИ ~5-10с!)
        pairs: list[tuple[str, str, str]] = []
        valid_ids: set[str] = set()
        seen_pairs: set[tuple[str, str]] = set()

        def _add_pair(id1: str, desc1: str, id2: str, desc2: str) -> None:
            key = tuple(sorted((id1, id2)))
            if key in seen_pairs or len(pairs) >= 12:
                return
            seen_pairs.add(key)  # type: ignore[arg-type]
            valid_ids.add(id1)
            valid_ids.add(id2)
            pairs.append((id1, id2, f"• {id1} ({desc1})  <->  {id2} ({desc2})"))

        # 1. Одиночные обращения против инцидентов в том же корпусе / аудитории
        for s in result.singletons:
            sb, sr = s.entities.building, s.entities.room
            for c in result.incidents[:20]:
                if sb and c.building and sb != c.building:
                    continue
                if sr and c.room and sr != c.room:
                    continue
                if (sr and c.room and sr == c.room) or (sb and c.building and sb == c.building and (not sr or not c.room)):
                    _add_pair(
                        s.id,
                        f"{sb or 'без корп.'}, ауд. {sr or '-'}: {s.text_masked[:95]}",
                        c.incident_id,
                        f"{c.building or 'весь вуз'}, ауд. {c.room or '-'}: {c.title}",
                    )

        # 2. Пары одиночных обращений в одной и той же аудитории или корпусе
        s_list = result.singletons[:40]
        for i in range(len(s_list)):
            for j in range(i + 1, len(s_list)):
                a, b = s_list[i], s_list[j]
                same_room = bool(a.entities.room and b.entities.room and a.entities.room == b.entities.room)
                same_bldg = bool(a.entities.building and b.entities.building and a.entities.building == b.entities.building)
                if same_room and (not a.entities.building or not b.entities.building or same_bldg):
                    _add_pair(
                        a.id,
                        f"{a.entities.building or ''}, ауд. {a.entities.room}: {a.text_masked[:95]}",
                        b.id,
                        f"{b.entities.building or ''}, ауд. {b.entities.room}: {b.text_masked[:95]}",
                    )
                elif same_bldg and not a.entities.room and not b.entities.room:
                    _add_pair(
                        a.id,
                        f"{a.entities.building}: {a.text_masked[:95]}",
                        b.id,
                        f"{b.entities.building}: {b.text_masked[:95]}",
                    )

        if not pairs:
            return {"links": [], "provider_used": f"{self.settings.provider}:{self._active_model_name(self.settings.provider)}", "latency_ms": int((time.perf_counter() - t0) * 1000)}

        sys_prompt = "Ты аналитик UniPulse. Отбирай только реальные причинно-следственные пары (причина->следствие). Отвечай строго JSON."
        user_prompt = (
            "Проверь пары-кандидаты. Объединяй ТОЛЬКО если одно событие реально является причиной или следствием другого "
            "(например: нет интернета -> не открывается сайт; нет света -> не работают ПК; отключили воду -> не работает санузел; шум ремонта -> сорвалась пара). "
            "НЕ объединяй разные несвязанные жалобы!\n\n"
            "КАНДИДАТЫ:\n" + "\n".join(p[2] for p in pairs) + "\n\n"
            'Верни строго JSON: {"links": [{"source_id": "...", "target_id": "...", "reason_ru": "Короткое объяснение"}]} '
            '(если реальных связей нет — {"links": []}).'
        )

        for provider in self._provider_fallback_order():
            if provider == "extractive_fallback":
                break
            try:
                raw = self._chat_complete(provider, sys_prompt, user_prompt, max_tokens=750)
                if not raw:
                    continue
                cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
                m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
                if not m:
                    continue
                parsed = json.loads(m.group(0))
                raw_links = parsed.get("links", [])
                verified: list[dict[str, str]] = []
                if isinstance(raw_links, list):
                    for item in raw_links[:8]:
                        if not isinstance(item, dict):
                            continue
                        src = str(item.get("source_id", "")).strip()
                        dst = str(item.get("target_id", "")).strip()
                        reason = str(item.get("reason_ru", "")).strip()
                        if src in valid_ids and dst in valid_ids and src != dst and len(reason) >= 8:
                            verified.append({"source_id": src, "target_id": dst, "reason_ru": reason[:260]})
                return {
                    "links": verified,
                    "provider_used": f"{provider}:{self._active_model_name(provider)}",
                    "latency_ms": int((time.perf_counter() - t0) * 1000),
                }
            except Exception as exc:
                logger.warning("Deep causal link discovery failed on %s: %s", provider, exc)
                if not self.settings.auto_fallback:
                    break

        return {
            "links": [],
            "provider_used": "extractive_fallback",
            "latency_ms": int((time.perf_counter() - t0) * 1000),
        }

    @staticmethod
    def _clean_llm_text(raw: str | None) -> str:
        if not raw:
            return ""
        cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
        cleaned = re.sub(r"^```(?:json|markdown)?\s*", "", cleaned).strip()
        cleaned = re.sub(r"\s*```$", "", cleaned).strip()
        return cleaned

    def run_problem_tribunal(
        self,
        card: IncidentCard,
        appeals: list[AppealRecord],
        sub_sim: Any = None,
    ) -> tuple[ProblemTribunal, float]:
        """«Суд над проблемой»: 3 независимые роли (Обвинитель / Защитник / Судья) через активную LLM."""
        algo_tribunal, algo_conf = IncidentClusterer.build_tribunal(
            appeals, sub_sim, card.scope, card.evidence
        )
        if len(appeals) < 2:
            return algo_tribunal, algo_conf

        disputed_set = set(algo_tribunal.disputed_appeal_ids)
        core_ids = {a.id for a in appeals[:15]}
        picked_appeals = [a for a in appeals if a.id in disputed_set or a.id in core_ids][:18]
        lines = [
            f"- [{a.id}] ({a.date} | корп.: {a.entities.building or 'не указ.'} | "
            f"ауд.: {a.entities.room or 'не указ.'} | отд.: {a.department}) {a.text_masked[:145]}"
            for a in picked_appeals
        ]
        dossier = "\n".join(lines)

        sys_pros = (
            "Ты Обвинитель в «Суде над проблемой» UniPulse. "
            "Докажи по фактам и [ID], что обращения вызваны одной общей причиной. 2-3 предложения на русском."
        )
        usr_pros = (
            f"КАРТОЧКА [{card.incident_id}]: {card.title} ({len(appeals)} обращ., масштаб: {card.scope})\n"
            f"ОБРАЩЕНИЯ:\n{dossier}\n\n"
            "Приведи конкретные аргументы ЗА то, что это единый инцидент с общей причиной."
        )

        sys_def = (
            "Ты Защитник-скептик в «Суде над проблемой» UniPulse. "
            "Ищи опровержения: разные кабинеты, разрыв дат, случайные совпадения или выбивающиеся [ID]. 2-3 предложения."
        )
        usr_def = (
            f"КАРТОЧКА [{card.incident_id}]: {card.title} ({len(appeals)} обращ., масштаб: {card.scope})\n"
            f"ОБРАЩЕНИЯ:\n{dossier}\n\n"
            "Попытайся опровергнуть группировку: укажи слабые места и конкретные спорные [ID], "
            "либо честно признай отсутствие противоречий."
        )

        valid_ids = {a.id for a in appeals}
        for provider in self._provider_fallback_order():
            if provider == "extractive_fallback":
                break
            try:
                if provider in {"cloud_api", "strata_local"}:
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        f_pros = pool.submit(self._chat_complete, provider, sys_pros, usr_pros, 350)
                        f_def = pool.submit(self._chat_complete, provider, sys_def, usr_def, 350)
                        raw_pros = f_pros.result()
                        raw_def = f_def.result()
                else:
                    raw_pros = self._chat_complete(provider, sys_pros, usr_pros, max_tokens=350)
                    raw_def = self._chat_complete(provider, sys_def, usr_def, max_tokens=350)

                pros_txt = self._clean_llm_text(raw_pros)
                def_txt = self._clean_llm_text(raw_def)
                if not pros_txt or not def_txt:
                    continue

                sys_jdg = (
                    "Ты Судья UniPulse. Взвесь аргументы Обвинителя и Защитника "
                    "и верни итоговый вердикт строго валидным JSON без markdown."
                )
                usr_jdg = (
                    f"КАРТОЧКА [{card.incident_id}]: {card.title} ({len(appeals)} обращ.)\n"
                    f"ОБРАЩЕНИЯ:\n{dossier}\n\n"
                    f"ОБВИНИТЕЛЬ:\n{pros_txt}\n\nЗАЩИТНИК:\n{def_txt}\n\n"
                    'Верни строго JSON: {"verdict": "confirmed|partial|needs_review", '
                    '"judge_ru": "2-3 предложения с решением и рекомендацией специалисту", '
                    '"confidence": 0.82, "disputed_appeal_ids": ["UP-..."]}'
                )
                raw_jdg = self._chat_complete(provider, sys_jdg, usr_jdg, max_tokens=420)
                cleaned_jdg = self._clean_llm_text(raw_jdg)
                m = re.search(r"\{.*\}", cleaned_jdg, flags=re.DOTALL)
                if not m:
                    continue
                parsed = json.loads(m.group(0))
                verdict = str(parsed.get("verdict", "partial")).strip()
                if verdict not in {"confirmed", "partial", "needs_review"}:
                    verdict = "partial"
                judge_txt = str(parsed.get("judge_ru", "")).strip()
                if not judge_txt:
                    continue

                raw_disputed = parsed.get("disputed_appeal_ids", [])
                disputed = (
                    [str(x).strip() for x in raw_disputed if str(x).strip() in valid_ids][:4]
                    if isinstance(raw_disputed, list)
                    else []
                )
                try:
                    conf_val = float(parsed.get("confidence", algo_conf))
                except (TypeError, ValueError):
                    conf_val = algo_conf
                conf_val = round(min(0.98, max(0.35, conf_val)), 3)

                return (
                    ProblemTribunal(
                        verdict=verdict,  # type: ignore[arg-type]
                        prosecutor_ru=pros_txt,
                        defender_ru=def_txt,
                        judge_ru=judge_txt,
                        disputed_appeal_ids=disputed,
                        source=f"3-agents:{provider}:{self._active_model_name(provider)}",
                    ),
                    conf_val,
                )
            except Exception as exc:
                logger.warning("Problem tribunal failed on %s for %s: %s", provider, card.incident_id, exc)
                if not self.settings.auto_fallback:
                    break

        return algo_tribunal, algo_conf

    @staticmethod
    def _local_analyst_answer(question: str, result: AnalysisResult) -> tuple[str, list[str]]:
        q_low = question.lower()
        q_tokens = [t for t in re.findall(r"[а-яёa-z0-9]{3,}", q_low) if t not in {"какие", "что", "где", "как", "самые", "проблемы", "сегодня", "покажи", "расскажи"}]

        scored: list[tuple[int, IncidentCard]] = []
        for c in result.incidents:
            hay = f"{c.incident_id} {c.title} {c.summary} {c.department} {c.building or ''} {c.room or ''} {' '.join(c.evidence.shared_terms)}".lower()
            hits = sum(1 for t in q_tokens if t in hay)
            if hits > 0:
                scored.append((hits * 10 + c.appeals_count, c))

        scored.sort(key=lambda x: x[0], reverse=True)
        picked = [c for _, c in scored[:4]] if scored else result.incidents[:4]

        if "пдн" in q_low or "персональн" in q_low:
            types_str = ", ".join(f"{k}: {v}" for k, v in result.summary.pii_by_type.items()) or "не обнаружено"
            return (
                f"Щит ПДн автоматически замаскировал {result.summary.pii_total_redacted} персональных данных до анализа ({types_str}). "
                f"Утечек в карточки и экспорт нет.",
                [],
            )

        lines = [
            f"Сводка по набору «{result.dataset_name}» ({result.summary.total_appeals} обращ. → {result.summary.total_incidents} проблем):"
        ]
        for c in picked:
            loc = ", ".join(x for x in (c.building, f"ауд. {c.room}" if c.room else None) if x) or "весь вуз"
            st_extra = ""
            if c.status == "in_progress":
                eta = f", ориентир — {c.resolution_eta}" if c.resolution_eta else ""
                st_extra = f" [РЕШАЕТСЯ{eta}]"
            elif c.status == "resolved":
                st_extra = " [РЕШЕНА]"
            lines.append(
                f"• [{c.incident_id}] {c.title} — {c.appeals_count} обращ. ({loc}) → {c.department}{st_extra}."
            )
        lines.append("Примечание: ответ сформирован автономно по данным карточек (LLM отключена или недоступна).")
        return "\n".join(lines), [c.incident_id for c in picked]

    def _provider_fallback_order(self) -> list[LLMProviderType]:
        primary = self.settings.provider
        if not self.settings.auto_fallback:
            return [primary, "extractive_fallback"]
        if primary == "cloud_api":
            return ["cloud_api", "strata_local", "extractive_fallback"]
        if primary == "strata_local":
            return ["strata_local", "cloud_api", "extractive_fallback"]
        if primary == "embedded_local":
            return ["embedded_local", "strata_local", "cloud_api", "extractive_fallback"]
        return ["extractive_fallback"]

    def _active_model_name(self, provider: LLMProviderType) -> str:
        if provider == "cloud_api":
            return self.settings.cloud_api_model
        if provider == "strata_local":
            return self._strata_loaded_model or self.settings.strata_api_model
        if provider == "embedded_local":
            return "gguf"
        return "local"

    def _resolve_endpoint(self, provider: LLMProviderType) -> tuple[str, str, str]:
        if provider == "cloud_api":
            return (
                _normalize_base_url(self.settings.cloud_api_base_url),
                self.settings.cloud_api_key.strip(),
                self.settings.cloud_api_model.strip(),
            )
        if provider == "strata_local":
            return (
                _normalize_base_url(self.settings.strata_api_base_url),
                self.settings.strata_api_key.strip(),
                self.settings.strata_api_model.strip(),
            )
        return "", "", ""

    def _chat_complete(
        self, provider: LLMProviderType, sys_prompt: str, user_prompt: str, max_tokens: int = 550
    ) -> str | None:
        return self._chat_messages(
            provider,
            [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=max_tokens,
        )

    def _chat_messages(
        self,
        provider: LLMProviderType,
        messages: list[dict[str, str]],
        max_tokens: int = 600,
    ) -> str | None:
        if provider == "embedded_local":
            path = self.settings.embedded_gguf_path.strip()
            if not path:
                return None
            try:
                from llama_cpp import Llama  # type: ignore[import-not-found]
            except ImportError:
                return None
            if self._embedded_llm is None:
                self._embedded_llm = Llama(model_path=path, n_ctx=4096, n_gpu_layers=-1, verbose=False)
            out = self._embedded_llm.create_chat_completion(
                messages=messages, temperature=0.0, max_tokens=max_tokens
            )
            return out["choices"][0]["message"]["content"]

        base_url, api_key, model = self._resolve_endpoint(provider)
        if not base_url or not model:
            return None
        if provider == "cloud_api" and not api_key:
            return None
        if provider == "strata_local":
            ready, loaded_model = self._probe_strata_ready()
            if not ready:
                return None
            if loaded_model:
                model = loaded_model

        headers = {"Content-Type": "application/json", "User-Agent": "UniPulse/1.0"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        body: dict[str, Any] = {
            "model": model,
            "temperature": 0.0,
            "max_tokens": max(180, min(max_tokens, 750)),
            "stream": True,
            "messages": messages,
        }
        if provider == "strata_local":
            body["chat_template_kwargs"] = {"enable_thinking": False}

        total_budget = 14.0 if provider == "strata_local" else 22.0
        deadline = time.monotonic() + total_budget
        timeout = (
            httpx.Timeout(connect=2.0, read=12.0, write=6.0, pool=4.0)
            if provider == "strata_local"
            else httpx.Timeout(connect=8.0, read=18.0, write=10.0, pool=8.0)
        )
        try:
            with httpx.Client(timeout=timeout, trust_env=not _is_local_url(base_url)) as client:
                with client.stream(
                    "POST", f"{base_url}/chat/completions", headers=headers, json=body
                ) as resp:
                    resp.raise_for_status()
                    ctype = (resp.headers.get("content-type") or "").lower()
                    if "application/json" in ctype and "text/event-stream" not in ctype:
                        raw_bytes = resp.read()
                        data = json.loads(raw_bytes.decode("utf-8", errors="replace"))
                        return str(data["choices"][0]["message"]["content"])

                    chunks: list[str] = []
                    for line in resp.iter_lines():
                        if time.monotonic() > deadline:
                            raise TimeoutError(f"{provider} exceeded {total_budget:.0f}s total budget")
                        line = line.strip()
                        if not line.startswith("data:"):
                            continue
                        payload_str = line[5:].strip()
                        if not payload_str or payload_str == "[DONE]":
                            continue
                        try:
                            obj = json.loads(payload_str)
                            choice = obj.get("choices", [{}])[0]
                            delta_txt = choice.get("delta", {}).get("content")
                            if delta_txt:
                                chunks.append(delta_txt)
                            else:
                                msg_txt = choice.get("message", {}).get("content")
                                if msg_txt:
                                    chunks.append(msg_txt)
                        except Exception:
                            continue
                    return "".join(chunks)
        except Exception:
            if provider == "strata_local":
                now = time.monotonic()
                self._strata_probe_ts = now
                self._strata_probe_ok = False
                self._strata_loaded_model = ""
                # Если локальная модель зависла или перегружена — на 90 с сразу идём в быстрый резерв
                self._strata_cooldown_until = now + 90.0
            raise

    @staticmethod
    def _build_card_prompts(
        appeals: list[AppealRecord],
        evidence: ClusterEvidence,
        scope: str,
        department: str,
        category: str,
    ) -> tuple[str, str]:
        sys_prompt = (
            "Ты старший ИИ-аналитик UniPulse (ЧГУ им. А.А. Кадырова). "
            "Твоя задача — осмыслить группу обращений и дать живую, понятную человеку общую характеристику проблемы "
            "(а НЕ просто копировать сырые сообщения!). Отвечай строго валидным JSON без markdown."
        )
        sample = appeals[:8]
        lines = [f"- [{a.id}] ({a.date}) {a.text_masked}" for a in sample]
        user_prompt = (
            "Проанализируй обращения и сформируй карточку проблемы в JSON с ключами:\n"
            "- title: короткий понятный заголовок проблемы с локацией (до 90 символов)\n"
            "- summary: ОСМЫСЛЕННАЯ ОБЩАЯ ХАРАКТЕРИСТИКА на естественном русском (2–4 предложения): "
            "1) чётко скажи, где именно и что случилось (например: «В кабинете 3-21 корпуса на б-р Дудаева, 17 нет доступа в интернет»); "
            "2) обобщи своими словами, о чём именно говорилось в сообщениях (например: «В обращениях студенты и преподаватели указывают, что невозможно выйти в сеть, пропадает Wi-Fi и не открывается UComplex»); "
            "3) добавь короткий вывод о вероятной первопричине (как гипотезу). НЕ копируй номера [UP-...] внутрь текста summary!\n"
            "- recommended_action: конкретный пошаговый план для службы — 3–4 коротких пункта, КАЖДЫЙ с новой строки (формат: 1) ...\\n2) ...\\n3) ...)\n"
            "- next_step: короткий первый шаг (до 120 символов)\n"
            "- severity: critical|high|medium|low\n"
            "- cited_ids: 3–5 реальных ID из списка ниже\n"
            "НЕ выдумывай факты, которых нет в обращениях!\n\n"
            f"Подразделение: {department} | Категория: {category} | Масштаб: {scope} (всего обращений: {len(appeals)})\n"
            f"Локация: корпус={evidence.matched_building or 'не указан'}, ауд.={evidence.matched_room or 'не указана'}\n"
            f"Обращения (без ПДн):\n" + "\n".join(lines)
        )
        return sys_prompt, user_prompt

    @staticmethod
    def _parse_and_validate_payload(
        raw_text: str, appeals: list[AppealRecord]
    ) -> LLMCardPayload | None:
        cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()
        m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not m:
            return None
        try:
            data = json.loads(m.group(0))
            payload = LLMCardPayload.model_validate(data)
        except Exception:
            return None

        valid_ids = {a.id for a in appeals}
        verified_cited = [cid for cid in payload.cited_ids if cid in valid_ids]
        if not verified_cited:
            verified_cited = [a.id for a in appeals[:3]]
        payload.cited_ids = verified_cited
        return payload
