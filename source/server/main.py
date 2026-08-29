"""Website-only Morning Brief application."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from server.realtime_routes import router as realtime_router
from server.setup_routes import router as setup_router
from server.web_routes import router as web_router
from server.x_routes import router as x_router

app = FastAPI(title="Shenzhou Morning Brief", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5190", "http://localhost:5190"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(setup_router)
app.include_router(web_router)
app.include_router(x_router)
app.include_router(realtime_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "product": "morning-brief-web"}
