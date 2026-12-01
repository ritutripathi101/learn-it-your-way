"""Automated system, release and performance tests from SYSTEM_TESTING.md, run against the real app.

Covered here: ST-11, ST-13, RT-4, RT-6, RT-7, RT-11, RT-12, RT-13, RT-14, RT-15, RT-18, RT-19,
RT-23, RT-24, PT-1 to PT-4. All other tests in SYSTEM_TESTING.md are done by hand.

Run on purpose only (from backend/):  RUN_LIVE_TESTS=1 python -m pytest tests_live -v
Tests run in file order: no-AI checks first, then the 3 real generations (PT-1 to PT-3), then the
cached ones (PT-4, RT-11), then the tests that need a server with different settings.

Real Gemini generations: PT-1, PT-2, PT-3. RT-18 never reaches Google (black-hole proxy) and RT-19
is refused by Google (unknown model), but both are still counted against the budget to be safe.
"""
import time

import pytest

from live_helpers import (FILES, MAX_REAL_GENERATIONS, TEST_PASSWORD, BlackHoleProxy, LiveServer, db_count,
                          file_bytes, record)


def upload(client, headers, key, *, cards=None, quiz=None, visual=True, endpoint="/study/generate"):
    """Send a file the same way the frontend does (multipart form). Returns (response, seconds)."""
    data = {"visual": "true" if visual else "false"}
    if cards is not None:
        data["card_count"] = str(cards)
    if quiz is not None:
        data["quiz_count"] = str(quiz)
    files = {"file": (FILES[key], file_bytes(key))}
    start = time.perf_counter()
    r = client.post(endpoint, data=data, files=files, headers=headers)
    return r, time.perf_counter() - start


def detail(r):
    try:
        return r.json().get("detail", "")
    except ValueError:
        return r.text[:200]


def check_rejected(server, user, test_id, key, status, message, *, visual=True, starts_with=False):
    """A rejected upload: exact status and message, no generation counted, server still up."""
    before = db_count("generations")
    with server.client() as c:
        r, secs = upload(c, user["headers"], key, cards=15, quiz=10, visual=visual)
    got = detail(r)
    record(test_id, f'{r.status_code} "{got}" ({secs:.1f} s; generations {before}->{db_count("generations")})')
    assert r.status_code == status
    assert got.startswith(message) if starts_with else got == message
    assert db_count("generations") == before, "a rejected file must not use the AI"
    assert server.alive() and server.health()["status"] == "ok", "server crashed"


# =========================================================================== 1. rejected files (no AI)
@pytest.mark.tid("ST-11")
def test_st11_docx_rejected(server, user):
    """Upload F7 (.docx). Covers FR-7, US-2."""
    check_rejected(server, user, "ST-11", "F7", 415,
                   "Unsupported file type. Upload a PDF or PowerPoint (.pptx) file.")


@pytest.mark.tid("RT-4")
def test_rt4_over_20mb_rejected(server, user):
    """Upload F6 (21.7 MB). Covers FR-7, NFR-3."""
    check_rejected(server, user, "RT-4", "F6", 413,
                   "This file is larger than 20 MB. Choose a smaller lecture file.")


@pytest.mark.tid("RT-6")
def test_rt6_empty_file_rejected(server, user):
    """Upload F9 (0 bytes). Covers FR-7."""
    check_rejected(server, user, "RT-6", "F9", 400, "The selected file is empty.")


@pytest.mark.tid("RT-7")
def test_rt7_scanned_pdf_visual_off(server, user):
    """Upload F8 (scanned PDF) with 'Read equations and diagrams' off. Covers DR-2."""
    check_rejected(server, user, "RT-7", "F8", 422, "No readable text was found", visual=False, starts_with=True)


