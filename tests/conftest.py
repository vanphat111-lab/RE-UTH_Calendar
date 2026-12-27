import pytest


@pytest.fixture(autouse=True)
def isolate_background_jobs(monkeypatch: pytest.MonkeyPatch) -> None:
    # API fixtures use fake providers or a shared temporary DB. Scheduler tests opt in.
    monkeypatch.setenv("JOBS_ENABLED", "false")
