"""Serve the local prediction form and its assets through the existing API."""

from pathlib import Path

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from fastapi import APIRouter

ASSETS = Path(__file__).with_name("static")
router = APIRouter()


@router.get("/", include_in_schema=False)
def prediction_page() -> FileResponse:
    """Return a self-contained form whose requests use the monitored prediction API."""
    return FileResponse(
        ASSETS / "index.html",
        headers={
            "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        },
    )


def static_files() -> StaticFiles:
    """Expose only packaged UI assets, without directory listings or symlink traversal."""
    return StaticFiles(directory=ASSETS, follow_symlink=False)
