import pytest

from elstats import simulation as SIM


@pytest.fixture(autouse=True)
def quick_simulation(monkeypatch):
    """Site builds in tests simulate the next round with fewer runs."""
    monkeypatch.setattr(SIM, "RUNS", 500)
