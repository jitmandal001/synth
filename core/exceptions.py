# Level 2: the app's own error types.
# Clients, services and repositories raise these instead of fastapi.HTTPException,
# so they don't depend on HTTP and can be reused from a script, a Celery worker
# (Level 6) or an Airflow task (Level 7). The web layer turns each one into a
# status code in a single place (see ERROR_STATUS_CODES in main.py).


class SynthError(Exception):
    """Base class for every expected Synth error. The message is safe to show users."""


# ---- requests and documents (raised by services) ----

class InvalidExtractionRequestError(SynthError):
    """POST /extract got both or neither of abstract and arxiv_id."""


class DocumentNotFoundError(SynthError):
    """No document exists with the requested id."""


# ---- auth (Level 3) ----

class InvalidTokenError(SynthError):
    """The access token is missing its signature, tampered with, expired or the wrong type."""


class NotAuthenticatedError(SynthError):
    """No access token was sent (missing Authorization: Bearer header)."""


class PermissionDeniedError(SynthError):
    """Logged in, but the user's roles don't grant the permission this route needs."""


class InvalidCredentialsError(SynthError):
    """Login failed. Same error for unknown email, wrong password or disabled account."""


class TokenReuseError(SynthError):
    """A refresh token that was already rotated came back: treat it as stolen."""


class UserAlreadyExistsError(SynthError):
    """A user with this email already exists."""


class UserNotFoundError(SynthError):
    """No user with this email or id."""


class RoleNotFoundError(SynthError):
    """No role with this name (roles are seeded by migration 1d3e21a001be)."""


class WeakPasswordError(SynthError):
    """The password is too short."""


class InvalidRoleChangeError(SynthError):
    """A role change that would break things, e.g. an admin removing their own admin role."""


class ExtractionNotFoundError(SynthError):
    """No extraction exists with the requested id."""


# ---- arXiv ----

class InvalidArxivIdError(SynthError):
    """arXiv rejected the ID's format (e.g. "not-an-id")."""


class ArxivPaperNotFoundError(SynthError):
    """The ID is well formed, but arXiv has no paper (or no abstract) for it."""


class ArxivUnavailableError(SynthError):
    """arXiv couldn't be reached or returned an unexpected error."""


# ---- LLM ----

class LLMNotConfiguredError(SynthError):
    """OPENROUTER_API_KEY is missing, so no LLM call can be made."""


class LLMExtractionError(SynthError):
    """The LLM call failed or never returned usable JSON."""
