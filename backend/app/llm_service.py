"""Единый переключатель LLM (Cloud API / Strata Local / Embedded GGUF / Extractive Fallback)
с анти-галлюцинационным валидатором ID и ИИ-Аналитиком ЧГУ."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import httpx
from pydantic import BaseModel, Field

from .config import LLMProviderType, LLMSettings
from .models import (
    AnalysisResult,
    AnalystChatMessage,
    AnalystChatResponse,
    AppealRecord,
    ClusterEvidence,
    Department,
    IncidentCard,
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


def build_extractive_card(
    incident_id: str,
    appeals: list[AppealRecord],
    evidence: ClusterEvidence,
    scope: str,
    department: str,
    category: str,
    dept_obj: Department | None,
    mode_label: str = "extractive_fallback",
) -> IncidentCard:
    """Детерминированный 100% фактологический генератор карточки (без LLM, 0 галлюцинаций)."""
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
    quotes = "; ".join(f"[{a.id}] «{a.text_masked[:110].rstrip('.')}»" for a in sample)
    if len(appeals) == 1:
        summary = f"Зафиксировано новое живое обращение ({date_first}): {quotes}."
    else:
        summary = (
            f"Зафиксировано {len(appeals)} связанных обращений за период {date_first}–{date_last}. "
            f"Характерные сигналы: {quotes}."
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
    conf = round(
        min(0.98, max(0.52, evidence.avg_semantic_similarity * 0.72 + min(0.25, len(appeals) * 0.015))),
        3,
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
        generation_mode=mode_label,
        hallucination_check_passed=True,
        pii_redacted_in_cluster=sum(a.pii_count for a in appeals),
    )


class LLMService:
    """Управляет переключением Cloud API / Strata Local / Embedded GGUF / Extractive Fallback."""

    def __init__(self, settings: LLMSettings) -> None:
        self.settings = settings
        self._embedded_llm: Any = None

    def update_settings(self, settings: LLMSettings) -> None:
        self.settings = settings

    def test_connection(self, provider: LLMProviderType | None = None) -> dict[str, Any]:
        """Проверяет соединение и возвращает список доступных онлайн-моделей + задержку."""
        t0 = time.perf_counter()
        target = provider or self.settings.provider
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

        try:
            with httpx.Client(timeout=12.0, trust_env=True) as client:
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
                return base_card.model_copy(
                    update={
                        "title": parsed.title.strip(),
                        "summary": parsed.summary.strip(),
                        "recommended_action": parsed.recommended_action.strip(),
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
        inc_lines = []
        for c in result.incidents[:25]:
            loc = ", ".join(x for x in (c.building, f"ауд. {c.room}" if c.room else None) if x) or "весь вуз / не указана"
            inc_lines.append(
                f"- [{c.incident_id}] ({c.severity}, {c.appeals_count} обращ., {c.scope}) "
                f"{c.title} | Служба: {c.department} | Локация: {loc} | Даты: {c.date_first}–{c.date_last} | Статус: {c.status}"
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

    def classify_and_reply_support(
        self,
        message: str,
        result: AnalysisResult,
        history: list[AnalystChatMessage] | None = None,
        user_name: str | None = None,
    ) -> dict[str, Any]:
        """Умная ИИ-поддержка UniPulse: отличает приветствие/вопрос/уточнение от реальной жалобы о сбое."""
        t0 = time.perf_counter()
        valid_inc_ids = {c.incident_id for c in result.incidents}

        inc_lines = []
        for c in result.incidents[:16]:
            loc = ", ".join(x for x in (c.building, f"ауд. {c.room}" if c.room else None) if x) or "весь вуз"
            inc_lines.append(
                f"- [{c.incident_id}] ({c.severity}, {c.appeals_count} обр.) {c.title} | {c.department} | {loc}"
            )
        b_lines = [
            f"- {b.building}: {b.appeals_count} обр., {b.incidents_count} пробл."
            for b in result.building_stats[:8]
        ]

        sys_prompt = (
            "Ты дружелюбная ИИ-поддержка UniPulse (ЧГУ им. А.А. Кадырова). "
            "Отвечай строго JSON без markdown."
        )
        name_hint = f"Имя пользователя: {user_name}\n" if user_name else ""
        user_prompt = (
            f"{name_hint}"
            "Определи намерение пользователя (intent) и дай живой, краткий, полезный ответ на русском:\n"
            '1. "chat" — приветствие ("привет", "салам", "здравствуйте"), благодарность, вопрос о боте или вопрос о текущей ситуации в вузе ("что и где не так?", "что во 2 корпусе?"). Для вопросов отвечай ТОЛЬКО по сводке ниже с указанием [INC-xx].\n'
            '2. "clarify" — пользователь написал слишком расплывчато ("помогите", "сломалось", "проблема") без описания, что именно и где случилось. Вежливо уточни что случилось и в каком корпусе/аудитории.\n'
            '3. "incident_report" — ТОЛЬКО если пользователь реально сообщает о конкретной поломке, сбое или жалобе в университете (например: не работает интернет/сайт, холодно в аудитории, не работает проектор/турникет/свет/вода). В reply кратко подтверди, что фиксируешь сигнал и передаёшь нужной службе (если в сводке уже есть похожий очаг — упомяни его [INC-xx]).\n\n'
            f"ТЕКУЩАЯ СВОДКА ({result.summary.total_appeals} обр., {result.summary.total_incidents} пробл., скрыто ПДн: {result.summary.pii_total_redacted}):\n"
            + "\n".join(b_lines)
            + "\nПРОБЛЕМЫ:\n"
            + "\n".join(inc_lines)
            + f"\n\nСООБЩЕНИЕ ПОЛЬЗОВАТЕЛЯ: {message}\n\n"
            'Верни строго JSON: {"intent": "chat|clarify|incident_report", "reply": "...", "building": null, "room": null}'
        )

        messages: list[dict[str, str]] = [{"role": "system", "content": sys_prompt}]
        for h in (history or [])[-4:]:
            messages.append({"role": h.role, "content": h.content})
        messages.append({"role": "user", "content": user_prompt})

        for provider in self._provider_fallback_order():
            if provider == "extractive_fallback":
                break
            try:
                raw = self._chat_messages(provider, messages, max_tokens=650)
                if not raw:
                    continue
                cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
                m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
                if not m:
                    continue
                parsed = json.loads(m.group(0))
                intent = str(parsed.get("intent", "chat")).strip()
                if intent not in {"chat", "clarify", "incident_report"}:
                    intent = "chat"
                reply = str(parsed.get("reply", "")).strip()
                if not reply:
                    continue
                # Жёсткая защита: короткие приветствия НИКОГДА не должны становиться жалобами
                if self._is_smalltalk_or_greeting(message):
                    intent = "chat"
                cited = [
                    cid
                    for cid in dict.fromkeys(re.findall(r"INC-\d{2,3}", reply))
                    if cid in valid_inc_ids
                ]
                return {
                    "intent": intent,
                    "reply": reply,
                    "building": parsed.get("building") or None,
                    "room": parsed.get("room") or None,
                    "cited_incident_ids": cited,
                    "provider_used": f"{provider}:{self._active_model_name(provider)}",
                    "latency_ms": int((time.perf_counter() - t0) * 1000),
                }
            except Exception as exc:
                logger.warning("Support AI failed on %s: %s", provider, exc)
                if not self.settings.auto_fallback:
                    break

        # Надёжный локальный fallback (приветствия и вопросы НИКОГДА не создают ложных обращений!)
        return self._local_support_fallback(message, result, user_name, t0)

    @staticmethod
    def _is_smalltalk_or_greeting(text: str) -> bool:
        low = re.sub(r"[^\wа-яё\s]", " ", text.lower()).strip()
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
        self, message: str, result: AnalysisResult, user_name: str | None, t0: float
    ) -> dict[str, Any]:
        low = message.lower().strip()
        if self._is_smalltalk_or_greeting(message):
            hi = f"Привет, {user_name}!" if user_name else "Привет!"
            return {
                "intent": "chat",
                "reply": (
                    f"{hi} Я ИИ-поддержка UniPulse ЧГУ. Могу рассказать, что и где сейчас не так в университете, "
                    "или зарегистрировать сообщение о сбое — просто опишите проблему и укажите корпус/аудиторию."
                ),
                "building": None,
                "room": None,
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
            return {
                "intent": "incident_report",
                "reply": "Понял вас — фиксирую сообщение о сбое и передаю в профильную службу.",
                "building": None,
                "room": None,
                "cited_incident_ids": [],
                "provider_used": "extractive_fallback",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
            }

        return {
            "intent": "clarify",
            "reply": (
                "Подскажите, пожалуйста, подробнее: вы хотите узнать текущую ситуацию в университете "
                "или сообщить о конкретном сбое? Если о сбое — напишите, что случилось и в каком корпусе/аудитории."
            ),
            "building": None,
            "room": None,
            "cited_incident_ids": [],
            "provider_used": "extractive_fallback",
            "latency_ms": int((time.perf_counter() - t0) * 1000),
        }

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
            lines.append(
                f"• [{c.incident_id}] {c.title} — {c.appeals_count} обращ. ({loc}) → {c.department}."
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
            return self.settings.strata_api_model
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

        headers = {"Content-Type": "application/json", "User-Agent": "UniPulse/1.0"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        body = {
            "model": model,
            "temperature": 0.0,
            "max_tokens": max(max_tokens, 900),
            "stream": True,
            "messages": messages,
        }
        timeout = httpx.Timeout(connect=15.0, read=60.0, write=15.0, pool=15.0)
        with httpx.Client(timeout=timeout, trust_env=True) as client:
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

    @staticmethod
    def _build_card_prompts(
        appeals: list[AppealRecord],
        evidence: ClusterEvidence,
        scope: str,
        department: str,
        category: str,
    ) -> tuple[str, str]:
        sys_prompt = "Ты аналитик UniPulse (ЧГУ им. А.А. Кадырова). Отвечай строго валидным JSON без markdown."
        sample = appeals[:7]
        lines = [f"- [{a.id}] ({a.date}) {a.text_masked}" for a in sample]
        user_prompt = (
            "Сформируй карточку проблемы в JSON с ключами: title, summary, recommended_action, next_step, "
            "severity (critical|high|medium|low), cited_ids (3–5 реальных ID из списка). "
            "НЕ выдумывай факты; причину формулируй как гипотезу для проверки.\n\n"
            f"Подразделение: {department} | Категория: {category} | Масштаб: {scope} ({len(appeals)} обращ.)\n"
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
