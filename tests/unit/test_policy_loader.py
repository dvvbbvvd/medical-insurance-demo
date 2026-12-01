import json
import shutil
from pathlib import Path

import pytest

from medical_insurance.policy_loader import load_policy_package


def test_demo_package_loads_official_and_fictional_sources() -> None:
    package = load_policy_package(Path("data/policies"), Path("data/rules"))
    assert len(package.documents) >= 5
    assert len(package.rules) >= 3
    assert package.manifest.source_kind == "mixed"

    documents = {document.id: document for document in package.documents}
    beijing = documents["beijing-ybj-2022-41"]
    zhejiang = documents["zhejiang-ybj-2022-17"]

    assert beijing.region_code == "110000"
    assert beijing.source_url.startswith("https://ybj.beijing.gov.cn/")
    assert zhejiang.region_code == "330000"
    assert zhejiang.source_url.startswith("https://ybj.zj.gov.cn/")

    official_document_ids = {
        document.id
        for document in package.documents
        if not document.issuer.startswith("虚构演示")
    }
    assert official_document_ids == {beijing.id, zhejiang.id}
    assert not {
        rule.source_document_id for rule in package.rules
    } & official_document_ids


def test_rule_with_unknown_anchor_is_rejected(tmp_path: Path) -> None:
    policies = tmp_path / "policies"
    rules = tmp_path / "rules"
    shutil.copytree(Path("tests/fixtures/policy_package/policies"), policies)
    shutil.copytree(Path("tests/fixtures/policy_package/rules"), rules)
    broken = rules / "broken.json"
    broken.write_text(
        json.dumps(
            {
                "id": "broken-rule",
                "source_document_id": "demo-filing",
                "source_anchor": "missing-anchor",
                "insured_region_code": "DEMO-A",
                "treatment_region_code": "DEMO-B",
                "insurance_type": "employee",
                "person_category": "active_employee",
                "filing_type": "long_term",
                "hospital_level": "secondary",
                "deductible_fen": 50000,
                "reimbursement_rate": "0.7",
                "annual_cap_fen": None,
                "effective_from": "2026-01-01",
                "effective_to": None,
                "version": "1.0.0",
                "notes": "测试错误引用",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=r"broken\.json.*missing-anchor"):
        load_policy_package(policies, rules)


def test_mixed_package_requires_source_url_for_official_document(
    tmp_path: Path,
) -> None:
    policies = tmp_path / "policies"
    rules = tmp_path / "rules"
    shutil.copytree(Path("tests/fixtures/policy_package/policies"), policies)
    shutil.copytree(Path("tests/fixtures/policy_package/rules"), rules)

    metadata_path = policies / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["source_kind"] = "mixed"
    metadata_path.write_text(
        json.dumps(metadata, ensure_ascii=False),
        encoding="utf-8",
    )

    document_path = policies / "filing.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["issuer"] = "某地医疗保障局"
    document["source_url"] = ""
    document_path.write_text(
        json.dumps(document, ensure_ascii=False),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="必须提供 http\\(s\\) 官方来源链接"):
        load_policy_package(policies, rules)
