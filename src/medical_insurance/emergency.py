"""在当前会话内识别急危重症提示词。"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from medical_insurance.text_processing import normalize_text

EMERGENCY_GUIDANCE = "请立即拨打 120 或前往最近的急诊科"


class EmergencyRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1)
    all_terms: list[str] = Field(min_length=1)


class SpecialPopulationRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1)
    terms: list[str] = Field(min_length=1)


class EmergencyCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    guidance: Literal["请立即拨打 120 或前往最近的急诊科"]
    terms: list[str] = Field(min_length=1)
    rules: list[EmergencyRule] = Field(min_length=1)
    special_populations: list[SpecialPopulationRule] = Field(default_factory=list)


class EmergencySignal(BaseModel):
    """只保留匹配词和提示，不保留用户输入的病情原文。"""

    model_config = ConfigDict(extra="forbid")

    is_emergency: bool
    matched_terms: list[str] = Field(default_factory=list)
    special_populations: list[str] = Field(default_factory=list)
    guidance: str = ""


class EmergencyDetector:
    def __init__(self, catalog: EmergencyCatalog) -> None:
        self._catalog = catalog
        self._terms = sorted(
            (normalize_text(term) for term in catalog.terms),
            key=len,
            reverse=True,
        )

    @classmethod
    def from_file(cls, path: Path) -> EmergencyDetector:
        catalog = EmergencyCatalog.model_validate_json(
            Path(path).read_text(encoding="utf-8")
        )
        return cls(catalog)

    def detect(self, description: str) -> EmergencySignal:
        normalized = normalize_text(description)
        triggered = any(
            all(normalize_text(term) in normalized for term in rule.all_terms)
            for rule in self._catalog.rules
        )
        if not triggered:
            return EmergencySignal(is_emergency=False)

        matched_terms: list[str] = []
        for term in self._terms:
            if term and term in normalized and not any(
                term in existing for existing in matched_terms
            ):
                matched_terms.append(term)

        special_populations = [
            population.label
            for population in self._catalog.special_populations
            if any(normalize_text(term) in normalized for term in population.terms)
        ]
        return EmergencySignal(
            is_emergency=True,
            matched_terms=matched_terms,
            special_populations=special_populations,
            guidance=self._catalog.guidance,
        )


__all__ = [
    "EMERGENCY_GUIDANCE",
    "EmergencyCatalog",
    "EmergencyDetector",
    "EmergencySignal",
]
