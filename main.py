# Level 2: main.py only builds the app and plugs the pieces together.
# Routes live in routers/, logic in services/, SQL in repositories/,
# outside APIs in clients/, settings and wiring in core/.
#
# POST /extract path, step 1 of 10: the request enters here.
# Next: routers/extraction.py
from fastapi import FastAPI

from core.error_handlers import register_exception_handlers
from routers import admin, auth, documents, extraction, extractions, health

app = FastAPI(                                    # the web application object uvicorn runs
    title="Synth API",                            # name shown on /docs
    description="A research intelligence backend",
    version="0.3.0",  # Level 3: authentication and permissions
)

register_exception_handlers(app)                  # any SynthError → JSON error with the right status

app.include_router(health.router)                 # adds GET /, /health (public), /config-check
app.include_router(auth.router)                   # Level 3: /auth/login, /refresh, /logout, /me
app.include_router(extraction.router)             # adds POST /extract  ← this path
app.include_router(documents.router)              # adds GET /documents, /documents/{id}
app.include_router(extractions.router)            # Level 3: PATCH /extractions/{id}/review
app.include_router(admin.router)                  # Level 3: /admin/users ...
