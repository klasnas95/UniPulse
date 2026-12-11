"""Двухуровневая кластеризация обращений с защитой от ложных объединений и объяснимостью."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Literal

import numpy as np
from sklearn.cluster import AgglomerativeClustering

from .models import AppealRecord, ClusterEvidence, ProblemTribunal

# Сервисы, способные вызывать массовые сбои на уровне всего вуза (даже в разных корпусах)
CAMPUS_SYSTEMIC_SERVICES = {
    "UComplex / ЭИОС",
    "Стипендия / Выплаты",
}

# Сервисы, способные вызывать системные сбои на уровне всего корпуса (в разных аудиториях одного корпуса)
BUILDING_SYSTEMIC_SERVICES = {
    "Wi-Fi",
    "Питьевые кулеры",
    "Расписание",
    "Горячая вода",
    "Турникеты / Пропуска",
    "Уличное освещение",
}

# Маркеры массовости в тексте (помогают отличать локальную поломку в одной ауд. от сбоя всего сервера)
MASS_SCOPE_MARKERS = (
    "по всему вузу",
    "во всём",
    "во всем",
    "на всех этажах",
    "всех корпусов",
    "у всех",
    "у всей",
    "массов",
    "сервер",
    "bad gateway",
    "502",
    "504",
    "timeout",
    "таймаут",
    "даже с мобильного",
    "ни с wi-fi, ни с lte",
    "всего курса",
    "всего третьего курса",
    "всей группы",
    "весь корпус",
)


def _parse_day(d: str) -> datetime | None:
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(d[:10], fmt)
        except ValueError:
            continue
    return None


def _days_apart(d1: str, d2: str) -> int:
    dt1, dt2 = _parse_day(d1), _parse_day(d2)
    if dt1 is None or dt2 is None:
        return 0
    return abs((dt1 - dt2).days)


def _is_numeric_room(room: str | None) -> bool:
    return bool(room and len(room) >= 2 and room[0].isdigit())


class IncidentClusterer:
    """Гибридная кластеризация: системные аномалии + локальные инциденты с доменными штрафами."""

    def __init__(
        self,
        distance_threshold: float = 0.46,
        time_window_days: int = 7,
        min_cluster_size: int = 2,
    ) -> None:
        self.distance_threshold = distance_threshold
        self.time_window_days = time_window_days
        self.min_cluster_size = min_cluster_size

    def cluster(
        self,
        appeals: list[AppealRecord],
        vectors: np.ndarray,
    ) -> list[dict]:
        """Возвращает список сырых кластеров (каждый — dict с indices, scope, evidence)."""
        n = len(appeals)
        if n == 0:
            return []

        sim_matrix = np.clip(np.matmul(vectors, vectors.T), -1.0, 1.0)
        assigned: set[int] = set()
        raw_clusters: list[dict] = []

        # === УРОВЕНЬ 1: Общеуниверситетские системные сбои (например, упал UComplex по всему вузу) ===
        campus_clusters = self._detect_campus_systemic(appeals, sim_matrix, assigned)
        raw_clusters.extend(campus_clusters)

        # === УРОВЕНЬ 2: Системные сбои уровня корпуса (например, Wi-Fi во всём Корпусе 3) ===
        building_clusters = self._detect_building_systemic(appeals, sim_matrix, assigned)
        raw_clusters.extend(building_clusters)

        # === УРОВЕНЬ 3: Локальные инциденты (составная матрица расстояний + AgglomerativeClustering) ===
        remaining = [i for i in range(n) if i not in assigned]
        if len(remaining) >= self.min_cluster_size:
            local_clusters = self._cluster_local(appeals, sim_matrix, remaining)
            raw_clusters.extend(local_clusters)

        # Сортируем по убыванию размера и присваиваем доказательства
        raw_clusters.sort(key=lambda c: len(c["indices"]), reverse=True)
        for c in raw_clusters:
            sub_sim = sim_matrix[np.ix_(c["indices"], c["indices"])]
            c["sub_sim"] = sub_sim
            c["evidence"] = self.build_evidence(
                appeals=[appeals[i] for i in c["indices"]],
                sub_sim=sub_sim,
                scope=c["scope"],
            )
        return raw_clusters

    def _detect_campus_systemic(
        self,
        appeals: list[AppealRecord],
        sim_matrix: np.ndarray,
        assigned: set[int],
    ) -> list[dict]:
        found: list[dict] = []
        for svc in CAMPUS_SYSTEMIC_SERVICES:
            # Кандидаты: содержат этот сервис И НЕ привязаны жёстко к одной конкретной локальной аудитории
            # (или имеют явные маркеры массового сбоя)
            candidates = []
            for i, a in enumerate(appeals):
                if i in assigned or svc not in a.entities.services:
                    continue
                low = a.text_masked.lower()
                has_mass = any(m in low for m in MASS_SCOPE_MARKERS)
                # Если в тексте явно упомянута одна конкретная аудитория (например «в 3-21 не открывается UComplex»)
                # и нет явных маркеров общевузовского сбоя — строго оставляем на локальный уровень!
                if _is_numeric_room(a.entities.room) and not has_mass:
                    continue
                candidates.append(i)

            if len(candidates) < 5:
                continue

            # Проверяем, действительно ли жалобы охватывают разные здания/комнаты или без локации (массовый сбой)
            # Отделяем локальную группу в одной конкретной комнате (например, 20 жалоб именно про ауд. 305)
            room_counts = Counter(
                appeals[i].entities.room for i in candidates if _is_numeric_room(appeals[i].entities.room)
            )
            dominant_local_rooms = {r for r, cnt in room_counts.items() if cnt >= 4}

            systemic_pool = []
            for i in candidates:
                a = appeals[i]
                low = a.text_masked.lower()
                has_mass = any(m in low for m in MASS_SCOPE_MARKERS)
                if a.entities.room in dominant_local_rooms and not has_mass:
                    continue
                # Исключаем единичные вопросы не про сбой, если их семантика далека от ядра
                systemic_pool.append(i)

            if len(systemic_pool) < 5:
                continue

            # Группируем кандидатов по семантике + времени (без штрафа за разные корпуса/комнаты!)
            sub_groups = self._subcluster_by_semantics_and_time(
                appeals, sim_matrix, systemic_pool, threshold=0.50, max_days=4
            )
            for grp in sub_groups:
                if len(grp) < 5:
                    continue
                # Подтверждаем, что это либо общевузовский сбой (≥2 корпусов или большинство без комнаты),
                # и не единичный локальный кабинет
                rooms = {appeals[i].entities.room for i in grp if _is_numeric_room(appeals[i].entities.room)}
                buildings = {appeals[i].entities.building for i in grp if appeals[i].entities.building}
                if len(rooms) == 1 and len(buildings) <= 1:
                    continue
                found.append({"indices": grp, "scope": "campus_systemic"})
                assigned.update(grp)

        return found

    def _detect_building_systemic(
        self,
        appeals: list[AppealRecord],
        sim_matrix: np.ndarray,
        assigned: set[int],
    ) -> list[dict]:
        found: list[dict] = []
        # Группируем по (корпус, системный сервис)
        buckets: dict[tuple[str, str], list[int]] = {}
        for i, a in enumerate(appeals):
            if i in assigned or not a.entities.building:
                continue
            for svc in a.entities.services:
                if svc in BUILDING_SYSTEMIC_SERVICES:
                    buckets.setdefault((a.entities.building, svc), []).append(i)

        for (building, svc), indices in buckets.items():
            indices = [i for i in indices if i not in assigned]
            if len(indices) < 5:
                continue
            # Если почти все обращения из одной конкретной комнаты — это локальный, а не корпусной сбой
            num_rooms = [appeals[i].entities.room for i in indices if _is_numeric_room(appeals[i].entities.room)]
            distinct_rooms = set(num_rooms)
            no_room_count = sum(1 for i in indices if not _is_numeric_room(appeals[i].entities.room))
            # Корпусной системный сбой: либо ≥2 разных аудитории, либо большинство жалоб про весь корпус без номера ауд.
            if len(distinct_rooms) == 1 and no_room_count < 3:
                continue

            sub_groups = self._subcluster_by_semantics_and_time(
                appeals, sim_matrix, indices, threshold=0.49, max_days=5
            )
            for grp in sub_groups:
                if len(grp) < 5:
                    continue
                grp_rooms = {appeals[i].entities.room for i in grp if _is_numeric_room(appeals[i].entities.room)}
                grp_no_room = sum(1 for i in grp if not _is_numeric_room(appeals[i].entities.room))
                if len(grp_rooms) == 1 and grp_no_room < 3:
                    continue
                found.append({"indices": grp, "scope": "building_systemic"})
                assigned.update(grp)
        return found

    def _subcluster_by_semantics_and_time(
        self,
        appeals: list[AppealRecord],
        sim_matrix: np.ndarray,
        indices: list[int],
        threshold: float,
        max_days: int,
    ) -> list[list[int]]:
        m = len(indices)
        if m < 2:
            return []
        dist = np.zeros((m, m), dtype=np.float32)
        for a_i in range(m):
            i = indices[a_i]
            for a_j in range(a_i + 1, m):
                j = indices[a_j]
                d = 1.0 - float(sim_matrix[i, j])
                if appeals[i].department != appeals[j].department:
                    d += 0.55
                gap = _days_apart(appeals[i].date, appeals[j].date)
                if gap > max_days:
                    d += min(0.6, 0.12 * (gap - max_days))
                # Бонус за пересечение сервисов
                shared_svc = set(appeals[i].entities.services) & set(appeals[j].entities.services)
                if shared_svc:
                    d -= 0.08
                d = float(np.clip(d, 0.0, 2.0))
                dist[a_i, a_j] = d
                dist[a_j, a_i] = d

        labels = AgglomerativeClustering(
            n_clusters=None,
            metric="precomputed",
            linkage="average",
            distance_threshold=threshold,
        ).fit_predict(dist)

        groups: dict[int, list[int]] = {}
        for pos, lbl in enumerate(labels):
            groups.setdefault(int(lbl), []).append(indices[pos])
        return [g for g in groups.values() if len(g) >= self.min_cluster_size]

    def _cluster_local(
        self,
        appeals: list[AppealRecord],
        sim_matrix: np.ndarray,
        indices: list[int],
    ) -> list[dict]:
        """Локальная кластеризация с жёсткой защитой от ложных объединений разных аудиторий/корпусов."""
        m = len(indices)
        dist = np.zeros((m, m), dtype=np.float32)

        for a_i in range(m):
            i = indices[a_i]
            ai = appeals[i]
            bi, ri = ai.entities.building, ai.entities.room
            svc_i = set(ai.entities.services)

            for a_j in range(a_i + 1, m):
                j = indices[a_j]
                aj = appeals[j]
                bj, rj = aj.entities.building, aj.entities.room
                svc_j = set(aj.entities.services)
                dom_i = set(ai.entities.causal_domains)
                dom_j = set(aj.entities.causal_domains)
                shared_causal = dom_i & dom_j
                same_room = bool(ri and rj and ri == rj)
                same_building = bool(bi and bj and bi == bj)
                no_loc_conflict = (not ri or not rj or ri == rj) and (not bi or not bj or bi == bj)
                gap = _days_apart(ai.date, aj.date)

                sem = float(sim_matrix[i, j])
                d = 1.0 - sem

                # 1. Разные подразделения → штраф (ИСКЛЮЧЕНИЕ: единая причинная связь в одной аудитории,
                #    ИЛИ очень близкие по смыслу жалобы в том же месте в пределах 2 дней при смежных отделах)
                if ai.department != aj.department:
                    if same_room and shared_causal and gap <= 3:
                        d += 0.05
                    elif same_room and gap <= 2 and sem >= 0.72:
                        d += 0.14
                    elif (
                        not ri
                        and not rj
                        and same_building
                        and shared_causal
                        and gap <= 2
                        and (shared_causal & {"NET_CONNECTIVITY", "POWER_SUPPLY", "WATER_SUPPLY"})
                    ):
                        d += 0.14
                    else:
                        d += 0.55

                # 2. Проверка конфликта / совпадения аудиторий
                if ri and rj:
                    if same_room:
                        if not bi or not bj or same_building:
                            d -= 0.16 if _is_numeric_room(ri) else 0.10
                    else:
                        # Разные известные аудитории → жёсткая защита от ложных склеек!
                        d += 0.85
                elif (ri and not rj) or (rj and not ri):
                    d += 0.06

                # 3. Проверка конфликта / совпадения корпусов
                if bi and bj:
                    if not same_building:
                        d += 0.78
                    else:
                        d -= 0.04
                elif (bi and not bj) or (bj and not bi):
                    if not same_room:
                        d += 0.06

                # 4. Проверка разрыва по времени
                if gap > self.time_window_days:
                    d += min(0.75, 0.25 + 0.08 * (gap - self.time_window_days))
                elif gap <= 2 and same_room:
                    d -= 0.04

                # 5. Совпадение сервисов И причинно-следственных доменов (причина ↔ следствие!)
                if shared_causal and no_loc_conflict and gap <= self.time_window_days:
                    if same_room:
                        # Например: «нет интернета в 305» + «не открывается сайт/гугл/UComplex в 305»
                        # или «пропал свет в 114» + «не включаются ПК в 114»
                        d -= 0.22
                    elif same_building and (ri is None and rj is None):
                        # Например: «во 2 корпусе нет интернета» + «во 2 корпусе не открывается сайт»
                        d -= 0.18
                    elif same_building and (svc_i & svc_j):
                        d -= 0.10
                    elif same_building and (ri is None or rj is None) and (shared_causal & {"NET_CONNECTIVITY", "POWER_SUPPLY", "WATER_SUPPLY"}):
                        # Например: «во 2 корпусе пропал интернет» + «в 204 ауд. 2 корпуса не грузится сайт»
                        d -= 0.14
                    elif svc_i and svc_j and (svc_i != svc_j) and (ri is None and rj is None):
                        d -= 0.08
                elif svc_i and svc_j:
                    if svc_i & svc_j:
                        d -= 0.14 if (same_building and gap == 0 and ai.department == aj.department) else 0.07
                    else:
                        d += 0.28

                d = float(np.clip(d, 0.0, 2.0))
                dist[a_i, a_j] = d
                dist[a_j, a_i] = d

        labels = AgglomerativeClustering(
            n_clusters=None,
            metric="precomputed",
            linkage="average",
            distance_threshold=self.distance_threshold,
        ).fit_predict(dist)

        groups: dict[int, list[int]] = {}
        for pos, lbl in enumerate(labels):
            groups.setdefault(int(lbl), []).append(indices[pos])

        clusters: list[dict] = []
        for grp in groups.values():
            if len(grp) < self.min_cluster_size:
                continue
            # Финальная проверка качества кластера: не держим кластер из 2 случайных далеких фраз
            # (но разрешаем причинно-следственную пару в одной аудитории, например «нет интернета» + «не открывается сайт»!)
            sub = sim_matrix[np.ix_(grp, grp)]
            triu = sub[np.triu_indices(len(grp), k=1)]
            avg_sem = float(np.mean(triu)) if len(triu) else 0.0
            if len(grp) == 2:
                a0, a1 = appeals[grp[0]], appeals[grp[1]]
                r0, r1 = a0.entities.room, a1.entities.room
                b0, b1 = a0.entities.building, a1.entities.building
                same_num_room = bool(r0 and r1 and r0 == r1 and _is_numeric_room(r0))
                same_bldg_no_room_conflict = bool(b0 and b1 and b0 == b1 and (not r0 or not r1 or r0 == r1))
                shared_causal = bool(
                    set(a0.entities.causal_domains) & set(a1.entities.causal_domains)
                )
                if same_num_room and shared_causal:
                    if avg_sem < 0.36:
                        continue
                elif same_bldg_no_room_conflict and shared_causal:
                    if avg_sem < 0.38:
                        continue
                elif same_num_room:
                    if avg_sem < 0.54:
                        continue
                elif avg_sem < 0.66:
                    continue
            if avg_sem < 0.38:
                continue
            clusters.append({"indices": grp, "scope": "local"})
        return clusters

    @staticmethod
    def build_evidence(
        appeals: list[AppealRecord],
        sub_sim: np.ndarray,
        scope: Literal["local", "building_systemic", "campus_systemic"],
    ) -> ClusterEvidence:
        """Формирует прозрачное объяснение «Почему объединено?» для карточки проблемы."""
        n = len(appeals)
        if n > 1:
            triu = sub_sim[np.triu_indices(n, k=1)]
            avg_sem = float(np.mean(triu))
            min_sem = float(np.min(triu))
        else:
            avg_sem, min_sem = 1.0, 1.0

        b_counts = Counter(a.entities.building for a in appeals if a.entities.building)
        r_counts = Counter(a.entities.room for a in appeals if a.entities.room)
        matched_building = (
            b_counts.most_common(1)[0][0]
            if b_counts and (n == 1 or b_counts.most_common(1)[0][1] >= max(2, int(n * 0.25)))
            else None
        )
        matched_room = (
            r_counts.most_common(1)[0][0]
            if r_counts and (n == 1 or r_counts.most_common(1)[0][1] >= max(2, int(n * 0.30)))
            else None
        )

        if scope == "campus_systemic":
            matched_building = None if len(b_counts) > 1 else matched_building
            matched_room = None
        elif scope == "building_systemic":
            matched_room = None if len(r_counts) > 1 else matched_room

        # Не дублируем «Столовая, б-р Дудаева, 17, ауд. Столовая» и «Библиотека, ул. А. Шерипова, 32, ауд. Библиотека»
        if matched_building and matched_room and not matched_room[0].isdigit():
            if matched_room.lower() in matched_building.lower():
                matched_room = None

        recovered = sum(
            1
            for a in appeals
            if a.entities.building_source == "text" or a.entities.room_source == "text"
        )

        dates = sorted(a.date for a in appeals if a.date)
        span_days = _days_apart(dates[0], dates[-1]) if len(dates) >= 2 else 0

        svc_counter = Counter(s for a in appeals for s in a.entities.services)
        shared_services = [s for s, cnt in svc_counter.most_common(4) if cnt >= max(2, n // 4)]

        kw_counter = Counter(k for a in appeals for k in a.entities.keywords)
        shared_terms = [k for k, cnt in kw_counter.most_common(8) if cnt >= 2][:6]

        parts = [f"Семантическая близость текстов: {round(avg_sem * 100)}%"]
        if scope == "campus_systemic":
            parts.append("обнаружен системный сбой на уровне нескольких корпусов вуза")
        elif scope == "building_systemic" and matched_building:
            parts.append(f"системный сбой по всему корпусу ({matched_building})")
        else:
            room_fmt = (
                f"ауд. {matched_room}"
                if matched_room and matched_room[0].isdigit()
                else matched_room
            )
            loc_bits = [x for x in (matched_building, room_fmt) if x]
            if loc_bits:
                parts.append(f"общая локация: {', '.join(loc_bits)}")
        if recovered:
            parts.append(f"локация восстановлена из текста у {recovered} обращ.")
        if span_days == 0:
            parts.append("все сигналы поступили в один день")
        else:
            parts.append(f"временное окно: {span_days} дн.")
        if shared_services:
            parts.append(f"общие объекты: {', '.join(shared_services[:3])}")

        all_services = {s for a in appeals for s in a.entities.services}
        causal_link_ru = ""
        if (all_services & {"Интернет / Сеть", "Wi-Fi"}) and (
            all_services & {"Веб-ресурсы / Сайт", "UComplex / ЭИОС"}
        ):
            loc_lbl = f" в ауд. {matched_room}" if matched_room else (f" ({matched_building})" if matched_building else "")
            causal_link_ru = (
                f"Причинно-следственная гипотеза: недоступность сайтов или UComplex{loc_lbl} "
                f"вероятно вызвана отсутствием интернета/сети в той же локации."
            )
        elif ("Электричество / Свет" in all_services) and (all_services & {"ПО / Компьютеры", "Компьютеры", "Проектор"}):
            loc_lbl = f" в ауд. {matched_room}" if matched_room else ""
            causal_link_ru = (
                f"Причинно-следственная гипотеза: отказ компьютеров/проектора{loc_lbl} "
                f"вероятно вызван отключением электропитания в той же аудитории."
            )
        elif ("Протечка / Кровля" in all_services) and ("Электричество / Свет" in all_services):
            causal_link_ru = (
                "Причинно-следственная гипотеза: перебои освещения вероятно вызваны протечкой потолка (риск короткого замыкания)."
            )

        if causal_link_ru:
            parts.append(causal_link_ru.rstrip("."))

        return ClusterEvidence(
            avg_semantic_similarity=round(avg_sem, 3),
            min_semantic_similarity=round(min_sem, 3),
            matched_building=matched_building,
            matched_room=matched_room,
            recovered_locations_count=recovered,
            date_span_days=span_days,
            shared_services=shared_services,
            shared_terms=shared_terms,
            causal_link_ru=causal_link_ru,
            explanation_ru="; ".join(parts) + ".",
        )

    @staticmethod
    def build_tribunal(
        appeals: list[AppealRecord],
        sub_sim: np.ndarray | None,
        scope: Literal["local", "building_systemic", "campus_systemic"],
        evidence: ClusterEvidence,
    ) -> tuple[ProblemTribunal, float]:
        """«Суд над проблемой»: Обвинитель (ЗА связь), Защитник (ПРОТИВ) и Судья (вердикт)."""
        n = len(appeals)
        if n == 0:
            return ProblemTribunal(), 0.5
        if n == 1:
            a0 = appeals[0]
            return (
                ProblemTribunal(
                    verdict="needs_review",
                    prosecutor_ru=f"Зафиксирован первичный сигнал [{a0.id}] по категории «{a0.category}».",
                    defender_ru="Независимых повторных обращений пока нет — массовость сбоя ещё не подтверждена.",
                    judge_ru="Одиночное живое обращение поставлено на контроль и ожидает проверки специалистом.",
                    source="algorithmic",
                ),
                0.62,
            )

        # 1. ОБВИНИТЕЛЬ — доказательства единой причины
        if scope == "campus_systemic":
            loc_phrase = "охватывают несколько корпусов вуза"
        else:
            room_fmt = (
                f"ауд. {evidence.matched_room}"
                if evidence.matched_room and evidence.matched_room[0].isdigit()
                else evidence.matched_room
            )
            loc_bits = [x for x in (evidence.matched_building, room_fmt) if x]
            loc_phrase = f"совпадают по локации ({', '.join(loc_bits)})" if loc_bits else "сходятся по теме"
            if evidence.recovered_locations_count > 0:
                loc_phrase += f" (вкл. {evidence.recovered_locations_count} локаций, восстановленных из текста)"

        svc_hint = f" по теме «{', '.join(evidence.shared_services[:2])}»" if evidence.shared_services else ""
        sim_pct = round(evidence.avg_semantic_similarity * 100)
        extra_proof = ""
        if evidence.causal_link_ru:
            extra_proof = " Прослеживается единая причинно-следственная связь."
        elif evidence.date_span_days <= 1:
            extra_proof = " Сигналы поступили синхронно."
        prosecutor_ru = (
            f"Все {n} обращений{svc_hint} {loc_phrase} со смысловой близостью {sim_pct}%.{extra_proof}"
        )

        # 2. ЗАЩИТНИК — активный поиск опровержений и спорных ID
        risk_score = 0
        objections: list[str] = []
        disputed_ids: list[str] = []

        num_rooms = Counter(a.entities.room for a in appeals if _is_numeric_room(a.entities.room))
        if len(num_rooms) >= 2:
            objections.append(f"обращения относятся к разным аудиториям ({', '.join(list(num_rooms.keys())[:4])})")
            risk_score += 2 if scope == "local" else 1

        if scope == "local" and evidence.matched_room:
            no_room = [a.id for a in appeals if not a.entities.room]
            if 0 < len(no_room) < n:
                objections.append(f"у {len(no_room)} из {n} обращений кабинет не указан явно")
                if len(no_room) / n >= 0.35:
                    risk_score += 1

        if evidence.date_span_days >= 4:
            objections.append(
                f"временной разброс составляет {evidence.date_span_days} дн. — возможны отдельные повторяющиеся эпизоды"
            )
            risk_score += 2 if evidence.date_span_days >= 8 else 1

        dept_counts = Counter(a.department for a in appeals)
        if len(dept_counts) >= 2:
            main_dept = dept_counts.most_common(1)[0][0]
            alt_appeals = [a for a in appeals if a.department != main_dept]
            objections.append(f"{len(alt_appeals)} обращ. затрагивают смежный профиль («{alt_appeals[0].department}»)")
            if not evidence.causal_link_ru:
                risk_score += 1

        if sub_sim is not None and getattr(sub_sim, "shape", None) == (n, n) and n >= 3:
            peer_means = sorted(
                ((float((np.sum(sub_sim[i]) - 1.0) / (n - 1)), appeals[i].id) for i in range(n)),
                key=lambda x: x[0],
            )
            outliers = [
                aid
                for sim_val, aid in peer_means
                if sim_val < 0.45 or sim_val < evidence.avg_semantic_similarity - 0.16
            ][:3]
            if outliers:
                disputed_ids.extend(outliers)
                min_p = peer_means[0][0]
                objections.append(
                    f"заявки {', '.join(outliers[:2])} слабее связаны с ядром по формулировке (сходство {round(min_p * 100)}%)"
                )
                risk_score += 2 if min_p < 0.36 else 1

        if not objections and n == 2:
            objections.append("выборка мала (2 сигнала) — нельзя полностью исключить случайное совпадение во времени")
            if evidence.avg_semantic_similarity < 0.65:
                risk_score += 1

        if objections:
            defender_ru = "Однако " + "; ".join(objections) + "."
        else:
            defender_ru = (
                "Проверены локации, даты и семантика всех обращений: "
                "конфликтов аудиторий, разрывов по времени и чужеродных заявок не обнаружено."
            )

        # 3. СУДЬЯ — калибровка уверенности и итоговый вердикт
        conf = 0.50 + evidence.avg_semantic_similarity * 0.40 + min(0.12, n * 0.008)
        if evidence.matched_room and len(num_rooms) <= 1 and evidence.date_span_days <= 3:
            conf += 0.05
        if evidence.causal_link_ru:
            conf += 0.04
        conf -= risk_score * 0.055
        conf = round(min(0.97, max(0.46, conf)), 3)

        verdict: Literal["confirmed", "partial", "needs_review"]
        if risk_score == 0 or (risk_score == 1 and conf >= 0.76 and not disputed_ids):
            verdict = "confirmed"
            judge_ru = (
                "Гипотеза подтверждена: совпадение локации, сроков и симптомов указывает на единую причину. "
                "Рекомендуется передать в профильную службу."
            )
        elif risk_score <= 2 and conf >= 0.60:
            verdict = "partial"
            judge_ru = (
                f"Гипотеза частично подтверждена: основное ядро инцидента едино, но крайние обращения ({', '.join(disputed_ids)}) стоит проверить оператору."
                if disputed_ids
                else "Гипотеза частично подтверждена: общая причина вероятна, но из-за разброса признаков рекомендуется проверка специалистом."
            )
        else:
            verdict = "needs_review"
            judge_ru = (
                f"Требуется ручная проверка: аргументы Защитника весомы — проверьте спорные обращения ({', '.join(disputed_ids)}) перед отправкой в службу."
                if disputed_ids
                else "Требуется ручная проверка: неоднородность обращений высока, возможна склейка разных эпизодов."
            )

        return (
            ProblemTribunal(
                verdict=verdict,
                prosecutor_ru=prosecutor_ru,
                defender_ru=defender_ru,
                judge_ru=judge_ru,
                disputed_appeal_ids=disputed_ids,
                source="algorithmic",
            ),
            conf,
        )
