"""Job status and queue position (Yunus, WBS-3.3); re-submit (Enes, WBS-3.2).

Owner: Yunus + Enes. Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/meetings/{meeting_id}/job")` serves `/api/meetings/{meeting_id}/job`.
Contract: docs/CONTRACTS.md §2.6, §2.8.
"""

from fastapi import APIRouter

router = APIRouter(tags=["jobs"])
