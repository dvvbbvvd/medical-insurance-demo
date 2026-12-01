"""政策包 JSON 加载与引用完整性校验。"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, TypeAdapter, ValidationError

from medical_insurance.models import (
    PolicyDocument,
    PolicyPackage,
    PolicyPackageManifest,
    PolicyRule,
)

ModelT = TypeVar("ModelT", bound=BaseModel)


def _load_model(path: Path, model_type: type[ModelT]) -> ModelT:
    """加载单个 JSON 模型，并把校验错误定位到具体文件。"""

    try:
        return model_type.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError, ValueError) as exc:
        raise ValueError(f"{path.name}: {exc}") from exc


def _load_rules(path: Path) -> list[PolicyRule]:
    """加载规则对象或规则数组，文件内任一规则无效时拒绝整份文件。"""

    adapter = TypeAdapter(PolicyRule | list[PolicyRule])
    try:
        loaded = adapter.validate_json(path.read_text(encoding="utf-8"))
        return [loaded] if isinstance(loaded, PolicyRule) else loaded
    except (OSError, ValidationError, ValueError) as exc:
        raise ValueError(f"{path.name}: {exc}") from exc


def _validate_unique(
    values: list[str],
    *,
    label: str,
) -> None:
    duplicates = sorted(value for value, count in Counter(values).items() if count > 1)
    if duplicates:
        raise ValueError(f"{label}必须唯一，发现重复值：{', '.join(duplicates)}")


def _validate_policy_package(
    package: PolicyPackage,
    rule_files: dict[str, str] | None = None,
) -> None:
    """校验所有跨文件引用；错误中包含足够的追溯信息。"""

    rule_files = rule_files or {}
    manifest = package.manifest
    manifest_regions = set(manifest.regions)

    _validate_unique([document.id for document in package.documents], label="政策文档 ID")
    _validate_unique([rule.id for rule in package.rules], label="规则 ID")

    documents_by_id: dict[str, PolicyDocument] = {}
    for document in package.documents:
        documents_by_id[document.id] = document
        if document.region_code not in manifest_regions:
            raise ValueError(
                f"政策文档 {document.id} 的地域 {document.region_code} 未列在 manifest.regions"
            )

        section_anchors = {section.anchor for section in document.sections}
        _validate_unique([section.anchor for section in document.sections], label="段落 anchor")

        if document.interpretation is not None:
            points = [
                point
                for point_list in (
                    document.interpretation.applicable_conditions,
                    document.interpretation.filing_tips,
                    document.interpretation.benefit_points,
                    document.interpretation.cautions,
                )
                for point in point_list
            ]
            missing_points = sorted(
                {point.anchor for point in points if point.anchor not in section_anchors}
            )
            if missing_points:
                raise ValueError(
                    f"政策文档 {document.id} 的解读引用了不存在的 anchor："
                    f"{', '.join(missing_points)}"
                )

        is_fictional = document.issuer.startswith("虚构演示")
        if manifest.source_kind == "fictional_demo" and not is_fictional:
            raise ValueError(
                f"政策文档 {document.id} 属于虚构演示包，发布机构必须以“虚构演示”开头"
            )
        if manifest.source_kind == "official" and is_fictional:
            raise ValueError(
                f"政策文档 {document.id} 属于官方政策包，不能使用虚构演示发布机构"
            )
        if (
            manifest.source_kind in {"official", "mixed"}
            and not is_fictional
            and not document.source_url.startswith(("https://", "http://"))
        ):
            raise ValueError(
                f"政策文档 {document.id} 属于官方政策，必须提供 http(s) 官方来源链接"
            )

    for rule in package.rules:
        origin = rule_files.get(rule.id)
        context = f"{origin}: " if origin else ""

        if rule.insured_region_code not in manifest_regions:
            raise ValueError(
                f"{context}规则 {rule.id} 的参保地 {rule.insured_region_code} "
                "未列在 manifest.regions"
            )
        if rule.treatment_region_code not in manifest_regions:
            raise ValueError(
                f"{context}规则 {rule.id} 的就医地 {rule.treatment_region_code} "
                "未列在 manifest.regions"
            )

        document = documents_by_id.get(rule.source_document_id)
        if document is None:
            raise ValueError(
                f"{context}规则 {rule.id} 引用了不存在的政策文档 "
                f"{rule.source_document_id}"
            )

        anchors = {section.anchor for section in document.sections}
        if rule.source_anchor not in anchors:
            raise ValueError(
                f"{context}规则 {rule.id} 引用了不存在的 anchor "
                f"{rule.source_anchor}"
            )

        if rule.effective_from < document.effective_from:
            raise ValueError(f"{context}规则 {rule.id} 的生效日期早于来源政策")
        if (
            document.effective_to is not None
            and (
                rule.effective_to is None
                or rule.effective_to > document.effective_to
            )
        ):
            raise ValueError(f"{context}规则 {rule.id} 的失效日期晚于来源政策")


def validate_policy_package(package: PolicyPackage) -> None:
    """校验唯一 ID、地域、日期和文档/anchor 引用。"""

    _validate_policy_package(package)


def load_policy_package(policy_dir: Path, rules_dir: Path) -> PolicyPackage:
    """加载政策包；所有文件通过校验后才返回完整对象。"""

    policy_dir = Path(policy_dir)
    rules_dir = Path(rules_dir)
    metadata_path = policy_dir / "metadata.json"
    if not metadata_path.is_file():
        raise ValueError(f"缺少政策包元数据文件：{metadata_path}")
    if not rules_dir.is_dir():
        raise ValueError(f"规则目录不存在：{rules_dir}")

    manifest = _load_model(metadata_path, PolicyPackageManifest)
    policy_paths = sorted(
        path for path in policy_dir.glob("*.json") if path.name != metadata_path.name
    )
    rule_paths = sorted(rules_dir.glob("*.json"))
    if not policy_paths:
        raise ValueError(f"政策目录中没有政策 JSON：{policy_dir}")
    if not rule_paths:
        raise ValueError(f"规则目录中没有规则 JSON：{rules_dir}")

    documents = [_load_model(path, PolicyDocument) for path in policy_paths]
    rules: list[PolicyRule] = []
    rule_files: dict[str, str] = {}
    for path in rule_paths:
        loaded_rules = _load_rules(path)
        for rule in loaded_rules:
            previous = rule_files.get(rule.id)
            if previous is not None:
                raise ValueError(f"规则 ID {rule.id} 重复出现在 {previous} 和 {path.name}")
            rules.append(rule)
            rule_files[rule.id] = path.name

    package = PolicyPackage(manifest=manifest, documents=documents, rules=rules)
    _validate_policy_package(package, rule_files)
    return package
