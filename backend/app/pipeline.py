"""Сквозной аналитический пайплайн UniPulse (пакетный CSV + живой приём из Telegram/UI)."""

from __future__ import annotations

import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import numpy as np

from .classifier import DepartmentClassifier
from .clusterer import IncidentClusterer, _days_apart
from .config import LLMSettings
from .embedder import EmbeddingService
from .entity_extractor import SERVICE_TO_CAUSAL_DOMAIN, extract_entities
from .llm_service import LLMService, build_extractive_card, synthesize_cluster_summary
from .models import (
    AnalysisMetricsSummary,
    AnalysisResult,
    AppealRecord,
    BuildingStat,
    Department,
    DepartmentStat,
    IncidentCard,
    LiveAppealInput,
    PulsePoint,
)
from .pii_shield import PIIShield

# Консервативная оценка ручного разбора 1 обращения: прочитать, классифицировать,
# сверить с предыдущими, занести в сводку ≈ 45 секунд.
MANUAL_SECONDS_PER_APPEAL = 45.0


class UniPulsePipeline:
    """Объединяет Щит ПДн, извлечение сущностей, эмбеддинги, кластеризацию и LLM."""

    def __init__(self, settings: LLMSettings) -> None:
        self.settings = settings
        self.pii_shield = PIIShield(ner_model_name=settings.pii_ner_model)
        self.embedder = EmbeddingService(model_name=settings.embedding_model)
        self.classifier = DepartmentClassifier(self.embedder)
        self.llm = LLMService(settings)

    def update_settings(self, settings: LLMSettings) -> None:
        if settings.embedding_model != self.settings.embedding_model:
            self.embedder = EmbeddingService(model_name=settings.embedding_model)
            self.classifier = DepartmentClassifier(self.embedder)
        if settings.pii_ner_model != self.settings.pii_ner_model:
            self.pii_shield = PIIShield(ner_model_name=settings.pii_ner_model)
        self.settings = settings
        self.llm.update_settings(settings)

    def analyze(
        self,
        raw_records: list[dict[str, str]],
        departments: list[Department],
        dataset_name: str = "appeals.csv",
        csv_meta: dict | None = None,
        use_llm: bool = True,
        use_ner: bool = True,
    ) -> AnalysisResult:
        """Полный цикл: ПДн → сущности → эмбеддинги → классификация → кластеры → карточки → пульс."""
        t0 = time.perf_counter()

        # 1. Щит ПДн + извлечение признаков
        appeals: list[AppealRecord] = []
        pii_by_type: Counter[str] = Counter()
        recovered_locations = 0

        # Адаптивная унификация корпусов (если CSV использует полные адреса ЧГУ вроде «Учебный корпус №2, ул. А. Шерипова, 32»)
        csv_buildings = {rec.get("building", "").strip() for rec in raw_records if rec.get("building", "").strip()}
        bldg_aliases = _build_building_aliases(csv_buildings)

        for rec in raw_records:
            masked, matches = self.pii_shield.redact(rec["text"], use_ner=use_ner)
            local_pii: Counter[str] = Counter(m.entity_type for m in matches)
            pii_by_type.update(local_pii)

            entities = extract_entities(
                text_masked=masked,
                csv_building=rec.get("building") or None,
                csv_room=rec.get("room") or None,
            )
            if entities.building in bldg_aliases:
                entities.building = bldg_aliases[entities.building]
            if entities.building_source == "text" or entities.room_source == "text":
                recovered_locations += 1

            appeals.append(
                AppealRecord(
                    id=rec["id"],
                    date=rec.get("date") or "2026-12-10",
                    created_at=rec.get("created_at") or "",
                    text_masked=masked,
                    building_raw=rec.get("building") or None,
                    room_raw=rec.get("room") or None,
                    channel=rec.get("channel") or "csv",
                    author_role=rec.get("author_role") or "",
                    pii_count=len(matches),
                    pii_types=dict(local_pii),
                    entities=entities,
                )
            )

        if not appeals:
            return self._empty_result(dataset_name, departments, csv_meta or {})

        # 2. Эмбеддинги (один проход для классификации, один для кластеризации)
        clf_texts = [DepartmentClassifier._enrich_for_classification(a) for a in appeals]
        clf_vecs = self.embedder.encode(clf_texts, task="classify")
        self.classifier.classify(appeals, departments, appeal_vectors=clf_vecs)

        cluster_texts = [a.text_masked for a in appeals]
        cluster_vecs = self.embedder.encode(cluster_texts, task="cluster")

        # 3. Двухуровневая кластеризация с защитой от ложных склеек
        clusterer = IncidentClusterer(
            distance_threshold=self.settings.cluster_threshold,
            time_window_days=self.settings.time_window_days,
            min_cluster_size=2,
        )
        raw_clusters = clusterer.cluster(appeals, cluster_vecs)

        dept_map = {d.name: d for d in departments}

        # 4. Генерация карточек проблем (параллельно, с анти-галлюцинационным контролем)
        def _make_card(args: tuple[int, dict]) -> IncidentCard:
            idx_num, cluster = args
            inc_id = f"INC-{idx_num:02d}"
            c_appeals = [appeals[i] for i in cluster["indices"]]
            dept_name = Counter(a.department for a in c_appeals).most_common(1)[0][0]
            cat_name = Counter(a.category for a in c_appeals).most_common(1)[0][0]
            dept_obj = dept_map.get(dept_name)

            if use_llm and self.settings.provider != "extractive_fallback":
                card = self.llm.generate_card(
                    incident_id=inc_id,
                    appeals=c_appeals,
                    evidence=cluster["evidence"],
                    scope=cluster["scope"],
                    department=dept_name,
                    category=cat_name,
                    dept_obj=dept_obj,
                    sub_sim=cluster.get("sub_sim"),
                )
            else:
                card = build_extractive_card(
                    incident_id=inc_id,
                    appeals=c_appeals,
                    evidence=cluster["evidence"],
                    scope=cluster["scope"],
                    department=dept_name,
                    category=cat_name,
                    dept_obj=dept_obj,
                    sub_sim=cluster.get("sub_sim"),
                )
            return card

        tasks = list(enumerate(raw_clusters, start=1))
        max_workers = 4 if (use_llm and self.settings.provider in {"cloud_api", "strata_local"}) else 1
        if max_workers > 1 and len(tasks) > 1:
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                incidents = list(pool.map(_make_card, tasks))
        else:
            incidents = [_make_card(t) for t in tasks]

        # Привязываем incident_id к каждому обращению
        appeal_by_id = {a.id: a for a in appeals}
        for card in incidents:
            for aid in card.appeal_ids:
                if aid in appeal_by_id:
                    appeal_by_id[aid].incident_id = card.incident_id

        # Сортируем карточки по приоритету (критические и крупнейшие — сверху)
        incidents.sort(key=lambda c: (c.priority_score, c.appeals_count), reverse=True)

        singletons = [a for a in appeals if a.incident_id is None]

        # 5. Расчёт «Пульса университета» + матрицы корпусов и загрузки служб
        pulse = compute_pulse(appeals, incidents)
        building_stats = compute_building_stats(appeals, incidents)
        department_stats = compute_department_stats(appeals, incidents, departments)

        elapsed = round(max(0.01, time.perf_counter() - t0), 2)
        manual_minutes = round((len(appeals) * MANUAL_SECONDS_PER_APPEAL) / 60.0, 1)
        time_saved_pct = round(max(0.0, (1.0 - elapsed / (manual_minutes * 60.0)) * 100.0), 2)

        modes_used = Counter(c.generation_mode for c in incidents)
        llm_mode_used = modes_used.most_common(1)[0][0] if modes_used else self.settings.provider

        summary = AnalysisMetricsSummary(
            total_appeals=len(appeals),
            total_incidents=len(incidents),
            systemic_incidents=sum(1 for c in incidents if c.scope != "local"),
            largest_incident_size=max((c.appeals_count for c in incidents), default=0),
            grouped_appeals_count=len(appeals) - len(singletons),
            singleton_appeals_count=len(singletons),
            pii_total_redacted=sum(pii_by_type.values()),
            pii_by_type=dict(pii_by_type),
            recovered_locations_count=recovered_locations,
            processing_seconds=elapsed,
            manual_estimate_minutes=manual_minutes,
            time_saved_percent=time_saved_pct,
            llm_mode_used=llm_mode_used,
            embedding_model_used=self.embedder.active_model_label,
        )

        return AnalysisResult(
            dataset_name=dataset_name,
            created_at=datetime.now(timezone.utc).isoformat(),
            csv_meta=csv_meta or {},
            summary=summary,
            departments=departments,
            building_stats=building_stats,
            department_stats=department_stats,
            incidents=incidents,
            singletons=singletons,
            appeals=appeals,
            pulse=pulse,
        )

    def ingest_live_appeal(
        self,
        result: AnalysisResult,
        payload: LiveAppealInput,
    ) -> dict:
        """Обрабатывает новое обращение в реальном времени (из Telegram-бота или формы на сайте)."""
        new_id = f"LIVE-{len(result.appeals) + 1:04d}"
        now_iso = datetime.now(timezone.utc).isoformat()
        today_str = payload.date or datetime.now().strftime("%Y-%m-%d")

        masked, matches = self.pii_shield.redact(payload.text, use_ner=True)
        local_pii = dict(Counter(m.entity_type for m in matches))
        entities = extract_entities(
            text_masked=masked,
            csv_building=payload.building,
            csv_room=payload.room,
        )
        known_buildings = {
            b
            for b in (
                [a.entities.building for a in result.appeals if a.entities.building]
                + [c.building for c in result.incidents if c.building]
            )
        }
        bldg_aliases = _build_building_aliases(known_buildings)
        if entities.building in bldg_aliases:
            entities.building = bldg_aliases[entities.building]

        appeal = AppealRecord(
            id=new_id,
            date=today_str,
            created_at=now_iso,
            text_masked=masked,
            building_raw=payload.building,
            room_raw=payload.room,
            channel=payload.channel,
            pii_count=len(matches),
            pii_types=local_pii,
            entities=entities,
            photo_url=payload.photo_url,
        )
        self.classifier.classify([appeal], result.departments)

        # Пытаемся привязать к существующему инциденту по семантике + локации
        new_vec = self.embedder.encode([appeal.text_masked], task="cluster")[0]
        matched_card: IncidentCard | None = None
        best_score = -1.0

        if result.incidents:
            inc_reps = [f"{c.title}. {c.summary}" for c in result.incidents]
            inc_vecs = self.embedder.encode(inc_reps, task="cluster")
            sims = np.matmul(inc_vecs, new_vec)

            for idx, card in enumerate(result.incidents):
                sim = float(sims[idx])
                card_svcs = set(card.evidence.shared_services)
                app_svcs = set(appeal.entities.services)
                card_causal = _services_to_causal(card_svcs)
                app_causal = set(appeal.entities.causal_domains)
                shared_causal = card_causal & app_causal
                same_room = bool(card.room and appeal.entities.room and card.room == appeal.entities.room)

                if card.department != appeal.department and sim < 0.72 and not (same_room and shared_causal):
                    continue
                # Проверка конфликта аудиторий для локальных инцидентов
                if card.scope == "local":
                    if card.room and appeal.entities.room and card.room != appeal.entities.room:
                        continue
                    if card.building and appeal.entities.building and card.building != appeal.entities.building:
                        continue
                elif card.scope == "building_systemic":
                    if card.building and appeal.entities.building != card.building:
                        continue

                bonus = 0.0
                if same_room:
                    bonus += 0.20
                if card.building and appeal.entities.building and card.building == appeal.entities.building:
                    bonus += 0.08
                if card_svcs & app_svcs:
                    bonus += 0.10
                if shared_causal:
                    # Причинно-следственная связка (например «нет интернета» ↔ «не открывается сайт»)
                    bonus += 0.22 if same_room else 0.08

                total_score = sim + bonus
                if total_score >= 0.56 and total_score > best_score:
                    best_score = total_score
                    matched_card = card

        result.appeals.insert(0, appeal)
        created_new_incident = False

        if matched_card is not None:
            appeal.incident_id = matched_card.incident_id
            matched_card.appeal_ids.insert(0, appeal.id)
            matched_card.appeals_count = len(matched_card.appeal_ids)
            matched_card.date_last = max(matched_card.date_last, appeal.date)
            matched_card.updated_at = now_iso
            matched_card.is_live_updated = True
            matched_card.pii_redacted_in_cluster += appeal.pii_count
            matched_card.priority_score = round(min(100.0, matched_card.priority_score + 2.5), 1)
            if appeal.entities.building_source == "text" or appeal.entities.room_source == "text":
                matched_card.evidence.recovered_locations_count += 1
            for svc in appeal.entities.services:
                if svc not in matched_card.evidence.shared_services and len(matched_card.evidence.shared_services) < 4:
                    matched_card.evidence.shared_services.append(svc)
            c_appeals = [a for a in result.appeals if a.incident_id == matched_card.incident_id]
            matched_card.summary = synthesize_cluster_summary(
                appeals=c_appeals,
                evidence=matched_card.evidence,
                scope=matched_card.scope,
                department=matched_card.department,
                category=matched_card.category,
            )
            matched_card.generation_mode = "extractive_fallback"
            if len(c_appeals) >= 2:
                c_vecs = self.embedder.encode([a.text_masked for a in c_appeals], task="cluster")
                matched_card.tribunal, matched_card.confidence = IncidentClusterer.build_tribunal(
                    c_appeals, np.matmul(c_vecs, c_vecs.T), matched_card.scope, matched_card.evidence
                )
        else:
            # Проверяем, не совпадает ли с кем-то из singletons → тогда рождается новый инцидент!
            partner = self._find_singleton_match(appeal, new_vec, result.singletons)
            if partner is not None:
                inc_id = f"INC-{len(result.incidents) + 1:02d}"
                pair = [appeal, partner]
                pair_vecs = self.embedder.encode([p.text_masked for p in pair], task="cluster")
                sim_mat = np.matmul(pair_vecs, pair_vecs.T)
                ev = IncidentClusterer.build_evidence(pair, sim_mat, scope="local")
                dept_obj = next((d for d in result.departments if d.name == appeal.department), None)
                new_card = build_extractive_card(
                    incident_id=inc_id,
                    appeals=pair,
                    evidence=ev,
                    scope="local",
                    department=appeal.department,
                    category=appeal.category,
                    dept_obj=dept_obj,
                    sub_sim=sim_mat,
                )
                new_card.updated_at = now_iso
                new_card.is_live_updated = True
                appeal.incident_id = inc_id
                partner.incident_id = inc_id
                result.singletons = [s for s in result.singletons if s.id != partner.id]
                result.incidents.insert(0, new_card)
                matched_card = new_card
                created_new_incident = True
            else:
                # Живое обращение из Telegram / Mini App / сайта сразу появляется вверху ленты как новая карточка!
                inc_id = f"INC-{len(result.incidents) + 1:02d}"
                ev = IncidentClusterer.build_evidence([appeal], np.ones((1, 1), dtype=np.float32), scope="local")
                dept_obj = next((d for d in result.departments if d.name == appeal.department), None)
                new_card = build_extractive_card(
                    incident_id=inc_id,
                    appeals=[appeal],
                    evidence=ev,
                    scope="local",
                    department=appeal.department,
                    category=appeal.category,
                    dept_obj=dept_obj,
                )
                new_card.updated_at = now_iso
                new_card.is_live_updated = True
                new_card.hypothesis_note = "Новое живое обращение — ожидает проверки специалистом"
                appeal.incident_id = inc_id
                result.incidents.insert(0, new_card)
                matched_card = new_card
                created_new_incident = True

        if matched_card is not None and payload.photo_url:
            if payload.photo_url not in matched_card.photo_urls:
                matched_card.photo_urls.insert(0, payload.photo_url)
                matched_card.photo_urls = matched_card.photo_urls[:8]

        # Обновляем агрегаты и «Пульс»
        self._refresh_summary_and_pulse(result)

        return {
            "appeal": appeal,
            "matched_incident": matched_card,
            "created_new_incident": created_new_incident,
            "match_score": round(max(0.0, min(1.0, best_score)), 3) if matched_card else 0.0,
        }

    def _find_singleton_match(
        self,
        appeal: AppealRecord,
        new_vec: np.ndarray,
        singletons: list[AppealRecord],
    ) -> AppealRecord | None:
        if not singletons:
            return None
        s_vecs = self.embedder.encode([s.text_masked for s in singletons], task="cluster")
        sims = np.matmul(s_vecs, new_vec)
        best_idx = -1
        best_sim = 0.0
        for i, s in enumerate(singletons):
            same_room = bool(s.entities.room and appeal.entities.room and s.entities.room == appeal.entities.room)
            shared_causal = bool(set(s.entities.causal_domains) & set(appeal.entities.causal_domains))
            if s.department != appeal.department and not (same_room and shared_causal):
                continue
            if s.entities.room and appeal.entities.room and s.entities.room != appeal.entities.room:
                continue
            if s.entities.building and appeal.entities.building and s.entities.building != appeal.entities.building:
                continue
            if _days_apart(s.date, appeal.date) > self.settings.time_window_days:
                continue
            score = float(sims[i])
            if same_room:
                score += 0.16
            if shared_causal and same_room:
                score += 0.22
            if score >= 0.62 and score > best_sim:
                best_sim = score
                best_idx = i
        return singletons[best_idx] if best_idx >= 0 else None

    @staticmethod
    def _refresh_summary_and_pulse(result: AnalysisResult) -> None:
        pii_counter: Counter[str] = Counter()
        recovered = 0
        for a in result.appeals:
            pii_counter.update(a.pii_types)
            if a.entities.building_source == "text" or a.entities.room_source == "text":
                recovered += 1

        result.incidents.sort(
            key=lambda c: (
                1 if c.is_live_updated else 0,
                c.updated_at if c.is_live_updated else "",
                c.priority_score,
                c.appeals_count,
            ),
            reverse=True,
        )
        result.pulse = compute_pulse(result.appeals, result.incidents)
        result.building_stats = compute_building_stats(result.appeals, result.incidents)
        result.department_stats = compute_department_stats(result.appeals, result.incidents, result.departments)

        s = result.summary
        s.total_appeals = len(result.appeals)
        s.total_incidents = len(result.incidents)
        s.systemic_incidents = sum(1 for c in result.incidents if c.scope != "local")
        s.largest_incident_size = max((c.appeals_count for c in result.incidents), default=0)
        s.singleton_appeals_count = len(result.singletons)
        s.grouped_appeals_count = s.total_appeals - s.singleton_appeals_count
        s.pii_total_redacted = sum(pii_counter.values())
        s.pii_by_type = dict(pii_counter)
        s.recovered_locations_count = recovered
        s.manual_estimate_minutes = round((s.total_appeals * MANUAL_SECONDS_PER_APPEAL) / 60.0, 1)

    def _empty_result(
        self, dataset_name: str, departments: list[Department], csv_meta: dict
    ) -> AnalysisResult:
        return AnalysisResult(
            dataset_name=dataset_name,
            created_at=datetime.now(timezone.utc).isoformat(),
            csv_meta=csv_meta,
            summary=AnalysisMetricsSummary(
                total_appeals=0,
                total_incidents=0,
                systemic_incidents=0,
                largest_incident_size=0,
                grouped_appeals_count=0,
                singleton_appeals_count=0,
                pii_total_redacted=0,
                recovered_locations_count=0,
                processing_seconds=0.0,
                manual_estimate_minutes=0.0,
                time_saved_percent=0.0,
                llm_mode_used=self.settings.provider,
                embedding_model_used=self.embedder.active_model_label,
            ),
            departments=departments,
        )


