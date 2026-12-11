"""Потокобезопасное хранилище состояния приложения (активный анализ, правки оператора, настройки)."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .config import DATA_DIR, AppConfig, load_config
from .clusterer import IncidentClusterer, _is_numeric_room
from .csv_loader import load_appeals_csv, load_departments_csv
from .entity_extractor import extract_entities, normalize_text_for_matching
from .evaluator import evaluate_all_labeled, evaluate_new_100, evaluate_on_dataset
from .llm_service import build_extractive_card
from .media_service import describe_photo_with_llm, save_uploaded_photo, transcribe_voice_bytes
from .models import (
    AdminChatMessage,
    AdminChatPostRequest,
    AnalysisResult,
    AnalystChatRequest,
    AnalystChatResponse,
    BotSupportRequest,
    BotSupportResponse,
    CommunityChatMessage,
    CommunityChatPostRequest,
    CreatedAppealItem,
    Department,
    EvaluationReport,
    IncidentCard,
    IncidentVerifyRequest,
    LiveAppealInput,
    OfficialMemoResponse,
    OperatorActionRequest,
    SettingsUpdateRequest,
)
from .pipeline import UniPulsePipeline


def build_status_notice(card: IncidentCard | None) -> str:
    """Формирует понятное сообщение о статусе «решается» / «решена» для сайта и Telegram-бота."""
    if card is None:
        return ""
    if card.status == "in_progress":
        custom = (card.public_status_message or "").strip()
        if custom:
            return custom
        has_loc_in_title = bool(
            (card.room and card.room.lower() in card.title.lower())
            or (card.building and card.building.lower() in card.title.lower())
        )
        loc_str = ""
        if not has_loc_in_title:
            room_fmt = f"ауд. {card.room}" if card.room and card.room[0].isdigit() else card.room
            bits = [x for x in (card.building, room_fmt) if x]
            if bits:
                loc_str = f" ({', '.join(bits)})"
        eta = f", ориентир восстановления — {card.resolution_eta.strip()}" if card.resolution_eta.strip() else ""
        return f"Знаем про «{card.title}»{loc_str} — «{card.department}» уже на месте и устраняет проблему{eta}."
    if card.status == "resolved":
        custom = (card.public_status_message or "").strip()
        if custom:
            return custom
        return (
            f"Проблема «{card.title}» отмечена как решённая подразделением «{card.department}». "
            f"Если сбой ещё сохраняется — напишите подробнее, мы перепроверим."
        )
    return ""


class AppState:
    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or load_config()
        self.pipeline = UniPulsePipeline(self.config.llm)
        self.departments: list[Department] = []
        self.result: AnalysisResult | None = None
        self.last_eval: EvaluationReport | None = None
        self.revision: int = 1
        self._admin_events: list[dict[str, Any]] = []
        self._admin_event_seq: int = 0
        self._admin_chat_path: Path = DATA_DIR / ".admin_chat.json"
        self._admin_chat: list[AdminChatMessage] = []
        self._admin_chat_seq: int = 0
        self.admin_chat_revision: int = 1
        self._watchers_path: Path = DATA_DIR / ".student_watchers.json"
        self._incident_watchers: dict[str, list[dict[str, Any]]] = {}
        self._student_events: list[dict[str, Any]] = []
        self._student_event_seq: int = 0
        self._community_chat_path: Path = DATA_DIR / ".community_chat.json"
        self._community_chat: list[CommunityChatMessage] = []
        self._community_chat_seq: int = 0
        self.community_chat_revision: int = 1
        self._enriching_ids: set[str] = set()
        self._enriched_counts: dict[str, int] = {}
        self._lock = threading.RLock()
        self._load_default_departments()
        self._load_admin_chat()
        self._load_watchers()
        self._load_community_chat()

    def _load_watchers(self) -> None:
        if not self._watchers_path.exists():
            return
        try:
            raw = json.loads(self._watchers_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._incident_watchers = {
                    str(k): [x for x in v if isinstance(x, dict)]
                    for k, v in raw.items()
                    if isinstance(v, list)
                }
        except Exception:
            self._incident_watchers = {}

    def _save_watchers(self) -> None:
        try:
            self._watchers_path.parent.mkdir(parents=True, exist_ok=True)
            self._watchers_path.write_text(
                json.dumps(self._incident_watchers, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _record_watcher(
        self,
        incident_id: str | None,
        tg_id: int | None,
        username: str | None,
        name: str | None,
        appeal_id: str,
        channel: str,
        message_text: str = "",
    ) -> dict[str, Any] | None:
        if not incident_id or (tg_id is None and not username and not name):
            return None
        entry = {
            "tg_id": tg_id,
            "username": (username or "").strip().lstrip("@"),
            "name": (name or "").strip(),
            "appeal_id": appeal_id,
            "channel": channel,
            "message": (message_text or "").strip()[:400],
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        lst = self._incident_watchers.setdefault(incident_id, [])
        lst.insert(0, entry)
        if len(lst) > 100:
            self._incident_watchers[incident_id] = lst[:100]
        self._save_watchers()
        return entry

    def get_admin_reporters(self) -> dict[str, list[dict[str, Any]]]:
        with self._lock:
            appeals_by_id = (
                {a.id: a.text_masked for a in self.result.appeals}
                if self.result is not None
                else {}
            )
            out: dict[str, list[dict[str, Any]]] = {}
            for inc_id, entries in self._incident_watchers.items():
                enriched: list[dict[str, Any]] = []
                for e in entries:
                    item = dict(e)
                    if not item.get("message"):
                        aid = str(item.get("appeal_id") or "")
                        if aid in appeals_by_id:
                            item["message"] = appeals_by_id[aid][:400]
                    enriched.append(item)
                out[inc_id] = enriched
            return out

    def _push_student_event(
        self,
        event_type: str,
        card: IncidentCard,
        notice: str,
    ) -> None:
        watchers = self._incident_watchers.get(card.incident_id, [])
        tg_ids = list(dict.fromkeys(int(w["tg_id"]) for w in watchers if w.get("tg_id")))
        if not tg_ids:
            return
        self._student_event_seq += 1
        ev = {
            "event_id": self._student_event_seq,
            "event_type": event_type,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "tg_ids": tg_ids,
            "incident_id": card.incident_id,
            "title": card.title,
            "department": card.department,
            "status": card.status,
            "resolution_eta": card.resolution_eta,
            "notice": notice,
        }
        self._student_events.append(ev)
        if len(self._student_events) > 200:
            self._student_events = self._student_events[-200:]

    def get_student_events(self, after_id: int = 0) -> dict[str, Any]:
        with self._lock:
            events = [e for e in self._student_events if e["event_id"] > after_id]
            return {"events": events, "latest_id": self._student_event_seq}

    def _load_community_chat(self) -> None:
        if not self._community_chat_path.exists():
            return
        try:
            raw = json.loads(self._community_chat_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                msgs = [CommunityChatMessage(**item) for item in raw[-200:] if isinstance(item, dict)]
                self._community_chat = msgs
                self._community_chat_seq = len(msgs)
        except Exception:
            self._community_chat = []

    def _save_community_chat(self) -> None:
        try:
            self._community_chat_path.parent.mkdir(parents=True, exist_ok=True)
            payload = [m.model_dump() for m in self._community_chat[-200:]]
            self._community_chat_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def get_community_chat(self, limit: int = 100) -> dict[str, Any]:
        with self._lock:
            items = self._community_chat[-limit:]
            return {
                "messages": [m.model_dump() for m in items],
                "revision": self.community_chat_revision,
                "count": len(self._community_chat),
            }

    def post_community_chat(self, req: CommunityChatPostRequest) -> CommunityChatMessage:
        with self._lock:
            clean_text = req.text.strip()
            if not clean_text:
                raise ValueError("Сообщение не может быть пустым.")
            masked, matches = self.pipeline.pii_shield.redact(clean_text, use_ner=False)
            self._community_chat_seq += 1
            msg = CommunityChatMessage(
                id=f"PUB-{self._community_chat_seq:04d}",
                author_name=(req.author_name or "Студент").strip()[:60] or "Студент",
                text=masked,
                incident_id=(req.incident_id or "").strip() or None,
                pii_redacted=len(matches),
                created_at=datetime.now(timezone.utc).isoformat(),
            )
            self._community_chat.append(msg)
            if len(self._community_chat) > 200:
                self._community_chat = self._community_chat[-200:]
            self.community_chat_revision += 1
            self.revision += 1
            self._save_community_chat()
            return msg

    def _load_admin_chat(self) -> None:
        if not self._admin_chat_path.exists():
            return
        try:
            raw = json.loads(self._admin_chat_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                msgs = [AdminChatMessage(**item) for item in raw[-200:] if isinstance(item, dict)]
                self._admin_chat = msgs
                self._admin_chat_seq = len(msgs)
        except Exception:
            self._admin_chat = []

    def _save_admin_chat(self) -> None:
        try:
            self._admin_chat_path.parent.mkdir(parents=True, exist_ok=True)
            payload = [m.model_dump() for m in self._admin_chat[-200:]]
            self._admin_chat_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def get_admin_chat(self, limit: int = 100, room: str = "all") -> dict[str, Any]:
        with self._lock:
            general_cnt = sum(1 for m in self._admin_chat if m.room == "general")
            dm_cnt = sum(1 for m in self._admin_chat if m.room == "dm")
            if room in {"general", "dm"}:
                filtered = [m for m in self._admin_chat if m.room == room]
            else:
                filtered = self._admin_chat
            items = filtered[-limit:]
            return {
                "messages": [m.model_dump() for m in items],
                "revision": self.admin_chat_revision,
                "count": len(self._admin_chat),
                "counts": {"general": general_cnt, "dm": dm_cnt, "total": len(self._admin_chat)},
            }

    def post_admin_chat(self, req: AdminChatPostRequest) -> AdminChatMessage:
        with self._lock:
            clean_text = req.text.strip()
            if not clean_text:
                raise ValueError("Сообщение не может быть пустым.")
            self._admin_chat_seq += 1
            msg = AdminChatMessage(
                id=f"MSG-{self._admin_chat_seq:04d}",
                room=req.room,
                sender=req.sender,
                text=clean_text,
                source=(req.source or "web").strip()[:32],
                incident_id=(req.incident_id or "").strip() or None,
                created_at=datetime.now(timezone.utc).isoformat(),
            )
            self._admin_chat.append(msg)
            if len(self._admin_chat) > 200:
                self._admin_chat = self._admin_chat[-200:]
            self.admin_chat_revision += 1
            self.revision += 1
            self._save_admin_chat()
            self._push_admin_event(
                event_type="admin_chat",
                appeal_id=msg.id,
                text_masked=msg.text,
                channel=msg.source,
                incident=None,
                extra={
                    "room": msg.room,
                    "sender": msg.sender,
                    "incident_id": msg.incident_id,
                },
            )
            return msg

    def _push_admin_event(
        self,
        event_type: str,
        appeal_id: str,
        text_masked: str,
        channel: str,
        incident: IncidentCard | None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        self._admin_event_seq += 1
        ev = {
            "event_id": self._admin_event_seq,
            "event_type": event_type,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "appeal_id": appeal_id,
            "text_masked": text_masked,
            "channel": channel,
            "incident": (
                {
                    "incident_id": incident.incident_id,
                    "title": incident.title,
                    "department": incident.department,
                    "building": incident.building,
                    "room": incident.room,
                    "appeals_count": incident.appeals_count,
                    "status": incident.status,
                    "resolution_eta": incident.resolution_eta,
                    "severity": incident.severity,
                    "updated_by": incident.updated_by,
                }
                if incident
                else None
            ),
        }
        if extra:
            ev.update(extra)
        self._admin_events.append(ev)
        if len(self._admin_events) > 200:
            self._admin_events = self._admin_events[-200:]

    def get_admin_events(self, after_id: int = 0) -> dict[str, Any]:
        with self._lock:
            events = [e for e in self._admin_events if e["event_id"] > after_id]
            return {"events": events, "latest_id": self._admin_event_seq}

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
            self.revision += 1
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
            self.revision += 1
            return self.result

    def _schedule_background_enrich(self, incident_ids: list[str]) -> None:
        """Тихо доуточняет общую характеристику инцидентов через активную LLM в фоне (не блокируя ответ)."""
        if self.config.llm.provider == "extractive_fallback":
            return
        targets: list[str] = []
        with self._lock:
            for iid in dict.fromkeys(incident_ids):
                if iid and iid not in self._enriching_ids:
                    self._enriching_ids.add(iid)
                    targets.append(iid)
        if not targets:
            return

        def _worker() -> None:
            for iid in targets:
                try:
                    self.enrich_incident(iid)
                except Exception:
                    pass
                finally:
                    with self._lock:
                        self._enriching_ids.discard(iid)

        threading.Thread(target=_worker, name="unipulse-bg-enrich", daemon=True).start()

    @staticmethod
    def _build_created_item(outcome: dict[str, Any]) -> CreatedAppealItem:
        app = outcome["appeal"]
        inc: IncidentCard | None = outcome.get("matched_incident")
        return CreatedAppealItem(
            appeal_id=app.id,
            text_masked=app.text_masked,
            department=inc.department if inc else app.department,
            pii_count=app.pii_count,
            incident_id=inc.incident_id if inc else None,
            incident_title=inc.title if inc else None,
            appeals_count=inc.appeals_count if inc else 1,
            status=inc.status if inc else "new",
            resolution_eta=inc.resolution_eta if inc else "",
            status_notice=str(outcome.get("status_notice") or ""),
            causal_link_ru=(inc.evidence.causal_link_ru if inc else "") or "",
            created_new_incident=bool(outcome.get("created_new_incident")),
        )

    def add_live_appeal(self, payload: LiveAppealInput) -> dict[str, Any]:
        # 1. Сначала скрываем ПДн до любого анализа ИИ (152-ФЗ) и проверяем, не указаны ли 2+ разные проблемы!
        masked_full, full_matches = self.pipeline.pii_shield.redact(payload.text, use_ner=True)
        split_issues = self.pipeline.llm.analyze_and_split_live_appeal(
            masked_full,
            building=payload.building,
            room=payload.room,
        )

        outcomes: list[dict[str, Any]] = []
        touched_ids: list[str] = []

        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)

            if len(split_issues) <= 1:
                sub_payloads = [payload]
            else:
                sub_payloads = [
                    LiveAppealInput(
                        text=str(item.get("text") or "").strip(),
                        building=item.get("building") or None,
                        room=item.get("room") or None,
                        date=payload.date,
                        channel=payload.channel,
                        photo_url=payload.photo_url if idx == 0 else None,
                        reporter_tg_id=payload.reporter_tg_id,
                        reporter_username=payload.reporter_username,
                        reporter_name=payload.reporter_name,
                    )
                    for idx, item in enumerate(split_issues)
                    if str(item.get("text") or "").strip()
                ]
                if not sub_payloads:
                    sub_payloads = [payload]

            for idx, sp in enumerate(sub_payloads):
                outcome = self.pipeline.ingest_live_appeal(res, sp)
                # Если сообщение было разделено после Щита ПДн, сохраняем точный счётчик скрытых ПДн на первой заявке
                if len(sub_payloads) > 1 and idx == 0 and full_matches and outcome["appeal"].pii_count == 0:
                    from collections import Counter

                    outcome["appeal"].pii_count = len(full_matches)
                    outcome["appeal"].pii_types = dict(Counter(m.entity_type for m in full_matches))
                    if outcome.get("matched_incident") is not None:
                        outcome["matched_incident"].pii_redacted_in_cluster += len(full_matches)
                    self.pipeline._refresh_summary_and_pulse(res)

                inc: IncidentCard | None = outcome.get("matched_incident")
                outcome["status_notice"] = build_status_notice(inc)
                watcher = self._record_watcher(
                    incident_id=inc.incident_id if inc else None,
                    tg_id=payload.reporter_tg_id,
                    username=payload.reporter_username,
                    name=payload.reporter_name,
                    appeal_id=outcome["appeal"].id,
                    channel=payload.channel,
                    message_text=outcome["appeal"].text_masked,
                )
                extra: dict[str, Any] = {}
                if sp.photo_url:
                    extra["photo_url"] = sp.photo_url
                if watcher:
                    extra["reporter"] = watcher
                if len(sub_payloads) > 1:
                    extra["split_part"] = f"{idx + 1}/{len(sub_payloads)}"
                self._push_admin_event(
                    event_type="live_appeal",
                    appeal_id=outcome["appeal"].id,
                    text_masked=outcome["appeal"].text_masked,
                    channel=payload.channel,
                    incident=inc,
                    extra=extra or None,
                )
                if inc is not None:
                    touched_ids.append(inc.incident_id)
                outcomes.append(outcome)

            self.revision += 1

        self._schedule_background_enrich(touched_ids)

        primary = outcomes[0]
        primary["split_count"] = len(outcomes)
        primary["items"] = [self._build_created_item(o).model_dump() for o in outcomes]
        return primary

    def update_incident(self, incident_id: str, action: OperatorActionRequest) -> dict[str, Any]:
        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
            card = next((c for c in res.incidents if c.incident_id == incident_id), None)
            if card is None:
                raise KeyError(f"Инцидент {incident_id} не найден")
            prev_status = card.status
            prev_eta = card.resolution_eta
            prev_msg = card.public_status_message

            if action.status is not None:
                card.status = action.status
                # При закрытии или возврате в «Ожидает / Отклонено» сбрасываем устаревший ориентир ремонта
                if action.status in {"resolved", "new", "rejected"} and action.resolution_eta is None:
                    card.resolution_eta = ""
                if action.status in {"new", "rejected"} and action.public_status_message is None:
                    card.public_status_message = ""
            if action.department is not None:
                card.department = action.department
                card.next_step = f"Передать на проверку в «{action.department}»"
            if action.operator_note is not None:
                card.operator_note = action.operator_note
            if action.resolution_eta is not None:
                card.resolution_eta = action.resolution_eta.strip()
            if action.public_status_message is not None:
                card.public_status_message = action.public_status_message.strip()
            if action.updated_by is not None:
                card.updated_by = action.updated_by.strip()
            card.updated_at = datetime.now(timezone.utc).isoformat()
            self.revision += 1

            # Автоматический Push всем студентам, которые жаловались на эту проблему
            if card.status == "in_progress" and (
                prev_status != "in_progress"
                or card.resolution_eta != prev_eta
                or card.public_status_message != prev_msg
            ):
                self._push_student_event("student_notify", card, build_status_notice(card))
            elif card.status == "resolved" and prev_status != "resolved":
                self._push_student_event("student_verify", card, build_status_notice(card))

            return card.model_dump()

    def verify_incident(self, incident_id: str, req: IncidentVerifyRequest) -> dict[str, Any]:
        """Обратная проверка студентом после статуса «Решена»: 👍 Да -> подтверждено, 👎 Нет -> возврат в очередь (НЕ в «Решается»)."""
        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
            card = next((c for c in res.incidents if c.incident_id == incident_id), None)
            if card is None:
                raise KeyError(f"Инцидент {incident_id} не найден")
            now_iso = datetime.now(timezone.utc).isoformat()
            who = (
                f"@{req.reporter_username.lstrip('@')}"
                if req.reporter_username
                else (req.reporter_name or (f"ID {req.reporter_tg_id}" if req.reporter_tg_id else "Студент"))
            )
            reporter_info = {
                "tg_id": req.reporter_tg_id,
                "username": (req.reporter_username or "").lstrip("@"),
                "name": req.reporter_name or "",
            }
            if req.ok:
                card.verified_ok_count += 1
                card.updated_at = now_iso
                self.revision += 1
                self._push_admin_event(
                    event_type="student_verified",
                    appeal_id=card.incident_id,
                    text_masked=f"{who} подтвердил, что проблема решена 👍",
                    channel="telegram" if req.reporter_tg_id else "web",
                    incident=card,
                    extra={"reporter": reporter_info},
                )
            else:
                card.reopened_count += 1
                # Важно: при «Проблема не решена» карточка возвращается в «Ожидает / На проверке», а НЕ в «Решается»!
                card.status = "new"
                card.resolution_eta = ""
                card.public_status_message = ""
                note_bit = f"Переоткрыто ({who}): проблема сохраняется"
                if req.comment and req.comment.strip():
                    note_bit += f" — {req.comment.strip()[:140]}"
                card.operator_note = (
                    f"{card.operator_note} | {note_bit}".strip(" |")
                    if card.operator_note
                    else note_bit
                )
                card.is_live_updated = True
                card.updated_at = now_iso
                self.revision += 1
                self._push_admin_event(
                    event_type="student_reopen",
                    appeal_id=card.incident_id,
                    text_masked=f"{who} сообщил, что проблема всё ещё не устранена 👎",
                    channel="telegram" if req.reporter_tg_id else "web",
                    incident=card,
                    extra={"reporter": reporter_info},
                )
            return card.model_dump()

    def ingest_photo_appeal(
        self,
        image_bytes: bytes,
        caption: str = "",
        building: str | None = None,
        room: str | None = None,
        channel: str = "telegram_photo",
        reporter_tg_id: int | None = None,
        reporter_username: str | None = None,
        reporter_name: str | None = None,
    ) -> dict[str, Any]:
        """Сохраняет фото поломки, опционально описывает его через Vision LLM и фиксирует обращение."""
        photo_url, _disk_path, jpeg_bytes = save_uploaded_photo(image_bytes)
        clean_caption = (caption or "").strip()
        vision_desc = ""
        if len(clean_caption) < 20:
            vision_desc = describe_photo_with_llm(jpeg_bytes, self.config.llm, caption=clean_caption)

        if clean_caption and vision_desc:
            full_text = f"{clean_caption} [По фото: {vision_desc}]"
        elif clean_caption:
            full_text = clean_caption
        elif vision_desc:
            full_text = f"Фото неисправности: {vision_desc}"
        else:
            full_text = "Приложено фото неисправности в университете (требуется осмотр службой)"

        outcome = self.add_live_appeal(
            LiveAppealInput(
                text=full_text,
                building=building,
                room=room,
                channel=channel,
                photo_url=photo_url,
                reporter_tg_id=reporter_tg_id,
                reporter_username=reporter_username,
                reporter_name=reporter_name,
            )
        )
        outcome["photo_url"] = photo_url
        outcome["vision_description"] = vision_desc
        return outcome

    def attach_photo_to_incident(
        self,
        incident_id: str,
        image_bytes: bytes,
        caption: str = "",
        reporter_tg_id: int | None = None,
        reporter_username: str | None = None,
        reporter_name: str | None = None,
    ) -> dict[str, Any]:
        """Прикрепляет дополнительное фото прямо к существующей заявке [INC-XX] и пересылает инженеру."""
        photo_url, _disk_path, jpeg_bytes = save_uploaded_photo(image_bytes)
        clean_caption = (caption or "").strip()
        vision_desc = ""
        if len(clean_caption) < 15:
            vision_desc = describe_photo_with_llm(jpeg_bytes, self.config.llm, caption=clean_caption)

        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
            card = next((c for c in res.incidents if c.incident_id == incident_id), None)
            if card is None:
                raise KeyError(f"Инцидент {incident_id} не найден")
            if photo_url not in card.photo_urls:
                card.photo_urls.insert(0, photo_url)
                card.photo_urls = card.photo_urls[:8]
            card.updated_at = datetime.now(timezone.utc).isoformat()
            card.is_live_updated = True
            note_text = clean_caption or vision_desc or f"Прикреплено дополнительное фото к заявке {card.incident_id}"
            watcher = self._record_watcher(
                incident_id=card.incident_id,
                tg_id=reporter_tg_id,
                username=reporter_username,
                name=reporter_name,
                appeal_id=f"PHOTO-{len(card.photo_urls)}",
                channel="telegram_photo",
                message_text=note_text,
            )
            self.revision += 1
            extra: dict[str, Any] = {"photo_url": photo_url}
            if watcher:
                extra["reporter"] = watcher
            self._push_admin_event(
                event_type="incident_photo",
                appeal_id=card.incident_id,
                text_masked=note_text,
                channel="telegram_photo",
                incident=card,
                extra=extra,
            )
            return {
                "incident": card.model_dump(),
                "photo_url": photo_url,
                "vision_description": vision_desc,
                "status_notice": build_status_notice(card),
            }

    def ingest_voice_appeal(
        self,
        audio_bytes: bytes,
        filename: str = "voice.ogg",
        channel: str = "telegram_voice",
        reporter_tg_id: int | None = None,
        reporter_username: str | None = None,
        reporter_name: str | None = None,
        last_incident_id: str | None = None,
        history: list[Any] | None = None,
    ) -> dict[str, Any]:
        """Распознаёт голосовое на русском (локальный faster-whisper) и умно маршрутизирует (вопрос / фото / жалоба)."""
        transcript, engine = transcribe_voice_bytes(audio_bytes, filename=filename)
        support = self.handle_bot_support(
            BotSupportRequest(
                message=transcript,
                history=history or [],
                channel=channel,
                user_name=reporter_name,
                reporter_tg_id=reporter_tg_id,
                reporter_username=reporter_username,
                last_incident_id=last_incident_id,
            )
        )
        return {
            **support.model_dump(),
            "transcript": transcript,
            "stt_engine": engine,
        }

    def generate_official_memo(self, incident_id: str) -> tuple[OfficialMemoResponse, IncidentCard]:
        """Генерирует официальную служебную записку проректору ЧГУ по выбранной проблеме (с проверкой ID)."""
        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
            card = next((c for c in res.incidents if c.incident_id == incident_id), None)
            if card is None:
                raise KeyError(f"Инцидент {incident_id} не найден")
            dept_obj = next((d for d in res.departments if d.name == card.department), None)

        sla_hours = dept_obj.sla_hours if dept_obj else 24
        dept_low = card.department.lower()
        if any(k in dept_low for k in ("цифров", "телекоммуникац", "информацион", "ит")):
            addressee = "Проректору по цифровой трансформации и информатизации"
        elif any(k in dept_low for k in ("учебн", "деканат", "студенческ", "научн", "библиотек")):
            addressee = "Проректору по учебной работе"
        elif any(k in dept_low for k in ("общежит", "столов", "пищеблок", "социальн", "молодёж")):
            addressee = "Проректору по социальной и воспитательной работе"
        else:
            addressee = "Проректору по административно-хозяйственной работе"

        loc = ", ".join(
            x
            for x in (
                card.building,
                f"ауд. {card.room}" if card.room and card.room[0].isdigit() else card.room,
            )
            if x
        ) or "объектах кампуса ЧГУ"

        today_ru = datetime.now().strftime("%d.%m.%Y")
        memo_num = f"СЗ-{card.incident_id}-{datetime.now().strftime('%m%d')}"
        cited = list(card.appeal_ids[:30])
        ids_inline = ", ".join(cited[:8]) + (f" и др. (всего {len(card.appeal_ids)})" if len(card.appeal_ids) > 8 else "")
        eta_bit = f" Текущий ориентир восстановления — {card.resolution_eta}." if card.resolution_eta else ""
        causal_bit = f" {card.evidence.causal_link_ru}" if card.evidence.causal_link_ru else ""
        related_bit = f"\nРекомендуемое взаимодействие со смежными подразделениями: {dept_obj.related_units}." if (dept_obj and dept_obj.related_units) else ""

        fallback_body = (
            f"Довожу до Вашего сведения, что в системе мониторинга обращений UniPulse в период "
            f"с {card.date_first} по {card.date_last} зафиксирован повторяющийся инцидент [{card.incident_id}]: "
            f"«{card.title}» (локация: {loc}). Всего поступило {card.appeals_count} связанных обращений "
            f"(подтверждённые ID: {ids_inline}).\n\n"
            f"Анализ обращений показывает следующее: {card.summary}{causal_bit} "
            f"Обоснование объединения: {card.evidence.explanation_ru}\n\n"
            f"В целях оперативного устранения неисправности и соблюдения нормативного срока реагирования "
            f"(SLA — {sla_hours} ч.) прошу поручить подразделению «{card.department}» выполнить следующие меры: "
            f"{card.recommended_action}.{eta_bit}{related_bit}\n\n"
            f"Персональные данные заявителей автоматически обезличены до анализа в соответствии с 152-ФЗ."
        )

        body = fallback_body
        provider_used = "extractive_fallback"

        # Если активна LLM — предлагаем сформулировать деловой текст ещё глаже, сохраняя все реальные факты и ID
        if self.config.llm.provider != "extractive_fallback":
            try:
                sys_p = (
                    "Ты помощник проректора ЧГУ им. А.А. Кадырова. Напиши текст служебной записки "
                    "(3 коротких абзаца строго официально-деловым стилем, без шапки и подписи). "
                    "Запрещено выдумывать числа, даты или ID, которых нет во входных данных."
                )
                user_p = (
                    f"Инцидент: {card.incident_id} — {card.title}\n"
                    f"Локация: {loc}\nПериод: {card.date_first} — {card.date_last}\n"
                    f"Количество обращений: {card.appeals_count} (ID: {ids_inline})\n"
                    f"Служба: {card.department} (SLA {sla_hours} ч.)\n"
                    f"Суть: {card.summary}\nРекомендация: {card.recommended_action}\n"
                    f"Доп. контекст: {card.evidence.explanation_ru}{causal_bit}{eta_bit}"
                )
                llm_txt, mode = self.pipeline.llm._call_with_fallback(sys_p, user_p, max_tokens=500, json_mode=False)
                if llm_txt and len(llm_txt.strip()) >= 120 and card.incident_id in llm_txt:
                    body = llm_txt.strip()
                    provider_used = mode
            except Exception:
                pass

        memo = OfficialMemoResponse(
            memo_number=memo_num,
            date=today_ru,
            addressee=addressee,
            from_unit="Оперативный центр мониторинга обращений UniPulse",
            subject=f"Об устранении инцидента «{card.title}» ({card.incident_id})",
            body=body,
            incident_id=card.incident_id,
            department=card.department,
            sla_hours=sla_hours,
            appeals_count=card.appeals_count,
            cited_ids=cited,
            provider_used=provider_used,
        )
        return memo, card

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
            else:
                self._recompute_card_audit(res, card)

            self.pipeline._refresh_summary_and_pulse(res)
            self.revision += 1
            return res

    def _recompute_card_audit(self, res: AnalysisResult, card: IncidentCard) -> None:
        import numpy as np

        by_id = {a.id: a for a in res.appeals}
        c_appeals = [by_id[aid] for aid in card.appeal_ids if aid in by_id]
        if not c_appeals:
            return
        vecs = self.pipeline.embedder.encode([a.text_masked for a in c_appeals], task="cluster")
        sub_sim = np.matmul(vecs, vecs.T)
        prev_causal = card.evidence.causal_link_ru
        ev = IncidentClusterer.build_evidence(c_appeals, sub_sim, scope=card.scope)
        if not ev.causal_link_ru and prev_causal:
            ev.causal_link_ru = prev_causal
        card.evidence = ev
        card.tribunal, card.confidence = IncidentClusterer.build_tribunal(
            c_appeals, sub_sim, card.scope, card.evidence
        )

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
            self._recompute_card_audit(res, dst)
            self.pipeline._refresh_summary_and_pulse(res)
            self.revision += 1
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

    def run_evaluation(self, dataset: str = "new_100") -> EvaluationReport:
        with self._lock:
            eval_depts = load_departments_csv(DATA_DIR / "departments.csv")
            if dataset == "new_100":
                report = evaluate_new_100(
                    pipeline=self.pipeline,
                    holdout_path=DATA_DIR / "appeals_holdout.csv",
                    holdout_gt_path=DATA_DIR / "appeals_holdout_gt.csv",
                    departments=eval_depts,
                )
            elif dataset == "all":
                report = evaluate_all_labeled(
                    pipeline=self.pipeline,
                    demo_path=DATA_DIR / "appeals_demo.csv",
                    demo_gt_path=DATA_DIR / "appeals_demo_gt.csv",
                    holdout_path=DATA_DIR / "appeals_holdout.csv",
                    holdout_gt_path=DATA_DIR / "appeals_holdout_gt.csv",
                    departments=eval_depts,
                )
            elif dataset == "demo":
                report = evaluate_on_dataset(
                    pipeline=self.pipeline,
                    appeals_path=DATA_DIR / "appeals_demo.csv",
                    ground_truth_path=DATA_DIR / "appeals_demo_gt.csv",
                    departments=eval_depts,
                )
            else:
                report = evaluate_on_dataset(
                    pipeline=self.pipeline,
                    appeals_path=DATA_DIR / "appeals_holdout.csv",
                    ground_truth_path=DATA_DIR / "appeals_holdout_gt.csv",
                    departments=eval_depts,
                )
            self.last_eval = report
            return report

    def enrich_incident(self, incident_id: str) -> IncidentCard:
        """Обогащает одну карточку через активную LLM с кэшированием и проверкой ID."""
        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
            idx = next((i for i, c in enumerate(res.incidents) if c.incident_id == incident_id), -1)
            if idx < 0:
                raise KeyError(f"Инцидент {incident_id} не найден")
            card = res.incidents[idx]
            # Кэш: если карточка уже обогащена активной LLM при текущем числе обращений — не гоняем повторно
            if (
                card.generation_mode != "extractive_fallback"
                and self._enriched_counts.get(incident_id) == card.appeals_count
            ):
                return card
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

        with self._lock:
            live_card = next((c for c in res.incidents if c.incident_id == incident_id), card)
            # Сохраняем все живые и операторские поля карточки
            enriched.status = live_card.status
            enriched.operator_note = live_card.operator_note
            enriched.resolution_eta = live_card.resolution_eta
            enriched.public_status_message = live_card.public_status_message
            enriched.updated_by = live_card.updated_by
            enriched.photo_urls = list(live_card.photo_urls)
            enriched.verified_ok_count = live_card.verified_ok_count
            enriched.reopened_count = live_card.reopened_count
            enriched.is_live_updated = live_card.is_live_updated
            enriched.updated_at = live_card.updated_at
            if live_card.tribunal.source.startswith("3-agents:"):
                enriched.tribunal = live_card.tribunal
                enriched.confidence = live_card.confidence
            for i, c in enumerate(res.incidents):
                if c.incident_id == incident_id:
                    res.incidents[i] = enriched
                    break
            if enriched.generation_mode != "extractive_fallback":
                self._enriched_counts[incident_id] = enriched.appeals_count
                res.summary.llm_mode_used = enriched.generation_mode
            self.revision += 1
            return enriched

    def run_incident_tribunal(self, incident_id: str) -> IncidentCard:
        """Запускает 3-ролевой «Суд над проблемой» (Обвинитель / Защитник / Судья) через ИИ."""
        import numpy as np

        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
            card = next((c for c in res.incidents if c.incident_id == incident_id), None)
            if card is None:
                raise KeyError(f"Инцидент {incident_id} не найден")
            by_id = {a.id: a for a in res.appeals}
            c_appeals = [by_id[aid] for aid in card.appeal_ids if aid in by_id]

        sub_sim = None
        if len(c_appeals) >= 2:
            vecs = self.pipeline.embedder.encode([a.text_masked for a in c_appeals], task="cluster")
            sub_sim = np.matmul(vecs, vecs.T)

        tribunal, conf = self.pipeline.llm.run_problem_tribunal(card, c_appeals, sub_sim=sub_sim)

        with self._lock:
            live_card = next((c for c in res.incidents if c.incident_id == incident_id), card)
            live_card.tribunal = tribunal
            live_card.confidence = conf
            if tribunal.source.startswith("3-agents:"):
                res.summary.llm_mode_used = tribunal.source.replace("3-agents:", "")
            self.revision += 1
            return live_card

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

    @staticmethod
    def _find_mentioned_active_incident(
        message: str, res: AnalysisResult, cited_ids: list[str]
    ) -> IncidentCard | None:
        """Проверяет, упоминает ли пользователь проблему, которая сейчас уже в работе (in_progress)."""
        by_id = {c.incident_id: c for c in res.incidents}
        for cid in cited_ids:
            card = by_id.get(cid)
            if card and card.status == "in_progress":
                return card

        active_cards = [c for c in res.incidents if c.status == "in_progress"]
        if not active_cards:
            return None

        ent = extract_entities(message)
        norm_low = normalize_text_for_matching(message).lower()
        for card in active_cards:
            if card.room and ent.room and card.room.lower() == ent.room.lower():
                if not ent.services or not card.evidence.shared_services or (set(ent.services) & set(card.evidence.shared_services)):
                    return card
            if card.scope == "campus_systemic" and card.evidence.shared_services:
                if set(ent.services) & set(card.evidence.shared_services):
                    return card
            if card.building and ent.building and card.building == ent.building:
                if card.evidence.shared_services and (set(ent.services) & set(card.evidence.shared_services)):
                    return card
            if card.room and card.room.lower() in norm_low and len(card.room) >= 3:
                return card
        return None

    def handle_bot_support(self, req: BotSupportRequest) -> BotSupportResponse:
        """Единый ИИ-поддержки для Telegram-бота и Mini App: общается, отвечает на вопросы и принимает реальные сбои."""
        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)

        ai = self.pipeline.llm.classify_and_reply_support(
            message=req.message,
            result=res,
            history=req.history,
            user_name=req.user_name,
            last_incident_id=req.last_incident_id,
        )

        if ai["intent"] == "attach_photo":
            return BotSupportResponse(
                intent="attach_photo",
                reply=ai["reply"],
                cited_incident_ids=ai.get("cited_incident_ids", []),
                target_incident_id=ai.get("target_incident_id") or req.last_incident_id,
                provider_used=ai["provider_used"],
                latency_ms=ai["latency_ms"],
            )

        if ai["intent"] != "incident_report":
            active_inc = self._find_mentioned_active_incident(req.message, res, ai["cited_incident_ids"])
            status_notice = build_status_notice(active_inc)
            reply_txt = ai["reply"]
            cited = list(ai["cited_incident_ids"])
            if active_inc and active_inc.incident_id not in cited:
                cited.insert(0, active_inc.incident_id)
            if status_notice:
                eta_missing = bool(active_inc and active_inc.resolution_eta and active_inc.resolution_eta not in reply_txt)
                if eta_missing or ("реша" not in reply_txt.lower() and "на месте" not in reply_txt.lower() and "устраня" not in reply_txt.lower()):
                    reply_txt = f"{reply_txt}\n\n{status_notice}"
            return BotSupportResponse(
                intent=ai["intent"],
                reply=reply_txt,
                cited_incident_ids=cited,
                matched_incident=active_inc,
                status_notice=status_notice,
                provider_used=ai["provider_used"],
                latency_ms=ai["latency_ms"],
            )

        # Реальный сбой: поддерживаем 1 или несколько (2..4) раздельных проблем из одного сообщения!
        report_text = str(ai.get("merged_issue") or "").strip() or req.message
        raw_issues = ai.get("issues") if isinstance(ai.get("issues"), list) else []
        issue_specs: list[dict[str, str | None]] = [
            {
                "text": str(it.get("text") or "").strip(),
                "building": it.get("building") or None,
                "room": it.get("room") or None,
            }
            for it in raw_issues[:4]
            if isinstance(it, dict) and str(it.get("text") or "").strip()
        ]
        if not issue_specs:
            issue_specs = [
                {
                    "text": report_text,
                    "building": ai.get("building"),
                    "room": ai.get("room"),
                }
            ]

        outcomes: list[dict[str, Any]] = []
        created_items: list[CreatedAppealItem] = []
        touched_ids: list[str] = []

        with self._lock:
            res = self.ensure_demo_loaded(use_llm=False)
            for idx, spec in enumerate(issue_specs):
                outcome = self.pipeline.ingest_live_appeal(
                    res,
                    LiveAppealInput(
                        text=spec["text"] or report_text,
                        building=spec.get("building"),
                        room=spec.get("room"),
                        channel=req.channel,
                        photo_url=req.photo_url if idx == 0 else None,
                        reporter_tg_id=req.reporter_tg_id,
                        reporter_username=req.reporter_username,
                        reporter_name=req.user_name,
                    ),
                )
                inc_for_ev: IncidentCard | None = outcome.get("matched_incident")
                outcome["status_notice"] = build_status_notice(inc_for_ev)
                watcher = self._record_watcher(
                    incident_id=inc_for_ev.incident_id if inc_for_ev else None,
                    tg_id=req.reporter_tg_id,
                    username=req.reporter_username,
                    name=req.user_name,
                    appeal_id=outcome["appeal"].id,
                    channel=req.channel,
                    message_text=outcome["appeal"].text_masked,
                )
                extra: dict[str, Any] = {}
                if idx == 0 and req.photo_url:
                    extra["photo_url"] = req.photo_url
                if watcher:
                    extra["reporter"] = watcher
                if len(issue_specs) > 1:
                    extra["split_part"] = f"{idx + 1}/{len(issue_specs)}"
                self._push_admin_event(
                    event_type="live_appeal",
                    appeal_id=outcome["appeal"].id,
                    text_masked=outcome["appeal"].text_masked,
                    channel=req.channel,
                    incident=inc_for_ev,
                    extra=extra or None,
                )
                if inc_for_ev is not None:
                    touched_ids.append(inc_for_ev.incident_id)
                outcomes.append(outcome)
                created_items.append(self._build_created_item(outcome))
            self.revision += 1

        self._schedule_background_enrich(touched_ids)

        primary = outcomes[0]
        appeal = primary["appeal"]
        inc: IncidentCard | None = primary.get("matched_incident")
        cited = list(ai["cited_incident_ids"])
        for it in created_items:
            if it.incident_id and it.incident_id not in cited:
                cited.append(it.incident_id)

        notices = [it.status_notice for it in created_items if it.status_notice]
        status_notice = "\n".join(dict.fromkeys(notices))
        reply_txt = ai["reply"]
        if len(created_items) >= 2:
            if str(len(created_items)) not in reply_txt and "разделил" not in reply_txt.lower() and "разн" not in reply_txt.lower():
                reply_txt = (
                    f"Внимательно разобрал ваше сообщение — здесь {len(created_items)} разные проблемы, "
                    f"направил каждую в профильную службу.\n\n{reply_txt}"
                )
        elif status_notice:
            reply_txt = f"{status_notice}\n\nВаш сигнал добавлен в карточку [{inc.incident_id}]." if inc else status_notice

        total_pii = sum(it.pii_count for it in created_items)
        return BotSupportResponse(
            intent="incident_report",
            reply=reply_txt,
            cited_incident_ids=cited,
            created_appeal_id=appeal.id,
            matched_incident=inc,
            created_items=created_items,
            status_notice=status_notice,
            pii_redacted_count=total_pii,
            provider_used=ai["provider_used"],
            latency_ms=ai["latency_ms"],
        )

    def confirm_me_too(self, incident_id: str, channel: str = "miniapp") -> IncidentCard:
        """Кнопка «У меня тоже (+1)» в Mini App: добавляет подтверждение и поднимает проблему вверх."""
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
            self._recompute_card_audit(res, card)
            self.pipeline._refresh_summary_and_pulse(res)
            self.revision += 1
            self._push_admin_event(
                event_type="me_too",
                appeal_id=appeal.id,
                text_masked=text,
                channel=channel,
                incident=card,
            )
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

            touched_cards: list[IncidentCard] = []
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
                    touched_cards.append(card)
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
                    touched_cards.append(card)
                    applied.append(lk)
                # Случай 2: два одиночных обращения образуют новый причинно-следственный инцидент
                elif src_id in sng_map and dst_id in sng_map:
                    a1, a2 = sng_map[src_id], sng_map[dst_id]
                    inc_id = f"INC-{len(res.incidents) + 1:02d}"
                    pair = [a1, a2]
                    vecs = self.pipeline.embedder.encode([p.text_masked for p in pair], task="cluster")
                    sim_mat = np.matmul(vecs, vecs.T)
                    ev = IncidentClusterer.build_evidence(pair, sim_mat, scope="local")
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
                        sub_sim=sim_mat,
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
                    touched_cards.append(dst_c)
                    applied.append(lk)

            seen_touched: set[str] = set()
            for tc in touched_cards:
                if tc.incident_id not in seen_touched and any(c.incident_id == tc.incident_id for c in res.incidents):
                    seen_touched.add(tc.incident_id)
                    self._recompute_card_audit(res, tc)

            if applied:
                self.pipeline._refresh_summary_and_pulse(res)

        return {
            "result": res.model_dump(),
            "links_applied": len(applied),
            "applied_links": applied,
            "provider_used": provider_used,
            "latency_ms": discovery.get("latency_ms", 0),
        }