@pytest.mark.tid("RT-23")
def test_rt23_over_400_pages_rejected(server, user):
    """Upload F10 (728 pages), then F10 (803 pages). Covers NFR-3."""
    results = []
    before = db_count("generations")
    with server.client() as c:
        for key, pages in (("F10a", 728), ("F10b", 803)):
            r, secs = upload(c, user["headers"], key, cards=15, quiz=10)
            results.append((key, pages, r.status_code, detail(r), secs))
    record("RT-23", "; ".join(f'{p} pages: {s} "{d}" ({t:.1f} s)' for _, p, s, d, t in results)
           + f"; generations {before}->{db_count('generations')}")
    for _key, pages, status, msg, _secs in results:
        assert status == 413
        assert msg == f"This PDF has {pages} pages. The limit is 400; split it into parts."
    assert db_count("generations") == before, "no AI use"
    assert server.alive()


@pytest.mark.tid("RT-24")
def test_rt24_blank_page_visual_off(server, user):
    """Upload F11 (blank one-page PDF) with 'Read equations and diagrams' off. Covers DR-2."""
    check_rejected(server, user, "RT-24", "F11", 422, "No readable text was found", visual=False, starts_with=True)


# =========================================================================== 2. accounts
@pytest.mark.tid("RT-12")
def test_rt12_duplicate_email(server, user):
    """Register with an email that already exists (different capitalisation). Covers FR-8."""
    with server.client() as c:
        r = c.post("/auth/register", json={"email": user["email"].upper(), "password": "Another-password-2"})
    record("RT-12", f'{r.status_code} "{detail(r)}"')
    assert r.status_code == 409
    assert detail(r) == "An account with this email already exists. Sign in instead."


@pytest.mark.tid("RT-13")
def test_rt13_wrong_password(server, user):
    """Sign in with a wrong password. Covers FR-8."""
    with server.client() as c:
        r = c.post("/auth/login", json={"email": user["email"], "password": "Wrong-password-9"})
    record("RT-13", f'{r.status_code} "{detail(r)}"')
    assert r.status_code == 401
    assert detail(r) == "Incorrect password. Try again."


@pytest.mark.tid("RT-14")
def test_rt14_unknown_email(server, user):
    """Sign in with an email that has no account. Covers FR-8."""
    with server.client() as c:
        r = c.post("/auth/login", json={"email": "nobody-here-live@example.com", "password": TEST_PASSWORD})
    record("RT-14", f'{r.status_code} "{detail(r)}"')
    assert r.status_code == 404
    assert detail(r) == "No account found for this email. Create an account first."


# =========================================================================== 3. performance (real Gemini)
def timed_generation(server, user, budget, shared, test_id, key, cards, quiz, *, expect_cached):
    before = db_count("generations", "user_id = ?", (user["id"],))
    if not expect_cached:
        budget.spend()
    with server.client() as c:
        r, secs = upload(c, user["headers"], key, cards=cards, quiz=quiz)
    after = db_count("generations", "user_id = ?", (user["id"],))
    if r.status_code != 200:
        record(test_id, f'{secs:.1f} s; {r.status_code} "{detail(r)}"')
        pytest.fail(f"{r.status_code}: {detail(r)}")
    pack = r.json()
    summary = (f"{secs:.1f} s; {len(pack['flashcards'])} cards, {len(pack['quiz'])} questions, "
               f"map {'yes' if pack.get('diagram') else 'no'}, cached={pack['cached']}, "
               f"daily count {before}->{after}")
    if pack.get("warnings"):
        summary += f"; warnings: {' | '.join(pack['warnings'])}"
    record(test_id, summary)
    shared[test_id] = {"pack": pack, "secs": secs}
    assert pack["cached"] is expect_cached
    assert pack["flashcards"] and pack["quiz"] and pack["diagram"]
    return pack, secs, before, after


@pytest.mark.tid("PT-1")
def test_pt1_f1_15_cards_10_questions(server, user, budget, shared):
    """F1, 15 cards, 10 questions. Target under 30 s. Covers NFR-1, FR-3."""
    pack, secs, before, after = timed_generation(server, user, budget, shared, "PT-1", "F1", 15, 10, expect_cached=False)
    assert after == before + 1
    assert secs < 30, f"took {secs:.1f} s (NFR-1 target 30 s)"


