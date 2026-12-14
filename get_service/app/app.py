import os
import threading

from fastapi import FastAPI

from .db.session import Base, engine
from .grpc_server import serve
from .routes import all_routes

app = FastAPI()
for sub_routes in all_routes:
    for route in sub_routes:
        app.include_router(route)

Base.metadata.create_all(bind=engine)

# Disabled on AWS Lambda, where code evaluation reads the database directly.
if os.getenv("GRPC_ENABLED", "true").lower() == "true":
    threading.Thread(target=serve, daemon=True).start()
