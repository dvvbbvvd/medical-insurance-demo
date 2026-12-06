from __future__ import annotations

import json
import re
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts.package_submission import SubmissionPackageError, package_submission

TITLE = "异地就医医保政策解读、检索与报销测算系统"


def test_readme_explains_history_and_rule_gap_boundaries() -> None:
    text = Path("README.md").read_text(encoding="utf-8")

    assert "MEDICAL_INSURANCE_HISTORY_MODE=session" in text
    assert "条件不足" in text
    assert "不代表最终结算结果" in text
    assert "14 份官方政策" in text
    assert "174 条真实住院规则" in text
    assert "8 条规则缺口" in text
    assert "北京、天津、上海、广州、杭州五城真实规则可计算" in text
    assert "重庆、南京、哈尔滨、西安及其他证据不足情形继续展示“条件不足”" in text
    assert "合法候选范围" in text
    assert "DEMO-A" not in text
    assert "DEMO-B" not in text


def test_streamlit_config_is_ready_for_public_deployment() -> None:
    config = Path(".streamlit/config.toml").read_text(encoding="utf-8")

    assert "headless = true" in config
    assert "gatherUsageStats = false" in config


def test_readme_explains_hospital_evidence_and_privacy() -> None:
    text = Path("README.md").read_text(encoding="utf-8")

    assert "20 条评价" in text
    assert "不提供诊断与治疗建议" in text
    assert "病情原文" in text
    assert "请立即拨打 120 或前往最近的急诊科" in text


def test_demo_script_heading_matches_case_count() -> None:
    text = Path("docs/demo-script.md").read_text(encoding="utf-8")

    case_count = len(re.findall(r"^### 案例", text, flags=re.MULTILINE))
    assert case_count == 5
    assert "## 现场可展示的五个案例" in text


def test_verification_checklist_names_all_nine_cities_with_evidence() -> None:
    text = Path("docs/data-verification.md").read_text(encoding="utf-8")

    for city in (
        "北京市",
        "天津市",
        "上海市",
        "重庆市",
        "广州市",
        "南京市",
        "哈尔滨市",
        "西安市",
        "杭州市",
    ):
        assert city in text

    for evidence_field in (
        "来源 URL",
        "发布机构",
        "标题",
        "核验日期",
        "核验人",
        "下次复核",
        "证据缺口",
    ):
        assert evidence_field in text


def test_verification_log_preserves_per_row_policy_dates() -> None:
    text = Path("docs/data-verification.md").read_text(encoding="utf-8")

    assert "医院资料统一核验日期" in text
    assert "政策与规则以各行注明的日期为准" in text


def test_each_city_explicitly_records_all_three_coverage_decisions() -> None:
    coverage = json.loads(
        Path("data/catalog/coverage.json").read_text(encoding="utf-8")
    )
    city_codes = {
        "110000",
        "120000",
        "310000",
        "500000",
        "440100",
        "320100",
        "230100",
        "610100",
        "330100",
    }
    by_code = {
        region["region_code"]: region for region in coverage["regions"]
    }

    assert city_codes <= by_code.keys()
    for city_code in city_codes:
        city = by_code[city_code]
        assert isinstance(city["policy_searchable"], bool)
        assert city["rule_status"] in {"computable", "gap", "policy_only"}
        assert city["hospital_status"] in {
            "recommendable",
            "gap",
            "missing",
        }


def test_public_documentation_contains_no_credentials_or_personal_email() -> None:
    public_docs = [
        "README.md",
        "docs/demo-script.md",
        "docs/course-checklist.md",
    ]
    credential_pattern = re.compile(
        r"(?i)\b(?:password|passwd|api[_-]?key|access[_-]?token|secret)\b"
        r"\s*[:=]\s*\S+"
    )
    email_pattern = re.compile(
        r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"
    )

    for relative_path in public_docs:
        text = Path(relative_path).read_text(encoding="utf-8")
        assert credential_pattern.search(text) is None
        assert email_pattern.search(text) is None


