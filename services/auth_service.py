# Level 3: the authentication logic. Uses core/security.py (the tools) and the
# user/token repositories (the SQL). Knows nothing about HTTP: routes (Step 7)
# and scripts call it, and it raises core.exceptions errors on failure.
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from core.config import get_settings
from core.exceptions import (
    InvalidCredentialsError,
    InvalidRoleChangeError,
    InvalidTokenError,
    RoleNotFoundError,
    TokenReuseError,
    UserAlreadyExistsError,
    UserNotFoundError,
    WeakPasswordError,
)
from core.security import (
    create_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)
from models import RefreshToken, User
from repositories import TokenRepository, UserRepository

MIN_PASSWORD_LENGTH = 8

# Hashed once at startup. Login checks a password against it when the email is
# unknown, so "unknown email" takes as long as "wrong password" and response
# times don't reveal which emails have accounts.
_DUMMY_HASH = hash_password("timing-equalizer-not-a-real-password")


@dataclass
class TokenPair:
    """What login and refresh return to the client."""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


@dataclass
class UserInfo:
    """Who a user is and what they may do (used by /auth/me and permission checks)."""
    id: int
    email: str
    is_active: bool
    roles: list[str]
    permissions: set[str]


def normalize_email(email: str) -> str:
    """ " Asha@X.com " and "asha@x.com" are the same account."""
    return email.strip().lower()


def _now() -> datetime:
    return datetime.now(timezone.utc)


class AuthService:
    def __init__(self, users: UserRepository, tokens: TokenRepository):
        self.users = users
        self.tokens = tokens
        # Both repositories share one request session, so one commit saves both.

    # ---------- login / refresh / logout ----------

    async def login(self, email: str, password: str) -> TokenPair:
        """Check the password and start a new session (a new token family)."""
        user = await self.users.get_by_email(normalize_email(email))
        if user is None:
            verify_password(password, _DUMMY_HASH)           # same work as a real check
            raise InvalidCredentialsError("Incorrect email or password.")
        if not verify_password(password, user.hashed_password) or not user.is_active:
            raise InvalidCredentialsError("Incorrect email or password.")

        pair, _ = await self._issue_tokens(user.id, family_id=uuid.uuid4())
        await self.tokens.commit()
        return pair

    async def refresh(self, raw_refresh_token: str) -> TokenPair:
        """Rotate: spend this refresh token, return a new pair in the same family.

        A token that was already rotated coming back means someone copied it:
        revoke the whole family so both the thief and the real user must log in.
        """
        token = await self.tokens.get_by_hash(
            hash_refresh_token(raw_refresh_token), for_update=True
        )
        if token is None:
            raise InvalidTokenError("Invalid or expired refresh token.")

        if token.revoked_at is not None:
            if token.replaced_by_id is not None:              # it was rotated before → reuse
                await self.tokens.revoke_family(token.family_id)
                await self.tokens.commit()
                raise TokenReuseError(
                    "Refresh token was already used. This session was revoked; log in again."
                )
            raise InvalidTokenError("Invalid or expired refresh token.")  # logged out / revoked

        if token.expires_at <= _now():
            raise InvalidTokenError("Invalid or expired refresh token.")

        user = await self.users.get_by_id(token.user_id)
        if user is None or not user.is_active:                # account disabled since login
            await self.tokens.revoke(token)
            await self.tokens.commit()
            raise InvalidTokenError("Invalid or expired refresh token.")

        pair, new_token = await self._issue_tokens(user.id, family_id=token.family_id)
        await self.tokens.mark_used(token, replaced_by_id=new_token.id)
        await self.tokens.commit()                            # old spent + new saved together
        return pair

    async def logout(self, raw_refresh_token: str) -> None:
        """End this session (this device). Unknown tokens are ignored."""
        token = await self.tokens.get_by_hash(hash_refresh_token(raw_refresh_token))
        if token is not None:
            await self.tokens.revoke_family(token.family_id)
            await self.tokens.commit()

    async def revoke_all_sessions(self, email: str) -> int:
        """Log a user out everywhere. Returns how many refresh tokens were revoked."""
        user = await self.users.get_by_email(normalize_email(email))
        if user is None:
            raise UserNotFoundError(f"No user with email {normalize_email(email)}.")
        count = await self.tokens.revoke_all_for_user(user.id)
        await self.tokens.commit()
        return count

    # ---------- users ----------

    async def create_user(self, email: str, password: str, role_names: list[str]) -> User:
        """Create a user with a hashed password and the given roles, in one transaction."""
        email = normalize_email(email)
        if len(password) < MIN_PASSWORD_LENGTH:
            raise WeakPasswordError(
                f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
            )
        if await self.users.get_by_email(email) is not None:
            raise UserAlreadyExistsError(f"A user with email {email} already exists.")

        roles = []
        for name in role_names:                               # check every role before writing
            role = await self.users.get_role_by_name(name)
            if role is None:
                raise RoleNotFoundError(f"Unknown role: {name}.")
            roles.append(role)

        user = await self.users.create_user(email, hash_password(password))
        for role in roles:
            await self.users.assign_role(user.id, role.id)
        await self.users.commit()
        return user

    async def list_users(self) -> list[UserInfo]:
        return [await self.get_user_info(user.id) for user in await self.users.list_users()]

    async def assign_role(self, user_id: int, role_name: str) -> UserInfo:
        """Give a user a role (no-op if they already have it)."""
        user, role = await self._user_and_role(user_id, role_name)
        await self.users.assign_role(user.id, role.id)
        await self.users.commit()
        return await self.get_user_info(user.id)

    async def remove_role(self, user_id: int, role_name: str, *, acting_user_id: int) -> UserInfo:
        """Take a role away. An admin can't remove their own admin role (no lock-out)."""
        user, role = await self._user_and_role(user_id, role_name)
        if user.id == acting_user_id and role.name == "admin":
            raise InvalidRoleChangeError("You can't remove your own admin role.")
        await self.users.remove_role(user.id, role.id)
        await self.users.commit()
        return await self.get_user_info(user.id)

    async def _user_and_role(self, user_id: int, role_name: str):
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise UserNotFoundError(f"No user with id {user_id}.")
        role = await self.users.get_role_by_name(role_name)
        if role is None:
            raise RoleNotFoundError(f"Unknown role: {role_name}.")
        return user, role

    async def get_user_info(self, user_id: int) -> UserInfo:
        """Roles and permissions for a user id (e.g. the id inside an access token)."""
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise UserNotFoundError(f"No user with id {user_id}.")
        return UserInfo(
            id=user.id,
            email=user.email,
            is_active=user.is_active,
            roles=await self.users.get_role_names(user.id),
            permissions=await self.users.get_permissions(user.id),
        )

    # ---------- helpers ----------

    async def _issue_tokens(
        self, user_id: int, *, family_id: uuid.UUID
    ) -> tuple[TokenPair, RefreshToken]:
        """New access token + new refresh token (only its hash is stored)."""
        raw, token_hash = new_refresh_token()
        row = await self.tokens.add(
            user_id=user_id,
            token_hash=token_hash,
            family_id=family_id,
            expires_at=_now() + timedelta(days=get_settings().refresh_token_days),
        )
        return TokenPair(create_access_token(user_id), raw), row
