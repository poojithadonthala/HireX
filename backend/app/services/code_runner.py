"""Run candidate code on a separately hosted Judge0 server.

HireX never executes submitted code itself. Every run goes to the Judge0
instance named by HIREX_JUDGE0_URL (optionally protected by
HIREX_JUDGE0_AUTH_TOKEN, sent as Judge0's X-Auth-Token header). When the URL is
not configured, coding questions report that the runner is unavailable.
"""
from __future__ import annotations

import base64
import json
import os
import threading
import time
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

# Judge0 CE language IDs.
LANGUAGES: dict[str, dict[str, Any]] = {
    "python": {"label": "Python 3", "judge0_id": 71},
    "javascript": {"label": "JavaScript (Node.js)", "judge0_id": 63},
    "cpp": {"label": "C++ (GCC)", "judge0_id": 54},
    "java": {"label": "Java", "judge0_id": 62},
}
MAX_SOURCE_CHARS = 50_000
MAX_STDIN_CHARS = 10_000
MAX_TEST_CASES = 20
DEFAULT_TIME_LIMIT_SECONDS = 2.0
MEMORY_LIMIT_KB = 128_000
# At most this many submissions are graded or run at once from this server, so one user cannot flood the runner.
MAX_CONCURRENT_RUNS = 4
_run_slots = threading.BoundedSemaphore(MAX_CONCURRENT_RUNS)
REQUEST_TIMEOUT_SECONDS = 20
POLL_ATTEMPTS = 12
POLL_INTERVAL_SECONDS = 0.5
OUTPUT_PREVIEW_CHARS = 2_000

# Judge0 status IDs: 1 queued, 2 processing, 3 accepted (ran to completion), 5 time limit,
# 6 compilation error, 7-12 runtime errors, 13 internal error, 14 exec format error.
STATUS_LABELS = {
    3: "Ran successfully",
    5: "Time limit exceeded",
    6: "Compilation error",
    13: "Code runner internal error",
    14: "Exec format error",
}


class CodeRunnerUnavailable(RuntimeError):
    """The code runner is not configured or could not be reached; nothing was graded."""


def runner_url() -> str:
    return os.getenv("HIREX_JUDGE0_URL", "").strip().rstrip("/")


def runner_configured() -> bool:
    url = runner_url()
    parts = urlsplit(url)
    return parts.scheme in {"http", "https"} and bool(parts.hostname)


def capabilities() -> dict[str, Any]:
    return {
        "coding_available": runner_configured(),
        "languages": [{"id": key, "label": value["label"]} for key, value in LANGUAGES.items()],
        "limits": {"max_source_chars": MAX_SOURCE_CHARS, "max_test_cases": MAX_TEST_CASES},
    }


def normalize_output(value: str | None) -> str:
    """Compare program output ignoring Windows line endings and trailing spaces or blank lines."""
    lines = str(value or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.rstrip() for line in lines).rstrip("\n")


def _b64(value: str) -> str:
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


def _unb64(value: Any) -> str:
    if not value:
        return ""
    try:
        return base64.b64decode(str(value)).decode("utf-8", errors="replace")
    except (ValueError, TypeError):
        return ""


def _headers() -> dict[str, str]:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    token = os.getenv("HIREX_JUDGE0_AUTH_TOKEN", "").strip()
    if token:
        headers["X-Auth-Token"] = token
    return headers


