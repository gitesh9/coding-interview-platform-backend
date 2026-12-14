"""End-to-end tests: real services, real PostgreSQL, through the API gateway.

    pip install -r tests/requirements.txt
    TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/test pytest tests

The database is wiped. Language runners are replaced by tests/local_runner.py
(Python and JavaScript, unsandboxed), Redis by an in-process fake, and OpenAI is
never called.
"""
import json
import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine, text
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parent.parent
DATABASE_URL = os.getenv("TEST_DATABASE_URL")
SECRET = "test-secret-that-is-long-enough-for-hs256-signing"

pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not set")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run_sql_file(engine, name: str) -> None:
    raw = engine.raw_connection()
    try:
        raw.cursor().execute((ROOT / "db" / name).read_text(encoding="utf-8"))
        raw.commit()
    finally:
        raw.close()


def reset(engine) -> None:
    with engine.begin() as db:
        db.execute(text("DROP SCHEMA public CASCADE"))
        db.execute(text("CREATE SCHEMA public"))


@pytest.fixture(scope="module")
def engine():
    engine = create_engine(DATABASE_URL)
    reset(engine)
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def api(engine, tmp_path_factory):
    run_sql_file(engine, "schema.sql")
    run_sql_file(engine, "seed.sql")

    names = ("gateway", "auth", "get", "eval", "collab", "interview", "ai", "runner")
    ports = {name: free_port() for name in names}
    url = {name: f"http://127.0.0.1:{port}" for name, port in ports.items()}

    env = dict(
        os.environ,
        PYTHONUNBUFFERED="1",
        DATABASE_URL=DATABASE_URL,
        GET_SERVICE_URL=DATABASE_URL,
        CODE_EVAL_SERVICE_URL=DATABASE_URL,
        JWT_SECRET_KEY=SECRET,
        OPENAI_API_KEY="not-used",
        WEAVIATE_HOST="",
        GRPC_ENABLED="false",
        GET_SERVICE_GRPC_HOST="",
        PYTHON_RUNNER_URL=url["runner"],
        JAVASCRIPT_RUNNER_URL=url["runner"],
        AUTH_SERVICE=url["auth"],
        GET_SERVICE=url["get"],
        CODE_EVALUATIONS_SERVICE=url["eval"],
        COLLABORATION_SERVICE=url["collab"],
        INTERVIEW_SERVICE=url["interview"],
        AI_SERVICE=url["ai"],
    )
    services = {
        "gateway": ("api_gateway", "app:app"),
        "auth": ("auth_service", "app.app:app"),
        "get": ("get_service", "app.app:app"),
        "eval": ("code_evaluations_service", "app.app:app"),
        "collab": ("tests", "local_collab:app"),
        "interview": ("interview_service", "app.app:app"),
        "ai": ("ai_results_service", "app.app:app"),
        "runner": ("tests", "local_runner:app"),
    }
    logs = tmp_path_factory.mktemp("logs")
    processes = []
    try:
        for name, (directory, target) in services.items():
            log = open(logs / f"{name}.log", "w")
            processes.append(subprocess.Popen(
                [sys.executable, "-m", "uvicorn", target, "--port", str(ports[name])],
                cwd=ROOT / directory, env=env, stdout=log, stderr=subprocess.STDOUT,
            ))
        deadline = time.time() + 60
        for name in services:
            while True:
                try:
                    httpx.get(f"{url[name]}/openapi.json", timeout=1).raise_for_status()
                    break
                except httpx.HTTPError:
                    if time.time() > deadline:
                        pytest.fail(f"{name} did not start:\n{(logs / f'{name}.log').read_text()}")
                    time.sleep(0.2)
        with httpx.Client(base_url=url["gateway"], timeout=60) as client:
            client.ws_url = url["gateway"].replace("http", "ws")
            yield client
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            process.wait(timeout=10)


