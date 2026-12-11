import hashlib
import os
import secrets
from time import time
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

LOCAL_HOSTS = ["localhost", "127.0.0.1"]
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
COOKIE = "contextforge_session"
CSRF_HEADER = "X-ContextForge-CSRF"
SESSION_SECONDS = 7 * 24 * 60 * 60
router = APIRouter(prefix="/api/v1/auth")


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Sessions:
    def __init__(self, database):
        self.db = database
        self.workspaces = {
            digest(token) for token in os.getenv("CONTEXTFORGE_TOKEN", "").split(",")
            if token.strip()
        }
        self.origin = os.getenv("CONTEXTFORGE_ORIGIN", "")
        if self.origin:
            url = urlsplit(self.origin)
            if (
                not url.hostname or url.username is not None
                or self.origin != f"{url.scheme}://{url.netloc}"
                or not (url.scheme == "https" or (
                    url.scheme == "http" and url.hostname in LOCAL_HOSTS
                ))
            ):
                raise ValueError("CONTEXTFORGE_ORIGIN must be an HTTPS or loopback HTTP origin")
        self.secure = self.origin.startswith("https://")
        self.cookie = "__Host-" + COOKIE if self.secure else COOKIE
        self.cookie_path = "/" if self.secure else "/api/v1"
        self.ttl = int(os.getenv("CONTEXTFORGE_SESSION_SECONDS", str(SESSION_SECONDS)))
        if self.ttl <= 0:
            raise ValueError("CONTEXTFORGE_SESSION_SECONDS must be positive")

        with database.connect() as db:
            db.execute("DELETE FROM auth_sessions WHERE expires<=?", (int(time()),))
            for row in db.execute("SELECT DISTINCT workspace FROM auth_sessions").fetchall():
                if row["workspace"] not in self.workspaces:
                    db.execute("DELETE FROM auth_sessions WHERE workspace=?", (row["workspace"],))

    def check_origin(self, request):
        expected = self.origin or f"http://{request.url.netloc}"
        if request.headers.getlist("origin") != [expected] or request.headers.getlist(CSRF_HEADER) != ["1"]:
            raise HTTPException(403, "Request must come from the configured dashboard origin")

    def workspace(self, token):
        candidate = digest(token)
        for workspace in self.workspaces:
            if secrets.compare_digest(candidate, workspace):
                return workspace
        raise unauthorized()

    def lookup(self, request):
        secret = request.cookies.get(self.cookie)
        if secret:
            with self.db.connect() as db:
                row = db.execute(
                    "SELECT workspace FROM auth_sessions WHERE digest=? AND expires>?",
                    (digest(secret), int(time())),
                ).fetchone()
            if row and row["workspace"] in self.workspaces:
                return row["workspace"]
        raise unauthorized()

    def revoke(self, db, request):
        secret = request.cookies.get(self.cookie)
        if secret:
            db.execute("DELETE FROM auth_sessions WHERE digest=?", (digest(secret),))


def unauthorized():
    return HTTPException(
        401, "Sign in with your local workspace token", headers={"WWW-Authenticate": "Bearer"}
    )


def scope(request: Request):
    sessions = request.app.state.sessions
    authorization = request.headers.getlist("authorization")
    if authorization:
        if (
            len(authorization) == 1 and authorization[0].startswith("Bearer ")
            and len(authorization[0]) <= 4103
        ):
            return sessions.workspace(authorization[0][7:])
        raise unauthorized()
    workspace = sessions.lookup(request)
    if request.method not in SAFE_METHODS:
        sessions.check_origin(request)
    return workspace


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=4096)


@router.post("/login")
def login(body: Login, request: Request, response: Response):
    sessions = request.app.state.sessions
    sessions.check_origin(request)
    workspace = sessions.workspace(body.token)
    secret = secrets.token_urlsafe(32)
    now = int(time())
    with sessions.db.connect() as db:
        db.execute("DELETE FROM auth_sessions WHERE expires<=?", (now,))
        sessions.revoke(db, request)
        db.execute(
            "INSERT INTO auth_sessions VALUES(?,?,?)",
            (digest(secret), workspace, now + sessions.ttl),
        )
    response.set_cookie(
        sessions.cookie, secret, max_age=sessions.ttl, path=sessions.cookie_path,
        secure=sessions.secure, httponly=True, samesite="strict",
    )
    return {"authenticated": True}


@router.get("/session")
def session(workspace=Depends(scope)):
    return {"authenticated": True}


@router.post("/logout")
def logout(request: Request, response: Response):
    sessions = request.app.state.sessions
    sessions.check_origin(request)
    with sessions.db.connect() as db:
        sessions.revoke(db, request)
    response.delete_cookie(
        sessions.cookie, path=sessions.cookie_path,
        secure=sessions.secure, httponly=True, samesite="strict",
    )
    return {"authenticated": False}
