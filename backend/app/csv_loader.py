"""Умный загрузчик CSV: автоопределение кодировки, разделителя и названий колонок."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

import chardet
import pandas as pd

from .models import Department

COLUMN_ALIASES: dict[str, list[str]] = {
    "id": ["id", "номер", "код", "appeal_id", "номер обращения", "№", "#"],
    "date": ["дата", "date", "дата обращения", "created_at", "timestamp", "время", "день"],
    "text": [
        "текст",
        "text",
        "сообщение",
        "обращение",
        "описание",
        "message",
        "description",
        "жалоба",
        "текст обращения",
        "комментарий",
    ],
    "building": ["корпус", "building", "здание", "объект", "локация", "место", "кампус"],
    "room": ["аудитория", "room", "кабинет", "класс", "помещение", "комната", "ауд", "каб"],
    "channel": ["channel", "канал", "источник"],
    "author_role": ["author_role", "role", "роль", "автор"],
}


def detect_encoding(raw_bytes: bytes) -> str:
    """Надёжно определяет кодировку CSV (включая UTF-8-SIG и Windows-1251 из Excel)."""
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    for enc in ("utf-8", "cp1251"):
        try:
            raw_bytes.decode(enc)
            return enc
        except UnicodeDecodeError:
            continue
    detected = chardet.detect(raw_bytes)
    return detected.get("encoding") or "utf-8"


def detect_delimiter(sample_text: str) -> str:
    """Определяет разделитель CSV (',' ';' или '\\t')."""
    first_lines = "\n".join(sample_text.splitlines()[:10])
    try:
        dialect = csv.Sniffer().sniff(first_lines, delimiters=",;\t|")
        return dialect.delimiter
    except csv.Error:
        counts = {d: first_lines.count(d) for d in (",", ";", "\t")}
        return max(counts, key=counts.get)


def _match_column(columns: list[str], aliases: list[str]) -> str | None:
    norm_map = {c.strip().lower(): c for c in columns}
    for alias in aliases:
        if alias in norm_map:
            return norm_map[alias]
    for col in columns:
        low = col.strip().lower()
        for alias in aliases:
            if alias in low:
                return col
    return None


def load_appeals_csv(
    source: Path | bytes,
    column_overrides: dict[str, str] | None = None,
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Загружает CSV обращений из файла или байтов, устойчиво к форматам Excel/жюри."""
    raw_bytes = source.read_bytes() if isinstance(source, Path) else source
    encoding = detect_encoding(raw_bytes)
    text_content = raw_bytes.decode(encoding, errors="replace")
    delimiter = detect_delimiter(text_content)

    df = pd.read_csv(
        io.StringIO(text_content),
        sep=delimiter,
        dtype=str,
        keep_default_na=False,
    )
    df.columns = [str(c).strip() for c in df.columns]
    cols = list(df.columns)

    mapping: dict[str, str | None] = {}
    for canonical, aliases in COLUMN_ALIASES.items():
        if column_overrides and column_overrides.get(canonical) in cols:
            mapping[canonical] = column_overrides[canonical]
        else:
            mapping[canonical] = _match_column(cols, aliases)

    if not mapping["text"]:
        # Если колонка текста не распознана по имени — берём самую длинную текстовую колонку
        avg_lens = {c: df[c].astype(str).str.len().mean() for c in cols}
        mapping["text"] = max(avg_lens, key=avg_lens.get) if avg_lens else None

    if not mapping["text"]:
        raise ValueError("Не удалось найти колонку с текстом обращений в CSV.")

    records: list[dict[str, str]] = []
    for idx, row in df.iterrows():
        text_val = str(row[mapping["text"]]).strip()
        if not text_val:
            continue
        rec_id = (
            str(row[mapping["id"]]).strip()
            if mapping["id"] and str(row[mapping["id"]]).strip()
            else f"ROW-{idx + 1:04d}"
        )
        rec_date = (
            str(row[mapping["date"]]).strip()
            if mapping["date"] and str(row[mapping["date"]]).strip()
            else ""
        )
        rec_building = (
            str(row[mapping["building"]]).strip()
            if mapping["building"]
            else ""
        )
        rec_room = (
            str(row[mapping["room"]]).strip()
            if mapping["room"]
            else ""
        )
        rec_channel = (
            str(row[mapping["channel"]]).strip()
            if mapping.get("channel") and str(row[mapping["channel"]]).strip()
            else "csv"
        )
        rec_role = (
            str(row[mapping["author_role"]]).strip()
            if mapping.get("author_role")
            else ""
        )
        records.append(
            {
                "id": rec_id,
                "date": _normalize_date(rec_date),
                "created_at": rec_date,
                "text": text_val,
                "building": rec_building,
                "room": rec_room,
                "channel": rec_channel,
                "author_role": rec_role,
            }
        )

    meta = {
        "encoding": encoding,
        "delimiter": delimiter,
        "original_columns": cols,
        "mapped_columns": mapping,
        "rows_loaded": len(records),
    }
    return records, meta


