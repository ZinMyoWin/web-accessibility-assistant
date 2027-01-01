"""Rules for every backend test."""

import pytest


@pytest.fixture(autouse=True)
def no_clean_up_in_a_real_database(monkeypatch):
    """Starting the API changes unfinished scans in the database of DATABASE_URL.

    Some tests start the whole API. They must never reach a real database that
    happens to be configured on this computer.
    """
    monkeypatch.setattr("app.main.fail_interrupted_scans", lambda: None)
