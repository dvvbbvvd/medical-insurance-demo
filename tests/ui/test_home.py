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
    assert "异地就医政策检索与演示测算包" in visible_markdown
    assert "1.1.0" in visible_markdown
    assert "2026-11-30" in visible_markdown
    assert "DEMO-A" in visible_markdown
    assert "110000" in visible_markdown
    assert "330000" in visible_markdown
    assert "官方政策正文 + 虚构演示测算规则" in visible_markdown
    assert "北京、浙江" in visible_markdown


def test_money_is_formatted_without_floating_point_conversion() -> None:
    assert format_fen(0) == "¥0.00"
    assert format_fen(123_456) == "¥1,234.56"
    assert format_fen(-5) == "-¥0.05"


def test_policy_types_are_shown_in_chinese() -> None:
    assert policy_type_zh(PolicyType.filing) == "备案"
    assert policy_type_zh(PolicyType.emergency) == "急诊抢救"
