# Level 3: all SQL for users, roles and permissions.
# Methods flush but don't commit: the service decides when an operation is
# complete and calls commit() once (see AuthService in Step 6).
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from models import Permission, Role, User, role_permissions, user_roles


class UserRepository:
    def __init__(self, session: AsyncSession):
        self.session = session                    # this request's session (from get_db)

    # ---------- reads ----------

    async def get_by_email(self, email: str) -> User | None:
        result = await self.session.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()

    async def get_by_id(self, user_id: int) -> User | None:
        return await self.session.get(User, user_id)   # lookup by primary key

    async def get_permissions(self, user_id: int) -> set[str]:
        """Every permission name the user has through any role. One query."""
        query = (
            select(Permission.name)
            .join(role_permissions, role_permissions.c.permission_id == Permission.id)
            .join(user_roles, user_roles.c.role_id == role_permissions.c.role_id)
            .where(user_roles.c.user_id == user_id)
        )
        result = await self.session.execute(query)
        return set(result.scalars().all())        # set: a permission from 2 roles counts once

    async def get_role_names(self, user_id: int) -> list[str]:
        query = (
            select(Role.name)
            .join(user_roles, user_roles.c.role_id == Role.id)
            .where(user_roles.c.user_id == user_id)
            .order_by(Role.name)
        )
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def list_users(self) -> list[User]:
        result = await self.session.execute(select(User).order_by(User.id))
        return list(result.scalars().all())

    async def get_role_by_name(self, name: str) -> Role | None:
        result = await self.session.execute(select(Role).where(Role.name == name))
        return result.scalar_one_or_none()

    # ---------- writes (flush, no commit) ----------

    async def create_user(self, email: str, hashed_password: str) -> User:
        user = User(email=email, hashed_password=hashed_password)
        self.session.add(user)
        await self.session.flush()                # sends the INSERT so user.id is known
        return user

    async def assign_role(self, user_id: int, role_id: int) -> None:
        """Give the user a role. Does nothing if they already have it."""
        exists = await self.session.execute(
            select(user_roles).where(
                user_roles.c.user_id == user_id, user_roles.c.role_id == role_id
            )
        )
        if exists.first() is None:
            await self.session.execute(
                insert(user_roles).values(user_id=user_id, role_id=role_id)
            )

    async def remove_role(self, user_id: int, role_id: int) -> None:
        await self.session.execute(
            delete(user_roles).where(
                user_roles.c.user_id == user_id, user_roles.c.role_id == role_id
            )
        )

    async def commit(self) -> None:
        await self.session.commit()
