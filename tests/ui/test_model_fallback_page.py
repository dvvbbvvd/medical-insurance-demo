from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from medical_insurance.ui import runtime

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SEARCH_PAGE = PROJECT_ROOT / "pages" / "1_政策检索.py"


@pytest.fixture(autouse=True)
def _clear_runtime_cache() -> None:
    runtime.get_runtime.clear()
    yield
    runtime.get_runtime.clear()


@pytest.fixture(params=["missing", "corrupt"])
def broken_model_path(
    request: pytest.FixtureRequest,
    tmp_path: Path,
) -> Path:
    path = tmp_path / f"{request.param}-model.joblib"
    if request.param == "corrupt":
        path.write_bytes(b"not a valid joblib model")
    return path


def test_model_failure_keeps_search_working(
    broken_model_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MEDICAL_INSURANCE_MODEL_PATH", str(broken_model_path))

    app = AppTest.from_file(SEARCH_PAGE).run(timeout=10)
    app.text_input(key="query").set_value("异地住院起付线是多少")
    app.button(key="search").click().run(timeout=10)

    visible_text = "\n".join(item.value for item in app.markdown)
    assert not app.exception
    assert "关键词回退" in visible_text
    assert "本次未使用模型" in visible_text