def _call(request: Request, opener: Callable) -> dict[str, Any]:
    try:
        with opener(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            raw = response.read(2_000_001)
    except HTTPError as error:
        status = int(error.code or 0)
        error.close()
        raise CodeRunnerUnavailable(f"The code runner rejected the request (HTTP {status}).") from None
    except (URLError, TimeoutError, OSError):
        raise CodeRunnerUnavailable("The code runner could not be reached.") from None
    if len(raw) > 2_000_000:
        raise CodeRunnerUnavailable("The code runner returned an unexpectedly large response.")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise CodeRunnerUnavailable("The code runner returned an unreadable response.") from None
    if not isinstance(payload, dict):
        raise CodeRunnerUnavailable("The code runner returned an unreadable response.")
    return payload


def _execute(language: str, source: str, stdin: str, time_limit: float, *, opener: Callable, sleeper: Callable) -> dict[str, Any]:
    url = runner_url()
    body = {
        "source_code": _b64(source),
        "language_id": LANGUAGES[language]["judge0_id"],
        "stdin": _b64(stdin),
        "cpu_time_limit": time_limit,
        "wall_time_limit": max(5.0, time_limit * 2.5),
        "memory_limit": MEMORY_LIMIT_KB,
        "enable_network": False,
    }
    request = Request(f"{url}/submissions?base64_encoded=true&wait=true", data=json.dumps(body).encode("utf-8"), headers=_headers(), method="POST")
    result = _call(request, opener)
    for _ in range(POLL_ATTEMPTS):
        status_id = int((result.get("status") or {}).get("id") or 0)
        if status_id > 2:
            return result
        token = str(result.get("token") or "")
        if not token:
            break
        sleeper(POLL_INTERVAL_SECONDS)
        poll = Request(f"{url}/submissions/{token}?base64_encoded=true&fields=status,stdout,stderr,compile_output,time,memory,token", headers=_headers(), method="GET")
        result = _call(poll, opener)
    raise CodeRunnerUnavailable("The code runner did not finish in time.")


def run_tests(language: str, source: str, tests: list[dict[str, Any]], *, time_limit: float = DEFAULT_TIME_LIMIT_SECONDS,
              opener: Callable | None = None, sleeper: Callable | None = None, wait_seconds: float = 30.0) -> dict[str, Any]:
    """Run ``source`` against each test case and compare normalized stdout with the expected output.

    Returns per-test results; hidden tests never include their input, expected output or program output.
    Raises CodeRunnerUnavailable when nothing could be graded.
    """
    if not runner_configured():
        raise CodeRunnerUnavailable("Coding questions need a code runner. Ask the administrator to set HIREX_JUDGE0_URL.")
    if language not in LANGUAGES:
        raise ValueError("Unsupported programming language.")
    if not _run_slots.acquire(timeout=max(0.0, wait_seconds)):
        raise CodeRunnerUnavailable("The code runner is busy. Please try again in a moment.")
    try:
        return _run_tests(language, source, tests, time_limit=time_limit, opener=opener or urlopen, sleeper=sleeper or time.sleep)
    finally:
        _run_slots.release()


def _run_tests(language: str, source: str, tests: list[dict[str, Any]], *, time_limit: float, opener: Callable, sleeper: Callable) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    compile_failure: dict[str, Any] | None = None
    for index, test in enumerate(tests[:MAX_TEST_CASES], start=1):
        hidden = bool(test.get("hidden"))
        row: dict[str, Any] = {"index": index, "hidden": hidden, "passed": False}
        if compile_failure:
            row.update({"status": "Not run (compilation failed)"})
            results.append(row)
            continue
        outcome = _execute(language, source, str(test.get("input") or ""), time_limit, opener=opener, sleeper=sleeper)
        status_id = int((outcome.get("status") or {}).get("id") or 0)
        stdout = _unb64(outcome.get("stdout"))
        stderr = _unb64(outcome.get("stderr"))
        compile_output = _unb64(outcome.get("compile_output"))
        passed = status_id == 3 and normalize_output(stdout) == normalize_output(test.get("expected_output"))
        status = STATUS_LABELS.get(status_id, "Runtime error" if 7 <= status_id <= 12 else "Not accepted")
        if status_id == 3 and not passed:
            status = "Wrong output"
        row.update({"passed": passed, "status": status, "time_seconds": outcome.get("time")})
        if not hidden:
            row.update({
                "input": str(test.get("input") or "")[:OUTPUT_PREVIEW_CHARS],
                "expected_output": str(test.get("expected_output") or "")[:OUTPUT_PREVIEW_CHARS],
                "output": stdout[:OUTPUT_PREVIEW_CHARS],
            })
        if compile_output and status_id == 6:
            row["compile_output"] = compile_output[:OUTPUT_PREVIEW_CHARS]
            compile_failure = row
        elif stderr and not hidden:
            row["error_output"] = stderr[:OUTPUT_PREVIEW_CHARS]
        results.append(row)
    passed_count = sum(1 for row in results if row["passed"])
    return {"language": language, "passed": passed_count, "total": len(results), "results": results}