def _build_building_aliases(known_buildings: set[str]) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for cb in known_buildings:
        cbl = cb.lower()
        if "корпус №1" in cbl or "корпус 1" in cbl:
            aliases["Корпус 1"] = cb
        if "корпус №2" in cbl or "корпус 2" in cbl:
            aliases["Корпус 2"] = cb
        if "общежити" in cbl and ("яшина" in cbl or "ул." in cbl):
            aliases["Общежитие №1"] = cb
    return aliases


def _services_to_causal(services: set[str]) -> set[str]:
    return {SERVICE_TO_CAUSAL_DOMAIN[s] for s in services if s in SERVICE_TO_CAUSAL_DOMAIN}


def compute_pulse(
    appeals: list[AppealRecord], incidents: list[IncidentCard]
) -> list[PulsePoint]:
    """Строит ЭКГ-ленту «Пульс университета» по дням с автоматической детекцией всплесков (z-score)."""
    by_day: dict[str, list[AppealRecord]] = defaultdict(list)
    for a in appeals:
        by_day[a.date[:10]].append(a)

    if not by_day:
        return []

    inc_map = {c.incident_id: c for c in incidents}
    sorted_days = sorted(by_day.keys())
    counts = np.array([len(by_day[d]) for d in sorted_days], dtype=np.float32)
    mean_c = float(np.mean(counts))
    std_c = float(np.std(counts)) if len(counts) > 1 else 0.0

    points: list[PulsePoint] = []
    for day, cnt in zip(sorted_days, counts):
        z = float((cnt - mean_c) / std_c) if std_c > 1e-5 else 0.0
        day_appeals = by_day[day]
        inc_counts = Counter(a.incident_id for a in day_appeals if a.incident_id)
        top_inc_id = inc_counts.most_common(1)[0][0] if inc_counts else None
        top_inc = inc_map.get(top_inc_id) if top_inc_id else None
        top_dept = Counter(a.department for a in day_appeals).most_common(1)[0][0]

        points.append(
            PulsePoint(
                date=day,
                total_appeals=int(cnt),
                z_score=round(z, 2),
                is_anomaly=bool(z >= 1.15 and int(cnt) >= 8),
                top_incident_id=top_inc_id,
                top_incident_title=top_inc.title if top_inc else None,
                top_department=top_dept,
            )
        )
    return points


