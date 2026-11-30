# Level 2: routers are the thin HTTP layer. Each route reads the request,
# calls one service method and returns the result. No SQL, no business rules.
from routers import admin, auth, documents, extraction, extractions, health

__all__ = ["admin", "auth", "documents", "extraction", "extractions", "health"]
