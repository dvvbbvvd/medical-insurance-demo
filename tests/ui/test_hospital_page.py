from pathlib import Path

from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PAGE = PROJECT_ROOT / "pages" / "4_医院推荐.py"


def hospital_app() -> AppTest:
    app = AppTest.from_file(PAGE).run(timeout=10)
    assert not app.exception
    return app


def test_emergency_input_stops_before_ordinary_ranking() -> None:
    app = hospital_app()
    app.selectbox(key="city_code").select("北京市")
    app.text_area(key="condition_text").set_value("突然持续胸痛并且呼吸困难")
    app.button(key="recommend").click().run(timeout=10)

    visible = "\n".join(item.value for item in app.markdown)
    assert "请立即拨打 120 或前往最近的急诊科" in visible
    assert "当前可比得分" not in visible
    assert app.button(key="show_emergency_hospitals").label == "查看有急诊科的医院"


def test_evidence_card_opens_to_original_sources() -> None:
    app = hospital_app()
    app.selectbox(key="city_code").select("北京市")
    app.text_area(key="condition_text").set_value("最近胸闷心慌")
    app.button(key="recommend").click().run(timeout=10)

    visible = "\n".join(item.value for item in app.markdown)
    expanders = "\n".join(item.label for item in app.expander)
    assert "官方资质" in visible
    assert "医生匹配" in visible
    assert "患者评价" in visible
    assert "查看原始证据" in expanders
    assert "https://" in visible


def test_clear_button_removes_condition_from_session() -> None:
    app = hospital_app()
    app.text_area(key="condition_text").set_value("最近胸闷心慌")
    app.button(key="clear_condition").click().run(timeout=10)
    assert app.session_state["condition_text"] == ""


def test_changing_department_invalidates_previous_recommendation() -> None:
    app = hospital_app()
    app.selectbox(key="city_code").select("北京市")
    app.text_area(key="condition_text").set_value("最近胸闷心慌")
    app.button(key="recommend").click().run(timeout=10)

    app.selectbox(key="department_code").select("神经内科")
    app.run(timeout=10)

    visible = "\n".join(item.value for item in app.markdown)
    assert "使用说明" in visible
    assert "科室匹配：心血管内科" not in visible
    assert "recommendation_response" not in app.session_state
