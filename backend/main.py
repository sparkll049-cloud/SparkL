import logging
import os
import time
from contextlib import asynccontextmanager
from app.routers.payments import router as payments_router
from app.core.idle_session import idle_session_error
import logging
import os
import time
from contextlib import asynccontextmanager
from app.routers.payments import router as payments_router
from app.core.idle_session import idle_session_error

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

logger = logging.getLogger("sparkl")

from app.routers import (
    dashboard,
    admin_lookup,
    study,
    admin_community,
    admin_questions,
    admin_users,
    admin_answers,
    admin_overview,
    avatar,
    viewer,
    courses,
    uploads,
    tus_uploads,
    questions,
    answers,
    community,
    quiz,
    bookmarks,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


app = FastAPI(title="SparkL API", lifespan=lifespan)

IDLE_TIMEOUT_SECONDS = int(os.getenv("SPARKL_IDLE_TIMEOUT_SECONDS", "3600"))


@app.middleware("http")
async def enforce_browser_idle_timeout(request: Request, call_next):
    """Reject browser API calls made with an activity timestamp older than 1 hour.

    The frontend records genuine user activity in localStorage and sends that
    timestamp with API requests. Requests from integrations that do not send
    the optional SparkL header retain the existing Bearer-token behaviour.
    """
    authorization = request.headers.get("authorization", "")
    activity_value = request.headers.get("x-sparkl-last-activity")

    if authorization.lower().startswith("bearer "):
        error_reason = idle_session_error(
            activity_value,
            now_ms=int(time.time() * 1000),
            timeout_seconds=IDLE_TIMEOUT_SECONDS,
        )
        if error_reason:
            return JSONResponse(
                status_code=401,
                content={"detail": "session_expired", "reason": error_reason},
                headers={"Cache-Control": "no-store"},
            )

    return await call_next(request)

default_origins = "http://localhost:3000"
raw_origins = os.getenv("ALLOWED_ORIGINS", default_origins)

# Trim whitespace and trailing slashes so a stray space or copy-pasted "/"
# in the env var doesn't silently break every cross-origin request
# (the browser reports this as a generic "Failed to fetch").
allowed_origins = [
    origin.strip().rstrip("/")
    for origin in raw_origins.split(",")
    if origin.strip()
]

if not allowed_origins:
    allowed_origins = [default_origins]

if allowed_origins == [default_origins] and os.getenv("ENV", "").lower() in (
    "prod",
    "production",
):
    logger.warning(
        "ALLOWED_ORIGINS is not set in production — only %s is allowed. "
        "Cross-origin requests from your real frontend domain will fail.",
        default_origins,
    )

logger.info("CORS allowed_origins=%s", allowed_origins)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(dashboard.router)
app.include_router(admin_lookup.router)
app.include_router(admin_community.router)
app.include_router(admin_questions.router)
app.include_router(admin_users.router)
app.include_router(admin_answers.router)
app.include_router(admin_overview.router)
app.include_router(avatar.router)
app.include_router(viewer.router)
app.include_router(courses.router)
app.include_router(uploads.router)
app.include_router(tus_uploads.router)
app.include_router(questions.router)
app.include_router(answers.router)
app.include_router(community.router)
app.include_router(payments_router)
app.include_router(study.router)
app.include_router(quiz.router)
app.include_router(bookmarks.router)


@app.get("/")
def root():
    return {"status": "SparkL API running"}
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

logger = logging.getLogger("sparkl")

from app.routers import (
    dashboard,
    admin_lookup,
    study,
    admin_community,
    admin_questions,
    admin_users,
    admin_answers,
    admin_overview,
    avatar,
    viewer,
    courses,
    uploads,
    tus_uploads,
    questions,
    answers,
    community,
    quiz,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


app = FastAPI(title="SparkL API", lifespan=lifespan)

IDLE_TIMEOUT_SECONDS = int(os.getenv("SPARKL_IDLE_TIMEOUT_SECONDS", "3600"))


@app.middleware("http")
async def enforce_browser_idle_timeout(request: Request, call_next):
    """Reject browser API calls made with an activity timestamp older than 1 hour.

    The frontend records genuine user activity in localStorage and sends that
    timestamp with API requests. Requests from integrations that do not send
    the optional SparkL header retain the existing Bearer-token behaviour.
    """
    authorization = request.headers.get("authorization", "")
    activity_value = request.headers.get("x-sparkl-last-activity")

    if authorization.lower().startswith("bearer "):
        error_reason = idle_session_error(
            activity_value,
            now_ms=int(time.time() * 1000),
            timeout_seconds=IDLE_TIMEOUT_SECONDS,
        )
        if error_reason:
            return JSONResponse(
                status_code=401,
                content={"detail": "session_expired", "reason": error_reason},
                headers={"Cache-Control": "no-store"},
            )

    return await call_next(request)

default_origins = "http://localhost:3000"
raw_origins = os.getenv("ALLOWED_ORIGINS", default_origins)

# Trim whitespace and trailing slashes so a stray space or copy-pasted "/"
# in the env var doesn't silently break every cross-origin request
# (the browser reports this as a generic "Failed to fetch").
allowed_origins = [
    origin.strip().rstrip("/")
    for origin in raw_origins.split(",")
    if origin.strip()
]

if not allowed_origins:
    allowed_origins = [default_origins]

if allowed_origins == [default_origins] and os.getenv("ENV", "").lower() in (
    "prod",
    "production",
):
    logger.warning(
        "ALLOWED_ORIGINS is not set in production — only %s is allowed. "
        "Cross-origin requests from your real frontend domain will fail.",
        default_origins,
    )

logger.info("CORS allowed_origins=%s", allowed_origins)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(dashboard.router)
app.include_router(admin_lookup.router)
app.include_router(admin_community.router)
app.include_router(admin_questions.router)
app.include_router(admin_users.router)
app.include_router(admin_answers.router)
app.include_router(admin_overview.router)
app.include_router(avatar.router)
app.include_router(viewer.router)
app.include_router(courses.router)
app.include_router(uploads.router)
app.include_router(tus_uploads.router)
app.include_router(questions.router)
app.include_router(answers.router)
app.include_router(community.router)
app.include_router(payments_router)
app.include_router(study.router)
app.include_router(quiz.router)


@app.get("/")
def root():
    return {"status": "SparkL API running"}