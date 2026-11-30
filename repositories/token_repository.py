# Level 3: all SQL for refresh tokens. Only hashes are ever stored or searched.
# Methods flush but don't commit: rotation (mark old used + add new) must be
# saved together, so the service calls commit() once at the end.
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models import RefreshToken


def _now() -> datetime:
    return datetime.now(timezone.utc)


class TokenRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def add(
        self, *, user_id: int, token_hash: str, family_id: uuid.UUID, expires_at: datetime
    ) -> RefreshToken:
        token = RefreshToken(
            user_id=user_id, token_hash=token_hash, family_id=family_id, expires_at=expires_at
        )
        self.session.add(token)
        await self.session.flush()                # token.id is now known
        return token

    async def get_by_hash(
        self, token_hash: str, *, for_update: bool = False
    ) -> RefreshToken | None:
        query = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        if for_update:
            # Lock the row until commit: two refreshes racing with the same token
            # run one after the other, so the second one sees it already used.
            query = query.with_for_update()
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def mark_used(self, token: RefreshToken, replaced_by_id: int) -> None:
        """Rotation: this token is spent; record which token replaced it."""
        token.revoked_at = _now()
        token.replaced_by_id = replaced_by_id
        await self.session.flush()

    async def revoke(self, token: RefreshToken) -> None:
        """Logout of one token (no-op if already revoked)."""
        if token.revoked_at is None:
            token.revoked_at = _now()
            await self.session.flush()

    async def revoke_family(self, family_id: uuid.UUID) -> int:
        """Reuse detected: kill every still-valid token from that login. Returns how many."""
        result = await self.session.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=_now())
        )
        return result.rowcount

    async def revoke_all_for_user(self, user_id: int) -> int:
        """Log the user out everywhere. Returns how many tokens were revoked."""
        result = await self.session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=_now())
        )
        return result.rowcount

    async def commit(self) -> None:
        await self.session.commit()