@pytest.mark.tid("PT-2")
def test_pt2_f1_auto(server, user, budget, shared):
    """F1, Auto generate (0 = auto, as the frontend sends it). Target under 30 s. Covers NFR-1, FR-12."""
    pack, secs, before, after = timed_generation(server, user, budget, shared, "PT-2", "F1", 0, 0, expect_cached=False)
    assert after == before + 1
    assert secs < 30, f"took {secs:.1f} s (NFR-1 target 30 s)"


@pytest.mark.tid("PT-3")
def test_pt3_f2_15_cards_10_questions(server, user, budget, shared):
    """F2, 15 cards, 10 questions. Target under 30 s. Covers NFR-1, FR-3."""
    pack, secs, before, after = timed_generation(server, user, budget, shared, "PT-3", "F2", 15, 10, expect_cached=False)
    assert after == before + 1
    assert secs < 30, f"took {secs:.1f} s (NFR-1 target 30 s)"


@pytest.mark.tid("PT-4")
def test_pt4_f1_cached(server, user, budget, shared):
    """F1 again with the PT-1 options: served from the cache. Covers NFR-1, FR-10."""
    if "PT-1" not in shared:
        pytest.skip("PT-1 did not produce a pack, so there is nothing cached (no new generation is started).")
    pack, secs, before, after = timed_generation(server, user, budget, shared, "PT-4", "F1", 15, 10, expect_cached=True)
    assert after == before
    assert secs < 30


@pytest.mark.tid("RT-11")
def test_rt11_same_file_same_options_uses_cache(server, user, budget, shared):
    """Generate from F1 again with the same options: almost instant, daily count unchanged. Covers FR-10, NFR-8."""
    if "PT-1" not in shared:
        pytest.skip("PT-1 did not produce a pack, so there is nothing cached (no new generation is started).")
    pack, secs, before, after = timed_generation(server, user, budget, shared, "RT-11", "F1", 15, 10, expect_cached=True)
    assert after == before, "daily count must not go up for a cached result"
    assert secs < 3, f"cached result took {secs:.1f} s"
    first = shared["PT-1"]["pack"]
    assert [c["question"] for c in pack["flashcards"]] == [c["question"] for c in first["flashcards"]]


# =========================================================================== 4. tests with changed settings
def main_server_still_normal(server, user):
    """After a special server is stopped, the normal one (settings from .env) still works."""
    assert server.alive() and server.health()["status"] == "ok"
    with server.client() as c:
        r = c.get("/study/sets", headers=user["headers"])
    assert r.status_code == 200


@pytest.mark.tid("ST-13")
def test_st13_daily_limit(server, user, shared):
    """GENERATIONS_PER_DAY=1 (test server only). The user already made a pack today from F1 (PT-1);
    a new pack from a different file (F3) is refused before any AI call. Saved sets still open.
    Covers FR-11, NFR-8."""
    used = db_count("generations", "user_id = ?", (user["id"],))
    if used < 1 or "PT-1" not in shared:
        pytest.fail("Precondition: the user must already have one generation today (PT-1). "
                    "Not sending F3, to avoid an unplanned real generation.")
    pack = shared["PT-1"]["pack"]
    with server.client() as c:  # save the PT-1 pack as a study set first
        saved = c.post("/study/sets", headers=user["headers"], json={
            "id": pack["id"], "filename": pack["filename"], "flashcards": pack["flashcards"],
            "quiz": [{k: q[k] for k in ("question", "choices", "answer", "explanation", "source") if k in q}
                     for q in pack["quiz"]],
            "diagram": pack["diagram"]})
    assert saved.status_code == 200, saved.text

    limited = LiveServer({"GENERATIONS_PER_DAY": "1"})
    try:
        before = db_count("generations")
        with limited.client() as c:
            r, secs = upload(c, user["headers"], "F3", cards=15, quiz=10)
            sets = c.get("/study/sets", headers=user["headers"])
            cached, _ = upload(c, user["headers"], "F1", cards=15, quiz=10)
        record("ST-13", f'F3: {r.status_code} "{detail(r)}" ({secs:.1f} s); saved sets: {sets.status_code}, '
                        f'{len(sets.json()) if sets.status_code == 200 else "?"} listed; cached F1: {cached.status_code}; '
                        f'generations {before}->{db_count("generations")}')
        assert r.status_code == 429
        assert detail(r) == ("Daily limit of 1 new study packs reached. "
                             "Saved and previously generated sets are still free to open.")
        assert db_count("generations") == before
        assert sets.status_code == 200 and any(s["id"] == saved.json()["id"] for s in sets.json())
        assert cached.status_code == 200 and cached.json()["cached"] is True
        assert limited.alive()
    finally:
        limited.stop()
    main_server_still_normal(server, user)


