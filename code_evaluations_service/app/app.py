import json
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI
from pydantic import BaseModel, Field

from .db.models import (
    OWNED_TABLES,
    HiddenTestcase,
    Submission,
    UserProblemStatus,
    UserProblemStatusEnum,
)
from .db.session import Base, SessionLocal, engine
from .get_service_client import get_problem
from .judge.judge import RUNNER_MODE, run_code
from .security import required_user_id

app = FastAPI()
Base.metadata.create_all(bind=engine, tables=OWNED_TABLES)

STATUS_LABELS = {
    "compile_error": "Compilation Error",
    "runtime_error": "Runtime Error",
    "time_limit": "Time Limit Exceeded",
}


class CodeSubmission(BaseModel):
    code: str = Field(max_length=50_000)
    language: str = Field(max_length=20)


def _normalize_output(val: Any) -> str:
    if val is None:
        return ""
    val_str = str(val).strip()
    try:
        parsed = json.loads(val_str)
        return json.dumps(parsed, sort_keys=True)
    except Exception:
        lines = [l.strip() for l in val_str.splitlines() if l.strip()]
        return "\n".join(lines)


def _compare_outputs(actual: str, expected: str) -> bool:
    if actual == expected:
        return True
    if not actual and not expected:
        return True
    norm_actual = _normalize_output(actual)
    norm_expected = _normalize_output(expected)
    if norm_actual == norm_expected:
        return True
    if norm_actual.lower() == norm_expected.lower():
        return True
    return False


def _safe_parse_json(val: Any) -> Any:
    """Recursively parse JSON strings (handling double/triple encoding) into dict or list."""
    if val is None:
        return {}
    if isinstance(val, (dict, list)):
        return val
    if isinstance(val, str):
        cur = val.strip()
        for _ in range(3):
            if not isinstance(cur, str):
                break
            cur_stripped = cur.strip()
            if (cur_stripped.startswith("{") and cur_stripped.endswith("}")) or (cur_stripped.startswith("[") and cur_stripped.endswith("]")):
                try:
                    cur = json.loads(cur_stripped)
                except Exception:
                    break
            else:
                break
        return cur
    return val


def _normalize_testcases(raw_tcs: Any) -> List[Dict[str, Any]]:
    if not raw_tcs:
        return []
    parsed = _safe_parse_json(raw_tcs)
    if not isinstance(parsed, list):
        if isinstance(parsed, dict):
            parsed = [parsed]
        elif isinstance(parsed, str) and parsed.strip():
            parsed = [{"input": parsed.strip(), "expectedOutput": ""}]
        else:
            return []

    normalized = []
    for i, item in enumerate(parsed):
        if isinstance(item, str):
            sub = _safe_parse_json(item)
            if isinstance(sub, dict):
                item = sub
            else:
                item = {"input": item, "expectedOutput": ""}
        if isinstance(item, dict):
            inp = item.get("input")
            if inp is None:
                inp = item.get("input_data") or item.get("stdin") or item.get("Testcases") or ""
            exp = item.get("expectedOutput")
            if exp is None:
                exp = item.get("expected_output") or item.get("output") or item.get("expected") or ""
            tc_id = item.get("id") or (i + 1)
            normalized.append({
                "id": tc_id,
                "input": str(inp),
                "expectedOutput": str(exp),
                "explanation": str(item.get("explanation") or ""),
            })
    return normalized


def _fetch_sample_testcases(problem, parsed_tmpl: Any, problem_id_str: str) -> List[Dict[str, Any]]:
    # 1. Check embedded in parsed execution_template
    if isinstance(parsed_tmpl, dict) and "sample_testcases" in parsed_tmpl:
        tcs = _normalize_testcases(parsed_tmpl.get("sample_testcases"))
        if tcs:
            return tcs

    # 2. Check problem attributes (if problem object has sample_testcases)
    if hasattr(problem, "sample_testcases"):
        tcs = _normalize_testcases(getattr(problem, "sample_testcases"))
        if tcs:
            return tcs

    # 3. Query direct from DB sample_testcases table
    pid = None
    if hasattr(problem, 'problem_id') and str(problem.problem_id).isdigit():
        pid = int(problem.problem_id)
    elif str(problem_id_str).isdigit():
        pid = int(problem_id_str)

    if pid is not None:
        try:
            from sqlalchemy import text
            db = SessionLocal()
            try:
                rows = db.execute(
                    text("SELECT id, input_data, expected_output, explanation FROM sample_testcases WHERE problem_id = :pid ORDER BY id"),
                    {"pid": pid}
                ).fetchall()
                if rows:
                    return [
                        {
                            "id": r[0],
                            "input": str(r[1] or ""),
                            "expectedOutput": str(r[2] or ""),
                            "explanation": str(r[3] or ""),
                        }
                        for r in rows
                    ]
            finally:
                db.close()
        except Exception as e:
            print(f"Error fetching sample_testcases from DB: {e}")

    return []


def _extract_template_for_language(parsed_templates: Any, language: str) -> dict:
    parsed = _safe_parse_json(parsed_templates)
    if not isinstance(parsed, dict):
        return {}

    lang_lower = (language or "").lower().strip()
    alias_map = {
        "py": ["python3", "python"],
        "python": ["python3", "python"],
        "python3": ["python3", "python"],
        "js": ["javascript", "js"],
        "javascript": ["javascript", "js"],
        "c++": ["cpp", "c++"],
        "cpp": ["cpp", "c++"],
        "golang": ["go", "golang"],
    }
    candidates = [language, lang_lower] + alias_map.get(lang_lower, [])

    # 1. Match candidate keys
    for c in candidates:
        if c in parsed:
            val = _safe_parse_json(parsed[c])
            if isinstance(val, dict):
                return val

    # 2. Top-level template (no language nesting)
    if any(k in parsed for k in ["input_parser", "function_call", "input_parsing", "inputParser", "functionCall"]):
        return parsed

    # 3. Known language fallbacks
    for fallback in ["python3", "python", "javascript", "cpp", "c", "java", "go", "rust"]:
        if fallback in parsed:
            val = _safe_parse_json(parsed[fallback])
            if isinstance(val, dict):
                return val

    # 4. Search all values in dict
    for v in parsed.values():
        val = _safe_parse_json(v)
        if isinstance(val, dict) and any(k in val for k in ["input_parser", "function_call", "input_parsing", "inputParser", "functionCall"]):
            return val

    return {}


