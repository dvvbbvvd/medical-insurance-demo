from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = PROJECT_ROOT / "tests" / "fixtures" / "policy_package"


def test_import_command_reports_coverage_and_check_date(tmp_path: Path) -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "scripts/import_policy_package.py",
            "--db",
            str(tmp_path / "fixture.db"),
            "--policies",
            str(FIXTURE_ROOT / "policies"),
            "--rules",
            str(FIXTURE_ROOT / "rules"),
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        check=False,
    )

    stdout = completed.stdout.decode("gbk")
    assert completed.returncode == 0, completed.stderr
    assert "官方文档：1 份" in stdout
    assert "地区：2 个" in stdout
    assert "完整规则：1 条" in stdout
    assert "规则缺口：1 个" in stdout
    assert "数据核验日期：2026-12-05" in stdout
