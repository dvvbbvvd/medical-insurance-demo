from __future__ import annotations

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
    assert "当前没有完整可计算规则" in text
    assert "DEMO-A" not in text
    assert "DEMO-B" not in text


def test_streamlit_config_is_ready_for_public_deployment() -> None:
    config = Path(".streamlit/config.toml").read_text(encoding="utf-8")

    assert "headless = true" in config
    assert "gatherUsageStats = false" in config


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
