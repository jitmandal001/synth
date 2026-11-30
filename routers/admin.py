# Level 3: user management. Every route needs manage:users (admin).
from fastapi import APIRouter, Depends, status

from core.dependencies import get_auth_service, require_permission
from routers.auth import to_user_response
from schemas import CreateUserRequest, RoleChangeRequest, UserResponse
from services import AuthService, UserInfo

router = APIRouter(prefix="/admin", tags=["admin"])

# Shared by every route below: 401 without a token, 403 without manage:users.
require_admin = require_permission("manage:users")


@router.get("/users", response_model=list[UserResponse])
async def list_users(
    _: UserInfo = Depends(require_admin),
    auth: AuthService = Depends(get_auth_service),
):
    """Every user with their roles and permissions."""
    return [to_user_response(u) for u in await auth.list_users()]


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: CreateUserRequest,
    _: UserInfo = Depends(require_admin),
    auth: AuthService = Depends(get_auth_service),
):
    """Create a user (default role: contributor). 409 if the email exists."""
    user = await auth.create_user(body.email, body.password, body.roles)
    return to_user_response(await auth.get_user_info(user.id))


@router.post("/users/{user_id}/roles", response_model=UserResponse)
async def add_role(
    user_id: int,
    body: RoleChangeRequest,
    _: UserInfo = Depends(require_admin),
    auth: AuthService = Depends(get_auth_service),
):
    """Give a user a role."""
    return to_user_response(await auth.assign_role(user_id, body.role))


@router.delete("/users/{user_id}/roles/{role}", response_model=UserResponse)
async def remove_role(
    user_id: int,
    role: str,
    admin: UserInfo = Depends(require_admin),
    auth: AuthService = Depends(get_auth_service),
):
    """Take a role away. You can't remove your own admin role."""
    return to_user_response(await auth.remove_role(user_id, role, acting_user_id=admin.id))
