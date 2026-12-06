from pathlib import Path

from streamlit.testing.v1 import AppTest

from medical_insurance.models import PolicyType
from medical_insurance.ui.formatting import format_fen, policy_type_zh

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_home_shows_package_and_disclaimer() -> None:
    app = AppTest.from_file(PROJECT_ROOT / "app.py").run(timeout=10)
    visible_markdown = "\n".join(item.value for item in app.markdown)

    assert not app.exception
    assert "课程演示" in visible_markdown
    assert "异地就医医保政策检索与报销测算包" in visible_markdown
    assert "1.5.0" in visible_markdown
    assert "2026-12-06" in visible_markdown
    assert "14 个地区" in visible_markdown
    assert "数据核验日期" in visible_markdown
    assert "北京市" in visible_markdown
    assert "广东省" in visible_markdown
    assert "浙江省" in visible_markdown
    assert "已登记来源的官方政策正文" in visible_markdown
    assert "广州职工医保住院规则可计算" in visible_markdown
    assert "北京居民医保住院规则可计算" in visible_markdown
    assert "DEMO-A" not in visible_markdown


def test_home_has_four_function_entries() -> None:
    app = AppTest.from_file(PROJECT_ROOT / "app.py").run(timeout=10)
    visible = "\n".join(item.value for item in app.markdown)

    for label in ("政策检索", "报销测算", "医院推荐", "测算记录"):
        assert label in visible


def test_money_is_formatted_without_floating_point_conversion() -> None:
    assert format_fen(0) == "¥0.00"
    assert format_fen(123_456) == "¥1,234.56"
    assert format_fen(-5) == "-¥0.05"


def test_policy_types_are_shown_in_chinese() -> None:
    assert policy_type_zh(PolicyType.filing) == "备案"
    assert policy_type_zh(PolicyType.emergency) == "急诊抢救"
