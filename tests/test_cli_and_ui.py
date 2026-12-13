import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from agent.graph import build_graph
from agent.schemas import MarketBrief
from run_cli import make_answer_fn, run_request
from tests.fakes import FakeLLM, make_results


def test_cli_run_with_scripted_answers_writes_three_files(install_api, tmp_path):
    install_api(make_results(60, title="Software Engineer"))
    logs = []
    run_request({"role": "Engineer", "location": "Texas"}, make_answer_fn(["Software Engineer", "Austin"]),
                        str(tmp_path), graph=build_graph(FakeLLM()), log=logs.append)
    assert any("Paused" in l for l in logs)
    assert (tmp_path / "brief.md").exists() and (tmp_path / "run_notes.md").exists()
    data = json.loads((tmp_path / "brief.json").read_text())
    MarketBrief(**data)
    notes = (tmp_path / "run_notes.md").read_text()
    assert "Which kind of engineer?" in notes and "Software Engineer" in notes


def test_streamlit_app_renders_without_credentials(monkeypatch):
    monkeypatch.setenv("ADZUNA_APP_ID", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py")).run(timeout=30)
    assert not at.exception
    assert any("Missing credentials" in e.value for e in at.error)
    assert at.title[0].value.startswith("🔎")


def test_streamlit_full_pause_and_resume_flow(install_api, monkeypatch):
    """Drives the real UI: submit ambiguous request -> questions appear -> answer -> brief appears."""
    import streamlit as st
    import agent.llm as llm_mod
    st.cache_resource.clear()
    install_api(make_results(60, title="Software Engineer"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(llm_mod, "get_llm", lambda: FakeLLM())

    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py")).run(timeout=30)
    at.text_input[0].set_value("Engineer")
    at.text_input[1].set_value("Texas")
    at.button[0].click()
    at.run(timeout=30)
    assert not at.exception, at.exception
    assert any("paused" in i.value for i in at.info)                       # the pause is shown
    labels = [t.label for t in at.text_input]
    assert "Which kind of engineer?" in labels and "Whole of Texas or one city?" in labels

    at.text_input[0].set_value("Software Engineer")
    at.text_input[1].set_value("Austin")
    at.button[0].click()
    at.run(timeout=30)
    assert not at.exception, at.exception
    assert any("Talent Market Brief: Software Engineer - Austin" in m.value for m in at.markdown)
    assert at.get("download_button")
