"""Скрипт запуска честного бенчмарка UniPulse на demo и holdout датасетах."""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.config import DATA_DIR, load_config
from backend.app.csv_loader import load_appeals_csv, load_departments_csv
from backend.app.evaluator import evaluate_on_dataset
from backend.app.pipeline import UniPulsePipeline


def main() -> None:
    cfg = load_config()
    pipeline = UniPulsePipeline(cfg.llm)
    departments = load_departments_csv(DATA_DIR / "departments.csv")

    print("=" * 72)
    print("UniPulse AI Core Benchmark & Reliability Stress Tests")
    print(f"Embedding model: {cfg.llm.embedding_model} | Threshold: {cfg.llm.cluster_threshold}")
    print("=" * 72)

    for label, app_file, gt_file in [
        ("DEMO (345 appeals)", "appeals_demo.csv", "appeals_demo_gt.csv"),
        ("HOLDOUT (150 unseen appeals)", "appeals_holdout.csv", "appeals_holdout_gt.csv"),
    ]:
        report = evaluate_on_dataset(
            pipeline=pipeline,
            appeals_path=DATA_DIR / app_file,
            ground_truth_path=DATA_DIR / gt_file,
            departments=departments,
            use_ner=True,
        )
        print(f"\n--- {label} ---")
        print(f"Classification Accuracy : {report.classification_accuracy * 100:.2f}%")
        print(f"Classification Macro-F1 : {report.classification_macro_f1 * 100:.2f}%")
        print(f"Clustering ARI          : {report.clustering_ari * 100:.2f}%")
        print(f"Clustering V-measure    : {report.clustering_v_measure * 100:.2f}%")
        print(f"Pairwise Precision      : {report.pairwise_precision * 100:.2f}%")
        print(f"Pairwise Recall         : {report.pairwise_recall * 100:.2f}%")
        print(f"Pairwise F1             : {report.pairwise_f1 * 100:.2f}%")
        print(f"False Merge Rate        : {report.false_merge_rate * 100:.2f}%")
        print(
            f"Speed                   : {report.processing_seconds:.2f}s vs "
            f"{report.manual_estimate_minutes:.1f} min manual ({report.speedup_factor:.0f}x faster)"
        )
        for st in report.stress_tests:
            mark = "PASS" if st.passed else "FAIL"
            print(f"  [{mark}] {st.name}: {st.score * 100:.1f}% — {st.details}")

    # Проверка стресс-теста Smart CSV Loader на cp1251 + ';' + переименованных колонках
    cp_records, cp_meta = load_appeals_csv(DATA_DIR / "appeals_holdout_cp1251.csv")
    print("\n--- SMART CSV LOADER (Windows-1251, ';', renamed cols) ---")
    print(json.dumps(cp_meta, ensure_ascii=False, indent=2))
    assert len(cp_records) == 150, f"Expected 150 rows, got {len(cp_records)}"
    print("Smart CSV Loader test: PASS")


if __name__ == "__main__":
    main()
