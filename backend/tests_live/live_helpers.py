"""Shared helpers for the live system tests.

Live system tests: the real backend, the real Gemini API and a separate database.

Rules (REQUIREMENTS.md Appendix B, "Exception: live system tests"):
  * Runs only on purpose:  RUN_LIVE_TESTS=1 python -m pytest tests_live -v   (from backend/)
  * At most MAX_REAL_GENERATIONS real Gemini generations per run (hard stop below).
  * Database: backend/live_test.db (deleted at the start of every run). learn_it.db is never used.
  * The API key is read only by the app itself from .env. These tests never open .env and never
    print the key; server logs are scrubbed before they are shown.
  * Settings for a test (GENERATIONS_PER_DAY, AI_TIMEOUT_SECONDS, GEMINI_MODEL, ...) are passed
    only in the environment of that test's server process. .env is never edited; the tests
    check that its size and modification time are unchanged at the end.
"""
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

import httpx

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FILES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "files")
LIVE_DB = os.path.join(BACKEND_DIR, "live_test.db")
REAL_DB = os.path.join(BACKEND_DIR, "learn_it.db")
ENV_FILE = os.path.join(BACKEND_DIR, ".env")

MAX_REAL_GENERATIONS = 5          # the agreed budget for this run (Appendix B allows up to 10)
TEST_PASSWORD = "Live-test-password-1"
KEY_PATTERN = re.compile(r"AIza[0-9A-Za-z_\-]{20,}")

# Variables that must come from .env (or the per-test overrides), never from the pytest process.
# tests/conftest.py blanks GEMINI_API_KEY in-process; if both suites ran together, that blank
# value would otherwise be inherited by the server and hide the real key from the app.
_STRIP_FROM_CHILD = {"GEMINI_API_KEY", "DATABASE_PATH", "JWT_SECRET", "GEMINI_MODEL",
                     "GEMINI_FALLBACK_MODEL", "GENERATIONS_PER_DAY", "AI_TIMEOUT_SECONDS",
                     "LOGIN_ATTEMPTS_PER_15_MIN", "MAX_PDF_PAGES"}

FILES = {
    "F1": "F1_F4_Chapter_9_Software_Evolution.pptx",
    "F2": "F2_ch14_Shortest_Paths.pdf",
    "F3": "F3_math_PDF_Row_Echelon_Forms.pdf",
    "F6": "F6_over_20MB.pdf",
    "F7": "F7_word_file.docx",
    "F8": "F8_scanned_no_text.pdf",
    "F9": "F9_empty_0_bytes.pdf",
    "F10a": "F10_over_400_pages_Linear_Algebra.pdf",
    "F10b": "F10_over_400_pages_Algorithm_Design.pdf",
    "F11": "F11_blank_page.pdf",
}


# --------------------------------------------------------------------------- results table
RESULTS = {}   # test id -> (actual result, outcome)


def record(test_id, actual):
    RESULTS[test_id] = [actual, RESULTS.get(test_id, [None, "?"])[1]]


# --------------------------------------------------------------------------- helpers
def scrub(text: str) -> str:
    return KEY_PATTERN.sub("[REDACTED]", text)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def db_count(table, where="1=1", params=()):
    con = sqlite3.connect(LIVE_DB)
    try:
        return con.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", params).fetchone()[0]
    finally:
        con.close()


def file_bytes(key):
    with open(os.path.join(FILES_DIR, FILES[key]), "rb") as fh:
        return fh.read()


class LiveServer:
    """One uvicorn process of the real backend, with extra settings only in its own environment."""

    def __init__(self, overrides=None, jwt_secret="live-test-jwt-secret-not-for-production"):
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        env = {k: v for k, v in os.environ.items() if k not in _STRIP_FROM_CHILD}
        env.update({"DATABASE_PATH": LIVE_DB, "JWT_SECRET": jwt_secret,
                    "GENERATIONS_PER_DAY": "10", "LOGIN_ATTEMPTS_PER_15_MIN": "15"})
        env.update(overrides or {})
        assert os.path.abspath(env["DATABASE_PATH"]) != REAL_DB
        self.log_path = os.path.join(tempfile.mkdtemp(prefix="learnit-live-"), "server.log")
        self._log = open(self.log_path, "w")
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=BACKEND_DIR, env=env, stdout=self._log, stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 60
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError("Server exited during startup:\n" + self.log_tail())
            try:
                if httpx.get(self.url + "/health", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                time.sleep(0.3)
        self.stop()
        raise RuntimeError("Server did not start:\n" + self.log_tail())

    def client(self, timeout=200):
        return httpx.Client(base_url=self.url, timeout=timeout)

    def health(self):
        return httpx.get(self.url + "/health", timeout=5).json()

    def alive(self):
        return self.proc.poll() is None

    def log_tail(self, lines=30):
        self._log.flush()
        with open(self.log_path) as fh:
            return scrub("".join(fh.readlines()[-lines:]))

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self._log.close()


class BlackHoleProxy:
    """A local 'proxy' that accepts connections and never answers, so the AI call hangs without
    ever reaching Google (no real generation, and the API key is never sent: an HTTPS proxy only
    sees the CONNECT line with the host name; the request itself would go inside TLS)."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        self.connections = 0
        self.held = []
        self._stop = False
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        self.sock.settimeout(0.5)
        while not self._stop:
            try:
                conn, _ = self.sock.accept()
            except (socket.timeout, OSError):
                continue
            self.connections += 1
            self.held.append(conn)

    def close(self):
        self._stop = True
        for c in self.held:
            c.close()
        self.sock.close()