def _failure(message: str) -> dict:
    return {
        "status": "Runtime Error",
        "error": message,
        "testCasesPassed": 0,
        "totalTestCases": 0,
        "testCaseResults": [],
    }


def _judge(submission: CodeSubmission, template: dict, testcases: List[Dict[str, Any]]) -> dict:
    """Run every test case. Hidden cases are counted but never sent to the client."""
    input_parser = str(
        template.get("input_parser")
        or template.get("input_parsing")
        or template.get("inputParser")
        or ""
    )
    function_call = str(
        template.get("function_call")
        or template.get("functionCall")
        or template.get("call")
        or ""
    )

    results: List[Dict[str, Any]] = []
    passed_count = 0
    status: Optional[str] = None
    error: Optional[str] = None
    runtime = "0"

    def run_case(case):
        return run_code(
            user_code=submission.code,
            input_data=case["input"],
            input_parsing=input_parser,
            function_call=function_call,
            language=submission.language,
        )

    # Each Lambda invocation is isolated, so cases can run side by side and stay
    # within API Gateway's 30 second limit. Containers are shared: one at a time.
    with ThreadPoolExecutor(max_workers=5 if RUNNER_MODE == "lambda" else 1) as pool:
        runs = list(pool.map(run_case, testcases))

    for case, run in zip(testcases, runs):
        hidden = case.get("hidden", False)
        runtime = run.runtime or runtime
        passed = run.status == "ok" and _compare_outputs(run.output, case["expectedOutput"])

        if passed:
            passed_count += 1
        elif status is None:
            status = STATUS_LABELS.get(run.status, "Wrong Answer")
            # Errors raised on a hidden input could echo that input back.
            if run.status != "ok" and not (hidden and run.status == "runtime_error"):
                error = run.error

        if not hidden:
            results.append({
                "id": case["id"],
                "input": case["input"],
                "expectedOutput": case["expectedOutput"],
                "actualOutput": run.output,
                "passed": passed,
            })

        # The same code cannot compile or finish in time for the next case either.
        if run.status in ("compile_error", "time_limit"):
            break

    return {
        "status": status or "Accepted",
        "runtime": runtime,
        "error": error,
        "testCasesPassed": passed_count,
        "totalTestCases": len(testcases),
        "testCaseResults": results,
    }


def _evaluate(problem_id: str, submission: CodeSubmission, include_hidden: bool):
    """Return (problem database id, result); the id is None when nothing ran."""
    problem = get_problem(problem_id, submission.language)
    if not problem:
        return None, _failure(f"Problem '{problem_id}' not found")

    parsed = _safe_parse_json(problem.execution_template)
    if not isinstance(parsed, dict):
        parsed = {}

    db_id = int(problem.problem_id)
    testcases = _fetch_sample_testcases(problem, parsed, problem_id)
    if include_hidden:
        with SessionLocal() as db:
            rows = (
                db.query(HiddenTestcase)
                .filter(HiddenTestcase.problem_id == db_id)
                .order_by(HiddenTestcase.id)
                .all()
            )
            testcases = testcases + [
                {"id": r.id, "input": r.input_data, "expectedOutput": r.expected_output, "hidden": True}
                for r in rows
            ]
    if not testcases:
        return None, _failure("No test cases are configured for this problem")

    template = _extract_template_for_language(parsed, submission.language)
    return db_id, _judge(submission, template, testcases)


def _record(user_id: int, problem_id: int, submission: CodeSubmission, result: dict) -> None:
    with SessionLocal() as db:
        db.add(Submission(
            problem_id=problem_id,
            user_id=user_id,
            code=submission.code,
            language=submission.language,
            status=result["status"],
            runtime=result.get("runtime"),
            test_cases_passed=result.get("testCasesPassed"),
            total_test_cases=result.get("totalTestCases"),
        ))
        solved = result["status"] == "Accepted"
        row = (
            db.query(UserProblemStatus)
            .filter(
                UserProblemStatus.user_id == user_id,
                UserProblemStatus.problem_id == problem_id,
            )
            .first()
        )
        if row is None:
            db.add(UserProblemStatus(
                user_id=user_id,
                problem_id=problem_id,
                status=UserProblemStatusEnum.solved if solved else UserProblemStatusEnum.attempted,
            ))
        elif solved:
            # A later failed attempt never un-solves a problem.
            row.status = UserProblemStatusEnum.solved
        db.commit()


# The /problems/... aliases let an AWS HTTP API route here without the gateway.
@app.post("/{problemId}/evaluate")
@app.post("/problems/{problemId}/submit")
def evaluate(
    problemId: str,
    submission: CodeSubmission,
    user_id: int = Depends(required_user_id),
):
    db_id, result = _evaluate(problemId, submission, include_hidden=True)
    if db_id is not None:
        try:
            _record(user_id, db_id, submission, result)
        except Exception as e:
            print(f"Error persisting submission: {e}")
    return result


@app.post("/{problemId}/sample")
@app.post("/problems/{problemId}/run")
def run_samples(problemId: str, submission: CodeSubmission):
    return _evaluate(problemId, submission, include_hidden=False)[1]
