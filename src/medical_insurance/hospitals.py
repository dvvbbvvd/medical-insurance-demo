"""医院、医生、重点专科和公开评价证据目录。"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field

from medical_insurance.models import HospitalEvidence, ReviewSourceConfig


class HospitalPackage(BaseModel):
    hospitals: list[HospitalEvidence] = Field(min_length=1)


class HospitalCatalog:
    """只读且经过完整性校验的医院证据目录。"""

    def __init__(self, hospitals: list[HospitalEvidence]) -> None:
        self._hospitals = sorted(
            hospitals,
            key=lambda hospital: (
                hospital.city_code,
                hospital.name,
                hospital.hospital_id,
            ),
        )
        hospital_ids = [hospital.hospital_id for hospital in self._hospitals]
        if len(hospital_ids) != len(set(hospital_ids)):
            raise ValueError("医院 ID 必须唯一")

        doctor_ids = [
            doctor.doctor_id
            for hospital in self._hospitals
            for doctor in hospital.doctors
        ]
        if len(doctor_ids) != len(set(doctor_ids)):
            raise ValueError("医生 ID 必须唯一")

    @classmethod
    def from_directory(
        cls,
        directory: Path,
        review_sources: Path,
    ) -> HospitalCatalog:
        directory = Path(directory)
        config = ReviewSourceConfig.model_validate_json(
            Path(review_sources).read_text(encoding="utf-8")
        )
        paths = sorted(directory.glob("*.json"))
        if not paths:
            raise ValueError("医院证据目录中没有 JSON 文件")

        hospitals: list[HospitalEvidence] = []
        for path in paths:
            if len(path.stem) != 6 or not path.stem.isdigit():
                raise ValueError(f"医院证据文件名必须是六位城市代码：{path.name}")
            package = HospitalPackage.model_validate_json(
                path.read_text(encoding="utf-8")
            )
            for hospital in package.hospitals:
                if hospital.city_code != path.stem:
                    raise ValueError(
                        f"医院城市代码与文件名不一致：{hospital.hospital_id}"
                    )
                for review in hospital.reviews:
                    if review.platform not in config.allowed_platforms:
                        raise ValueError(
                            f"评价平台不在白名单：{review.platform}"
                        )
                hospitals.append(hospital)
        return cls(hospitals)

    def all(self) -> list[HospitalEvidence]:
        return list(self._hospitals)

    def get(self, hospital_id: str) -> HospitalEvidence:
        for hospital in self._hospitals:
            if hospital.hospital_id == hospital_id:
                return hospital
        raise KeyError(f"未收录医院：{hospital_id}")

    def for_city(self, city_code: str) -> list[HospitalEvidence]:
        return [
            hospital
            for hospital in self._hospitals
            if hospital.city_code == city_code
        ]


__all__ = ["HospitalCatalog", "HospitalPackage"]
