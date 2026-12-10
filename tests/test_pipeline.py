"""Юнит- и интеграционные тесты ядра UniPulse (ПДн, сущности, CSV, кластеризация, экспорт)."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.config import DATA_DIR, LLMSettings
from backend.app.csv_loader import load_appeals_csv, load_departments_csv
from backend.app.entity_extractor import extract_entities
from backend.app.evaluator import evaluate_on_dataset
from backend.app.exporter import export_executive_pdf, export_incidents_csv, export_result_json
from backend.app.llm_service import LLMService
from backend.app.models import AppealRecord, LiveAppealInput
from backend.app.pii_shield import PIIShield
from backend.app.pipeline import UniPulsePipeline


def test_smart_csv_loader_handles_cp1251_and_renamed_cols() -> None:
    records, meta = load_appeals_csv(DATA_DIR / "appeals_holdout_cp1251.csv")
    assert len(records) == 150
    assert meta["encoding"] == "cp1251"
    assert meta["delimiter"] == ";"
    assert meta["mapped_columns"]["text"] == "Сообщение"
    assert meta["mapped_columns"]["room"] == "Кабинет"


def test_pii_shield_masks_russian_pii_without_leaks() -> None:
    shield = PIIShield(ner_model_name="")
    raw = (
        "Пишет Иванов Алексей Петрович, зачётка № 22-45891. "
        "Звоните +7 (928) 555-01-42 или пишите test.user99@mail.ru."
    )
    masked, matches = shield.redact(raw, use_ner=False)
    assert "Иванов" not in masked
    assert "555-01-42" not in masked
    assert "test.user99@mail.ru" not in masked
    assert "22-45891" not in masked
    assert len(matches) >= 4


def test_entity_extractor_recovers_room_and_building_from_free_text() -> None:
    e1 = extract_entities("На третьей паре в кабинете 305 второго корпуса не открылся UComplex")
    assert e1.building == "Корпус 2"
    assert e1.building_source == "text"
    assert e1.room == "305"
    assert e1.room_source == "text"
    assert e1.pair_number == 3
    assert "UComplex / ЭИОС" in e1.services

    e2 = extract_entities("В 305-й аудитории снова не работает интернет")
    assert e2.room == "305"
    assert "Интернет / Сеть" in e2.services


def test_anti_hallucination_validator_filters_fake_ids() -> None:
    appeals = [
        AppealRecord(id="CHSU-0001", date="2026-12-01", text_masked="Нет сети в 305"),
        AppealRecord(id="CHSU-0002", date="2026-12-01", text_masked="Не грузится UComplex в 305"),
    ]
    fake_llm_output = """```json
    {
      "title": "Сетевой инцидент в аудитории 305",
      "summary": "Поступило 2 обращения о проблемах с сетью.",
      "recommended_action": "Проверить коммутатор в ауд. 305.",
      "next_step": "Передать в ИТ-службу",
      "severity": "high",
      "cited_ids": ["CHSU-0001", "INVENTED-9999"]
    }
    ```"""
    parsed = LLMService._parse_and_validate_payload(fake_llm_output, appeals)
    assert parsed is not None
    assert parsed.cited_ids == ["CHSU-0001"]


def test_holdout_evaluation_passes_quality_and_reliability_gates() -> None:
    settings = LLMSettings(provider="extractive_fallback", pii_ner_model="")
    pipeline = UniPulsePipeline(settings)
    depts = load_departments_csv(DATA_DIR / "departments.csv")
    report = evaluate_on_dataset(
        pipeline=pipeline,
        appeals_path=DATA_DIR / "appeals_holdout.csv",
        ground_truth_path=DATA_DIR / "appeals_holdout_gt.csv",
        departments=depts,
        use_ner=False,
    )
    assert report.classification_accuracy >= 0.85
    assert report.clustering_ari >= 0.70
    assert report.false_merge_rate <= 0.08
    for st in report.stress_tests:
        assert st.passed, f"Stress test failed: {st.name} — {st.details}"


def test_live_intake_and_exports_work_end_to_end() -> None:
    settings = LLMSettings(provider="extractive_fallback", pii_ner_model="")
    pipeline = UniPulsePipeline(settings)
    depts = load_departments_csv(DATA_DIR / "departments.csv")
    raw_records, meta = load_appeals_csv(DATA_DIR / "appeals_demo.csv")
    res = pipeline.analyze(raw_records, depts, "appeals_demo.csv", meta, use_llm=False, use_ner=False)

    assert res.summary.total_appeals == len(raw_records)
    assert res.summary.total_incidents >= 12
    assert res.summary.pii_total_redacted > 0

    # Живое обращение про 305 аудиторию должно привязаться к существующему инциденту!
    live_out = pipeline.ingest_live_appeal(
        res,
        LiveAppealInput(
            text="На третьей паре в 305-й аудитории снова пропал интернет, тел +7 928 555-01-99",
            channel="telegram",
        ),
    )
    assert live_out["appeal"].pii_count >= 1
    assert "555-01-99" not in live_out["appeal"].text_masked
    assert live_out["matched_incident"] is not None
    assert live_out["matched_incident"].room == "305"

    # Проверка всех 3 форматов экспорта
    csv_bytes = export_incidents_csv(res)
    json_bytes = export_result_json(res)
    pdf_bytes = export_executive_pdf(res)
    assert len(csv_bytes) > 500
    assert len(json_bytes) > 1000
    assert pdf_bytes.startswith(b"%PDF")


def test_causal_clustering_links_no_internet_with_site_not_opening() -> None:
    """Проверяет причинную связку: «нет интернета» + «не открывается сайт» в одной аудитории."""
    settings = LLMSettings(provider="extractive_fallback", pii_ner_model="")
    pipeline = UniPulsePipeline(settings)
    depts = load_departments_csv(DATA_DIR / "departments.csv")

    records = [
        {"id": "C-1", "date": "2026-12-10", "text": "В 509 аудитории Корпуса 2 пропал интернет", "building": "Корпус 2", "room": "509"},
        {"id": "C-2", "date": "2026-12-10", "text": "В кабинете 509 второго корпуса не открывается сайт Google и онлайн-тест", "building": "", "room": ""},
        {"id": "C-3", "date": "2026-12-10", "text": "В 204 аудитории Корпуса 1 не открывается сайт вуза", "building": "Корпус 1", "room": "204"},
        {"id": "P-1", "date": "2026-12-10", "text": "В 114 аудитории выбило электричество и нет питания в розетках", "building": "Корпус 3", "room": "114"},
        {"id": "P-2", "date": "2026-12-10", "text": "В 114 кабинете третьего корпуса не включаются компьютеры", "building": "", "room": ""},
    ]
    res = pipeline.analyze(records, depts, "causal_test.csv", use_llm=False, use_ner=False)

    # C-1 и C-2 обязаны объединиться (одна аудитория 509 + причинная связь интернет → сайт),
    # а C-3 (другая аудитория 204!) НЕ должен попасть к ним!
    inc_509 = next((c for c in res.incidents if "C-1" in c.appeal_ids), None)
    assert inc_509 is not None
    assert "C-2" in inc_509.appeal_ids
    assert "C-3" not in inc_509.appeal_ids
    assert "Причинно-следственная гипотеза" in inc_509.evidence.causal_link_ru

    # P-1 (электричество АХЧ) и P-2 (не включаются ПК ИТ) в той же ауд. 114 тоже должны связаться!
    inc_114 = next((c for c in res.incidents if "P-1" in c.appeal_ids), None)
    assert inc_114 is not None
    assert "P-2" in inc_114.appeal_ids
    assert "электропитания" in inc_114.evidence.causal_link_ru


def test_causal_clustering_links_building_level_internet_and_site() -> None:
    """Проверяет причинную связку на уровне корпуса без номера аудитории: «нет интернета» + «не открывается сайт»."""
    settings = LLMSettings(provider="extractive_fallback", pii_ner_model="")
    pipeline = UniPulsePipeline(settings)
    depts = load_departments_csv(DATA_DIR / "departments.csv")

    records = [
        {"id": "B-1", "date": "2026-12-10", "text": "В Корпусе 4 полностью не работает интернет", "building": "Корпус 4", "room": ""},
        {"id": "B-2", "date": "2026-12-10", "text": "В четвёртом корпусе не открывается ни один сайт в браузере", "building": "", "room": ""},
        {"id": "B-3", "date": "2026-12-10", "text": "В Корпусе 1 сломан стул в 108 аудитории", "building": "Корпус 1", "room": "108"},
    ]
    res = pipeline.analyze(records, depts, "causal_building.csv", use_llm=False, use_ner=False)
    inc_b4 = next((c for c in res.incidents if "B-1" in c.appeal_ids), None)
    assert inc_b4 is not None
    assert "B-2" in inc_b4.appeal_ids
    assert "B-3" not in inc_b4.appeal_ids
    assert "Причинно-следственная гипотеза" in inc_b4.evidence.causal_link_ru


def test_official_chgu_v2_dataset_quality_and_traps() -> None:
    """Проверка реального официального датасета ЧГУ v2 (500 обращений, 14 подразделений, все ловушки)."""
    from backend.app.config import DATA_DIR
    from backend.app.csv_loader import load_appeals_csv, load_departments_csv

    appeals_path = DATA_DIR / "UniPulse_CHGU_appeals_v2.csv"
    depts_path = DATA_DIR / "UniPulse_CHGU_departments_v2.csv"
    assert appeals_path.exists() and depts_path.exists()

    depts = load_departments_csv(depts_path)
    records, meta = load_appeals_csv(appeals_path)
    assert len(depts) == 14
    assert len(records) == 500
    assert any("chesu.ru" in d.source_url for d in depts)

    pipeline = UniPulsePipeline(LLMSettings(provider="extractive_fallback"))
    res = pipeline.analyze(records, depts, appeals_path.name, csv_meta=meta, use_llm=False, use_ner=True)

    # 0 ложных маскирований улиц ЧГУ (Дудаева, Яшина, Шерипова, Кишиевой)
    assert res.summary.pii_total_redacted == 0
    assert res.summary.recovered_locations_count >= 50

    # Ловушка ауд. 3-21: интернет + UComplex вместе с причинно-следственной гипотезой,
    # а холод в 3-21 — отдельно; одиночная парта и личный Bluetooth — одиночные!
    inc_321_net = next((c for c in res.incidents if "UP-0299" in c.appeal_ids), None)
    inc_321_heat = next((c for c in res.incidents if "UP-0256" in c.appeal_ids), None)
    assert inc_321_net is not None and inc_321_heat is not None
    assert inc_321_net.incident_id != inc_321_heat.incident_id
    assert "UP-0301" in inc_321_net.appeal_ids  # UComplex в 3-21
    assert "UP-0308" in inc_321_net.appeal_ids  # опечатка «интерент»
    assert "UP-0463" in inc_321_net.appeal_ids  # «потеряли подключение»
    assert "Причинно-следственная гипотеза" in inc_321_net.evidence.causal_link_ru
    assert "телекоммуникац" in inc_321_net.department.lower()
    assert "капитального ремонта" in inc_321_heat.department.lower()

    singleton_ids = {s.id for s in res.singletons}
    assert "UP-0168" in singleton_ids  # одна парта в 3-21
    assert "UP-0203" in singleton_ids  # личный Bluetooth в 3-21

    # Общевузовский UComplex (D11), выплаты стипендий (D13), матпомощь (D05), инициативы (D10)
    inc_ucomplex = next((c for c in res.incidents if "UP-0271" in c.appeal_ids), None)
    inc_stipend = next((c for c in res.incidents if "UP-0041" in c.appeal_ids), None)
    inc_mathelp = next((c for c in res.incidents if "UP-0467" in c.appeal_ids), None)
    assert inc_ucomplex is not None and inc_ucomplex.scope == "campus_systemic"
    assert "автоматизирован" in inc_ucomplex.department.lower()
    assert inc_stipend is not None and inc_stipend.appeals_count >= 22
    assert "бухгалтер" in inc_stipend.department.lower()
    assert inc_mathelp is not None and "воспитательн" in inc_mathelp.department.lower()
