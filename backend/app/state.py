"""Потокобезопасное хранилище состояния приложения (активный анализ, правки оператора, настройки)."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from concurrent.futures import ThreadPoolExecutor

from .config import DATA_DIR, AppConfig, load_config
from .clusterer import IncidentClusterer, _is_numeric_room
from .csv_loader import load_appeals_csv, load_departments_csv
from .evaluator import evaluate_on_dataset
from .llm_service import build_extractive_card
from .models import (
    AnalysisResult,
    AnalystChatRequest,
    AnalystChatResponse,
    BotSupportRequest,
    BotSupportResponse,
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
        v2_dept = DATA_DIR / "UniPulse_CHGU_departments_v2.csv"
        dept_path = v2_dept if v2_dept.exists() else (DATA_DIR / "departments.csv")
        if dept_path.exists():
            self.departments = load_departments_csv(dept_path)

    def ensure_demo_loaded(self, use_llm: bool = False) -> AnalysisResult:
        with self._lock:
            if self.result is not None:
                return self.result
            v2_path = DATA_DIR / "UniPulse_CHGU_appeals_v2.csv"
            demo_path = v2_path if v2_path.exists() else (DATA_DIR / "appeals_demo.csv")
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
            "chgu_v2": (DATA_DIR / "UniPulse_CHGU_appeals_v2.csv", DATA_DIR / "UniPulse_CHGU_departments_v2.csv"),
            "demo": (DATA_DIR / "appeals_demo.csv", DATA_DIR / "departments.csv"),
            "holdout": (DATA_DIR / "appeals_holdout.csv", DATA_DIR / "departments.csv"),
            "holdout_cp1251": (DATA_DIR / "appeals_holdout_cp1251.csv", DATA_DIR / "departments.csv"),
        }
        entry = preset_map.get(preset)
        if entry is None or not entry[0].exists():
            raise FileNotFoundError(f"Пресет '{preset}' не найден.")
        path, dept_path = entry
        with self._lock:
            if dept_path.exists():
                self.departments = load_departments_csv(dept_path)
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
            eval_depts = load_departments_csv(DATA_DIR / "departments.csv")
            report = evaluate_on_dataset(
                pipeline=self.pipeline,
                appeals_path=app_path,
                ground_truth_path=gt_path,
                departments=eval_depts,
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

    def handle_bot_support(self, req: BotSupportRequest) -> BotSupportResponse:
        """Единый ИИ-поддержки для Telegram-бота и Mini App: общается, отвечает на вопросы и принимает реальные сбои."""
        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)

        ai = self.pipeline.llm.classify_and_reply_support(
            message=req.message,
            result=res,
            history=req.history,
            user_name=req.user_name,
        )

        if ai["intent"] != "incident_report":
            return BotSupportResponse(
                intent=ai["intent"],
                reply=ai["reply"],
                cited_incident_ids=ai["cited_incident_ids"],
                provider_used=ai["provider_used"],
                latency_ms=ai["latency_ms"],
            )

        # Реальный сбой: прогоняем через Щит ПДн + кластеризацию + поднимаем карточку на #1 дашборда!
        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
            outcome = self.pipeline.ingest_live_appeal(
                res,
                LiveAppealInput(
                    text=req.message,
                    building=ai.get("building"),
                    room=ai.get("room"),
                    channel=req.channel,
                ),
            )

        appeal = outcome["appeal"]
        inc: IncidentCard | None = outcome.get("matched_incident")
        cited = list(ai["cited_incident_ids"])
        if inc and inc.incident_id not in cited:
            cited.insert(0, inc.incident_id)

        return BotSupportResponse(
            intent="incident_report",
            reply=ai["reply"],
            cited_incident_ids=cited,
            created_appeal_id=appeal.id,
            matched_incident=inc,
            pii_redacted_count=appeal.pii_count,
            provider_used=ai["provider_used"],
            latency_ms=ai["latency_ms"],
        )

    def confirm_me_too(self, incident_id: str, channel: str = "miniapp") -> IncidentCard:
        """Кнопка «У меня тоже (+1)» в Mini App: добавляет подтверждение и поднимает проблему вверх."""
        from datetime import datetime, timezone

        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
            card = next((c for c in res.incidents if c.incident_id == incident_id), None)
            if card is None:
                raise KeyError(f"Инцидент {incident_id} не найден")

            now_iso = datetime.now(timezone.utc).isoformat()
            today_str = datetime.now().strftime("%Y-%m-%d")
            loc_str = ", ".join(x for x in (card.building, f"ауд. {card.room}" if card.room else None) if x)
            text = f"Подтверждение из Mini App («У меня тоже»): {card.title}" + (f" ({loc_str})" if loc_str else "")
            new_id = f"LIVE-{len(res.appeals) + 1:04d}"

            from .entity_extractor import extract_entities
            from .models import AppealRecord

            appeal = AppealRecord(
                id=new_id,
                date=today_str,
                created_at=now_iso,
                text_masked=text,
                building_raw=card.building,
                room_raw=card.room,
                channel=channel,
                entities=extract_entities(text, card.building, card.room),
                department=card.department,
                category=card.category,
                classification_confidence=0.99,
                incident_id=card.incident_id,
            )
            res.appeals.insert(0, appeal)
            card.appeal_ids.insert(0, appeal.id)
            card.appeals_count = len(card.appeal_ids)
            card.date_last = max(card.date_last, today_str)
            card.updated_at = now_iso
            card.is_live_updated = True
            card.priority_score = round(min(100.0, card.priority_score + 2.0), 1)
            self.pipeline._refresh_summary_and_pulse(res)
            return card

    def run_deep_causal_link(self) -> dict[str, Any]:
        """Запускает глубокий ИИ-поиск причинно-следственных связей и безопасно применяет валидные гипотезы."""
        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
        discovery = self.pipeline.llm.discover_causal_links(res)
        links = discovery.get("links", [])
        provider_used = discovery.get("provider_used", "extractive_fallback")
        applied: list[dict[str, str]] = []

        if not links:
            return {
                "result": res.model_dump(),
                "links_applied": 0,
                "applied_links": [],
                "provider_used": provider_used,
                "latency_ms": discovery.get("latency_ms", 0),
            }

        with self._lock:
            import numpy as np

            for lk in links:
                src_id, dst_id, reason = lk["source_id"], lk["target_id"], lk["reason_ru"]
                inc_map = {c.incident_id: c for c in res.incidents}
                sng_map = {a.id: a for a in res.singletons}

                # Защита от конфликта разных числовых аудиторий
                def _loc_of(item_id: str) -> tuple[str | None, str | None]:
                    if item_id in inc_map:
                        return inc_map[item_id].building, inc_map[item_id].room
                    if item_id in sng_map:
                        return sng_map[item_id].entities.building, sng_map[item_id].entities.room
                    return None, None

                b1, r1 = _loc_of(src_id)
                b2, r2 = _loc_of(dst_id)
                if b1 and b2 and b1 != b2:
                    continue
                if r1 and r2 and _is_numeric_room(r1) and _is_numeric_room(r2) and r1 != r2:
                    continue

                note = f"Причинно-следственная гипотеза ИИ ({provider_used}): {reason}"

                # Случай 1: одиночное обращение → существующая карточка
                if src_id in sng_map and dst_id in inc_map:
                    app = sng_map[src_id]
                    card = inc_map[dst_id]
                    app.incident_id = card.incident_id
                    card.appeal_ids.insert(0, app.id)
                    card.appeals_count = len(card.appeal_ids)
                    card.pii_redacted_in_cluster += app.pii_count
                    card.evidence.causal_link_ru = note
                    res.singletons = [x for x in res.singletons if x.id != app.id]
                    applied.append(lk)
                elif dst_id in sng_map and src_id in inc_map:
                    app = sng_map[dst_id]
                    card = inc_map[src_id]
                    app.incident_id = card.incident_id
                    card.appeal_ids.insert(0, app.id)
                    card.appeals_count = len(card.appeal_ids)
                    card.pii_redacted_in_cluster += app.pii_count
                    card.evidence.causal_link_ru = note
                    res.singletons = [x for x in res.singletons if x.id != app.id]
                    applied.append(lk)
                # Случай 2: два одиночных обращения образуют новый причинно-следственный инцидент
                elif src_id in sng_map and dst_id in sng_map:
                    a1, a2 = sng_map[src_id], sng_map[dst_id]
                    inc_id = f"INC-{len(res.incidents) + 1:02d}"
                    pair = [a1, a2]
                    vecs = self.pipeline.embedder.encode([p.text_masked for p in pair], task="cluster")
                    ev = IncidentClusterer.build_evidence(pair, np.matmul(vecs, vecs.T), scope="local")
                    ev.causal_link_ru = note
                    dept_obj = next((d for d in res.departments if d.name == a1.department), None)
                    new_card = build_extractive_card(
                        incident_id=inc_id,
                        appeals=pair,
                        evidence=ev,
                        scope="local",
                        department=a1.department,
                        category=a1.category,
                        dept_obj=dept_obj,
                        mode_label=f"causal:{provider_used}",
                    )
                    a1.incident_id = inc_id
                    a2.incident_id = inc_id
                    res.singletons = [x for x in res.singletons if x.id not in {a1.id, a2.id}]
                    res.incidents.insert(0, new_card)
                    applied.append(lk)
                # Случай 3: объединение двух карточек по причинно-следственной связи
                elif src_id in inc_map and dst_id in inc_map:
                    src_c, dst_c = inc_map[src_id], inc_map[dst_id]
                    if src_c.appeals_count > dst_c.appeals_count:
                        src_c, dst_c = dst_c, src_c
                    merged_ids = list(dict.fromkeys(dst_c.appeal_ids + src_c.appeal_ids))
                    dst_c.appeal_ids = merged_ids
                    dst_c.appeals_count = len(merged_ids)
                    dst_c.date_first = min(dst_c.date_first, src_c.date_first)
                    dst_c.date_last = max(dst_c.date_last, src_c.date_last)
                    dst_c.pii_redacted_in_cluster += src_c.pii_redacted_in_cluster
                    dst_c.evidence.causal_link_ru = note
                    for aid in src_c.appeal_ids:
                        app = next((a for a in res.appeals if a.id == aid), None)
                        if app is not None:
                            app.incident_id = dst_c.incident_id
                    res.incidents = [c for c in res.incidents if c.incident_id != src_c.incident_id]
                    applied.append(lk)

            if applied:
                self.pipeline._refresh_summary_and_pulse(res)

        return {
            "result": res.model_dump(),
            "links_applied": len(applied),
            "applied_links": applied,
            "provider_used": provider_used,
            "latency_ms": discovery.get("latency_ms", 0),
        }
