"""Provider configuration tests (offline: models are only CONSTRUCTED, never called)."""
import pytest

import agent.llm as llm_mod
import config
from agent.schemas import BatchSkills, BriefDraft, IntakeResult, SearchPlan
from run_cli import check_credentials
from tools.adzuna import search_jobs

SCHEMAS = (IntakeResult, SearchPlan, BatchSkills, BriefDraft)


@pytest.fixture
def provider(monkeypatch):
    def _set(name, **env):
        monkeypatch.setenv("LLM_PROVIDER", name)
        monkeypatch.delenv("LLM_MODEL", raising=False)
        for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY"):
            monkeypatch.delenv(k, raising=False)
        for k, v in env.items():
            monkeypatch.setenv(k, v)
    return _set


def _exercise(llm):
    """Every provider must support what the graph needs: tool binding + structured output."""
    assert llm.bind_tools([search_jobs]) is not None
    for schema in SCHEMAS:
        assert llm.with_structured_output(schema, **llm_mod.structured_kwargs(llm)) is not None


def test_gemini_provider(provider):
    provider("gemini", GOOGLE_API_KEY="test-google-key")
    llm = llm_mod.get_llm()
    assert type(llm).__name__ == "ChatGoogleGenerativeAI"
    assert llm.model.endswith(llm_mod.DEFAULT_MODELS["gemini"])
    _exercise(llm)


def test_gemini_aliases_and_model_override(provider):
    provider("google_genai", GOOGLE_API_KEY="k", LLM_MODEL="gemini-2.5-pro")
    assert config.llm_provider() == "gemini"
    assert llm_mod.get_llm().model.endswith("gemini-2.5-pro")


def test_anthropic_provider_still_works(provider):
    provider("anthropic", ANTHROPIC_API_KEY="test")
    llm = llm_mod.get_llm()
    assert type(llm).__name__ == "ChatAnthropic" and llm.model == llm_mod.DEFAULT_MODELS["anthropic"]
    assert llm_mod.structured_kwargs(llm) == {"method": "json_schema"}
    _exercise(llm)


def test_openai_provider_still_works(provider):
    pytest.importorskip("langchain_openai")
    provider("openai", OPENAI_API_KEY="test")
    llm = llm_mod.get_llm()
    assert type(llm).__name__ == "ChatOpenAI"
    _exercise(llm)


def test_unsupported_provider_has_clear_error(provider):
    provider("llama")
    with pytest.raises(RuntimeError, match="anthropic.*openai.*gemini"):
        llm_mod.get_llm()


def test_credential_check_names_the_right_key_per_provider(provider, monkeypatch):
    monkeypatch.setenv("ADZUNA_APP_ID", "x")
    monkeypatch.setenv("ADZUNA_APP_KEY", "y")
    for name, var in [("anthropic", "ANTHROPIC_API_KEY"), ("openai", "OPENAI_API_KEY"), ("gemini", "GOOGLE_API_KEY")]:
        provider(name)
        assert any(var in m for m in check_credentials()), name
        monkeypatch.setenv(var, "set")
        assert check_credentials() == [], name
    provider("nonsense")
    assert any("LLM_PROVIDER must be one of" in m for m in check_credentials())


def test_structured_kwargs_only_for_anthropic(provider):
    provider("gemini", GOOGLE_API_KEY="k")
    assert llm_mod.structured_kwargs(llm_mod.get_llm()) == {}   # Gemini default is already json_schema
