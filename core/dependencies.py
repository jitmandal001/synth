# Level 2: dependency providers. Routes declare what they need, e.g.
#     service: IngestionService = Depends(get_ingestion_service)
# and FastAPI builds the chain for each request:
#     get_db -> get_document_repository -> get_ingestion_service
# Within one request every provider runs once and its result is shared, so all
# services in that request use the same database session.
# In tests (Level 4) any link can be swapped with app.dependency_overrides,
# e.g. a fake repository or a SQLite session, without touching routes or services.
#
# POST /extract path, step 4 of 10: FastAPI runs get_ingestion_service, which
# needs get_document_repository, which needs get_db (step 5, core/database.py).
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.exceptions import (
    InvalidTokenError,
    NotAuthenticatedError,
    PermissionDeniedError,
    UserNotFoundError,
)
from core.security import decode_access_token
from repositories import DocumentRepository, TokenRepository, UserRepository
from services import AuthService, DocumentService, IngestionService, UserInfo


def get_document_repository(
    db: AsyncSession = Depends(get_db),           # FastAPI first opens a DB session
) -> DocumentRepository:
    return DocumentRepository(db)                 # repository that uses that session


def get_document_service(
    repository: DocumentRepository = Depends(get_document_repository),
) -> DocumentService:
    return DocumentService(repository)            # (GET /documents path, not this one)


def get_ingestion_service(
    repository: DocumentRepository = Depends(get_document_repository),  # needs the repository first
) -> IngestionService:
    return IngestionService(repository)           # handed to the route as `service`


# ---------- Level 3: authentication ----------

def get_auth_service(db: AsyncSession = Depends(get_db)) -> AuthService:
    # Both repositories share this request's session, so one commit saves both.
    return AuthService(UserRepository(db), TokenRepository(db))


# Reads "Authorization: Bearer <token>" and adds the 🔒 Authorize button to /docs.
# auto_error=False: we raise our own NotAuthenticatedError (→ 401) instead of FastAPI's 403.
bearer_scheme = HTTPBearer(auto_error=False, description="Paste the access_token from POST /auth/login")


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    auth: AuthService = Depends(get_auth_service),
) -> UserInfo:
    """Who is calling? 401 if there's no token, or it's bad, expired, or for a disabled user."""
    if credentials is None:
        raise NotAuthenticatedError("Not authenticated. Send Authorization: Bearer <access_token>.")
    user_id = decode_access_token(credentials.credentials)   # signature + expiry → user id
    try:
        user = await auth.get_user_info(user_id)             # roles + permissions from the DB
    except UserNotFoundError:
        raise InvalidTokenError("Invalid or expired token.") from None  # user deleted since login
    if not user.is_active:
        raise InvalidTokenError("Invalid or expired token.")             # account disabled
    return user


def require_permission(permission: str):
    """Build a dependency that lets the route run only if the user has `permission`.

    Routes name a permission, never a role:
        user: UserInfo = Depends(require_permission("ingest:document"))
    Which roles grant it is data in the database (role_permissions).
    """
    async def check(user: UserInfo = Depends(get_current_user)) -> UserInfo:
        if permission not in user.permissions:
            raise PermissionDeniedError(f"Missing permission: {permission}.")
        return user
    return check
