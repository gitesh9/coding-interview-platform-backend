import os

import httpx

INTERVIEW_SERVICE = os.getenv("INTERVIEW_SERVICE", "http://interview_service:8005")


async def can_access(session_id: str, token: str) -> bool:
    """True if the token's owner is the interviewer or candidate of the session.

    The interview service already enforces this, so ask it rather than copy the
    rule (and the JWT secret) here.
    """
    if not token or not session_id.replace("-", "").isalnum():
        return False
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(
                f"{INTERVIEW_SERVICE}/sessions/{session_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.RequestError as e:
        print(f"Access check failed: {e}")
        return False
    return response.status_code == 200
