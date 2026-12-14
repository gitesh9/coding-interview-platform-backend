"""HTTP runner: accepts source + input, runs run.sh in a throwaway sandbox.

The same file is copied into every code_runners/<lang>/ directory.

Isolation, when the server runs as root (the Docker Compose setup): every
execution gets its own unprivileged uid and a private workspace, and anything
still running under that uid is killed afterwards. Where the process is already
unprivileged (AWS Lambda) only the process group is killed; isolation then comes
from the platform.
"""
import os
import queue
import shutil
import signal
import subprocess
import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI()

RUN_SCRIPT = os.path.abspath(os.getenv("RUN_SCRIPT", "run.sh"))
SANDBOX_ROOT = os.getenv("SANDBOX_ROOT", "/sandboxes")
EXEC_TIMEOUT_SECONDS = int(os.getenv("EXEC_TIMEOUT", "20"))
MAX_CONCURRENCY = int(os.getenv("MAX_CONCURRENCY", "4"))
MAX_OUTPUT_BYTES = 64 * 1024
FIRST_SANDBOX_UID = 20000

# Only these reach user code: toolchain locations, never service configuration.
PASSTHROUGH_ENV = ("PATH", "LANG", "JAVA_HOME", "RUSTUP_HOME", "CARGO_HOME", "GOROOT")

_uids: "queue.Queue[int]" = queue.Queue()
for _offset in range(MAX_CONCURRENCY):
    _uids.put(FIRST_SANDBOX_UID + _offset)


class ExecuteRequest(BaseModel):
    filename: str          # e.g. "main.py", "Main.java", "main.cpp"
    source: str            # full source code to compile/run
    input: str = ""        # stdin content


class ExecuteResponse(BaseModel):
    status: str            # ok | compile_error | runtime_error | time_limit
    output: str
    error: str
    runtime: str


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/execute", response_model=ExecuteResponse)
def execute(req: ExecuteRequest) -> ExecuteResponse:
    if os.path.basename(req.filename) != req.filename or req.filename.startswith("."):
        raise HTTPException(status_code=400, detail="Invalid filename")

    uid = _uids.get()
    try:
        return _execute(req, uid if os.geteuid() == 0 else None)
    finally:
        _uids.put(uid)


def _execute(req: ExecuteRequest, uid: "int | None") -> ExecuteResponse:
    os.makedirs(SANDBOX_ROOT, exist_ok=True)
    workspace = os.path.join(SANDBOX_ROOT, str(uuid.uuid4()))
    os.mkdir(workspace, 0o700)

    try:
        for name, content in ((req.filename, req.source), ("input.txt", req.input)):
            path = os.path.join(workspace, name)
            with open(path, "w") as f:
                f.write(content or "")
            if uid is not None:
                os.chown(path, uid, uid)
        if uid is not None:
            os.chown(workspace, uid, uid)

        env = {k: os.environ[k] for k in PASSTHROUGH_ENV if k in os.environ}
        env.update(HOME=workspace, TMPDIR=workspace, WORKSPACE=workspace)

        identity = {}
        if uid is not None:
            identity = {"user": uid, "group": uid, "extra_groups": []}
            env["DEDICATED_UID"] = "1"

        process = subprocess.Popen(
            ["bash", RUN_SCRIPT],
            env=env,
            cwd=workspace,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            **identity,
        )
        timed_out = False
        try:
            process.wait(timeout=EXEC_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            _kill(process, uid)

        if timed_out:
            return ExecuteResponse(
                status="time_limit",
                output="",
                error="TIME_LIMIT_EXCEEDED",
                runtime=str(EXEC_TIMEOUT_SECONDS * 1000),
            )

        return ExecuteResponse(
            status=_read(workspace, "status.txt") or "runtime_error",
            output=_read(workspace, "output.txt"),
            error=_read(workspace, "error.txt"),
            runtime=_read(workspace, "time.txt"),
        )
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


def _kill(process: subprocess.Popen, uid: "int | None") -> None:
    """Kill the run and anything it left behind."""
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    if uid is not None:
        # A fork can call setsid() and leave the group, but it cannot leave the uid.
        subprocess.run(
            ["bash", "-c", "kill -9 -1"],
            user=uid, group=uid, extra_groups=[],
            check=False, capture_output=True,
        )
    process.wait()


def _read(workspace: str, name: str) -> str:
    path = os.path.join(workspace, name)
    # User code owns the workspace, so never follow a link it may have planted.
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return ""
    with os.fdopen(fd, "rb") as f:
        try:
            data = f.read(MAX_OUTPUT_BYTES)
        except OSError:
            return ""
    return (data or b"").decode("utf-8", errors="replace").strip()


_baseline_pids: "set[int] | None" = None


def _running_pids() -> "set[int]":
    return {int(name) for name in os.listdir("/proc") if name.isdigit()}


def _reset_environment(baseline: "set[int]") -> None:
    """Lambda reuses environments: remove whatever the last run left behind."""
    for pid in _running_pids() - baseline - {os.getpid()}:
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    for entry in os.scandir("/tmp"):
        if entry.is_dir(follow_symlinks=False):
            shutil.rmtree(entry.path, ignore_errors=True)
        else:
            try:
                os.unlink(entry.path)
            except OSError:
                pass


def lambda_handler(event, context):
    """AWS Lambda entry point: the event is the ExecuteRequest body."""
    global _baseline_pids
    in_lambda = "AWS_LAMBDA_FUNCTION_NAME" in os.environ
    if in_lambda and _baseline_pids is None:
        _baseline_pids = _running_pids()
    try:
        return execute(ExecuteRequest(**event)).model_dump()
    finally:
        if in_lambda:
            _reset_environment(_baseline_pids)
