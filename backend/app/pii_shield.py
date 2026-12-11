"""Щит персональных данных (PII Shield): маскировка ФИО, телефонов, email, зачёток ДО анализа."""

from __future__ import annotations

import logging
import re
from typing import Any

from .models import PIIMatch

logger = logging.getLogger(__name__)

# Телефоны РФ (+7, 8, с пробелами/скобками/дефисами)
RE_PHONE = re.compile(
    r"(?<!\d)(?:\+7|8)[\s\-]?\(?\d{3}\)?[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}(?!\d)"
)
RE_EMAIL = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
RE_STUDENT_ID = re.compile(
    r"(?i)\b(?:зач[её]тк[аеиу]|зач[её]тн(?:ая|ой)\s+книжк[аеиу]|студбилет[аеу]?|студенческ(?:ий|ого)\s+билет[аеу]?)\s*(?:№|N|#)?\s*[:\-]?\s*[A-Za-zА-Яа-я0-9\-]{4,14}\b"
)
RE_PASSPORT = re.compile(r"\b\d{4}\s+\d{6}\b|\b\d{3}-\d{3}-\d{3}\s?\d{2}\b")
RE_TG_HANDLE = re.compile(r"(?<!\w)@[A-Za-z0-9_]{5,32}\b")

# Русские ФИО: Фамилия Имя Отчество (с окончанием отчества -вич/-вна/-ич/-ична)
# или Фамилия И.О.
RE_FIO_FULL = re.compile(
    r"\b[А-ЯЁ][а-яё]{2,20}\s+[А-ЯЁ][а-яё]{2,20}\s+[А-ЯЁ][а-яё]{3,22}(?:ович|евич|ич|овна|евна|ична|ыч)\b"
)
RE_FIO_INITIALS = re.compile(r"\b[А-ЯЁ][а-яё]{2,20}\s+[А-ЯЁ]\.\s?[А-ЯЁ]\.")
# Двусловные имена после маркеров: «пишет Иванов Алексей», «от Петровой Анны»
RE_FIO_CONTEXT = re.compile(
    r"(?<=пишет\s)[А-ЯЁ][а-яё]{2,20}\s+[А-ЯЁ][а-яё]{2,20}\b|"
    r"(?<=уважением,\s)[А-ЯЁ][а-яё]{2,20}\s+[А-ЯЁ][а-яё]{2,20}\b|"
    r"(?<=студент\s)[А-ЯЁ][а-яё]{2,20}\s+[А-ЯЁ][а-яё]{2,20}\b|"
    r"(?<=преподаватель\s)[А-ЯЁ][а-яё]{2,20}\s+[А-ЯЁ][а-яё]{2,20}\b"
)

# Стоп-слова, которые NER может ошибочно принять за имена (университетские термины/улицы ЧГУ)
NON_PERSON_WHITELIST = {
    "ucomplex",
    "wi-fi",
    "wifi",
    "moodle",
    "windows",
    "python",
    "office",
    "iprbooks",
    "bad gateway",
    "главный корпус",
    "шерипова",
    "а. шерипова",
    "дудаева",
    "дудаев",
    "бульвар дудаева",
    "бульваре дудаева",
    "яшина",
    "льва яшина",
    "субры",
    "кишиевой",
    "субры кишиевой",
    "киевская",
    "киевской",
    "кадырова",
    "а.а. кадырова",
    "чгу",
    "имфит",
    "лань",
    "эбс лань",
    "грозный",
    "эиос",
    "скуд",
    "мир",
    "сбп",
}


