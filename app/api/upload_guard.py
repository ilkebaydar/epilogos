"""Refuses a bad upload before its body is read (Abdul, WBS-12.4; review of PR #26, point 5).

FastAPI reads the whole body of a request, and writes an uploaded file to a temporary file, before
the endpoint's own checks run. Without this guard anybody could fill the disk without a login.

``UploadGuard`` runs before that, for ``POST /api/meetings`` only:

1. no valid access token: 401, the same answer as ``get_current_user``. Only the token is checked,
   without the database; the endpoint still loads the user and checks the role (FR-07);
2. a declared size (``Content-Length``) over the limit: 413 with the file size rule (FR-08, AC-06).

A missing or false ``Content-Length`` is not caught here: ``max_body_size`` on the routes counts
the bytes that really arrive (``app/main.py``, ``app/api/meetings.py``).

Known limits: a Viewer, or a user deleted since the token was issued, is only refused after the
upload; the number of uploads per user is not limited.
"""

from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.deps import _access_token, _unauthorized
from app.core.config import get_settings
from app.core.security import TokenError, decode_token
from app.services.uploads import UploadLimits, size_rejected, upload_body_limit

UPLOAD_PATH = "/api/meetings"


class UploadGuard:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        refusal = None
        if scope["type"] == "http" and (scope["method"], scope["path"]) == ("POST", UPLOAD_PATH):
            refusal = _refusal(Request(scope))
        await (refusal or self._app)(scope, receive, send)


def _refusal(request: Request) -> JSONResponse | None:
    try:
        decode_token(_access_token(request) or "", expected_type="access")
    except TokenError:
        error = _unauthorized()
        return JSONResponse({"detail": error.detail}, error.status_code, headers=error.headers)

    limits = UploadLimits.from_settings(get_settings())
    declared = request.headers.get("content-length", "")
    if declared.isdecimal() and int(declared) > upload_body_limit(limits):
        return JSONResponse(
            {"detail": size_rejected(limits.max_bytes).message},
            status.HTTP_413_CONTENT_TOO_LARGE,
        )
    return None
