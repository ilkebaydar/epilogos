"""Create the first Admin at setup (FR-01: Admins are never created by registration).

    python -m app.db.create_admin admin@example.com
    docker compose exec api python -m app.db.create_admin admin@example.com

The password is asked twice on the terminal (never a command-line argument, so it does not end
up in shell history or `ps`), must have at least 8 characters (NFR-17) and is stored only as a
bcrypt hash (NFR-01).
"""

import argparse
import asyncio
import getpass
import sys

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db.models import Role, RoleName, User
from app.db.session import worker_session

MIN_PASSWORD_LENGTH = 8


class AccountExistsError(Exception):
    """The e-mail already has an account; the script never changes existing accounts."""


async def create_admin(db: AsyncSession, email: str, password: str) -> str:
    """Create a new Admin account for ``email``. Does not commit.

    An existing account is refused and left untouched, whatever its role: this script only
    creates accounts, so it can never silently raise someone's privileges or reset a password.
    Promotions go through the Admin UI (``PATCH /api/users/{id}/role``, FR-03).
    """
    existing = await db.scalar(select(User.id).where(User.email == email))
    if existing is not None:
        raise AccountExistsError(email)

    admin_role = (await db.execute(select(Role).where(Role.name == RoleName.ADMIN))).scalar_one()
    db.add(User(email=email, password_hash=hash_password(password), role_id=admin_role.id))
    await db.flush()
    return "created"


async def _run(email: str, password: str) -> str:
    async with worker_session() as db:
        outcome = await create_admin(db, email, password)
        await db.commit()
        return outcome


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.db.create_admin", description=__doc__)
    parser.add_argument("email", help="e-mail address of the new Admin")
    args = parser.parse_args(argv)

    try:
        email = validate_email(args.email, check_deliverability=False).normalized.lower()
    except EmailNotValidError as exc:
        print(f"Invalid e-mail address: {exc}", file=sys.stderr)
        return 2

    password = getpass.getpass("Password: ")
    if len(password) < MIN_PASSWORD_LENGTH:
        print(f"Password must have at least {MIN_PASSWORD_LENGTH} characters.", file=sys.stderr)
        return 2
    if getpass.getpass("Repeat password: ") != password:
        print("Passwords do not match.", file=sys.stderr)
        return 2

    try:
        outcome = asyncio.run(_run(email, password))
    except AccountExistsError:
        print(
            f"An account for {email} already exists; nothing was changed. "
            "An Admin can change its role on the Users page.",
            file=sys.stderr,
        )
        return 1
    print(f"Admin {email}: {outcome}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
