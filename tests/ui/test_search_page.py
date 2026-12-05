from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import medical_insurance.config as config
import medical_insurance.ui.runtime as runtime
from medical_insurance.models import PolicyType
from medical_insurance.policy_loader import load_policy_package
from medical_insurance.policy_repository import PolicyRepository
from medical_insurance.ui.formatting import policy_type_zh

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SEARCH_PAGE = PROJECT_ROOT / "pages" / "1_政策检索.py"
ORIGINAL_DB_PATH = runtime.DEFAULT_DB_PATH
ORIGINAL_MODEL_PATH = runtime.DEFAULT_MODEL_PATH


@pytest.fixture(autouse=True)
def _restore_shared_runtime_config() -> None:
    """防止页面路径覆盖影响同进程后续测试。"""

    config.DEFAULT_DB_PATH = ORIGINAL_DB_PATH
    config.DEFAULT_MODEL_PATH = ORIGINAL_MODEL_PATH
    runtime.DEFAULT_DB_PATH = ORIGINAL_DB_PATH
    runtime.DEFAULT_MODEL_PATH = ORIGINAL_MODEL_PATH
    yield
    config.DEFAULT_DB_PATH = ORIGINAL_DB_PATH
    config.DEFAULT_MODEL_PATH = ORIGINAL_MODEL_PATH
    runtime.DEFAULT_DB_PATH = ORIGINAL_DB_PATH
    runtime.DEFAULT_MODEL_PATH = ORIGINAL_MODEL_PATH


def _run_search_page_with_paths(
    *,
    db_path: Path,
    model_path: Path,
) -> AppTest:
    """在独立页面运行中替换数据库和模型路径。"""

    source = f"""
from pathlib import Path
import runpy

import medical_insurance.config as config
import medical_insurance.ui.runtime as runtime

db_path = Path({str(db_path)!r})
model_path = Path({str(model_path)!r})
config.DEFAULT_DB_PATH = db_path
config.DEFAULT_MODEL_PATH = model_path
runtime.DEFAULT_DB_PATH = db_path
runtime.DEFAULT_MODEL_PATH = model_path
runpy.run_path({str(SEARCH_PAGE)!r}, run_name="__main__")
"""
    return AppTest.from_string(source).run(timeout=10)


def _run_search_page_with_fixture_package(tmp_path: Path) -> AppTest:
    """导入真实的地区层级夹具，并启动独立的检索页。"""

    db_path = tmp_path / "guangdong-search.db"
    package = load_policy_package(
        PROJECT_ROOT / "tests" / "fixtures" / "policy_package" / "policies",
        PROJECT_ROOT / "tests" / "fixtures" / "policy_package" / "rules",
    )
    PolicyRepository(db_path).import_package(package)
    return _run_search_page_with_paths(
        db_path=db_path,
        model_path=tmp_path / "missing-model.joblib",
    )


