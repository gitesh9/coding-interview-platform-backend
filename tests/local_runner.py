"""Stand-in for the language runners, for tests on machines without Docker.

Runs Python and JavaScript only, with NO sandboxing. Never expose it.
"""
import os
import shutil
import subprocess
import sys
import tempfile

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI()


class ExecuteRequest(BaseModel):
    filename: str
    source: str
    input: str = ""


@app.post("/execute")
def execute(req: ExecuteRequest):
    command = sys.executable if req.filename.endswith(".py") else shutil.which("node")
    with tempfile.TemporaryDirectory() as workspace:
        path = os.path.join(workspace, req.filename)
        with open(path, "w", encoding="utf-8") as f:
            f.write(req.source)
        try:
            run = subprocess.run(
                [command, path], input=req.input, capture_output=True, text=True, timeout=3
            )
        except subprocess.TimeoutExpired:
            return {"status": "time_limit", "output": "", "error": "TIME_LIMIT_EXCEEDED", "runtime": "2000"}
    status = "ok" if run.returncode == 0 else "runtime_error"
    return {"status": status, "output": run.stdout.strip(), "error": run.stderr.strip(), "runtime": "1"}
