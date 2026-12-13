import pytest

import tools.adzuna as adzuna


@pytest.fixture(autouse=True)
def fake_env(monkeypatch):
    monkeypatch.setenv("ADZUNA_APP_ID", "test-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "test-key")
    monkeypatch.setattr(adzuna.time, "sleep", lambda s: None)   # no real waiting in retry tests


@pytest.fixture
def install_api(monkeypatch):
    """install_api(pool_or_callable, **kw) patches requests.get and returns the FakeAdzuna recorder."""
    from tests.fakes import FakeAdzuna

    def _install(pool, **kw):
        fake = FakeAdzuna(pool, **kw)
        monkeypatch.setattr(adzuna.requests, "get", fake)
        return fake
    return _install
