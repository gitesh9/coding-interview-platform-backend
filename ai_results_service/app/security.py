import os
from typing import Optional

import jwt
from fastapi import Header, HTTPException

JWT_ALGORITHM = "HS256"


def _secret() -> str:
    secret = os.getenv("JWT_SECRET_KEY")
    if not secret:
        raise RuntimeError("JWT_SECRET_KEY must be set")
    return secret


JWT_SECRET = _secret()


def optional_user_id(authorization: str = Header(default="")) -> Optional[int]:
    if not authorization.startswith("Bearer "):
        return None
    try:
        payload = jwt.decode(authorization[7:], JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        return None


def required_user_id(authorization: str = Header(default="")) -> int:
    user_id = optional_user_id(authorization)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Sign in required")
    return user_id