def make_submission_source(root: Path) -> Path:
    (root / "deliverables" / "research-report").mkdir(parents=True)
    (root / "deliverables" / "presentation").mkdir(parents=True)
    (root / "deliverables" / "research-report" / "研究报告.md").write_text(
        "# 研究报告\n\n课程演示。\n",
        encoding="utf-8",
    )
    (root / "deliverables" / "presentation" / "课程答辩.pptx").write_bytes(b"pptx")
    (root / "deliverables" / "presentation" / "答辩视频.mp4").write_bytes(b"mp4")
    (root / "src").mkdir()
    (root / "src" / "demo.py").write_text("print('ok')\n", encoding="utf-8")
    (root / "data").mkdir()
    (root / "data" / "questions.csv").write_text(
        "sample_id,question\n1,异地就医怎么备案\n",
        encoding="utf-8",
    )
    (root / ".git").mkdir()
    (root / ".git" / "config").write_text("private", encoding="utf-8")
    (root / ".venv").mkdir()
    (root / ".venv" / "pyvenv.cfg").write_text("private", encoding="utf-8")
    (root / "__pycache__").mkdir()
    (root / "__pycache__" / "demo.pyc").write_bytes(b"cache")
    (root / "demo.db").write_bytes(b"sqlite")
    (root / "run.log").write_text("temporary", encoding="utf-8")
    return root


def test_submission_package_has_required_files_and_excludes_rebuildables(
    tmp_path: Path,
) -> None:
    source = make_submission_source(tmp_path / "source")
    output = tmp_path / "output"

    archive = package_submission("第7组", TITLE, source, output)

    assert archive == output / f"第7组+{TITLE}+实验报告+数据+代码+PPT.zip"
    with ZipFile(archive) as package:
        names = set(package.namelist())
        assert f"第7组+{TITLE}/deliverables/research-report/研究报告.md" in names
        assert f"第7组+{TITLE}/deliverables/presentation/课程答辩.pptx" in names
        assert f"第7组+{TITLE}/deliverables/presentation/答辩视频.mp4" in names
        assert f"第7组+{TITLE}/src/demo.py" in names
        assert f"第7组+{TITLE}/提交清单.md" in names
        assert not any(
            marker in name
            for name in names
            for marker in ("/.git/", "/.venv/", "__pycache__")
        )
        assert not any(name.endswith(("demo.db", ".log")) for name in names)

        manifest = package.read(f"第7组+{TITLE}/提交清单.md").decode("utf-8")
        assert "研究报告" in manifest
        assert "课程答辩.pptx" in manifest
        assert "答辩视频.mp4" in manifest
        assert "演示政策" in manifest


@pytest.mark.parametrize("group", ["", "X", "第X组", "第七组", "7组", "第7组+"])
def test_submission_package_rejects_invalid_group(
    tmp_path: Path,
    group: str,
) -> None:
    source = make_submission_source(tmp_path / "source")

    with pytest.raises(SubmissionPackageError, match="组号"):
        package_submission(group, TITLE, source, tmp_path / "output")


@pytest.mark.parametrize(
    "relative_path",
    [
        "deliverables/research-report/研究报告.md",
        "deliverables/presentation/课程答辩.pptx",
        "deliverables/presentation/答辩视频.mp4",
    ],
)
def test_submission_package_rejects_missing_required_file(
    tmp_path: Path,
    relative_path: str,
) -> None:
    source = make_submission_source(tmp_path / "source")
    (source / relative_path).unlink()

    with pytest.raises(SubmissionPackageError, match="缺少必需文件"):
        package_submission("第7组", TITLE, source, tmp_path / "output")


@pytest.mark.parametrize(
    "private_text",
    [
        "联系人：张三，身份证 110101199001011234",
        "手机号 13800138000",
        "邮箱 student@example.com",
    ],
)
def test_submission_package_rejects_personal_information(
    tmp_path: Path,
    private_text: str,
) -> None:
    source = make_submission_source(tmp_path / "source")
    report = source / "deliverables" / "research-report" / "研究报告.md"
    report.write_text(private_text, encoding="utf-8")

    with pytest.raises(SubmissionPackageError, match="个人信息"):
        package_submission("第7组", TITLE, source, tmp_path / "output")
