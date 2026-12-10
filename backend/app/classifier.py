"""Динамический гибридный классификатор обращений по справочнику departments.csv."""

from __future__ import annotations

import numpy as np

from .embedder import EmbeddingService
from .models import AppealRecord, Department


class DepartmentClassifier:
    """Zero-shot + keyword гибрид: адаптируется к ЛЮБОМУ departments.csv без переобучения."""

    def __init__(self, embedder: EmbeddingService) -> None:
        self.embedder = embedder

    def classify(
        self,
        appeals: list[AppealRecord],
        departments: list[Department],
        appeal_vectors: np.ndarray | None = None,
    ) -> None:
        """Заполняет поля department, category и classification_confidence in-place."""
        if not appeals or not departments:
            return

        # 1. Формируем текстовые профили подразделений и их категорий
        dept_profiles = [
            f"{d.name}. Зона ответственности: {d.zone}. Категории: {', '.join(d.categories)}."
            for d in departments
        ]
        dept_vecs = self.embedder.encode(dept_profiles, task="classify")

        if appeal_vectors is None or len(appeal_vectors) != len(appeals):
            texts = [self._enrich_for_classification(a) for a in appeals]
            appeal_vectors = self.embedder.encode(texts, task="classify")

        # Матрица косинусной близости (N_appeals x N_depts)
        sem_sim = np.matmul(appeal_vectors, dept_vecs.T)

        # Предвычисляем эмбеддинги подкатегорий для каждого подразделения
        cat_vecs_by_dept: dict[str, tuple[list[str], np.ndarray]] = {}
        for d in departments:
            cats = d.categories or [d.name]
            cat_prompts = [f"{d.name} — {c}" for c in cats]
            cat_vecs_by_dept[d.name] = (cats, self.embedder.encode(cat_prompts, task="classify"))

        for idx, appeal in enumerate(appeals):
            low_text = appeal.text_masked.lower()
            loc_text = f"{appeal.entities.building or ''} {appeal.entities.room or ''}".lower()
            full_low = f"{low_text} {loc_text}"
            services_low = " ".join(appeal.entities.services).lower()

            scores = np.zeros(len(departments), dtype=np.float32)
            for d_idx, dept in enumerate(departments):
                sem = float(sem_sim[idx, d_idx])
                kw_hits = 0.0
                for kw in dept.keywords:
                    if kw and kw in full_low:
                        kw_hits += 1.0 if len(kw) >= 5 else 0.6
                # Мягкий насыщающийся бонус за ключевые слова (до +0.28)
                kw_bonus = min(0.28, 0.095 * kw_hits)

                # Доменный буст по извлечённым сущностям (например, «Общежитие №1» → DORM)
                entity_bonus = self._entity_dept_bonus(appeal, dept, services_low)
                scores[d_idx] = sem + kw_bonus + entity_bonus

            best_idx = int(np.argmax(scores))
            sorted_scores = np.sort(scores)
            best_score = float(sorted_scores[-1])
            second_score = float(sorted_scores[-2]) if len(sorted_scores) > 1 else 0.0
            margin = max(0.0, best_score - second_score)

            # Калиброванная уверенность в [0.45, 0.99]
            conf = float(np.clip(0.50 + 0.35 * best_score + 0.65 * margin, 0.45, 0.99))

            chosen_dept = departments[best_idx]
            appeal.department = chosen_dept.name
            appeal.classification_confidence = round(conf, 3)

            # Выбираем лучшую категорию внутри подразделения
            cats, c_vecs = cat_vecs_by_dept[chosen_dept.name]
            if len(cats) == 1:
                appeal.category = cats[0]
            else:
                c_sim = np.matmul(c_vecs, appeal_vectors[idx])
                appeal.category = cats[int(np.argmax(c_sim))]

    @staticmethod
    def _enrich_for_classification(a: AppealRecord) -> str:
        parts = [a.text_masked]
        if a.entities.building:
            parts.append(f"Корпус: {a.entities.building}")
        if a.entities.room:
            parts.append(f"Помещение: {a.entities.room}")
        if a.entities.services:
            parts.append(f"Сервисы: {', '.join(a.entities.services)}")
        return " | ".join(parts)

    @staticmethod
    def _entity_dept_bonus(appeal: AppealRecord, dept: Department, services_low: str) -> float:
        dept_low = f"{dept.name} {dept.zone}".lower()
        bonus = 0.0
        b = (appeal.entities.building or "").lower()
        r = (appeal.entities.room or "").lower()

        if "общежити" in b and "общежити" in dept_low:
            bonus += 0.16
        if ("столов" in r or "буфет" in r) and ("питани" in dept_low or "столов" in dept_low):
            bonus += 0.14
        if ("калитк" in r or "двор" in r) and ("безопасност" in dept_low or "пропуск" in dept_low):
            bonus += 0.10

        svc_hints = [
            ("ucomplex", "ucomplex"),
            ("wi-fi", "wi-fi"),
            ("проектор", "проектор"),
            ("компьютер", "компьютер"),
            ("отопление", "отопление"),
            ("протечка", "сантехник"),
            ("расписание", "расписание"),
            ("справки", "справк"),
            ("турникеты", "турникет"),
            ("уличное освещение", "освещение территории"),
            ("стипендия", "стипенди"),
            ("прачечная", "стиральн"),
            ("горячая вода", "горячая вода"),
            ("кулеры", "кулер"),
        ]
        for svc_key, dept_key in svc_hints:
            if svc_key in services_low and dept_key in dept_low:
                bonus += 0.12
        return min(0.24, bonus)
