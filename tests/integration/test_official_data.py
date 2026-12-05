import json
from pathlib import Path

import pytest

from medical_insurance.policy_loader import load_policy_package

MUNICIPALITY_CODES = ("110000", "120000", "310000", "500000")
PROVINCE_CITY_CODES = (
    ("440000", "440100"),
    ("320000", "320100"),
    ("230000", "230100"),
    ("610000", "610100"),
    ("330000", "330100"),
)


@pytest.mark.parametrize("region_code", MUNICIPALITY_CODES)
def test_municipality_has_searchable_official_policy(region_code: str) -> None:
    package = load_policy_package("data/policies", "data/rules")
    documents = [
        document
        for document in package.documents
        if region_code in document.region_codes
    ]

    assert documents
    assert all(
        document.source_url.startswith(("https://", "http://"))
        for document in documents
    )
    assert all(document.source_status == "official_gov" for document in documents)
    assert all(document.source_checked_at is not None for document in documents)


def test_coverage_marks_every_municipality_as_computable_or_gapped() -> None:
    package = load_policy_package("data/policies", "data/rules")
    coverage = {
        item["region_code"]: item
        for item in json.loads(
            Path("data/catalog/coverage.json").read_text(encoding="utf-8")
        )["regions"]
    }

    for region_code in MUNICIPALITY_CODES:
        item = coverage[region_code]
        rules = [
            rule
            for rule in package.rules
            if rule.region_code == region_code
        ]
        gaps = [
            gap
            for gap in package.rule_gaps
            if gap.region_code == region_code
        ]

        assert item["status"] in {"computable", "gap"}
        if item["status"] == "computable":
            assert rules
            assert not gaps
            for rule in rules:
                supported = {
                    field
                    for evidence in rule.evidence
                    for field in evidence.supports
                }
                assert "deductible_fen" in supported
                assert any(
                    field.startswith("payment_tiers[")
                    for field in supported
                )
        else:
            assert gaps
            assert not rules
            assert item["rule_status"] == "gap"
            for gap in gaps:
                assert gap.policy_document_ids
                assert {
                    "insurance_type",
                    "person_category",
                    "hospital_level",
                    "deductible_fen",
                    "payment_tiers",
                    "annual_limit_fen",
                } <= set(gap.missing_fields)


def test_municipality_effective_dates_only_use_explicit_official_dates() -> None:
    package = load_policy_package("data/policies", "data/rules")
    documents = {
        document.region_code: document for document in package.documents
    }

    assert documents["120000"].effective_date_status == "verified"
    assert str(documents["120000"].effective_from) == "2023-01-01"
    assert str(documents["120000"].effective_to) == "None"
    for region_code in ("310000", "500000"):
        assert documents[region_code].effective_date_status == (
            "pending_verification"
        )
        assert documents[region_code].effective_from is None
        assert documents[region_code].effective_to is None


@pytest.mark.parametrize(
    ("province_code", "city_code"),
    PROVINCE_CITY_CODES,
)
def test_city_inherits_searchable_province_policy(
    province_code: str, city_code: str
) -> None:
    package = load_policy_package("data/policies", "data/rules")

    assert any(
        province_code in document.region_codes
        for document in package.documents
    )
    assert any(
        rule.region_code == city_code for rule in package.rules
    ) or any(gap.region_code == city_code for gap in package.rule_gaps)