def register(api, role: str) -> dict:
    response = api.post("/auth/register", json={
        "name": f"Test {role}", "email": f"{uuid.uuid4().hex}@example.com",
        "password": "test-password-123", "role": role,
    })
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.fixture(scope="module")
def candidate(api):
    return register(api, "candidate")


@pytest.fixture(scope="module")
def interviewer(api):
    return register(api, "interviewer")


def problems(api, headers=None) -> dict:
    response = api.get("/get/problems-set/", headers=headers)
    assert response.status_code == 200, response.text
    return {p["slug"]: p for p in response.json()}


def official(engine, slug: str, language: str) -> str:
    if language == "python":
        with engine.connect() as db:
            return db.execute(text("SELECT official_solution FROM problems WHERE slug = :s"), {"s": slug}).scalar_one()
    return {
        "sum-of-array": "class Solution { sumArray(nums) { return nums.reduce((a, b) => a + b, 0); } }",
        "two-sum": "class Solution { twoSum(nums, target) { const seen = new Map();"
                   " for (let i = 0; i < nums.length; i++) { if (seen.has(target - nums[i]))"
                   " return [seen.get(target - nums[i]), i]; seen.set(nums[i], i); } } }",
        "reverse-string": "class Solution { reverse(s) { return [...s].reverse().join(''); } }",
    }[slug]


def test_register_rejects_bad_input(api):
    body = {"name": "x", "email": "x@example.com", "password": "short", "role": "candidate"}
    assert api.post("/auth/register", json=body).status_code == 422
    body.update(password="long-enough-password", role="admin")
    assert api.post("/auth/register", json=body).status_code == 422


def test_search_returns_real_ids(api):
    listed = problems(api)
    results = api.get("/get/problems", params={"value": "two sum"}).json()
    assert [r["id"] for r in results] == [listed["two-sum"]["id"]]
    assert api.get("/get/problems", params={"value": "%"}).json() == []


@pytest.mark.parametrize("language", ["python", "javascript"])
@pytest.mark.parametrize("slug", ["sum-of-array", "two-sum", "reverse-string"])
def test_official_solutions_pass_run(api, engine, slug, language):
    problem_id = problems(api)[slug]["id"]
    body = {"code": official(engine, slug, language), "language": language}
    result = api.post(f"/problems/{problem_id}/run", json=body).json()
    assert result["status"] == "Accepted", result
    assert result["testCasesPassed"] == 2


def test_submit_requires_sign_in(api):
    problem_id = problems(api)["sum-of-array"]["id"]
    body = {"code": "class Solution: pass", "language": "python"}
    assert api.post(f"/problems/{problem_id}/submit", json=body).status_code == 401


def test_submit_uses_hidden_tests_and_tracks_solved(api, engine, candidate):
    problem_id = problems(api)["sum-of-array"]["id"]
    url = f"/problems/{problem_id}/submit"

    # Passes both samples but not the hidden cases.
    cheat = "class Solution:\n    def sumArray(self, nums):\n        return 10 if len(nums) == 4 else 0\n"
    result = api.post(url, json={"code": cheat, "language": "python"}, headers=candidate).json()
    assert result["status"] == "Wrong Answer", result
    assert (result["testCasesPassed"], result["totalTestCases"]) == (2, 5)
    assert len(result["testCaseResults"]) == 2, "hidden cases must not be sent to the client"
    assert problems(api, candidate)["sum-of-array"]["isSolved"] is False

    good = {"code": official(engine, "sum-of-array", "python"), "language": "python"}
    assert api.post(url, json=good, headers=candidate).json()["status"] == "Accepted"
    assert problems(api, candidate)["sum-of-array"]["isSolved"] is True

    # A later failure keeps it solved.
    api.post(url, json={"code": cheat, "language": "python"}, headers=candidate)
    assert problems(api, candidate)["sum-of-array"]["isSolved"] is True

    with engine.connect() as db:
        rows = db.execute(text("SELECT status FROM submissions ORDER BY id")).scalars().all()
    assert rows == ["Wrong Answer", "Accepted", "Wrong Answer"]