def _normalize_date(raw: str) -> str:
    if not raw:
        return "2026-12-10"
    parsed = pd.to_datetime(raw, errors="coerce", dayfirst="." in raw)
    if pd.isna(parsed):
        return raw[:10]
    return parsed.strftime("%Y-%m-%d")


def load_departments_csv(source: Path | bytes) -> list[Department]:
    """Загружает справочник подразделений (departments.csv)."""
    raw_bytes = source.read_bytes() if isinstance(source, Path) else source
    encoding = detect_encoding(raw_bytes)
    text_content = raw_bytes.decode(encoding, errors="replace")
    delimiter = detect_delimiter(text_content)

    df = pd.read_csv(
        io.StringIO(text_content),
        sep=delimiter,
        dtype=str,
        keep_default_na=False,
    )
    df.columns = [str(c).strip() for c in df.columns]
    cols = list(df.columns)

    name_col = _match_column(cols, ["department_name", "name", "подразделение", "отдел", "служба", "department"])
    zone_col = _match_column(cols, ["responsibilities", "zone", "зона", "ответственность", "описание", "зоны ответственности"])
    scope_col = _match_column(cols, ["official_scope_summary", "scope", "функции"])
    cat_col = _match_column(cols, ["categories", "категории", "категория", "темы"])
    kw_col = _match_column(cols, ["keywords", "ключевые слова", "теги"])
    id_col = _match_column(cols, ["department_id", "id", "код"])
    sla_col = _match_column(cols, ["sla_hours", "sla", "срок"])
    contact_col = _match_column(cols, ["contact_channel", "контакт", "email", "почта"])
    related_col = _match_column(cols, ["related_units", "смежные", "связанные"])
    url_col = _match_column(cols, ["source_url", "url", "ссылка"])
    verif_col = _match_column(cols, ["verification_note", "примечание", "note"])

    if not name_col:
        name_col = cols[0]

    import re

    stop_kw = {
        "при", "для", "или", "по", "на", "в", "во", "и", "с", "со", "не", "к", "о", "об", "из", "за",
        "уточнить", "совместно", "необходимости", "вопросы", "общие", "организация", "сопровождение",
        "работы", "работе", "деятельности", "подразделение", "отдел", "управление", "университете",
    }

    departments: list[Department] = []
    for i, row in df.iterrows():
        name = str(row[name_col]).strip()
        if not name:
            continue
        dept_id = str(row[id_col]).strip() if id_col and str(row[id_col]).strip() else f"DEPT-{i + 1}"
        zone_main = str(row[zone_col]).strip() if zone_col else name
        scope_extra = str(row[scope_col]).strip() if scope_col else ""
        zone = f"{zone_main} {scope_extra}".strip() if scope_extra and scope_extra not in zone_main else zone_main

        raw_cats = str(row[cat_col]).strip() if cat_col else ""
        categories = [c.strip() for c in raw_cats.replace(";", "|").split("|") if c.strip()]
        if not categories and zone_main:
            # Берём только содержательные формулировки (без служебных оговорок «при необходимости...»)
            clean_zone = re.split(r"(?i)(?:при\s+необходимости|по\s+мелким|совместно\s+с|первичное\s+обращение)", zone_main)[0]
            cats_split = [p.strip(" .;") for p in re.split(r"[;,.]", clean_zone) if len(p.strip()) >= 5]
            categories = cats_split[:5] or [name]

        raw_kws = str(row[kw_col]).strip() if kw_col else ""
        keywords = [k.strip().lower() for k in raw_kws.replace(";", ",").split(",") if k.strip()]
        if not keywords:
            # Автоматически извлекаем ключевые слова из responsibilities + official_scope_summary (важно для v2!)
            tokens = re.findall(r"[а-яёa-z0-9\-]{4,}", f"{name} {zone}".lower())
            seen_kw: set[str] = set()
            for tok in tokens:
                stem = tok[:7] if len(tok) > 8 else tok
                if tok in stop_kw or stem in stop_kw or tok.startswith("d0") or tok.startswith("d1"):
                    continue
                if tok not in seen_kw:
                    seen_kw.add(tok)
                    keywords.append(tok)

        sla = 24
        if sla_col and str(row[sla_col]).strip().isdigit():
            sla = int(str(row[sla_col]).strip())
        contact = str(row[contact_col]).strip() if contact_col else ""
        related = str(row[related_col]).strip() if related_col else ""
        src_url = str(row[url_col]).strip() if url_col else ""
        verif_note = str(row[verif_col]).strip() if verif_col else ""

        departments.append(
            Department(
                department_id=dept_id,
                name=name,
                zone=zone,
                categories=categories or [name],
                keywords=keywords[:30],
                sla_hours=sla,
                contact_channel=contact,
                related_units=related,
                source_url=src_url,
                verification_note=verif_note,
            )
        )

    return departments
