"""Jira connection, test, user search and export.

Owner: İlke (WBS-10.1/10.2). Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/jira/connection")` serves `/api/jira/connection`.
Contract: docs/CONTRACTS.md §2.6, §2.8.
"""

from fastapi import APIRouter

router = APIRouter(tags=["jira"])