def test_errors_on_hidden_cases_do_not_leak_input(api, candidate):
    problem_id = problems(api)["sum-of-array"]["id"]
    leak = ("class Solution:\n    def sumArray(self, nums):\n"
            "        if nums == [7]: raise Exception(str(nums))\n        return sum(nums)\n")
    result = api.post(f"/problems/{problem_id}/submit",
                      json={"code": leak, "language": "python"}, headers=candidate).json()
    assert result["status"] == "Runtime Error", result
    assert "[7]" not in json.dumps(result)


def test_time_limit_is_reported_as_such(api):
    problem_id = problems(api)["sum-of-array"]["id"]
    loop = "class Solution:\n    def sumArray(self, nums):\n        while True: pass\n"
    result = api.post(f"/problems/{problem_id}/run", json={"code": loop, "language": "python"}).json()
    assert result["status"] == "Time Limit Exceeded", result


def test_ai_requires_sign_in(api):
    assert api.post("/ai/hint", json={"code": "", "problemDescription": "", "language": "python"}).status_code == 401


def test_interview_permissions_and_live_code(api, candidate, interviewer):
    stranger = register(api, "candidate")
    problem_id = problems(api)["two-sum"]["id"]
    body = {"problemIds": [problem_id], "timeLimit": 30}

    assert api.post("/interviews/sessions", json=body, headers=candidate).status_code == 403
    session = api.post("/interviews/sessions", json=body, headers=interviewer).json()
    detail = f"/interviews/sessions/{session['id']}"
    assert api.get(detail).status_code == 401
    assert api.get(detail, headers=stranger).status_code == 404

    join = {"joinCode": session["joinCode"].lower()}
    assert api.post("/interviews/sessions/join", json=join, headers=interviewer).status_code == 403
    assert api.post("/interviews/sessions/join", json=join, headers=candidate).status_code == 200
    assert api.get(detail, headers=candidate).json()["joinCode"] is None
    assert api.get(detail, headers=interviewer).json()["joinCode"] == session["joinCode"]

    def socket_for(headers=None):
        token = headers["Authorization"].split()[1] if headers else ""
        return connect(f"{api.ws_url}/collab/{session['id']}?token={token}", open_timeout=10)

    for intruder in (None, stranger):
        with pytest.raises(WebSocketException):
            with socket_for(intruder) as ws:
                ws.recv(timeout=5)

    with socket_for(interviewer) as watching, socket_for(candidate) as typing:
        time.sleep(0.5)  # both subscriptions must be in place before publishing
        typing.send(json.dumps({"type": "code_update", "code": "x = 1", "language": "python"}))
        assert json.loads(watching.recv(timeout=5))["code"] == "x = 1"


def test_rate_limit(api):
    codes = [api.post("/auth/login", json={"email": "no@example.com", "password": "x"}).status_code
             for _ in range(25)]
    assert 429 in codes


def test_schema_upgrades_old_submissions_table(engine):
    """Runs last: it replaces the database contents."""
    reset(engine)
    with engine.begin() as db:
        db.execute(text("CREATE TYPE submissionstate AS ENUM ('successfull', 'failed')"))
        db.execute(text(
            "CREATE TABLE submissions (id serial PRIMARY KEY, problem_id integer, user_id varchar,"
            " code text, language varchar, status submissionstate NOT NULL, submitted_at timestamp)"))
        db.execute(text("INSERT INTO submissions (problem_id, user_id, code, language, status)"
                        " VALUES (1, '7', 'x', 'python', 'successfull')"))
    run_sql_file(engine, "schema.sql")
    run_sql_file(engine, "schema.sql")  # re-running is safe
    with engine.connect() as db:
        row = db.execute(text("SELECT user_id, status, runtime FROM submissions")).one()
    assert tuple(row) == (7, "Accepted", None)
