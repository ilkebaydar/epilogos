"""Review lists and actions for action items and decisions.

Owner: Yunus (WBS-9.1). Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/items/{item_id}")` serves `/api/items/{item_id}`.
Contract: docs/CONTRACTS.md §2.6, §2.8.
"""

from fastapi import APIRouter

router = APIRouter(tags=["items"])
