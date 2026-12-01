"""训练并发布课程演示意图分类模型。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from medical_insurance.model_training import run_training  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--processed",
        type=Path,
        default=ROOT / "data/intents/processed/questions.csv",
    )
    parser.add_argument(
        "--model",
        type=Path,
        default=ROOT / "models/intent_classifier.joblib",
    )
    parser.add_argument(
        "--artifacts",
        type=Path,
        default=ROOT / "artifacts/intent",
    )
    args = parser.parse_args()

    report = run_training(args.processed, args.model, args.artifacts)
    print(
        json.dumps(
            {
                "model_version": report.model_version,
                "selected_c": report.selected_c,
                "data_sha256": report.data_sha256,
                "validation": report.validation_metrics,
                "test": report.test_metrics,
                "keyword_baseline": report.keyword_baseline_metrics,
                "model_path": str(report.model_path),
                "artifact_dir": str(report.artifact_dir),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
