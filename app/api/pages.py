"""Server-rendered pages (CONTRACTS §2.6). Owner: Yunus.

Every page route lives here; nobody else edits this file. A route only renders its template: the
page's JavaScript loads data from the REST API with ``apiFetch`` (``static/js/api.js``), which
redirects to ``/login`` on 401. Template owners: ``partials/review.html`` + ``static/js/review.js``
(Abdul, UI-06), ``admin_jira.html`` + ``static/js/admin_jira.js`` (İlke, UI-07), the rest Yunus.
"""

from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import get_settings
from app.workers.stages import stages_for_mode

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=TEMPLATES_DIR)

router = APIRouter(include_in_schema=False, default_response_class=HTMLResponse)


def render(request: Request, name: str, active: str = "", **context: Any) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        name,
        {"inference_mode": get_settings().inference_mode, "active": active, **context},
    )


@router.get("/login")
async def login_page(request: Request) -> HTMLResponse:  # UI-01 (login + register)
    return render(request, "login.html")


@router.get("/")
async def meetings_page(request: Request) -> HTMLResponse:  # UI-02
    return render(request, "meetings.html", active="meetings")


@router.get("/upload")
async def upload_page(request: Request) -> HTMLResponse:  # UI-03
    s = get_settings()
    return render(
        request,
        "upload.html",
        active="upload",
        max_upload_mb=s.max_upload_mb,
        max_duration_min=s.max_duration_min,
        # Speakers are separated in local mode, and in cloud mode with the remote service.
        speaker_count=s.inference_mode == "local" or s.remote_diarization,
        diarizes="diarizing" in stages_for_mode(
            s.inference_mode, remote_diarization=s.remote_diarization
        ),
    )


@router.get("/meetings/{meeting_id}/progress")
async def progress_page(request: Request, meeting_id: UUID) -> HTMLResponse:  # UI-04
    return render(request, "progress.html", active="meetings", meeting_id=meeting_id)


@router.get("/meetings/{meeting_id}")
async def meeting_page(request: Request, meeting_id: UUID) -> HTMLResponse:  # UI-05, UI-06, UI-09
    return render(request, "meeting.html", active="meetings", meeting_id=meeting_id)


@router.get("/admin/jira")
async def admin_jira_page(request: Request) -> HTMLResponse:  # UI-07
    return render(request, "admin_jira.html", active="admin_jira")


@router.get("/admin/users")
async def admin_users_page(request: Request) -> HTMLResponse:  # UI-08
    return render(request, "admin_users.html", active="admin_users")