def test_search_shows_pending_effective_date_without_crashing(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "pending-date-search.db"
    package = load_policy_package(
        PROJECT_ROOT / "tests" / "fixtures" / "policy_package" / "policies",
        PROJECT_ROOT / "tests" / "fixtures" / "policy_package" / "rules",
    )
    document = package.documents[0].model_copy(
        update={
            "effective_date_status": "pending_verification",
            "effective_from": None,
            "effective_to": None,
        }
    )
    PolicyRepository(db_path).import_package(
        package.model_copy(update={"documents": [document]})
    )

    app = _run_search_page_with_paths(
        db_path=db_path,
        model_path=tmp_path / "missing-model.joblib",
    )

    visible_text = "\n".join(
        [item.value for item in app.markdown]
        + [item.value for item in app.caption]
    )
    assert not app.exception
    assert "生效日期待核验" in visible_text


def test_guangdong_search_offers_guangzhou_and_policy_scope(
    tmp_path: Path,
) -> None:
    app = _run_search_page_with_fixture_package(tmp_path)
    app.selectbox("省级地区").select("广东省").run(timeout=10)

    visible_text = "".join(block.value for block in app.markdown)

    assert not app.exception
    assert any(option == "广东省" for option in app.selectbox("省级地区").options)
    assert any(
        option == "广州市"
        for option in app.selectbox("城市（可选）").options
    )
    assert "省级政策" in visible_text
    assert "城市政策" in visible_text
    assert "可测算" in visible_text
    assert "条件不足" in visible_text


def test_guangzhou_city_search_offers_calculation_button(
    tmp_path: Path,
) -> None:
    app = _run_search_page_with_fixture_package(tmp_path)
    app.selectbox("省级地区").select("广东省").run(timeout=10)
    app.selectbox("城市（可选）").select("广州市").run(timeout=10)

    assert not app.exception
    assert "带此政策去测算" in [button.label for button in app.button]


def test_province_only_search_has_no_calculation_button(
    tmp_path: Path,
) -> None:
    app = _run_search_page_with_fixture_package(tmp_path)
    app.selectbox("省级地区").select("广东省").run(timeout=10)

    assert not app.exception
    assert "带此政策去测算" not in [button.label for button in app.button]


def test_search_shows_intent_and_policy_detail() -> None:
    app = AppTest.from_file(SEARCH_PAGE).run(timeout=10)
    app.text_input(key="query").set_value("异地就医备案要准备什么")
    app.button(key="search").click().run(timeout=10)

    expander_labels = "\n".join(item.label for item in app.expander)
    visible_text = "\n".join(
        [item.value for item in app.markdown]
        + [item.value for item in app.caption]
    )

    assert not app.exception
    assert "识别过程" in expander_labels
    assert "关键词基线" in visible_text
    assert "模型证据" in visible_text
    assert "是否改变排序" in visible_text


def test_manual_policy_type_overrides_without_loading_missing_model(
    tmp_path: Path,
) -> None:
    app = _run_search_page_with_paths(
        db_path=PROJECT_ROOT / "data" / "demo.db",
        model_path=tmp_path / "missing-model.joblib",
    )
    app.text_input(key="query").set_value("异地就医备案要准备什么")
    app.selectbox(key="manual_policy_type").select("备案")
    app.button(key="search").click().run(timeout=10)

    visible_text = "\n".join(item.value for item in app.markdown)

    assert not app.exception
    assert "手动纠正" in visible_text
    assert "manual-v1" in visible_text


def test_empty_policy_library_shows_import_command_without_exception(
    tmp_path: Path,
) -> None:
    app = _run_search_page_with_paths(
        db_path=tmp_path / "empty.db",
        model_path=tmp_path / "unused-model.joblib",
    )
    warning_text = "\n".join(item.value for item in app.warning)
    code_text = "\n".join(item.value for item in app.code)

    assert not app.exception
    assert "当前政策库为空" in warning_text
    assert "import_policy_package.py" in code_text


def test_empty_query_lists_recent_policies_and_has_fixed_controls() -> None:
    app = AppTest.from_file(SEARCH_PAGE).run(timeout=10)

    visible_text = "\n".join(item.value for item in app.markdown)
    province_options = app.selectbox("省级地区").options
    city_options = app.selectbox("城市（可选）").options
    assert not app.exception
    assert app.text_input(key="query").value == ""
    assert app.selectbox("省级地区").value == "全部省份"
    assert app.selectbox("城市（可选）").value == "全部城市"
    assert "北京市" in province_options
    assert "浙江省" in province_options
    assert city_options == ["全部城市"]
    assert app.checkbox(key="include_general").value is True
    assert app.button(key="search").label == "搜索政策"
    assert "最近更新" in visible_text


@pytest.mark.parametrize(
    ("query", "title", "source_url"),
    [
        (
            "北京 异地就医备案",
            "北京市医疗保障局关于进一步做好基本医疗保险跨省异地就医直接结算工作的通知",
            "https://ybj.beijing.gov.cn/zwgk/2024zcwj/202406/t20240619_3720622.html",
        ),
        (
            "浙江 异地就医 直接结算",
            "浙江省医疗保障局 浙江省财政厅关于进一步深化基本医疗保险异地就医直接结算工作的通知",
            "https://ybj.zj.gov.cn/art/2022/11/30/art_1229225623_2449058.html",
        ),
    ],
)
def test_search_finds_official_real_region_policy(
    query: str,
    title: str,
    source_url: str,
) -> None:
    app = AppTest.from_file(SEARCH_PAGE).run(timeout=10)
    app.text_input(key="query").set_value(query)
    app.button(key="search").click().run(timeout=10)

    visible_text = "\n".join(
        [item.value for item in app.markdown]
        + [item.value for item in app.caption]
    )

    assert not app.exception
    assert title in visible_text
    assert "官方政策" in visible_text
    assert source_url in visible_text
    assert "当前仅提供官方政策检索，不提供真实金额测算" in visible_text


def test_default_search_has_no_calculation_button_or_amount_fields() -> None:
    app = AppTest.from_file(SEARCH_PAGE).run(timeout=10)
    button_labels = [item.label for item in app.button]

    assert not app.exception
    assert "带此政策去测算" not in button_labels
    assert not any("金额" in label or "比例" in label for label in button_labels)


def test_policy_type_mapping_is_stable_for_all_supported_types() -> None:
    assert {value: policy_type_zh(value) for value in PolicyType} == {
        PolicyType.filing: "备案",
        PolicyType.benefits: "待遇",
        PolicyType.settlement: "结算",
        PolicyType.directory: "目录",
        PolicyType.emergency: "急诊抢救",
    }


def test_environment_model_override_is_available_to_page_runtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    selected_model = tmp_path / "environment-model.joblib"
    monkeypatch.setenv("MEDICAL_INSURANCE_MODEL_PATH", str(selected_model))

    app = AppTest.from_file(SEARCH_PAGE).run(timeout=10)
    app.text_input(key="query").set_value("异地住院起付线是多少")
    app.button(key="search").click().run(timeout=10)

    visible_text = "\n".join(item.value for item in app.markdown)
    assert not app.exception
    assert "关键词回退" in visible_text


def test_question_outside_policy_types_is_shown_as_other() -> None:
    app = AppTest.from_file(SEARCH_PAGE).run(timeout=10)
    app.text_input(key="query").set_value("今天天气不错")
    app.button(key="search").click().run(timeout=10)

    visible_text = "\n".join(item.value for item in app.markdown)

    assert not app.exception
    assert "**系统识别：** 其他" in visible_text
