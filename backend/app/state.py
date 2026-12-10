"""Потокобезопасное хранилище состояния приложения (активный анализ, правки оператора, настройки)."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from concurrent.futures import ThreadPoolExecutor

from .config import DATA_DIR, AppConfig, load_config
from .csv_loader import load_appeals_csv, load_departments_csv
from .evaluator import evaluate_on_dataset
from .models import (
    AnalysisResult,
    AnalystChatRequest,
    AnalystChatResponse,
    Department,
    EvaluationReport,
    IncidentCard,
    LiveAppealInput,
    OperatorActionRequest,
    SettingsUpdateRequest,
)
from .pipeline import UniPulsePipeline


class AppState:
    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or load_config()
        self.pipeline = UniPulsePipeline(self.config.llm)
        self.departments: list[Department] = []
        self.result: AnalysisResult | None = None
        self.last_eval: EvaluationReport | None = None
        self._lock = threading.RLock()
        self._load_default_departments()

    def _load_default_departments(self) -> None:
        dept_path = DATA_DIR / "departments.csv"
        if dept_path.exists():
            self.departments = load_departments_csv(dept_path)

    def ensure_demo_loaded(self, use_llm: bool = False) -> AnalysisResult:
        with self._lock:
            if self.result is not None:
                return self.result
            demo_path = DATA_DIR / "appeals_demo.csv"
            if demo_path.exists():
                records, meta = load_appeals_csv(demo_path)
                self.result = self.pipeline.analyze(
                    raw_records=records,
                    departments=self.departments,
                    dataset_name=demo_path.name,
                    csv_meta=meta,
                    use_llm=use_llm,
                )
            else:
                self.result = self.pipeline._empty_result("empty", self.departments, {})
            return self.result

    def analyze_bytes(
        self,
        appeals_bytes: bytes,
        filename: str,
        departments_bytes: bytes | None = None,
        use_llm: bool = True,
        column_overrides: dict[str, str] | None = None,
    ) -> AnalysisResult:
        with self._lock:
            if departments_bytes:
                self.departments = load_departments_csv(departments_bytes)
            records, meta = load_appeals_csv(appeals_bytes, column_overrides=column_overrides)
            self.result = self.pipeline.analyze(
                raw_records=records,
                departments=self.departments,
                dataset_name=filename,
                csv_meta=meta,
                use_llm=use_llm,
            )
            return self.result

    def analyze_preset(self, preset: str, use_llm: bool = True) -> AnalysisResult:
        preset_map = {
            "demo": DATA_DIR / "appeals_demo.csv",
            "holdout": DATA_DIR / "appeals_holdout.csv",
            "holdout_cp1251": DATA_DIR / "appeals_holdout_cp1251.csv",
        }
        path = preset_map.get(preset)
        if path is None or not path.exists():
            raise FileNotFoundError(f"Пресет '{preset}' не найден.")
        with self._lock:
            records, meta = load_appeals_csv(path)
            self.result = self.pipeline.analyze(
                raw_records=records,
                departments=self.departments,
                dataset_name=path.name,
                csv_meta=meta,
                use_llm=use_llm,
            )
            return self.result

    def add_live_appeal(self, payload: LiveAppealInput) -> dict[str, Any]:
        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
            return self.pipeline.ingest_live_appeal(res, payload)

    def update_incident(self, incident_id: str, action: OperatorActionRequest) -> dict[str, Any]:
        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
            card = next((c for c in res.incidents if c.incident_id == incident_id), None)
            if card is None:
                raise KeyError(f"Инцидент {incident_id} не найден")
            if action.status is not None:
                card.status = action.status
            if action.department is not None:
                card.department = action.department
                card.next_step = f"Передать на проверку в «{action.department}»"
            if action.operator_note is not None:
                card.operator_note = action.operator_note
            return card.model_dump()

    def detach_appeal(self, incident_id: str, appeal_id: str) -> AnalysisResult:
        """Human-in-the-Loop: оператор открепляет ошибочное обращение из карточки."""
        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
            card = next((c for c in res.incidents if c.incident_id == incident_id), None)
            if card is None:
                raise KeyError(f"Инцидент {incident_id} не найден")
            if appeal_id not in card.appeal_ids:
                raise KeyError(f"Обращение {appeal_id} не входит в {incident_id}")

            card.appeal_ids = [aid for aid in card.appeal_ids if aid != appeal_id]
            card.cited_ids = [aid for aid in card.cited_ids if aid != appeal_id]
            card.appeals_count = len(card.appeal_ids)

            appeal = next((a for a in res.appeals if a.id == appeal_id), None)
            if appeal is not None:
                appeal.incident_id = None
                res.singletons.insert(0, appeal)

            # Если в карточке осталось меньше 2 обращений — распускаем кластер
            if card.appeals_count < 2:
                for rem_id in card.appeal_ids:
                    rem_app = next((a for a in res.appeals if a.id == rem_id), None)
                    if rem_app is not None:
                        rem_app.incident_id = None
                        res.singletons.insert(0, rem_app)
                res.incidents = [c for c in res.incidents if c.incident_id != incident_id]

            self.pipeline._refresh_summary_and_pulse(res)
            return res

    def merge_incidents(self, source_id: str, target_id: str) -> AnalysisResult:
        """Human-in-the-Loop: оператор объединяет две карточки в одну."""
        if source_id == target_id:
            raise ValueError("Нельзя объединить карточку саму с собой.")
        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
            src = next((c for c in res.incidents if c.incident_id == source_id), None)
            dst = next((c for c in res.incidents if c.incident_id == target_id), None)
            if src is None or dst is None:
                raise KeyError("Одна из карточек не найдена.")

            merged_ids = list(dict.fromkeys(dst.appeal_ids + src.appeal_ids))
            dst.appeal_ids = merged_ids
            dst.appeals_count = len(merged_ids)
            dst.date_first = min(dst.date_first, src.date_first)
            dst.date_last = max(dst.date_last, src.date_last)
            dst.pii_redacted_in_cluster += src.pii_redacted_in_cluster
            dst.evidence.explanation_ru += f" Объединено оператором с {src.incident_id}."
            dst.status = "confirmed"

            for aid in src.appeal_ids:
                app = next((a for a in res.appeals if a.id == aid), None)
                if app is not None:
                    app.incident_id = dst.incident_id

            res.incidents = [c for c in res.incidents if c.incident_id != source_id]
            self.pipeline._refresh_summary_and_pulse(res)
            return res

    def update_llm_settings(self, req: SettingsUpdateRequest) -> dict[str, Any]:
        with self._lock:
            updates = req.model_dump(exclude_none=True)
            # Не перезаписываем ключ маскированным значением из UI (с «...» или «***»)
            for key_field in ("cloud_api_key", "strata_api_key"):
                val = updates.get(key_field)
                if val is not None and ("..." in val or set(val) == {"*"} or val == ""):
                    updates.pop(key_field, None)
            new_settings = self.config.llm.model_copy(update=updates)
            self.config.llm = new_settings
            self.pipeline.update_settings(new_settings)
            return new_settings.public_view()

    def run_evaluation(self, dataset: str = "holdout") -> EvaluationReport:
        with self._lock:
            if dataset == "demo":
                app_path = DATA_DIR / "appeals_demo.csv"
                gt_path = DATA_DIR / "appeals_demo_gt.csv"
            else:
                app_path = DATA_DIR / "appeals_holdout.csv"
                gt_path = DATA_DIR / "appeals_holdout_gt.csv"
            report = evaluate_on_dataset(
                pipeline=self.pipeline,
                appeals_path=app_path,
                ground_truth_path=gt_path,
                departments=self.departments,
            )
            self.last_eval = report
            return report

    def enrich_incident(self, incident_id: str) -> IncidentCard:
        """Обогащает одну карточку через активную LLM (Qwen-3.8-Max / Strata) с проверкой ID."""
        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
            idx = next((i for i, c in enumerate(res.incidents) if c.incident_id == incident_id), -1)
            if idx < 0:
                raise KeyError(f"Инцидент {incident_id} не найден")
            card = res.incidents[idx]
            by_id = {a.id: a for a in res.appeals}
            c_appeals = [by_id[aid] for aid in card.appeal_ids if aid in by_id]
            dept_obj = next((d for d in res.departments if d.name == card.department), None)

        enriched = self.pipeline.llm.generate_card(
            incident_id=card.incident_id,
            appeals=c_appeals,
            evidence=card.evidence,
            scope=card.scope,
            department=card.department,
            category=card.category,
            dept_obj=dept_obj,
        )
        # Сохраняем ручные правки оператора (статус и комментарий)
        enriched.status = card.status
        enriched.operator_note = card.operator_note

        with self._lock:
            for i, c in enumerate(res.incidents):
                if c.incident_id == incident_id:
                    res.incidents[i] = enriched
                    break
            res.summary.llm_mode_used = enriched.generation_mode
            return enriched

    def enrich_top_incidents(self, limit: int = 8) -> AnalysisResult:
        """Параллельно обогащает топ-N приоритетных карточек через активную LLM."""
        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
            target_ids = [c.incident_id for c in res.incidents[:limit]]

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(self.enrich_incident, target_ids))

        with self._lock:
            return self.ensure_demo_loaded(use_llm=False)

    def ask_analyst(self, req: AnalystChatRequest) -> AnalystChatResponse:
        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
        return self.pipeline.llm.answer_analyst_question(
            question=req.question,
            result=res,
            history=req.history,
        )