def compute_building_stats(
    appeals: list[AppealRecord], incidents: list[IncidentCard]
) -> list[BuildingStat]:
    """Считает карту очагов по корпусам и общежитиям ЧГУ."""
    app_by_b: Counter[str] = Counter()
    for a in appeals:
        label = a.entities.building or "Весь вуз / не указан"
        app_by_b[label] += 1

    inc_by_b: dict[str, list[IncidentCard]] = defaultdict(list)
    for c in incidents:
        label = c.building or "Весь вуз / не указан"
        inc_by_b[label].append(c)

    all_buildings = set(app_by_b.keys()) | set(inc_by_b.keys())
    stats: list[BuildingStat] = []
    for b in all_buildings:
        b_incs = sorted(inc_by_b.get(b, []), key=lambda x: x.priority_score, reverse=True)
        top = b_incs[0] if b_incs else None
        stats.append(
            BuildingStat(
                building=b,
                appeals_count=app_by_b.get(b, 0),
                incidents_count=len(b_incs),
                critical_count=sum(1 for x in b_incs if x.severity in {"critical", "high"}),
                top_incident_id=top.incident_id if top else None,
                top_incident_title=top.title if top else None,
            )
        )
    stats.sort(key=lambda x: (x.critical_count, x.appeals_count), reverse=True)
    return stats


def compute_department_stats(
    appeals: list[AppealRecord],
    incidents: list[IncidentCard],
    departments: list[Department],
) -> list[DepartmentStat]:
    """Считает нагрузку обращений и проблем на каждое подразделение."""
    sla_map = {d.name: d.sla_hours for d in departments}
    app_cnt = Counter(a.department for a in appeals)
    inc_cnt = Counter(c.department for c in incidents)
    names = list(dict.fromkeys([d.name for d in departments] + list(app_cnt.keys())))
    out = [
        DepartmentStat(
            department=name,
            appeals_count=app_cnt.get(name, 0),
            incidents_count=inc_cnt.get(name, 0),
            sla_hours=sla_map.get(name, 24),
        )
        for name in names
        if app_cnt.get(name, 0) > 0 or inc_cnt.get(name, 0) > 0
    ]
    out.sort(key=lambda x: x.appeals_count, reverse=True)
    return out
