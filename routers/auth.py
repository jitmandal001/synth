# Level 3: log in, refresh, log out, and "who am I". Thin: each route calls AuthService.
from fastapi import APIRouter, Depends, status

from core.dependencies import get_auth_service, get_current_user
from schemas import LoginRequest, RefreshRequest, TokenResponse, UserResponse
from services import AuthService, UserInfo

router = APIRouter(prefix="/auth", tags=["auth"])


def to_user_response(user: UserInfo) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        is_active=user.is_active,
        roles=user.roles,
        permissions=sorted(user.permissions),
    )


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, auth: AuthService = Depends(get_auth_service)):
    """Email + password → access token (15 min) + refresh token (7 days)."""
    pair = await auth.login(body.email, body.password)
    return TokenResponse(access_token=pair.access_token, refresh_token=pair.refresh_token)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(body: RefreshRequest, auth: AuthService = Depends(get_auth_service)):
    """Spend a refresh token, get a new pair. Reusing an old one ends the session (401)."""
    pair = await auth.refresh(body.refresh_token)
    return TokenResponse(access_token=pair.access_token, refresh_token=pair.refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: RefreshRequest, auth: AuthService = Depends(get_auth_service)):
    """End this session: its refresh tokens stop working. The access token expires on its own."""
    await auth.logout(body.refresh_token)


@router.get("/me", response_model=UserResponse)
async def me(user: UserInfo = Depends(get_current_user)):
    """The logged-in user, their roles and permissions."""
    return to_user_response(user)
