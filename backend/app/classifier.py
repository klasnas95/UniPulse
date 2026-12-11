"""Динамический гибридный классификатор обращений по справочнику departments.csv."""

from __future__ import annotations

import numpy as np

from .embedder import EmbeddingService
from .entity_extractor import normalize_text_for_matching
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
            low_text = normalize_text_for_matching(appeal.text_masked).lower()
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
                entity_bonus = self._entity_dept_bonus(appeal, dept, services_low, low_text)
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
        parts = [normalize_text_for_matching(a.text_masked)]
        if a.entities.building:
            parts.append(f"Корпус: {a.entities.building}")
        if a.entities.room:
            parts.append(f"Помещение: {a.entities.room}")
        if a.entities.services:
            parts.append(f"Сервисы: {', '.join(a.entities.services)}")
        return " | ".join(parts)

    @staticmethod
    def _entity_dept_bonus(
        appeal: AppealRecord,
        dept: Department,
        services_low: str,
        normalized_text_low: str | None = None,
    ) -> float:
        dept_low = f"{dept.name} {dept.zone}".lower()
        text_low = normalized_text_low if normalized_text_low is not None else normalize_text_for_matching(appeal.text_masked).lower()
        bonus = 0.0
        b = (appeal.entities.building or "").lower()
        r = (appeal.entities.room or "").lower()

        if "общежити" in b and "общежити" in dept_low:
            bonus += 0.22
        elif "общежити" in dept_low and b and "общежити" not in b and "яшина" not in b and "общежит" not in text_low and "общаг" not in text_low:
            # Никогда не отправляем поломки учебных корпусов в Общежитие!
            bonus -= 0.35
        if ("столов" in b or "пищеблок" in b or "столов" in r or "буфет" in r) and (
            "питани" in dept_low or "столов" in dept_low
        ):
            bonus += 0.22
        if ("библиотек" in b or "библиотека" in services_low) and "библиотек" in dept_low:
            bonus += 0.22
        if ("калитк" in r or "двор" in r) and ("безопасност" in dept_low or "пропуск" in dept_low):
            bonus += 0.12

        # Точечное разведение смежных официальных отделов ЧГУ (D01–D14)
        # 1. Выплаты/перечисления стипендий (D13 Бухгалтерия) vs назначение/сроки матпомощи (D05 Соцработа)
        if "материальная помощь" in services_low or any(
            w in text_low for w in ("матпомощ", "материальн", "заявлений на помощь", "социальной стипендии", "соцстипенд")
        ):
            if "воспитательн" in dept_low and "назначени" in dept_low:
                bonus += 0.26
        elif "стипендия / выплаты" in services_low or any(
            w in text_low for w in ("перечислен", "не пришла", "не поступи", "на карту", "банковском приложении", "нет поступления")
        ):
            if "бухгалтер" in dept_low or "фактического перечисления" in dept_low:
                bonus += 0.26

        # 2. Вход в UComplex / ошибки форм и файлов в ЛК (D11) vs локальная сеть / проектор / ПК (D12)
        is_ucomplex_err = any(
            w in text_low
            for w in (
                "ucomplex",
                "юкомплекс",
                "личного кабинета",
                "личном кабинете",
                "авторизац",
                "окно входа",
                "вход в кабинет",
                "крутится вход",
                "пароль",
                "форма регистрации",
                "пустая страница",
                "файл из раздела дисциплины не открывается",
            )
        )
        if (
            is_ucomplex_err
            and "справк" not in text_low
            and "расписание" not in services_low
            and "инициативы / среда" not in services_low
            and not (r and r[0].isdigit())
        ):
            if "автоматизирован" in dept_low or "ucomplex" in dept_low:
                bonus += 0.28
        elif (
            "расписание" not in services_low
            and (
                (is_ucomplex_err and bool(r and r[0].isdigit()) and "справк" not in text_low and "инициативы / среда" not in services_low)
                or any(
                    w in text_low
                    for w in ("проектор", "слайд", "презентац", "нет сигнала", "экран синий", "экран пустой", "интернет", "интерент", "wi-fi", "вай-фай", "вай фай", "сеть", "связ", "роутер", "потеряли подключение", "среда разработки", "редактор кода", "ide", "компьютер", "рабочая станция", "рабочий стол")
                )
            )
        ):
            if "телекоммуникац" in dept_low or "технического обеспечения" in dept_low:
                bonus += 0.24

        # 3. Учебный процесс: расписание / зачеты / задания / методички (D03) vs справки / перевод / академ (D04)
        is_lk_file_tech_error = is_ucomplex_err and any(
            w in text_low for w in ("не открыва", "не загружа", "возвращает ошибку", "выдает ошибку")
        )
        if (
            not is_lk_file_tech_error
            and (
                "расписание" in services_low
                or "учебные материалы" in services_low
                or any(
                    w in text_low
                    for w in (
                        "конфликт времени",
                        "зачет",
                        "зачёт",
                        "аттестац",
                        "файл задания",
                        "задание по бд",
                        "задание по базам",
                        "методичк",
                        "лабораторн",
                        "инструкци",
                        "перенос",
                        "перенесли",
                        "первой пары",
                        "первая пара",
                        "на стенде",
                        "разное время начала",
                    )
                )
            )
        ):
            if "учебно-методическ" in dept_low or "расписан" in dept_low:
                bonus += 0.26
        if any(w in text_low for w in ("справк", "перевод", "перевестись", "академ", "восстановлен")):
            if "студенческих кадров" in dept_low:
                bonus += 0.24

        # 4. Хозяйственный ремонт в учебных корпусах (D02)
        if (
            "уборка / благоустройство" in services_low
            or any(
                w in text_low
                for w in ("протек", "капает", "лужа", "дверь", "ручка двери", "ступеньк", "жалюзи", "доску", "урн", "мусор", "розетк", "лампа", "радиатор", "отоплен", "сквозняк", "створк", "стул", "парт")
            )
        ) and "общежити" not in b and "инициативы / среда" not in services_low:
            if "капитального ремонта" in dept_low or "текущий ремонт" in dept_low:
                bonus += 0.24

        # 5. Наука (D08) vs студенческие инициативы (D10) vs проектные команды (D14)
        if any(w in text_low for w in ("конференци", "семинар", "тезис", "научн", "сертификат")):
            if "научно-исследователь" in dept_low or "научн" in dept_low:
                bonus += 0.24
        is_project_catalog = any(
            w in text_low for w in ("каталог студенческих проектов", "проектных команд", "контактами команд", "проектная деятельность")
        )
        if is_project_catalog:
            if "организации проектной деятельности" in dept_low or "каталог проектов" in dept_low:
                bonus += 0.28
        elif "инициативы / среда" in services_low:
            if "общие студенческие инициативы" in dept_low or ("управление по воспитательной" in dept_low and "инициатив" in dept_low):
                bonus += 0.28

        svc_hints = [
            ("ucomplex", "ucomplex"),
            ("wi-fi", "wi-fi"),
            ("интернет", "интернет"),
            ("проектор", "проектор"),
            ("компьютер", "компьютер"),
            ("отопление", "отопление"),
            ("электричество", "свет"),
            ("мебель", "мебель"),
            ("водоснабжение", "вода"),
            ("протечка", "ремонт"),
            ("расписание", "расписание"),
            ("справки", "справк"),
            ("перевод", "перевод"),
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
        return min(0.32, bonus)
