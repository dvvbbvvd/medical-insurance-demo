"""基于 BM25 的政策段落检索与可解释过滤。"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from pydantic import BaseModel, ConfigDict, Field
from rank_bm25 import BM25Okapi

from medical_insurance.models import (
    IntentPrediction,
    PolicyType,
    RegionRole,
    SearchUnit,
)
from medical_insurance.regions import RegionCatalog
from medical_insurance.text_processing import tokenize


class SearchResult(BaseModel):
    """一条可追溯到政策段落的检索结果。"""

    model_config = ConfigDict(extra="forbid")

    unit: SearchUnit
    score: float
    base_score: float
    matched_terms: list[str] = Field(default_factory=list)
    region_labels: list[str] = Field(default_factory=list)
    excerpt: str
    is_expired: bool
    type_boosted: bool = False
    intent_method: str = "none"
    intent_likely_changed_order: bool = False

    @property
    def document_id(self) -> str:
        return self.unit.document_id

    @property
    def policy_type(self) -> PolicyType:
        return self.unit.policy_type

    @property
    def anchor(self) -> str:
        return self.unit.anchor


class PolicySearchService:
    """在内存政策段落上执行硬过滤、BM25 排序和解释。"""

    def __init__(
        self,
        units: Sequence[SearchUnit],
        regions: RegionCatalog | None = None,
    ) -> None:
        self._units = list(units)
        self._regions = regions
        self._field_tokens = [
            tokenize(
                " ".join(
                    [
                        unit.document_title,
                        unit.heading,
                        unit.text,
                        *unit.tags,
                    ]
                )
            )
            for unit in self._units
        ]
        self._bm25 = (
            BM25Okapi(self._field_tokens)
            if self._field_tokens and any(self._field_tokens)
            else None
        )

    def search(
        self,
        query: str,
        insured_region_code: str | None = None,
        treatment_region_code: str | None = None,
        manual_policy_type: PolicyType | None = None,
        intent_preference: IntentPrediction | None = None,
        include_general: bool = True,
        published_from: date | None = None,
        published_to: date | None = None,
        as_of: date | None = None,
        limit: int = 10,
    ) -> list[SearchResult]:
        """按地区与元数据硬过滤后返回可解释的检索结果。"""

        effective_as_of = as_of or date.today()
        query_tokens = tokenize(query)
        query_term_set = set(query_tokens)

        candidates = [
            (index, unit)
            for index, unit in enumerate(self._units)
            if self._passes_filters(
                unit,
                insured_region_code=insured_region_code,
                treatment_region_code=treatment_region_code,
                regions=self._regions,
                manual_policy_type=manual_policy_type,
                include_general=include_general,
                published_from=published_from,
                published_to=published_to,
            )
        ]

        if not query_tokens:
            return [
                self._make_result(
                    unit,
                    score=0.0,
                    matched_terms=[],
                    as_of=effective_as_of,
                )
                for _, unit in sorted(
                    candidates,
                    key=lambda item: (
                        -item[1].published_at.toordinal(),
                        item[1].document_title,
                        item[1].anchor,
                    ),
                )[: max(limit, 0)]
            ]

        if self._bm25 is None:
            return []

        bm25_scores = self._bm25.get_scores(query_tokens)
        ranked: list[tuple[float, int, SearchUnit, list[str]]] = []
        for index, unit in candidates:
            field_tokens = self._field_tokens[index]
            matched_terms = sorted(query_term_set.intersection(field_tokens))
            if not matched_terms:
                continue

            title_terms = set(tokenize(unit.document_title))
            tag_terms = set(tokenize(" ".join(unit.tags)))
            title_hits = len(query_term_set.intersection(title_terms))
            tag_hits = len(query_term_set.intersection(tag_terms))
            score = float(bm25_scores[index]) + title_hits * 0.5 + tag_hits * 0.75
            if score <= 0:
                continue
            ranked.append((score, index, unit, matched_terms))

        ranked.sort(
            key=lambda item: (
                -item[0],
                -item[2].published_at.toordinal(),
                item[2].document_title,
                item[2].anchor,
            )
        )
        baseline_order = [
            (unit.document_id, unit.anchor) for _score, _index, unit, _terms in ranked
        ]
        boost_active = (
            intent_preference is not None
            and manual_policy_type is None
            and intent_preference.method == "model"
            and intent_preference.confidence >= 0.55
            and intent_preference.intent.value != "other"
        )
        boosted_ranked = [
            (
                score * 1.15
                if boost_active
                and unit.policy_type.value == intent_preference.intent.value
                else score,
                index,
                unit,
                matched_terms,
                score,
                boost_active
                and unit.policy_type.value == intent_preference.intent.value,
            )
            for score, index, unit, matched_terms in ranked
        ]
        boosted_ranked.sort(
            key=lambda item: (
                -item[0],
                -item[2].published_at.toordinal(),
                item[2].document_title,
                item[2].anchor,
            )
        )
        final_order = [
            (unit.document_id, unit.anchor)
            for _score, _index, unit, _terms, _base_score, _boosted in boosted_ranked
        ]
        changed_order = len(final_order) > 1 and final_order != baseline_order
        return [
            self._make_result(
                unit,
                score=score,
                base_score=base_score,
                matched_terms=matched_terms,
                as_of=effective_as_of,
                type_boosted=type_boosted,
                intent_method="model" if boost_active else "none",
                intent_likely_changed_order=changed_order,
            )
            for (
                score,
                _,
                unit,
                matched_terms,
                base_score,
                type_boosted,
            ) in boosted_ranked[: max(limit, 0)]
        ]

    @staticmethod
    def _passes_filters(
        unit: SearchUnit,
        *,
        insured_region_code: str | None,
        treatment_region_code: str | None,
        regions: RegionCatalog | None,
        manual_policy_type: PolicyType | None,
        include_general: bool,
        published_from: date | None,
        published_to: date | None,
    ) -> bool:
        if manual_policy_type is not None and unit.policy_type != manual_policy_type:
            return False
        if published_from is not None and unit.published_at < published_from:
            return False
        if published_to is not None and unit.published_at > published_to:
            return False

        if insured_region_code is None and treatment_region_code is None:
            return include_general or unit.region_role != RegionRole.general
        if unit.region_role == RegionRole.general:
            return include_general

        insured_codes = PolicySearchService._selected_codes(
            insured_region_code,
            regions,
        )
        treatment_codes = PolicySearchService._selected_codes(
            treatment_region_code,
            regions,
        )
        insured_match = (
            bool(insured_codes.intersection(unit.region_codes))
            and unit.region_role in {RegionRole.insured, RegionRole.both}
        )
        treatment_match = (
            bool(treatment_codes.intersection(unit.region_codes))
            and unit.region_role in {RegionRole.treatment, RegionRole.both}
        )
        return insured_match or treatment_match

    @staticmethod
    def _selected_codes(
        selected_code: str | None,
        regions: RegionCatalog | None,
    ) -> set[str]:
        if selected_code is None:
            return set()
        if regions is None:
            return {selected_code}
        return set(regions.search_codes(selected_code))

    @classmethod
    def _make_result(
        cls,
        unit: SearchUnit,
        *,
        score: float,
        base_score: float | None = None,
        matched_terms: list[str],
        as_of: date,
        type_boosted: bool = False,
        intent_method: str = "none",
        intent_likely_changed_order: bool = False,
    ) -> SearchResult:
        return SearchResult(
            unit=unit,
            score=round(score, 6),
            base_score=round(score if base_score is None else base_score, 6),
            matched_terms=matched_terms,
            region_labels=cls._region_labels(unit.region_role),
            excerpt=cls._excerpt(unit.text),
            is_expired=unit.effective_to is not None and unit.effective_to < as_of,
            type_boosted=type_boosted,
            intent_method=intent_method,
            intent_likely_changed_order=intent_likely_changed_order,
        )

    @staticmethod
    def _region_labels(role: RegionRole) -> list[str]:
        labels = {
            RegionRole.insured: ["参保地政策"],
            RegionRole.treatment: ["就医地政策"],
            RegionRole.both: ["参保地政策", "就医地政策"],
            RegionRole.general: ["通用政策"],
        }
        return labels[role]

    @staticmethod
    def _excerpt(text: str) -> str:
        return text if len(text) <= 160 else f"{text[:157]}..."
