"""Create a user (an admin by default). The password is typed hidden, never echoed.

Run from the project root:
    python scripts/create_admin.py you@example.com
    python scripts/create_admin.py curator@example.com --role curator
"""
import argparse
import asyncio
import getpass
import sys
from pathlib import Path

# Level 3: find the project root so `core`, `services`, ... can be imported.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import SessionLocal, engine
from core.exceptions import SynthError
from repositories import TokenRepository, UserRepository
from services import AuthService


async def create(email: str, password: str, roles: list[str]) -> None:
    try:
        async with SessionLocal() as session:
            service = AuthService(UserRepository(session), TokenRepository(session))
            user = await service.create_user(email, password, roles)
            info = await service.get_user_info(user.id)
    finally:
        await engine.dispose()

    print(f"Created user {info.id}: {info.email}")
    print(f"  roles:       {', '.join(info.roles)}")
    print(f"  permissions: {', '.join(sorted(info.permissions))}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a Synth user.")
    parser.add_argument("email")
    parser.add_argument(
        "--role", action="append", dest="roles",
        help="role to assign (repeatable). Default: admin",
    )
    args = parser.parse_args()
    roles = args.roles or ["admin"]

    password = getpass.getpass("Password: ")              # typed hidden
    if password != getpass.getpass("Repeat password: "):
        sys.exit("Passwords don't match.")

    try:
        asyncio.run(create(args.email, password, roles))
    except SynthError as exc:                              # duplicate email, weak password, unknown role
        sys.exit(f"Error: {exc}")


if __name__ == "__main__":
    main()
