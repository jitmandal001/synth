"""Check every Synth endpoint, with authentication and permissions, against a running server.

Creates three temporary users (admin, contributor, curator) directly in the
database, runs the checks over HTTP, then deletes them. No LLM calls, no changes
to real documents.

Start the app first, then in a second terminal:
    python scripts/smoke_test_for_L3.py
    python scripts/smoke_test_for_L3.py --base-url http://127.0.0.1:8001
"""
import argparse
import asyncio
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import delete

from core.database import SessionLocal, engine
from models import User
from repositories import TokenRepository, UserRepository
from services import AuthService

parser = argparse.ArgumentParser()
parser.add_argument("--base-url", default="http://127.0.0.1:8000")
args = parser.parse_args()

PASSWORD = "smoke-test-password"
USERS = {
    "admin": "smoke-admin@example.com",
    "contributor": "smoke-contributor@example.com",
    "curator": "smoke-curator@example.com",
}
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name:<52} {detail}")


def call(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(args.base_url + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        return exc.code, json.loads(raw) if raw else None


def run_db(work):
    """Run one async DB job; dispose the pool so the next asyncio.run gets fresh connections."""
    async def go():
        try:
            async with SessionLocal() as session:
                return await work(session)
        finally:
            await engine.dispose()
    return asyncio.run(go())


async def create_users(session):
    await session.execute(delete(User).where(User.email.in_(USERS.values())))
    await session.commit()
    auth = AuthService(UserRepository(session), TokenRepository(session))
    for role, email in USERS.items():
        await auth.create_user(email, PASSWORD, [role])


async def delete_users(session):
    await session.execute(delete(User).where(User.email.in_(USERS.values())))  # tokens + role links cascade
    await session.commit()


try:
    call("GET", "/health")
except urllib.error.URLError:
    sys.exit(f"Synth is not running at {args.base_url}. Start it first.")

run_db(create_users)
try:
    # ---- public ----
    check("GET / is public", call("GET", "/")[0] == 200)
    check("GET /health is public", call("GET", "/health")[0] == 200)

    # ---- login ----
    tokens = {}
    for role, email in USERS.items():
        status, body = call("POST", "/auth/login", {"email": email, "password": PASSWORD})
        tokens[role] = body
        check(f"login as {role}", status == 200 and body["token_type"] == "bearer", str(status))
    status, body = call("POST", "/auth/login", {"email": USERS["admin"], "password": "wrong-password"})
    check("wrong password → 401", status == 401, str(status))
    status, body2 = call("POST", "/auth/login", {"email": "nobody@example.com", "password": PASSWORD})
    check("unknown email → same 401 message", status == 401 and body2 == body, str(status))

    access = {role: pair["access_token"] for role, pair in tokens.items()}

    # ---- who am I ----
    status, me = call("GET", "/auth/me", token=access["curator"])
    check("/auth/me shows roles + permissions", status == 200 and me["roles"] == ["curator"]
          and me["permissions"] == ["read:document", "review:extraction"], str(status))
    check("/auth/me without token → 401", call("GET", "/auth/me")[0] == 401)
    check("/auth/me with garbage token → 401", call("GET", "/auth/me", token="not.a.token")[0] == 401)

    # ---- permissions per role (no LLM calls, no data changes) ----
    # Each row: (method, path, body, {who: expected status}).
    # 400/404 for an allowed role means "got past auth, then the request itself was rejected".
    matrix = [
        ("GET", "/documents", None, {"none": 401, "contributor": 200, "curator": 200, "admin": 200}),
        ("POST", "/extract", {}, {"none": 401, "curator": 403, "contributor": 400, "admin": 400}),
        ("PATCH", "/extractions/999999999/review", {"status": "approved"},
         {"none": 401, "contributor": 403, "curator": 404, "admin": 404}),
        ("GET", "/config-check", None, {"none": 401, "contributor": 403, "curator": 403, "admin": 200}),
        ("GET", "/admin/users", None, {"none": 401, "contributor": 403, "curator": 403, "admin": 200}),
    ]
    for method, path, body, expected in matrix:
        got = {who: call(method, path, body, None if who == "none" else access[who])[0] for who in expected}
        check(f"{method} {path}", got == expected, " ".join(f"{k}={v}" for k, v in got.items()))

    status, docs = call("GET", "/documents", token=access["contributor"])
    if docs:
        check("GET /documents/{id} with read:document", call("GET", f"/documents/{docs[0]['id']}", token=access["contributor"])[0] == 200)

    status, body = call("GET", "/config-check", token=access["admin"])
    check("/config-check reports auth but no secret key", status == 200 and body["auth"]["jwt_secret_key_configured"] is True
          and "jwt_secret_key" not in body["auth"])

    # ---- refresh rotation + reuse detection + logout ----
    first = tokens["contributor"]
    status, second = call("POST", "/auth/refresh", {"refresh_token": first["refresh_token"]})
    check("refresh → new token pair", status == 200 and second["refresh_token"] != first["refresh_token"], str(status))
    status, body = call("POST", "/auth/refresh", {"refresh_token": first["refresh_token"]})
    check("replayed refresh token → 401 (reuse detected)", status == 401, str(status))
    status, _ = call("POST", "/auth/refresh", {"refresh_token": second["refresh_token"]})
    check("…and that session's newest token is revoked too", status == 401, str(status))

    status, pair = call("POST", "/auth/login", {"email": USERS["curator"], "password": PASSWORD})
    check("logout → 204", call("POST", "/auth/logout", {"refresh_token": pair["refresh_token"]})[0] == 204)
    check("refresh after logout → 401", call("POST", "/auth/refresh", {"refresh_token": pair["refresh_token"]})[0] == 401)
finally:
    run_db(delete_users)

passed = sum(results)
print(f"\n{passed}/{len(results)} checks passed")
sys.exit(0 if passed == len(results) else 1)
