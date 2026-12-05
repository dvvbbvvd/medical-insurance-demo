"""把版本化政策 JSON 导入 SQLite 演示数据库。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from medical_insurance.config import DEFAULT_DB_PATH  # noqa: E402
from medical_insurance.policy_loader import load_policy_package  # noqa: E402
from medical_insurance.policy_repository import PolicyRepository  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="SQLite 数据库路径")
    parser.add_argument(
        "--policies",
        type=Path,
        default=PROJECT_ROOT / "data" / "policies",
        help="政策 JSON 目录",
    )
    parser.add_argument(
        "--rules",
        type=Path,
        default=PROJECT_ROOT / "data" / "rules",
        help="规则 JSON 目录",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    package = load_policy_package(args.policies, args.rules)
    repository = PolicyRepository(args.db)
    summary = repository.import_package(package)
    package_info = repository.get_package_info()

    print(f"政策包：{package_info.name}")
    print(f"版本：{package_info.version}")
    print(f"官方文档：{summary.document_count} 份")
    print(f"地区：{summary.region_count} 个")
    print(f"完整规则：{summary.rule_count} 条")
    print(f"规则缺口：{summary.rule_gap_count} 个")
    checked_at = (
        package.data_checked_at.isoformat()
        if package.data_checked_at is not None
        else "未提供"
    )
    print(f"数据核验日期：{checked_at}")
    print(f"数据库：{args.db.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
