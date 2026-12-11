"""Meetings: upload and delete (Enes, WBS-2.1); list and detail (Yunus, WBS-3.3).

Owner: Enes + Yunus. Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/meetings")` serves `/api/meetings`.
Contract: docs/CONTRACTS.md §2.6, §2.8.
"""

from fastapi import APIRouter

router = APIRouter(tags=["meetings"])
