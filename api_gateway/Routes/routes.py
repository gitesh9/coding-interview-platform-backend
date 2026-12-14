import asyncio
import os
from urllib.parse import urlencode

import httpx
import websockets
from fastapi import APIRouter, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from .rate_limit import limit

AUTH_SERVICE = os.getenv("AUTH_SERVICE", "http://auth_service:8001")
GET_SERVICE = os.getenv("GET_SERVICE", "http://get_service:8002")
CODE_EVALUATION_SERVICE = os.getenv("CODE_EVALUATIONS_SERVICE", "http://code_evaluations_service:8003")
COLLABORATION_SERVICE = os.getenv("COLLABORATION_SERVICE", "http://collaboration_service:8004")
INTERVIEW_SERVICE = os.getenv("INTERVIEW_SERVICE", "http://interview_service:8005")
AI_SERVICE = os.getenv("AI_SERVICE", "http://ai_results_service:8006")

# Judging runs every test case in turn, so it gets longer than a plain request.
EVALUATION_TIMEOUT = 120.0
AI_TIMEOUT = 60.0

router = APIRouter()


async def _proxy(request: Request, url: str, timeout: float = 15.0) -> JSONResponse:
    if request.url.query:
        url += f"?{request.url.query}"
    headers = {
        name: value
        for name, value in request.headers.items()
        if name.lower() in ("authorization", "content-type", "accept")
    }
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.request(
                request.method, url, headers=headers, content=await request.body()
            )
    except httpx.RequestError as e:
        print(f"Gateway request to {url} failed: {e}")
        return JSONResponse(status_code=502, content={"detail": "Service unavailable"})

    try:
        content = response.json()
    except ValueError:
        content = {"detail": "Unexpected response from service"}
    return JSONResponse(status_code=response.status_code, content=content)


@router.post("/auth/{path:path}", dependencies=[limit("auth", 20)])
async def proxy_auth(path: str, request: Request):
    return await _proxy(request, f"{AUTH_SERVICE}/{path}")


@router.get("/get/problems", dependencies=[limit("search", 30)])
async def proxy_search(request: Request):
    return await _proxy(request, f"{GET_SERVICE}/problems")


@router.get("/get/{path:path}")
async def proxy_get(path: str, request: Request):
    return await _proxy(request, f"{GET_SERVICE}/{path}")


@router.post("/problems/{problem_id}/run", dependencies=[limit("execute", 20)])
@router.post("/problems/{problem_id}/sample", dependencies=[limit("execute", 20)])
async def proxy_run(problem_id: str, request: Request):
    return await _proxy(request, f"{CODE_EVALUATION_SERVICE}/{problem_id}/sample", EVALUATION_TIMEOUT)


@router.post("/problems/{problem_id}/submit", dependencies=[limit("execute", 20)])
@router.post("/problems/{problem_id}/evaluate", dependencies=[limit("execute", 20)])
async def proxy_submit(problem_id: str, request: Request):
    return await _proxy(request, f"{CODE_EVALUATION_SERVICE}/{problem_id}/evaluate", EVALUATION_TIMEOUT)


@router.get("/interviews/sessions")
@router.post("/interviews/sessions")
async def proxy_sessions(request: Request):
    return await _proxy(request, f"{INTERVIEW_SERVICE}/sessions")


@router.post("/interviews/sessions/join", dependencies=[limit("join", 10)])
async def proxy_session_join(request: Request):
    return await _proxy(request, f"{INTERVIEW_SERVICE}/sessions/join")


@router.patch("/interviews/sessions/{session_id}/end")
async def proxy_session_end(session_id: str, request: Request):
    return await _proxy(request, f"{INTERVIEW_SERVICE}/sessions/{session_id}/end")


@router.get("/interviews/sessions/{session_id}")
async def proxy_session_detail(session_id: str, request: Request):
    return await _proxy(request, f"{INTERVIEW_SERVICE}/sessions/{session_id}")


@router.post("/ai/{path:path}", dependencies=[limit("ai", 15)])
async def proxy_ai(path: str, request: Request):
    return await _proxy(request, f"{AI_SERVICE}/{path}", AI_TIMEOUT)


@router.websocket("/collab/{session_id}")
async def proxy_collab_ws(websocket: WebSocket, session_id: str):
    token = websocket.query_params.get("token", "")
    ws_url = COLLABORATION_SERVICE.replace("http", "ws", 1)
    try:
        # Connect upstream first so a rejected token rejects the client handshake.
        backend = await websockets.connect(f"{ws_url}/ws/{session_id}?{urlencode({'token': token})}")
    except Exception:
        await websocket.close(code=1008)
        return

    await websocket.accept()

    async def to_backend():
        try:
            while True:
                await backend.send(await websocket.receive_text())
        except WebSocketDisconnect:
            pass

    async def to_client():
        async for message in backend:
            await websocket.send_text(message)

    # Whichever side closes first ends both directions.
    tasks = [asyncio.create_task(to_backend()), asyncio.create_task(to_client())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await backend.close()
        try:
            await websocket.close()
        except (RuntimeError, WebSocketDisconnect):
            pass  # the client already closed
