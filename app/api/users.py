"""Admin: list users and change roles.

Owner: Abdul (WBS-1.2). Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/users")` serves `/api/users`.
Contract: docs/CONTRACTS.md §2.6, §2.8.
"""

from fastapi import APIRouter

router = APIRouter(tags=["users"])
