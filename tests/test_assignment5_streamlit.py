"""Streamlit session tests. Windows asyncio requires loopback for its self-pipe."""

from streamlit.testing.v1 import AppTest

from ribot.final_chat import REFUSAL
from ribot.preparedness import ROOT


def make_app():
    app = AppTest.from_file(str(ROOT / "app.py")).run()
    app.radio[0].set_value("Simulated FakeLLM (no model server)").run()
    assert not app.exception
    return app


def test_streamlit_grounding_calculator_and_reset():
    app = make_app()
    app.chat_input[0].set_value("Where should I place a generator?").run()
    assert not app.exception
    assert any("generator_safety.md:0" in field.value for field in app.text)
    app.chat_input[0].set_value("What is tomorrow's weather forecast?").run()
    assert any(field.value == REFUSAL for field in app.text)
    next(button for button in app.button if button.label == "Calculate").click().run()
    assert app.metric[0].value == "12 US gallons"
    assert len(app.session_state["bot"].logger.turns) == 4
    next(button for button in app.button if button.label == "Reset conversation").click().run()
    assert app.session_state["bot"].logger.turns == []
    assert app.session_state["evidence"] == {}


def test_streamlit_sessions_are_isolated():
    first = make_app()
    first.chat_input[0].set_value("What is tomorrow's weather forecast?").run()
    second = make_app()
    assert len(first.session_state["bot"].logger.turns) == 2
    assert second.session_state["bot"].logger.turns == []

