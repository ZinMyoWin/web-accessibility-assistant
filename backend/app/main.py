"""Compose the FastAPI application; endpoint implementations live in app.api."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import auth, preferences, repairs, scans, system
from app.api.mcp import router as mcp_router
from app.config import get_allowed_origins, get_allowed_origin_regex
from app.services.auth_service import warn_about_missing_jwt_secret
from app.services.email_service import warn_about_email_settings
from app.services.scan_jobs import fail_interrupted_scans

warn_about_missing_jwt_secret()
warn_about_email_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """FastAPI runs the part before ``yield`` once, before it accepts requests."""
    fail_interrupted_scans()
    yield


app = FastAPI(title="Web Accessibility Assistant API", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def describe_wrong_input(_request: Request, error: RequestValidationError) -> JSONResponse:
    """Say what is wrong, but do not send the input back.

    FastAPI repeats the input in its answer. That fails when the input is not
    normal text, and it would also repeat a password.
    """
    details = [
        {key: value for key, value in detail.items() if key != "input"}
        for detail in error.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(details)})


app.include_router(mcp_router)
app.include_router(system.router)
app.include_router(scans.router)
app.include_router(auth.router)
app.include_router(repairs.router)
app.include_router(preferences.router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_origins(),
    allow_origin_regex=get_allowed_origin_regex(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
