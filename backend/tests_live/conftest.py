"""pytest hooks and fixtures for the live system tests. Rules and helpers: see live_helpers.py."""
import os
import sqlite3
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from live_helpers import (ENV_FILE, LIVE_DB, MAX_REAL_GENERATIONS, REAL_DB, RESULTS,  # noqa: E402
                          TEST_PASSWORD, LiveServer, db_count, scrub)


def pytest_collection_modifyitems(config, items):
    if os.getenv("RUN_LIVE_TESTS") == "1":
        return
    skip = pytest.mark.skip(reason="Live tests call the real Gemini API. Run on purpose with RUN_LIVE_TESTS=1.")
    for item in items:
        if "tests_live" in str(item.fspath):
            item.add_marker(skip)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    marker = item.get_closest_marker("tid")
    if marker and rep.when == "call":
        tid = marker.args[0]
        actual = RESULTS.get(tid, ["(no result recorded)", ""])[0]
        if rep.failed and actual == "(no result recorded)":
            actual = scrub(str(rep.longrepr).strip().splitlines()[-1])[:200]
        RESULTS[tid] = [actual, "Pass" if rep.passed else "Fail"]


def pytest_configure(config):
    config.addinivalue_line("markers", "tid(id): SYSTEM_TESTING.md test id")


def pytest_terminal_summary(terminalreporter):
    if not RESULTS:
        return
    tr = terminalreporter
    tr.section("Live system test results")
    tr.write_line("| Test ID | Actual result | Pass/Fail |")
    tr.write_line("| --- | --- | --- |")
    for tid, (actual, outcome) in RESULTS.items():
        tr.write_line(f"| {tid} | {scrub(str(actual))} | {outcome} |")


# --------------------------------------------------------------------------- fixtures
@pytest.fixture(scope="session", autouse=True)
def live_session():
    """Fresh live database, .env untouched check, generation budget check."""
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(LIVE_DB + suffix):
            os.remove(LIVE_DB + suffix)
    env_stat = os.stat(ENV_FILE) if os.path.exists(ENV_FILE) else None   # metadata only, never the content
    real_db_stat = os.stat(REAL_DB) if os.path.exists(REAL_DB) else None
    yield
    if env_stat:
        after = os.stat(ENV_FILE)
        assert (after.st_size, after.st_mtime) == (env_stat.st_size, env_stat.st_mtime), ".env was changed"
    if real_db_stat:
        after = os.stat(REAL_DB)
        assert (after.st_size, after.st_mtime) == (real_db_stat.st_size, real_db_stat.st_mtime), "learn_it.db was changed"
    if os.path.exists(LIVE_DB):
        total = db_count("generations")
        assert total <= MAX_REAL_GENERATIONS, f"{total} real generations recorded, budget is {MAX_REAL_GENERATIONS}"


@pytest.fixture(scope="session")
def server():
    """The normal test server (settings from .env, plus the separate database)."""
    srv = LiveServer()
    yield srv
    srv.stop()


@pytest.fixture(scope="session")
def budget():
    """Call budget.spend() right before any request that may start a real generation."""
    class Budget:
        used = 0

        def spend(self):
            if self.used >= MAX_REAL_GENERATIONS:
                pytest.fail(f"Generation budget of {MAX_REAL_GENERATIONS} reached; request not sent.")
            self.used += 1
    return Budget()


@pytest.fixture(scope="session")
def user(server):
    """One account used for every generation, so the daily count can be checked in one place."""
    email = f"live-{int(time.time())}@example.com"
    with server.client() as c:
        r = c.post("/auth/register", json={"email": email, "password": TEST_PASSWORD})
        assert r.status_code == 200, r.text
        token = r.json()["token"]
    con = sqlite3.connect(LIVE_DB)
    user_id = con.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()[0]
    con.close()
    return {"email": email, "token": token, "id": user_id,
            "headers": {"Authorization": f"Bearer {token}"}}


@pytest.fixture(scope="session")
def shared():
    """Values passed between ordered tests (for example the PT-1 pack for later checks)."""
    return {}
