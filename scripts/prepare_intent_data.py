"""清洗意图数据并生成固定划分。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from medical_insurance.intent_data import prepare_intent_dataset  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="准备意图分类数据")
    parser.add_argument(
        "--raw",
        type=Path,
        default=Path("data/intents/raw/questions.csv"),
    )
    parser.add_argument(
        "--processed",
        type=Path,
        default=Path("data/intents/processed/questions.csv"),
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("artifacts/intent/dataset_summary.json"),
    )
    parser.add_argument("--random-state", type=int, default=42)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    summary = prepare_intent_dataset(
        args.raw,
        args.processed,
        args.report,
        random_state=args.random_state,
    )
    print(summary.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
