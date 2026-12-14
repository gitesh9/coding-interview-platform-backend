"""The collaboration service with an in-process fake Redis, for tests."""
import sys
from pathlib import Path

import fakeredis

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collaboration_service"))

from app import app as service  # noqa: E402

service._redis_client = fakeredis.FakeAsyncRedis(decode_responses=True)
app = service.app
