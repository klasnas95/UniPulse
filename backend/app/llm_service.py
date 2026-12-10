"""Единый переключатель LLM (Cloud API / Strata Local / Embedded GGUF / Extractive Fallback)
с анти-галлюцинационным валидатором ID."""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from typing import Any

import httpx
from pydantic import BaseModel, Field

from .config import LLMProviderType, LLMSettings
from .models import AppealRecord, ClusterEvidence, Department, IncidentCard

logger = logging.getLogger(__name__)


class LLMCardPayload(BaseModel):
    title: str = Field(..., min_length=4, max_length=140)
    summary: str = Field(..., min_length=10, max_length=600)
    recommended_action: str = Field(..., min_length=8, max_length=400)
    next_step: str = Field(..., min_length=5, max_length=160)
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

    # Формируем заголовок строго из фактов кластера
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
            room_label = (
                f"ауд. {evidence.matched_room}"
                if evidence.matched_room[0].isdigit()
                else evidence.matched_room
            )
            loc_parts.append(room_label)
        loc_str = f" — {', '.join(loc_parts)}" if loc_parts else ""
        title = f"{main_svc}{loc_str}"

    # Берём 2–3 наиболее репрезентативных примера с реальными ID
    sample = appeals[:3]
    sample_ids = [a.id for a in sample]
    quotes = "; ".join(f"[{a.id}] «{a.text_masked[:110].rstrip('.')}»" for a in sample)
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
        """Проверяет доступность выбранного ИИ-провайдера (для кнопки в настройках UI)."""
        target = provider or self.settings.provider
        if target == "extractive_fallback":
            return {
                "ok": True,
                "provider": target,
                "message": "Автономный фактологический режим готов (работает локально без внешней LLM).",
                "models": [],
            }
        if target == "embedded_local":
            path = self.settings.embedded_gguf_path.strip()
            if not path:
                return {
                    "ok": False,
                    "provider": target,
                    "message": "Не указан путь к файлу .gguf (EMBEDDED_GGUF_PATH). Используйте профиль Full или переключитесь на API/Strata.",
                    "models": [],
                }
            return {
                "ok": True,
                "provider": target,
                "message": f"Указан встроенный GGUF-файл: {path}",
                "models": [path],
            }

        base_url, api_key, model = self._resolve_endpoint(target)
        if not base_url:
            return {"ok": False, "provider": target, "message": "Не указан Base URL.", "models": []}
        if target == "cloud_api" and not api_key:
            return {"ok": False, "provider": target, "message": "Не указан API-ключ.", "models": []}

        headers = {"User-Agent": "UniPulse/1.0"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        try:
            with httpx.Client(timeout=12.0, trust_env=True) as client:
                resp = client.get(f"{base_url}/models", headers=headers)
                if resp.status_code == 200:
                    payload = resp.json()
                    models = [m.get("id", "") for m in payload.get("data", []) if isinstance(m, dict)]
                    return {
                        "ok": True,
                        "provider": target,
                        "message": f"Подключение успешно ({base_url}). Доступно моделей: {len(models)}.",
                        "active_model": model,
                        "models": models[:25],
                    }
                return {
                    "ok": False,
                    "provider": target,
                    "message": f"Сервер ответил кодом {resp.status_code}: {resp.text[:160]}",
                    "models": [],
                }
        except Exception as exc:
            return {
                "ok": False,
                "provider": target,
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
        # Всегда строим проверенный фактологический скелет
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
                raw_json = self._call_provider(provider, appeals, evidence, scope, department, category)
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
                        "generation_mode": provider,
                        "hallucination_check_passed": True,
                    }
                )
            except Exception as exc:
                logger.warning("LLM provider %s failed for %s: %s", provider, incident_id, exc)
                if not self.settings.auto_fallback:
                    break
        return base_card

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

    def _call_provider(
        self,
        provider: LLMProviderType,
        appeals: list[AppealRecord],
        evidence: ClusterEvidence,
        scope: str,
        department: str,
        category: str,
    ) -> str | None:
        if provider == "embedded_local":
            return self._call_embedded_gguf(appeals, evidence, scope, department, category)

        base_url, api_key, model = self._resolve_endpoint(provider)
        if not base_url or not model:
            return None
        if provider == "cloud_api" and not api_key:
            return None

        sys_prompt, user_prompt = self._build_prompts(appeals, evidence, scope, department, category)
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "UniPulse/1.0",
        }
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        body = {
            "model": model,
            "temperature": 0.0,
            "max_tokens": 500,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        timeout = 15.0 if provider == "cloud_api" else 20.0
        with httpx.Client(timeout=timeout, trust_env=True) as client:
            resp = client.post(f"{base_url}/chat/completions", headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]

    def _call_embedded_gguf(
        self,
        appeals: list[AppealRecord],
        evidence: ClusterEvidence,
        scope: str,
        department: str,
        category: str,
    ) -> str | None:
        path = self.settings.embedded_gguf_path.strip()
        if not path:
            return None
        try:
            from llama_cpp import Llama  # type: ignore[import-not-found]
        except ImportError:
            return None
        if self._embedded_llm is None:
            self._embedded_llm = Llama(model_path=path, n_ctx=4096, n_gpu_layers=-1, verbose=False)
        sys_prompt, user_prompt = self._build_prompts(appeals, evidence, scope, department, category)
        out = self._embedded_llm.create_chat_completion(
            messages=[
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.0,
            max_tokens=450,
        )
        return out["choices"][0]["message"]["content"]

    @staticmethod
    def _build_prompts(
        appeals: list[AppealRecord],
        evidence: ClusterEvidence,
        scope: str,
        department: str,
        category: str,
    ) -> tuple[str, str]:
        sys_prompt = (
            "Ты аналитик системы UniPulse (ЧГУ им. А.А. Кадырова). "
            "Твоя задача — строго по переданным обращениям сформировать карточку проблемы в формате JSON.\n"
            "ЖЕСТКИЕ ПРАВИЛА:\n"
            "1. НЕ выдумывай факты, аудитории, даты или причины, которых нет в обращениях.\n"
            "2. Формулируй связь как гипотезу, требующую проверки.\n"
            "3. В поле cited_ids укажи ТОЛЬКО реальные ID из переданного списка.\n"
            "4. Отвечай строго валидным JSON без markdown-оберток с ключами: "
            "title, summary, recommended_action, next_step, severity (critical|high|medium|low), cited_ids (список строк)."
        )

        # Ограничиваем до 10 репрезентативных обращений для скорости и компактности контекста
        sample = appeals[:10]
        lines = [f"- [{a.id}] ({a.date}) {a.text_masked}" for a in sample]
        user_prompt = (
            f"Подразделение: {department}\n"
            f"Категория: {category}\n"
            f"Масштаб: {scope} (всего обращений: {len(appeals)})\n"
            f"Извлечённая локация: корпус={evidence.matched_building or 'не указан'}, "
            f"аудитория={evidence.matched_room or 'не указана'}\n"
            f"Обращения (уже анонимизированы):\n" + "\n".join(lines) + "\n\n"
            "Верни строго JSON."
        )
        return sys_prompt, user_prompt

    @staticmethod
    def _parse_and_validate_payload(
        raw_text: str, appeals: list[AppealRecord]
    ) -> LLMCardPayload | None:
        # Вырезаем JSON даже если модель добавила ```json ... ``` или <think>...</think>
        cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()
        m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not m:
            return None
        try:
            data = json.loads(m.group(0))
            payload = LLMCardPayload.model_validate(data)
        except Exception:
            return None

        # Анти-галлюцинационный валидатор ID: оставляем только реально существующие в кластере ID!
        valid_ids = {a.id for a in appeals}
        verified_cited = [cid for cid in payload.cited_ids if cid in valid_ids]
        if not verified_cited:
            verified_cited = [a.id for a in appeals[:3]]
        payload.cited_ids = verified_cited
        return payload
