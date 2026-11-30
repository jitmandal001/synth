"""Log a user out everywhere: revoke every refresh token they hold.

Use it when an account may be compromised. Their access tokens still work
until they expire (at most ACCESS_TOKEN_MINUTES), but no new ones can be issued.

Run from the project root:
    python scripts/revoke_sessions.py someone@example.com
"""
import argparse
import asyncio
import sys
from pathlib import Path

# Level 3: find the project root so `core`, `services`, ... can be imported.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import SessionLocal, engine
from core.exceptions import SynthError
from repositories import TokenRepository, UserRepository
from services import AuthService


async def revoke(email: str) -> int:
    try:
        async with SessionLocal() as session:
            service = AuthService(UserRepository(session), TokenRepository(session))
            return await service.revoke_all_sessions(email)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Revoke all of a user's sessions.")
    parser.add_argument("email")
    args = parser.parse_args()

    try:
        count = asyncio.run(revoke(args.email))
    except SynthError as exc:                      # unknown email
        sys.exit(f"Error: {exc}")

    print(f"Revoked {count} active session token(s) for {args.email.strip().lower()}.")
    print("They must log in again once their current access token expires.")


if __name__ == "__main__":
    main()
