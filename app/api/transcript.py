"""Transcript, speaker rename and media stream with HTTP 206 Range.

Owner: Yunus (WBS-11.2). Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/meetings/{id}/transcript")` serves `/api/meetings/{id}/transcript`.
Contract: docs/CONTRACTS.md §2.6, §2.8.
"""

from fastapi import APIRouter

router = APIRouter(tags=["transcript"])