@pytest.mark.tid("RT-15")
def test_rt15_sign_in_rate_limit(server, user):
    """Wrong password 16 times within 15 minutes on a freshly started server (empty attempt counter,
    LOGIN_ATTEMPTS_PER_15_MIN=15). Attempts 1-15: 401; attempt 16: 429. Covers FR-14, NFR-4."""
    fresh = LiveServer({"LOGIN_ATTEMPTS_PER_15_MIN": "15"})
    try:
        codes = []
        with fresh.client() as c:
            for _ in range(16):
                r = c.post("/auth/login", json={"email": user["email"], "password": "Wrong-password-9"})
                codes.append(r.status_code)
        last = detail(r)
        record("RT-15", f'attempts 1-15: {sorted(set(codes[:15]))}; attempt 16: {codes[15]} "{last}"')
        assert codes[:15] == [401] * 15
        assert codes[15] == 429
        assert last == "Too many attempts. Try again in a few minutes."
    finally:
        fresh.stop()
    main_server_still_normal(server, user)


@pytest.mark.tid("RT-18")
def test_rt18_ai_timeout(server, user, budget):
    """AI_TIMEOUT_SECONDS=1 (test server only). The server's outgoing HTTPS goes to a local proxy that
    never answers, so the AI step hangs without reaching Google. Expect 504 and a readable message,
    no crash. Covers NFR-2, NFR-1."""
    budget.spend()  # counted to be safe, although no request reaches Google
    proxy = BlackHoleProxy()
    slow = LiveServer({"AI_TIMEOUT_SECONDS": "1",
                       "HTTPS_PROXY": f"http://127.0.0.1:{proxy.port}",
                       "HTTP_PROXY": f"http://127.0.0.1:{proxy.port}",
                       "NO_PROXY": "", "no_proxy": ""})
    try:
        with slow.client() as c:
            r, secs = upload(c, user["headers"], "F3", cards=5, quiz=3)
        ok = slow.alive() and slow.health()["status"] == "ok"
        record("RT-18", f'{r.status_code} "{detail(r)}" after {secs:.1f} s; server still up: {ok}; '
                        f'AI request held by local proxy: {proxy.connections > 0}')
        assert r.status_code == 504
        assert detail(r) == "The study pack took too long to generate. Please try again."
        assert secs < 15
        assert ok
        assert proxy.connections > 0, "the AI request did not go through the local proxy"
    finally:
        slow.stop()
        proxy.close()
    main_server_still_normal(server, user)


@pytest.mark.tid("RT-19")
def test_rt19_wrong_model_name(server, user, budget):
    """GEMINI_MODEL set to a name that does not exist (test server only). Google refuses the request
    (404), so no study pack is generated. Expect a readable message, no crash, attempt not counted.
    Covers NFR-2."""
    budget.spend()  # a real API request is sent, even though Google refuses it
    wrong = LiveServer({"GEMINI_MODEL": "no-such-model-live-test"})
    try:
        before = db_count("generations", "user_id = ?", (user["id"],))
        with wrong.client() as c:
            r, secs = upload(c, user["headers"], "F2", cards=5, quiz=3)
        after = db_count("generations", "user_id = ?", (user["id"],))
        ok = wrong.alive() and wrong.health()["status"] == "ok"
        record("RT-19", f'{r.status_code} "{detail(r)}" ({secs:.1f} s); server still up: {ok}; '
                        f'daily count {before}->{after}')
        assert r.status_code == 502
        assert detail(r).startswith("The configured Gemini model was not found")
        assert after == before, "a failed attempt must not count toward the daily limit"
        assert ok
    finally:
        wrong.stop()
    main_server_still_normal(server, user)
    assert budget.used <= MAX_REAL_GENERATIONS