class PIIShield:
    """Гибридный детектор ПДн: быстрые точные правила + опциональный русский NER."""

    def __init__(self, ner_model_name: str = "") -> None:
        self.ner_model_name = ner_model_name.strip()
        self._ner_pipeline: Any = None
        self._ner_failed = False

    def _get_ner(self) -> Any:
        if not self.ner_model_name or self._ner_failed:
            return None
        if self._ner_pipeline is not None:
            return self._ner_pipeline
        try:
            import torch
            from transformers import pipeline

            device = 0 if torch.cuda.is_available() else -1
            self._ner_pipeline = pipeline(
                "token-classification",
                model=self.ner_model_name,
                aggregation_strategy="simple",
                device=device,
            )
            logger.info("Loaded Russian NER model for PII Shield: %s", self.ner_model_name)
        except Exception as exc:
            logger.warning("PII NER unavailable (%s), using regex-only mode.", exc)
            self._ner_failed = True
            return None
        return self._ner_pipeline

    def redact(self, text: str, use_ner: bool = True) -> tuple[str, list[PIIMatch]]:
        """Маскирует ПДн в одном тексте. Возвращает (очищенный_текст, список_совпадений)."""
        if not text:
            return "", []

        matches: list[PIIMatch] = []
        counters: dict[str, int] = {}

        def _next_token(etype: str, source: str) -> str:
            counters[etype] = counters.get(etype, 0) + 1
            label_map = {
                "PHONE": "ТЕЛЕФОН",
                "EMAIL": "EMAIL",
                "STUDENT_ID": "ДОКУМЕНТ_СТУД",
                "PASSPORT": "ПАСПОРТ_СНИЛС",
                "URL_HANDLE": "КОНТАКТ",
                "FIO": "ФИО",
            }
            placeholder = f"[{label_map[etype]}_{counters[etype]}]"
            matches.append(
                PIIMatch(
                    entity_type=etype,  # type: ignore[arg-type]
                    placeholder=placeholder,
                    source=source,  # type: ignore[arg-type]
                )
            )
            return placeholder

        masked = text
        regex_rules: list[tuple[str, re.Pattern[str]]] = [
            ("EMAIL", RE_EMAIL),
            ("PHONE", RE_PHONE),
            ("STUDENT_ID", RE_STUDENT_ID),
            ("PASSPORT", RE_PASSPORT),
            ("URL_HANDLE", RE_TG_HANDLE),
            ("FIO", RE_FIO_FULL),
            ("FIO", RE_FIO_INITIALS),
            ("FIO", RE_FIO_CONTEXT),
        ]

        for etype, pattern in regex_rules:
            masked = pattern.sub(lambda m, et=etype: _next_token(et, "regex"), masked)

        # Опциональный NER-проход для нестандартных имён/фамилий (например, без отчества)
        if use_ner and self.ner_model_name:
            ner = self._get_ner()
            if ner is not None:
                masked = self._apply_ner_person_mask(masked, ner, _next_token)

        return masked, matches

    def _apply_ner_person_mask(self, text: str, ner: Any, token_fn: Any) -> str:
        try:
            entities = ner(text[:1000])
        except Exception:
            return text

        # Фильтруем только PER с высокой уверенностью и вне плейсхолдеров/белого списка
        spans: list[tuple[int, int]] = []
        for ent in entities:
            group = str(ent.get("entity_group", "")).upper()
            score = float(ent.get("score", 0.0))
            if "PER" not in group or score < 0.86:
                continue
            start = int(ent.get("start", -1))
            end = int(ent.get("end", -1))
            if start < 0 or end <= start:
                continue
            frag = text[start:end].strip()
            if len(frag) < 3 or "[" in frag or "]" in frag:
                continue
            frag_low = frag.lower()
            if frag_low in NON_PERSON_WHITELIST or any(
                w in frag_low for w in ("дудаев", "дудаве", "шерип", "яшин", "яшен", "кишиев", "кадыров", "субр", "лань", "имфит")
            ):
                continue
            # Избегаем маскирования обычных нарицательных слов с маленькой буквы
            if not any(ch.isupper() for ch in frag):
                continue
            spans.append((start, end))

        if not spans:
            return text

        # Склеиваем соседние спаны (Имя + Фамилия через пробел)
        spans.sort()
        merged: list[tuple[int, int]] = []
        for s, e in spans:
            if merged and s - merged[-1][1] <= 2:
                merged[-1] = (merged[-1][0], max(merged[-1][1], e))
            else:
                merged.append((s, e))

        # Заменяем справа налево, чтобы индексы не сдвигались
        out = text
        for s, e in reversed(merged):
            placeholder = token_fn("FIO", "ner")
            out = out[:s] + placeholder + out[e:]
        return out

    def redact_batch(
        self, texts: list[str], use_ner: bool = True
    ) -> tuple[list[str], list[list[PIIMatch]]]:
        masked_list: list[str] = []
        matches_list: list[list[PIIMatch]] = []
        for txt in texts:
            m_txt, m_items = self.redact(txt, use_ner=use_ner)
            masked_list.append(m_txt)
            matches_list.append(m_items)
        return masked_list, matches_list
