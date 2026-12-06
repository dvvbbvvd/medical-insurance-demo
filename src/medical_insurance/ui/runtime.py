"""Streamlit 进程内共享的应用服务。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from medical_insurance.config import (
    DEFAULT_DB_PATH,
    DEFAULT_MODEL_PATH,
    DEFAULT_POLICIES_DIR,
    DEFAULT_RULES_DIR,
)
from medical_insurance.emergency import EmergencyDetector
from medical_insurance.hospitals import HospitalCatalog
from medical_insurance.intent_classifier import IntentClassifierService
from medical_insurance.policy_loader import load_policy_package
from medical_insurance.policy_repository import PolicyRepository
from medical_insurance.recommendation import (
    DepartmentMapper,
    HospitalRecommender,
    RecommendationConfig,
)
from medical_insurance.regions import RegionCatalog
from medical_insurance.search import PolicySearchService

# 仅部署默认数据库会按需导入；测试或运维显式替换路径时保留空库提示。
AUTO_BOOTSTRAP_DB_PATH = DEFAULT_DB_PATH


class RuntimeUnavailable(RuntimeError):
    """应用数据或服务无法初始化时显示的中文异常。"""


@dataclass(frozen=True, slots=True)
class ApplicationRuntime:
    """页面共享的仓库、检索、分类和医院推荐服务。"""

    repository: PolicyRepository
    search_service: PolicySearchService
    classifier: IntentClassifierService
    hospital_recommender: HospitalRecommender | None
    hospital_error: str | None


def bootstrap_policy_database(
    db_path: Path,
    policies_dir: Path,
    rules_dir: Path,
) -> None:
    """首次启动时用版本化 JSON 初始化空政策库。"""

    repository = PolicyRepository(db_path)
    package = load_policy_package(policies_dir, rules_dir)
    imported = repository.get_package_info()
    if imported is not None and imported.version == package.manifest.version:
        return
    repository.import_package(package)


def get_runtime() -> ApplicationRuntime:
    """为当前页面脚本运行创建本地数据访问与业务服务。"""

    catalog_dir = DEFAULT_POLICIES_DIR.parent / "catalog"
    try:
        if DEFAULT_DB_PATH == AUTO_BOOTSTRAP_DB_PATH:
            bootstrap_policy_database(
                DEFAULT_DB_PATH,
                DEFAULT_POLICIES_DIR,
                DEFAULT_RULES_DIR,
            )
        repository = PolicyRepository(DEFAULT_DB_PATH)
        regions = RegionCatalog.from_file(
            catalog_dir / "regions.json"
        )
        search_service = PolicySearchService(
            repository.list_search_units(),
            regions,
        )
        model_path = Path(
            os.environ.get("MEDICAL_INSURANCE_MODEL_PATH", DEFAULT_MODEL_PATH)
        )
        classifier = IntentClassifierService(model_path)
    except Exception as exc:
        raise RuntimeUnavailable(
            "应用数据或服务加载失败。请检查政策 JSON、数据库和项目依赖后重试。"
        ) from exc

    try:
        hospital_catalog = HospitalCatalog.from_directory(
            DEFAULT_POLICIES_DIR.parent / "hospitals",
            catalog_dir / "review_sources.json",
        )
        hospital_recommender = HospitalRecommender(
            catalog=hospital_catalog,
            mapper=DepartmentMapper.from_file(
                catalog_dir / "symptom_department_map.json"
            ),
            emergency_detector=EmergencyDetector.from_file(
                catalog_dir / "emergency_terms.json"
            ),
            config=RecommendationConfig.from_file(
                catalog_dir / "recommendation_weights.json"
            ),
        )
        hospital_error = None
    except Exception:
        hospital_recommender = None
        hospital_error = (
            "医院推荐资料加载失败，政策检索与报销测算仍可使用。"
            "请检查医院证据 JSON、科室映射和评分配置。"
        )

    return ApplicationRuntime(
        repository=repository,
        search_service=search_service,
        classifier=classifier,
        hospital_recommender=hospital_recommender,
        hospital_error=hospital_error,
    )
