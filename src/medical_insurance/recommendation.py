"""本地病情到科室的确定性映射。"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from medical_insurance.emergency import EmergencyDetector, EmergencySignal
from medical_insurance.hospitals import HospitalCatalog
from medical_insurance.models import (
    DesignationKind,
    HospitalEvidence,
    HospitalLevel,
    HospitalScore,
    ReviewScope,
)
from medical_insurance.text_processing import normalize_text


class DepartmentDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    code: str = Field(min_length=1)
    label: str = Field(min_length=1)
    terms: list[str] = Field(min_length=1)


class DepartmentCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    departments: list[DepartmentDefinition] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_department_codes(self) -> DepartmentCatalog:
        codes = [department.code for department in self.departments]
        if len(codes) != len(set(codes)):
            raise ValueError("科室代码必须唯一")
        return self


class DepartmentMapping(BaseModel):
    """不保留原始病情文本，避免后续误写日志或历史记录。"""

    model_config = ConfigDict(extra="forbid")

    status: Literal["mapped", "ambiguous", "unmapped"]
    codes: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    matched_terms: list[str] = Field(default_factory=list)


class DepartmentMapper:
    def __init__(self, catalog: DepartmentCatalog) -> None:
        self._departments = catalog.departments

    @classmethod
    def from_file(cls, path: Path) -> DepartmentMapper:
        catalog = DepartmentCatalog.model_validate_json(
            Path(path).read_text(encoding="utf-8")
        )
        return cls(catalog)

    def map(self, description: str) -> DepartmentMapping:
        normalized = normalize_text(description)
        codes: list[str] = []
        labels: list[str] = []
        matched_terms: list[str] = []

        for department in self._departments:
            department_terms = [
                term
                for term in department.terms
                if normalize_text(term) in normalized
            ]
            if not department_terms:
                continue
            codes.append(department.code)
            labels.append(department.label)
            matched_terms.extend(
                term
                for term in department_terms
                if term not in matched_terms
            )

        if len(codes) == 1:
            status: Literal["mapped", "ambiguous", "unmapped"] = "mapped"
        elif len(codes) > 1:
            status = "ambiguous"
        else:
            status = "unmapped"
        return DepartmentMapping(
            status=status,
            codes=codes,
            labels=labels,
            matched_terms=matched_terms,
        )

    def contains(self, department_code: str) -> bool:
        return any(
            department.code == department_code
            for department in self._departments
        )


class RecommendationConfig(BaseModel):
    """可在课程中解释和审计的固定评分参数。"""

    model_config = ConfigDict(extra="forbid")

    official_max_points: int = Field(ge=1)
    doctor_max_points: int = Field(ge=1)
    review_max_points: int = Field(ge=1)
    hospital_level_points: dict[HospitalLevel, int]
    specialty_points_by_designation: dict[DesignationKind, int]
    specialty_bonus_cap: int = Field(ge=0)
    doctor_title_points: dict[str, int]
    doctor_department_points: int = Field(ge=0)
    doctor_specialty_points: int = Field(ge=0)
    minimum_review_count: int = Field(ge=1)
    prior_weight: Decimal = Field(gt=Decimal("0"))
    prior_mean: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    review_half_life_days: int = Field(gt=0)
    review_max_age_days: int = Field(gt=0)
    doctor_evidence_max_age_days: int = Field(gt=0)
    allowed_platforms: list[str] = Field(min_length=1)

    @classmethod
    def from_file(cls, path: Path) -> RecommendationConfig:
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))

    @model_validator(mode="after")
    def validate_fixed_caps(self) -> RecommendationConfig:
        if (
            self.official_max_points,
            self.doctor_max_points,
            self.review_max_points,
        ) != (45, 30, 25):
            raise ValueError("三项评分上限必须固定为 45、30、25")
        expected_levels = {
            HospitalLevel.primary,
            HospitalLevel.secondary,
            HospitalLevel.tertiary,
        }
        if set(self.hospital_level_points) != expected_levels:
            raise ValueError("医院等级权重必须且只能包含一级、二级和三级")
        if any(points < 0 for points in self.hospital_level_points.values()):
            raise ValueError("医院等级权重不能为负")
        if set(self.specialty_points_by_designation) != set(DesignationKind):
            raise ValueError("科室独特优势权重必须且只能包含六类证据")
        if any(
            points < 0
            for points in self.specialty_points_by_designation.values()
        ):
            raise ValueError("科室独特优势权重不能为负")
        if any(points < 0 for points in self.doctor_title_points.values()):
            raise ValueError("医生职称权重不能为负")
        return self


def _score_official_evidence(
    hospital: HospitalEvidence,
    department_code: str,
    as_of: date,
    config: RecommendationConfig,
) -> tuple[int | None, list[str], list[str]]:
    if not (hospital.checked_at <= as_of <= hospital.next_review_at):
        return (
            None,
            ["医院公开资料不在当前核验有效期内，不计入官方资质分。"],
            [],
        )

    level_points = config.hospital_level_points[hospital.hospital_level]
    matching_specialties = [
        specialty
        for specialty in hospital.specialties
        if specialty.department_code == department_code
    ]
    specialty_points = min(
        sum(
            config.specialty_points_by_designation[item.designation]
            for item in matching_specialties
        ),
        config.specialty_bonus_cap,
    )
    points = min(
        level_points + specialty_points,
        config.official_max_points,
    )

    reasons = [
        f"医院等级为 {hospital.hospital_level.value}，计 {level_points} 分。"
    ]
    if matching_specialties:
        reasons.append(
            f"目标科室有 {len(matching_specialties)} 项科室独特优势证据，"
            f"计 {specialty_points} 分。"
        )
    evidence_ids = [source.source_id for source in hospital.grade_sources]
    evidence_ids.extend(
        specialty.source.source_id for specialty in matching_specialties
    )
    return points, reasons, evidence_ids


def _score_doctor_evidence(
    hospital: HospitalEvidence,
    department_code: str,
    symptom_terms: list[str],
    as_of: date,
    config: RecommendationConfig,
) -> tuple[int | None, list[str], list[str], bool]:
    if not (hospital.checked_at <= as_of <= hospital.next_review_at):
        return (
            None,
            ["医院公开资料已过期，医生资料不计入当前匹配分。"],
            [],
            False,
        )

    normalized_terms = [
        normalize_text(term) for term in symptom_terms if normalize_text(term)
    ]
    candidates: list[tuple[int, str]] = []
    symptom_direction_matched = False
    stale_count = 0
    for doctor in hospital.doctors:
        if doctor.department_code != department_code:
            continue
        latest_valid_date = doctor.source_checked_at + timedelta(
            days=config.doctor_evidence_max_age_days
        )
        if not (doctor.source_checked_at <= as_of <= latest_valid_date):
            stale_count += 1
            continue

        title_points = config.doctor_title_points.get(
            doctor.professional_title,
            0,
        )
        normalized_specialty = normalize_text(doctor.specialty)
        symptom_match = any(
            term in normalized_specialty for term in normalized_terms
        )
        symptom_direction_matched = symptom_direction_matched or symptom_match
        points = (
            title_points
            + config.doctor_department_points
            + (config.doctor_specialty_points if symptom_match else 0)
        )
        points = min(points, config.doctor_max_points)
        detail = (
            f"{doctor.name}（{doctor.professional_title}）与目标科室匹配，"
            f"专业方向{'命中' if symptom_match else '未命中'}病情词。"
        )
        candidates.append((points, f"{detail} 计 {points} 分。|{doctor.doctor_id}"))

    if not candidates:
        reason = "没有当前有效的目标科室医生公开资料，不计医生匹配分。"
        if stale_count:
            reason = "目标科室医生公开资料已超过核验有效期，不计医生匹配分。"
        return None, [reason], [], False

    best_points, best_detail = max(
        candidates,
        key=lambda candidate: (-candidate[0], candidate[1]),
    )
    reason, doctor_id = best_detail.rsplit("|", maxsplit=1)
    return best_points, [reason], [doctor_id], symptom_direction_matched


def _score_review_evidence(
    hospital: HospitalEvidence,
    department_code: str,
    as_of: date,
    config: RecommendationConfig,
) -> tuple[float | None, list[str], list[str]]:
    if not (hospital.checked_at <= as_of <= hospital.next_review_at):
        return (
            None,
            ["医院公开资料已过期，患者评价不计入当前评分。"],
            [],
        )

    usable_reviews = [
        review
        for review in hospital.reviews
        if review.platform in config.allowed_platforms
        and review.collected_at <= as_of
        and review.collected_at
        >= as_of - timedelta(days=config.review_max_age_days)
        and (
            review.scope is ReviewScope.hospital
            or review.department_code == department_code
        )
    ]
    usable_count = sum(review.review_count for review in usable_reviews)
    if usable_count < config.minimum_review_count:
        return (
            None,
            [
                f"可用评价共 {usable_count} 条，少于 {config.minimum_review_count} 条，"
                "标记为证据不足。"
            ],
            [],
        )

    weighted_count = Decimal("0")
    weighted_rating_sum = Decimal("0")
    for review in usable_reviews:
        age_days = Decimal((as_of - review.collected_at).days)
        half_life = Decimal(config.review_half_life_days)
        decay = Decimal("0.5") ** (age_days / half_life)
        sample = Decimal(review.review_count)
        normalized_rating = review.rating / review.rating_scale
        weighted_sample = sample * decay
        weighted_count += weighted_sample
        weighted_rating_sum += weighted_sample * normalized_rating

    weighted_rating = weighted_rating_sum / weighted_count
    adjusted_rating = (
        config.prior_weight * config.prior_mean
        + weighted_count * weighted_rating
    ) / (config.prior_weight + weighted_count)
    points = (
        adjusted_rating * Decimal(config.review_max_points)
    ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    reason = (
        f"可用评价 {usable_count} 条，按评分量程归一化并做时间衰减后，"
        f"计 {points} 分。"
    )
    evidence_ids = [
        f"review:{review.platform}:{review.scope.value}:"
        f"{review.department_code or 'hospital'}"
        for review in usable_reviews
    ]
    return float(points), [reason], evidence_ids


def score_hospital(
    hospital: HospitalEvidence,
    department_code: str,
    symptom_terms: list[str],
    as_of: date,
    config: RecommendationConfig,
) -> HospitalScore:
    official_points, official_reasons, official_ids = _score_official_evidence(
        hospital,
        department_code,
        as_of,
        config,
    )
    (
        doctor_points,
        doctor_reasons,
        doctor_ids,
        symptom_direction_matched,
    ) = _score_doctor_evidence(
        hospital,
        department_code,
        symptom_terms,
        as_of,
        config,
    )
    review_points, review_reasons, review_ids = _score_review_evidence(
        hospital,
        department_code,
        as_of,
        config,
    )

    if official_points is None or doctor_points is None:
        comparable = None
    elif review_points is None:
        comparable = round((official_points + doctor_points) / 75 * 100, 1)
    else:
        comparable = round(official_points + doctor_points + review_points, 1)

    normalized_terms = [
        normalize_text(term) for term in symptom_terms if normalize_text(term)
    ]
    matching_specialties = [
        specialty
        for specialty in hospital.specialties
        if specialty.department_code == department_code
    ]
    symptom_focus_matched = any(
        normalized_focus in normalized_term
        or normalized_term in normalized_focus
        for specialty in matching_specialties
        for focus in specialty.focus_terms
        if (normalized_focus := normalize_text(focus))
        for normalized_term in normalized_terms
    )
    if symptom_focus_matched:
        distinctive_match_level = "symptom"
    elif matching_specialties:
        distinctive_match_level = "department"
    elif symptom_direction_matched:
        distinctive_match_level = "doctor"
    else:
        distinctive_match_level = "none"

    return HospitalScore(
        distinctive_match_level=distinctive_match_level,
        official_points=official_points,
        doctor_points=doctor_points,
        review_points=review_points,
        total_or_comparable_points=comparable,
        official_status=(
            "sufficient" if official_points is not None else "insufficient"
        ),
        doctor_status=(
            "sufficient" if doctor_points is not None else "insufficient"
        ),
        review_status=(
            "sufficient" if review_points is not None else "insufficient"
        ),
        reasons=[*official_reasons, *doctor_reasons, *review_reasons],
        evidence_ids=[*official_ids, *doctor_ids, *review_ids],
    )


class RecommendationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    city_code: str = Field(pattern=r"^\d{6}$")
    description: str = Field(min_length=1)
    department_code: str | None = None
    show_emergency_hospitals: bool = False
    as_of: date = Field(default_factory=date.today)


class HospitalRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hospital: HospitalEvidence
    score: HospitalScore


class RecommendationResponse(BaseModel):
    """推荐响应不保留原始病情文本。"""

    model_config = ConfigDict(extra="forbid")

    status: Literal[
        "emergency_redirect",
        "department_required",
        "no_hospital_evidence",
        "ranked",
        "no_comparable_hospital",
        "same_city_fallback",
    ]
    emergency: EmergencySignal
    mapping: DepartmentMapping
    selected_department: str | None = None
    hospitals: list[HospitalRecommendation] = Field(default_factory=list)
    fallback_hospitals: list[HospitalEvidence] = Field(default_factory=list)
    emergency_hospitals: list[HospitalEvidence] = Field(default_factory=list)
    message: str


class HospitalRecommender:
    """在同一城市和科室范围内执行硬筛选与可解释排序。"""

    def __init__(
        self,
        catalog: HospitalCatalog,
        mapper: DepartmentMapper,
        emergency_detector: EmergencyDetector,
        config: RecommendationConfig,
    ) -> None:
        self._catalog = catalog
        self._mapper = mapper
        self._emergency_detector = emergency_detector
        self._config = config

    def recommend(self, request: RecommendationRequest) -> RecommendationResponse:
        mapping = self._mapper.map(request.description)
        emergency = self._emergency_detector.detect(request.description)
        city_hospitals = [
            hospital
            for hospital in self._catalog.for_city(request.city_code)
            if hospital.checked_at <= request.as_of <= hospital.next_review_at
        ]

        if emergency.is_emergency:
            emergency_hospitals = []
            if request.show_emergency_hospitals:
                emergency_hospitals = sorted(
                    (
                        hospital
                        for hospital in city_hospitals
                        if hospital.emergency_department
                    ),
                    key=lambda hospital: (
                        -{"tertiary": 3, "secondary": 2, "primary": 1}[
                            hospital.hospital_level.value
                        ],
                        hospital.name,
                        hospital.hospital_id,
                    ),
                )[:5]
            return RecommendationResponse(
                status="emergency_redirect",
                emergency=emergency,
                mapping=mapping,
                emergency_hospitals=emergency_hospitals,
                message=emergency.guidance,
            )

        if not city_hospitals:
            return RecommendationResponse(
                status="no_hospital_evidence",
                emergency=emergency,
                mapping=mapping,
                message="该城市暂无当前有效的已核验医院资料。",
            )

        department_code = request.department_code
        if department_code is not None:
            if not self._mapper.contains(department_code):
                return RecommendationResponse(
                    status="department_required",
                    emergency=emergency,
                    mapping=mapping,
                    message="请选择科室目录中的有效科室。",
                )
        elif mapping.status == "mapped":
            department_code = mapping.codes[0]
        else:
            return RecommendationResponse(
                status="department_required",
                emergency=emergency,
                mapping=mapping,
                message=(
                    "病情涉及多个科室，请先明确选择科室。"
                    if mapping.status == "ambiguous"
                    else "暂无法根据描述确定科室，请手动选择。"
                ),
            )

        matching_hospitals = [
            hospital
            for hospital in city_hospitals
            if self._has_current_matching_doctor(
                hospital,
                department_code,
                request.as_of,
            )
        ]
        if not matching_hospitals:
            fallback_hospitals = sorted(
                city_hospitals,
                key=lambda hospital: (
                    -{"tertiary": 3, "secondary": 2, "primary": 1}[
                        hospital.hospital_level.value
                    ],
                    hospital.name,
                    hospital.hospital_id,
                ),
            )[:2]
            return RecommendationResponse(
                status="same_city_fallback",
                emergency=emergency,
                mapping=mapping,
                selected_department=department_code,
                fallback_hospitals=fallback_hospitals,
                message="该科室的医生匹配尚未核验；以下仅列出同城已核验医院。",
            )

        ranked = []
        for hospital in matching_hospitals:
            score = score_hospital(
                hospital,
                department_code=department_code,
                symptom_terms=mapping.matched_terms,
                as_of=request.as_of,
                config=self._config,
            )
            if score.total_or_comparable_points is not None:
                ranked.append(HospitalRecommendation(hospital=hospital, score=score))

        if not ranked:
            return RecommendationResponse(
                status="no_comparable_hospital",
                emergency=emergency,
                mapping=mapping,
                selected_department=department_code,
                message="目标科室医院当前缺少可比较的官方或医生证据。",
            )

        ranked.sort(
            key=lambda item: (
                -{
                    "symptom": 3,
                    "department": 2,
                    "doctor": 1,
                    "none": 0,
                }[item.score.distinctive_match_level],
                -item.score.total_or_comparable_points,
                item.hospital.name,
                item.hospital.hospital_id,
            )
        )
        return RecommendationResponse(
            status="ranked",
            emergency=emergency,
            mapping=mapping,
            selected_department=department_code,
            hospitals=ranked[:5],
            message="以下为依据当前公开证据的候选医院，不提供诊断与治疗建议。",
        )

    def direct_department_coverage(
        self,
        city_code: str,
        department_codes: list[str],
        as_of: date,
    ) -> tuple[int, int]:
        city_hospitals = [
            hospital
            for hospital in self._catalog.for_city(city_code)
            if hospital.checked_at <= as_of <= hospital.next_review_at
        ]
        direct_count = sum(
            any(
                self._has_current_matching_doctor(
                    hospital,
                    department_code,
                    as_of,
                )
                for hospital in city_hospitals
            )
            for department_code in department_codes
        )
        return direct_count, len(department_codes)

    def _has_current_matching_doctor(
        self,
        hospital: HospitalEvidence,
        department_code: str,
        as_of: date,
    ) -> bool:
        latest_valid_age = timedelta(
            days=self._config.doctor_evidence_max_age_days
        )
        return any(
            doctor.department_code == department_code
            and doctor.source_checked_at <= as_of
            and as_of - doctor.source_checked_at <= latest_valid_age
            for doctor in hospital.doctors
        )


__all__ = [
    "DepartmentCatalog",
    "DepartmentDefinition",
    "DepartmentMapper",
    "DepartmentMapping",
    "HospitalRecommendation",
    "HospitalRecommender",
    "RecommendationConfig",
    "RecommendationRequest",
    "RecommendationResponse",
    "score_hospital",
]
