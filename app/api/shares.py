"""Meeting sharing (FR-41).

Owner: Abdul (WBS-1.2). Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/meetings/{meeting_id}/shares")` serves `/api/meetings/{meeting_id}/shares`.
Contract: docs/CONTRACTS.md §2.6, §2.8.
"""

from fastapi import APIRouter

router = APIRouter(tags=["shares"])
