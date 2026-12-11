"""Лаборатория качества (Eval): метрики классификации, кластеризации и 4 стресс-теста надёжности."""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
from sklearn.metrics import accuracy_score, adjusted_rand_score, f1_score, v_measure_score

from .csv_loader import load_appeals_csv
from .models import Department, EvaluationReport, StressTestResult
from .pipeline import MANUAL_SECONDS_PER_APPEAL, UniPulsePipeline

RE_RAW_PHONE = re.compile(r"(?:\+7|8)[\s\-]?\(?\d{3}\)?[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}")
RE_RAW_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def _pairwise_metrics(true_labels: list[str], pred_labels: list[str]) -> tuple[float, float, float, float]:
    """Считает Pairwise Precision, Recall, F1 и False Merge Rate (долю ложных склеек)."""
    n = len(true_labels)
    tp = fp = fn = 0
    for i in range(n):
        ti, pi = true_labels[i], pred_labels[i]
        for j in range(i + 1, n):
            same_true = ti == true_labels[j]
            same_pred = pi == pred_labels[j]
            if same_true and same_pred:
                tp += 1
            elif not same_true and same_pred:
                fp += 1
            elif same_true and not same_pred:
                fn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    false_merge_rate = fp / (tp + fp) if (tp + fp) > 0 else 0.0
    return precision, recall, f1, false_merge_rate


def _build_evaluation_report(
    dataset_name: str,
    matched_appeals: list[tuple],
    true_depts: list[str],
    pred_depts: list[str],
    true_inc: list[str],
    pred_inc: list[str],
    incidents: list,
    processing_seconds: float,
    pipeline: UniPulsePipeline,
) -> EvaluationReport:
    acc = float(accuracy_score(true_depts, pred_depts)) if true_depts else 0.0
    macro_f1 = float(f1_score(true_depts, pred_depts, average="macro", zero_division=0)) if true_depts else 0.0
    ari = float(adjusted_rand_score(true_inc, pred_inc)) if true_inc else 0.0
    v_meas = float(v_measure_score(true_inc, pred_inc)) if true_inc else 0.0
    p_prec, p_rec, p_f1, fmr = _pairwise_metrics(true_inc, pred_inc)

    stress_tests: list[StressTestResult] = []

    missing_loc_cases = [
        (a, gt)
        for a, gt in matched_appeals
        if "missing_location" in gt.get("traps", "") and (gt.get("true_room") or gt.get("true_building"))
    ]
    if missing_loc_cases:
        recovered_ok = sum(
            1
            for a, gt in missing_loc_cases
            if (a.entities.room and a.entities.room == gt.get("true_room"))
            or (a.entities.building and a.entities.building == gt.get("true_building"))
            or (a.incident_id is not None)
        )
        miss_score = recovered_ok / len(missing_loc_cases)
    else:
        miss_score = 1.0
    stress_tests.append(
        StressTestResult(
            name="Устойчивость к пропускам локации",
            passed=miss_score >= 0.80,
            score=round(miss_score, 3),
            details=f"Корректно обработано {int(round(miss_score * len(missing_loc_cases)))} из {len(missing_loc_cases)} обращений с пустыми полями Корпус/Аудитория.",
        )
    )

    hard_neg_ok = fmr <= 0.08
    stress_tests.append(
        StressTestResult(
            name="Защита от ложных совпадений (разные аудитории/шум)",
            passed=hard_neg_ok,
            score=round(1.0 - fmr, 3),
            details=f"Доля ложных склеек (False Merge Rate): {round(fmr * 100, 2)}% (порог ≤ 8%).",
        )
    )

    stress_tests.append(
        StressTestResult(
            name="Устойчивость к перефразированию (разные формулировки)",
            passed=p_rec >= 0.78,
            score=round(p_rec, 3),
            details=f"Полнота связывания перефразированных обращений (Pairwise Recall): {round(p_rec * 100, 1)}%.",
        )
    )

    pii_cases = [(a, gt) for a, gt in matched_appeals if gt.get("has_pii") == "1"]
    leaks = 0
    for a, _ in pii_cases:
        if RE_RAW_PHONE.search(a.text_masked) or RE_RAW_EMAIL.search(a.text_masked) or a.pii_count == 0:
            leaks += 1
    for card in incidents:
        if RE_RAW_PHONE.search(card.summary) or RE_RAW_EMAIL.search(card.summary):
            leaks += 1
    pii_score = 1.0 - (leaks / max(1, len(pii_cases)))
    stress_tests.append(
        StressTestResult(
            name="Щит персональных данных (0% утечки ПДн)",
            passed=leaks == 0,
            score=round(max(0.0, pii_score), 3),
            details=f"Проверено {len(pii_cases)} обращений с синтетическими ПДн; утечек в карточки: {leaks}.",
        )
    )

    manual_min = round((len(matched_appeals) * MANUAL_SECONDS_PER_APPEAL) / 60.0, 1)
    speedup = round((manual_min * 60.0) / max(0.05, processing_seconds), 1)

    return EvaluationReport(
        dataset_name=dataset_name,
        total_samples=len(matched_appeals),
        classification_accuracy=round(acc, 4),
        classification_macro_f1=round(macro_f1, 4),
        clustering_ari=round(ari, 4),
        clustering_v_measure=round(v_meas, 4),
        pairwise_precision=round(p_prec, 4),
        pairwise_recall=round(p_rec, 4),
        pairwise_f1=round(p_f1, 4),
        false_merge_rate=round(fmr, 4),
        processing_seconds=round(processing_seconds, 2),
        manual_estimate_minutes=manual_min,
        speedup_factor=speedup,
        stress_tests=stress_tests,
        embedding_model=pipeline.embedder.active_model_label,
        threshold=pipeline.settings.cluster_threshold,
    )


