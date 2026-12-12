"""Admin: list users and change roles.

Owner: Abdul (WBS-1.2). Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/users")` serves `/api/users`.
Contract: docs/CONTRACTS.md §2.6, §2.8. FR-03, FR-06.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, require_role
from app.db.models import Role, RoleName, User
from app.schemas.auth import RoleUpdate, UserOut

router = APIRouter(tags=["users"])

AdminUser = Annotated[User, Depends(require_role(RoleName.ADMIN))]


@router.get("/users", response_model=list[UserOut])
async def list_users(_: AdminUser, db: Annotated[AsyncSession, Depends(get_db)]) -> list[UserOut]:
    users = (await db.execute(select(User).order_by(User.email))).scalars().all()
    return [UserOut.from_user(u) for u in users]


@router.patch("/users/{user_id}/role", response_model=UserOut)
async def change_role(
    user_id: UUID,
    payload: RoleUpdate,
    _: AdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserOut:
    """Set a user's role; it applies to their next request (roles are read per request).

    The last Admin cannot be demoted: there would be nobody left to manage roles or the Jira
    connection, and a new Admin could only be created again from the server shell.
    """
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.role.name == RoleName.ADMIN and payload.role != RoleName.ADMIN:
        # Lock the Admin rows until commit, so two Admins demoting each other at the same moment
        # cannot both see "2 Admins" and leave none.
        admin_ids = (
            (
                await db.execute(
                    select(User.id)
                    .join(Role)
                    .where(Role.name == RoleName.ADMIN)
                    .with_for_update(of=User)
                )
            )
            .scalars()
            .all()
        )
        if len(admin_ids) == 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This is the last Admin; make another user Admin first",
            )
    user.role = (await db.execute(select(Role).where(Role.name == payload.role))).scalar_one()
    await db.commit()
    await db.refresh(user)
    return UserOut.from_user(user)
