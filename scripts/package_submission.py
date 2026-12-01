from __future__ import annotations

import argparse
import os
import re
import tempfile
from datetime import date
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

TITLE_PATTERN = re.compile(r"^[^<>:\"/\\|?*\x00-\x1f]+$")
GROUP_PATTERN = re.compile(r"^第[0-9]+组$")
REQUIRED_FILES = (
    Path("deliverables/research-report/研究报告.md"),
    Path("deliverables/presentation/课程答辩.pptx"),
    Path("deliverables/presentation/答辩视频.mp4"),
)
EXCLUDED_DIRECTORIES = frozenset(
    {
        ".git",
        ".venv",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".codex-build",
        ".codex-finalizer",
        ".superpowers",
        "node_modules",
    }
)
EXCLUDED_FILES = frozenset({".coverage", ".DS_Store"})
EXCLUDED_SUFFIXES = frozenset({".db", ".log", ".pyc", ".pyo", ".zip"})
TEXT_SUFFIXES = frozenset(
    {
        ".csv",
        ".json",
        ".md",
        ".py",
        ".toml",
        ".txt",
        ".yaml",
        ".yml",
    }
)
PRIVATE_PATTERNS = (
    (
        "身份证号",
        re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"),
    ),
    (
        "手机号",
        re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    ),
    (
        "邮箱",
        re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    ),
    (
        "姓名",
        re.compile(
            r"(?:联系人|真实姓名|姓名)\s*[:：]\s*"
            r"(?!\s*(?:待补|成员|姓名|学号|[A-D]\b))(?:[\u4e00-\u9fff·]{2,8})"
        ),
    ),
)


class SubmissionPackageError(ValueError):
    """提交包不满足课程要求时抛出的中文错误。"""


def _validate_metadata(group: str, title: str) -> None:
    if not GROUP_PATTERN.fullmatch(group):
        raise SubmissionPackageError(
            "组号必须使用“第<阿拉伯数字>组”的格式，且不能是占位值 X"
        )
    normalized_title = title.strip()
    if not normalized_title:
        raise SubmissionPackageError("项目标题不能为空")
    if not TITLE_PATTERN.fullmatch(normalized_title):
        raise SubmissionPackageError("项目标题包含 Windows 文件名不允许的字符")


def _is_excluded(relative_path: Path) -> bool:
    if any(part in EXCLUDED_DIRECTORIES for part in relative_path.parts[:-1]):
        return True
    if relative_path.name in EXCLUDED_FILES:
        return True
    return relative_path.suffix.lower() in EXCLUDED_SUFFIXES


def _iter_submission_files(source_root: Path) -> list[Path]:
    files: list[Path] = []
    for path in source_root.rglob("*"):
        relative_path = path.relative_to(source_root)
        if _is_excluded(relative_path):
            continue
        if path.is_file() and not path.is_symlink():
            files.append(path)
    return sorted(files, key=lambda path: path.as_posix())


def _scan_private_information(source_root: Path, files: list[Path]) -> None:
    for path in files:
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            relative_path = path.relative_to(source_root)
            raise SubmissionPackageError(
                f"无法检查文本文件编码：{relative_path.as_posix()}"
            ) from error
        for label, pattern in PRIVATE_PATTERNS:
            if pattern.search(text):
                relative_path = path.relative_to(source_root)
                raise SubmissionPackageError(
                    f"提交材料中发现可能的个人信息（{label}）："
                    f"{relative_path.as_posix()}。请改为匿名成员编号或待补占位。"
                )


def _build_manifest(group: str, title: str) -> str:
    return f"""# 课程提交清单

- 组号：{group}
- 项目：{title}
- 打包日期：{date.today().isoformat()}

## 必需材料

- [x] 研究报告：`deliverables/research-report/研究报告.md`
- [x] 答辩 PPT：`deliverables/presentation/课程答辩.pptx`
- [x] 代码：`app.py`、`pages/`、`src/`、`scripts/`
- [x] 数据：`data/intents/`、`data/policies/`、`data/rules/`
- [x] 实验产物：`artifacts/intent/`
- [x] 答辩视频：`deliverables/presentation/答辩视频.mp4`

## 提交前核对

- [ ] 已把组号、成员姓名、学号和实际分工补充完整。
- [ ] 已确认 PPT 与视频能够正常打开和播放。
- [ ] 已确认答辩视频按课程邮箱要求单独发送。
- [ ] 已确认压缩包内不含身份信息、虚拟环境、缓存或 `demo.db`。
- [ ] 已核对报告与 PPT 对虚构演示政策及实验指标的说明。

> 本项目中的政策、比例和金额均为课程演示数据，不代表医保部门正式核定。
"""


def package_submission(
    group: str,
    title: str,
    source_root: Path,
    output_dir: Path,
) -> Path:
    """校验课程材料并生成可提交的 ZIP 包。"""

    _validate_metadata(group, title)
    source_root = Path(source_root).resolve()
    output_dir = Path(output_dir).resolve()
    if not source_root.is_dir():
        raise SubmissionPackageError(f"源目录不存在：{source_root}")

    missing = [
        relative_path.as_posix()
        for relative_path in REQUIRED_FILES
        if not (source_root / relative_path).is_file()
    ]
    if missing:
        raise SubmissionPackageError("缺少必需文件：" + "、".join(missing))

    files = _iter_submission_files(source_root)
    _scan_private_information(source_root, files)

    output_dir.mkdir(parents=True, exist_ok=True)
    archive_name = f"{group}+{title.strip()}+实验报告+数据+代码+PPT.zip"
    archive_path = output_dir / archive_name
    package_prefix = f"{group}+{title.strip()}"
    manifest = _build_manifest(group, title.strip())

    temporary_handle = tempfile.NamedTemporaryFile(
        prefix=".submission-",
        suffix=".zip",
        dir=output_dir,
        delete=False,
    )
    temporary_path = Path(temporary_handle.name)
    temporary_handle.close()
    try:
        with ZipFile(temporary_path, "w", compression=ZIP_DEFLATED) as package:
            for path in files:
                relative_path = path.relative_to(source_root)
                package.write(path, f"{package_prefix}/{relative_path.as_posix()}")
            package.writestr(f"{package_prefix}/提交清单.md", manifest)
        os.replace(temporary_path, archive_path)
    finally:
        temporary_path.unlink(missing_ok=True)

    return archive_path


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="校验并打包课程提交材料")
    parser.add_argument("--group", required=True, help="实际组号，例如：第7组")
    parser.add_argument("--title", required=True, help="课程项目完整标题")
    parser.add_argument("--source", type=Path, default=Path("."), help="项目根目录")
    parser.add_argument("--output", type=Path, default=Path("deliverables"), help="输出目录")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    try:
        archive = package_submission(args.group, args.title, args.source, args.output)
    except SubmissionPackageError as error:
        print(f"打包失败：{error}")
        return 1
    print(f"提交包已生成：{archive}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