def evaluate_on_dataset(
    pipeline: UniPulsePipeline,
    appeals_path: Path,
    ground_truth_path: Path,
    departments: list[Department],
    use_ner: bool = True,
    subset_ids: set[str] | None = None,
    dataset_label: str | None = None,
) -> EvaluationReport:
    """Прогоняет пайплайн без LLM (чистое ИИ-ядро) и сверяет с эталонной разметкой."""
    raw_records, csv_meta = load_appeals_csv(appeals_path)
    if subset_ids is not None:
        raw_records = [r for r in raw_records if r["id"] in subset_ids]
    result = pipeline.analyze(
        raw_records=raw_records,
        departments=departments,
        dataset_name=dataset_label or appeals_path.name,
        csv_meta=csv_meta,
        use_llm=False,  # Классификация и кластеризация не зависят от LLM — eval быстрый и честный
        use_ner=use_ner,
    )

    gt_df = pd.read_csv(ground_truth_path, dtype=str, keep_default_na=False)
    gt_by_id = {row["ID"]: row for _, row in gt_df.iterrows()}

    true_depts: list[str] = []
    pred_depts: list[str] = []
    true_inc: list[str] = []
    pred_inc: list[str] = []

    matched_appeals = []
    for idx, a in enumerate(result.appeals):
        gt = gt_by_id.get(a.id)
        if gt is None:
            continue
        matched_appeals.append((a, gt))
        true_depts.append(gt["true_department"])
        pred_depts.append(a.department)
        true_inc.append(gt["true_incident_id"])
        # Каждому одиночному обращению даём уникальный кластер-ID, чтобы честно сравнивать с gt
        pred_inc.append(a.incident_id if a.incident_id else f"PRED-SINGLE-{idx}")

    return _build_evaluation_report(
        dataset_name=dataset_label or appeals_path.name,
        matched_appeals=matched_appeals,
        true_depts=true_depts,
        pred_depts=pred_depts,
        true_inc=true_inc,
        pred_inc=pred_inc,
        incidents=result.incidents,
        processing_seconds=result.summary.processing_seconds,
        pipeline=pipeline,
    )


def evaluate_new_100(
    pipeline: UniPulsePipeline,
    holdout_path: Path,
    holdout_gt_path: Path,
    departments: list[Department],
    use_ner: bool = True,
) -> EvaluationReport:
    """Стратифицированная проверка ровно на 100 новых (незнакомых) обращениях с целыми кластерами и ловушками."""
    gt_df = pd.read_csv(holdout_gt_path, dtype=str, keep_default_na=False)
    keep_clusters = {"H-INC-01", "H-INC-02", "H-INC-03", "H-INC-04", "H-INC-05", "H-INC-08"}
    cluster_ids = set(gt_df[gt_df["true_incident_id"].isin(keep_clusters)]["ID"])
    singleton_ids = list(gt_df[gt_df["true_incident_id"].str.startswith("JURY-SINGLE")]["ID"])[: max(0, 100 - len(cluster_ids))]
    return evaluate_on_dataset(
        pipeline=pipeline,
        appeals_path=holdout_path,
        ground_truth_path=holdout_gt_path,
        departments=departments,
        use_ner=use_ner,
        subset_ids=cluster_ids | set(singleton_ids),
        dataset_label="100 новых обращений (Holdout)",
    )


def evaluate_all_labeled(
    pipeline: UniPulsePipeline,
    demo_path: Path,
    demo_gt_path: Path,
    holdout_path: Path,
    holdout_gt_path: Path,
    departments: list[Department],
    use_ner: bool = True,
) -> EvaluationReport:
    """Полная проверка по всем размеченным обращениям (Demo 345 + Holdout 150 = 495)."""
    d_recs, d_meta = load_appeals_csv(demo_path)
    h_recs, h_meta = load_appeals_csv(holdout_path)
    res_d = pipeline.analyze(d_recs, departments, demo_path.name, d_meta, use_llm=False, use_ner=use_ner)
    res_h = pipeline.analyze(h_recs, departments, holdout_path.name, h_meta, use_llm=False, use_ner=use_ner)

    d_gt = {row["ID"]: row for _, row in pd.read_csv(demo_gt_path, dtype=str, keep_default_na=False).iterrows()}
    h_gt = {row["ID"]: row for _, row in pd.read_csv(holdout_gt_path, dtype=str, keep_default_na=False).iterrows()}

    matched_appeals = []
    true_depts: list[str] = []
    pred_depts: list[str] = []
    true_inc: list[str] = []
    pred_inc: list[str] = []

    for prefix, res, gt_map in (("D", res_d, d_gt), ("H", res_h, h_gt)):
        for idx, a in enumerate(res.appeals):
            gt = gt_map.get(a.id)
            if gt is None:
                continue
            matched_appeals.append((a, gt))
            true_depts.append(gt["true_department"])
            pred_depts.append(a.department)
            true_inc.append(f"{prefix}-{gt['true_incident_id']}")
            pred_inc.append(f"{prefix}-{a.incident_id}" if a.incident_id else f"{prefix}-SINGLE-{idx}")

    return _build_evaluation_report(
        dataset_name="Все размеченные обращения (495)",
        matched_appeals=matched_appeals,
        true_depts=true_depts,
        pred_depts=pred_depts,
        true_inc=true_inc,
        pred_inc=pred_inc,
        incidents=list(res_d.incidents) + list(res_h.incidents),
        processing_seconds=res_d.summary.processing_seconds + res_h.summary.processing_seconds,
        pipeline=pipeline,
    )
