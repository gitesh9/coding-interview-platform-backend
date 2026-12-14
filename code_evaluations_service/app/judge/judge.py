import json
import os
import threading
from typing import NamedTuple

import httpx

from .builders import builder_map

# Runners are reached over HTTP (Docker Compose) or, with RUNNER_MODE=lambda,
# invoked directly as AWS Lambda functions so they need no network endpoint.
RUNNER_MODE = os.getenv("RUNNER_MODE", "http")
LANGUAGES = ("python", "c", "cpp", "java", "rust", "go", "javascript")
RUNNER_URLS = {
    lang: os.getenv(f"{lang.upper()}_RUNNER_URL", f"http://{lang}_runner:9000")
    for lang in LANGUAGES
}
RUNNER_FUNCTIONS = {
    lang: os.getenv(f"{lang.upper()}_RUNNER_FUNCTION", f"coding-{lang}-runner")
    for lang in LANGUAGES
}
FILENAME_MAP = {
    "python": "main.py",
    "c": "main.c",
    "cpp": "main.cpp",
    "java": "Main.java",
    "rust": "main.rs",
    "go": "main.go",
    "javascript": "main.js",
}
ALIASES = {"python3": "python", "py": "python", "js": "javascript", "c++": "cpp", "golang": "go"}

RUNNER_REQUEST_TIMEOUT = float(os.getenv("RUNNER_REQUEST_TIMEOUT", "25.0"))

_lambda_client = None
_lambda_client_lock = threading.Lock()


class RunResult(NamedTuple):
    status: str  # ok | compile_error | runtime_error | time_limit
    output: str
    error: str
    runtime: str


def _get_lambda_client():
    global _lambda_client
    with _lambda_client_lock:  # creating a boto3 client is not thread-safe
        if _lambda_client is None:
            import boto3
            from botocore.config import Config

            _lambda_client = boto3.client(
                "lambda",
                config=Config(read_timeout=RUNNER_REQUEST_TIMEOUT, retries={"max_attempts": 0}),
            )
    return _lambda_client


def _execute(language: str, payload: dict) -> dict:
    if RUNNER_MODE == "lambda":
        response = _get_lambda_client().invoke(
            FunctionName=RUNNER_FUNCTIONS[language], Payload=json.dumps(payload)
        )
        data = json.loads(response["Payload"].read())
        if response.get("FunctionError"):
            raise RuntimeError(data.get("errorMessage", "runner function failed"))
        return data

    with httpx.Client(timeout=RUNNER_REQUEST_TIMEOUT) as client:
        response = client.post(f"{RUNNER_URLS[language]}/execute", json=payload)
        response.raise_for_status()
        return response.json()


def run_code(
    user_code: str,
    input_data: str,
    input_parsing: str,
    function_call: str,
    language: str,
) -> RunResult:
    """Build the source for `language` and run it on that language's runner."""
    normalized = (language or "").lower().strip()
    language = ALIASES.get(normalized, normalized)

    if language not in FILENAME_MAP:
        return RunResult("runtime_error", "", f"Invalid language: {normalized}", "")

    source = builder_map[language](user_code, input_parsing, function_call)
    try:
        data = _execute(
            language,
            {"filename": FILENAME_MAP[language], "source": source, "input": input_data},
        )
    except Exception as e:
        print(f"Runner call failed for {language}: {e}")
        return RunResult("runtime_error", "", "Code runner is unavailable", "")

    return RunResult(
        str(data.get("status") or "runtime_error"),
        str(data.get("output") or "").strip(),
        str(data.get("error") or "").strip(),
        str(data.get("runtime") or "").strip(),
    )
