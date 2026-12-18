"""PeopleOS FastAPI application entrypoint."""

from __future__ import annotations

import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.routers import audit, auth, compliance, documents, hiring, offers, onboarding, org, people, performance, policy_qa, privacy, retention

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://peoples-olive.vercel.app",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    req_id = request.headers.get("X-Request-Id") or f"req_{uuid.uuid4().hex[:12]}"
    request.state.request_id = req_id
    response = await call_next(request)
    response.headers["X-Request-Id"] = req_id
    return response


@app.exception_handler(HTTPException)
async def structured_http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    req_id = getattr(request.state, "request_id", None)
    if isinstance(exc.detail, dict):
        code = exc.detail.get("code", "HTTP_ERROR")
        message = exc.detail.get("message", str(exc.detail))
        details = {k: v for k, v in exc.detail.items() if k not in ("code", "message")}
    else:
        code = "HTTP_ERROR"
        message = str(exc.detail)
        details = {}
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": code, "message": message, "request_id": req_id, "details": details}},
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "peopleos-api"}


api_prefix = settings.api_prefix
app.include_router(auth.router, prefix=api_prefix)
app.include_router(people.router, prefix=api_prefix)
app.include_router(org.router, prefix=api_prefix)
app.include_router(documents.router, prefix=api_prefix)
app.include_router(audit.router, prefix=api_prefix)
app.include_router(privacy.router, prefix=api_prefix)
app.include_router(offers.router, prefix=api_prefix)
app.include_router(onboarding.router, prefix=api_prefix)
app.include_router(compliance.router, prefix=api_prefix)
app.include_router(policy_qa.router, prefix=api_prefix)
app.include_router(performance.router, prefix=api_prefix)
app.include_router(hiring.router, prefix=api_prefix)
app.include_router(retention.router, prefix=api_prefix)
