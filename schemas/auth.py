# Level 3: request and response shapes for /auth and /admin.
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255, examples=["admin@example.com"])
    password: str = Field(min_length=1, max_length=256)


class RefreshRequest(BaseModel):
    """Body of /auth/refresh and /auth/logout."""
    refresh_token: str = Field(min_length=1)


class TokenResponse(BaseModel):
    access_token: str                             # send as  Authorization: Bearer <this>
    refresh_token: str                            # keep it; send to /auth/refresh when the access token expires
    token_type: str = "bearer"


class UserResponse(BaseModel):
    """A user, their roles, and the permissions those roles grant."""
    id: int
    email: str
    is_active: bool
    roles: list[str]
    permissions: list[str]                        # sorted list (JSON has no sets)


class CreateUserRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=256)  # length rule (8+) is checked by AuthService
    roles: list[str] = Field(default_factory=lambda: ["contributor"])


class RoleChangeRequest(BaseModel):
    role: str = Field(examples=["curator"])
