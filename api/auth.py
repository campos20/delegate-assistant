"""Login with the WCA website (OAuth authorization code with PKCE), for Delegates only.

The WCA token is used once, to read the user's ID and Delegate status, and then dropped. The
session is a signed cookie that holds only the ID.
"""

import base64
import hashlib
import logging
import secrets
from typing import Annotated
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer

from api.settings import Settings

WCA = "https://www.worldcubeassociation.org"
# Listed one by one so that an unknown new status is refused.
DELEGATE_STATUSES = {
    "senior_delegate",
    "regional_delegate",
    "delegate",
    "junior_delegate",
    "trainee_delegate",
}
LOGIN_SECONDS = 10 * 60
# Delegate status is checked at login, so this is also how long a former Delegate keeps access.
SESSION_SECONDS = 12 * 3600

log = logging.getLogger("api")


def _serializer(settings: Settings, salt: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.session_secret, salt=salt)


def _read(settings: Settings, request: Request, name: str, max_age: int) -> dict | None:
    try:
        return _serializer(settings, name).loads(request.cookies.get(name, ""), max_age=max_age)
    except BadSignature:  # also covers expired ones
        return None


def _write(settings: Settings, response: Response, name: str, value: dict, max_age: int) -> None:
    response.set_cookie(
        name,
        _serializer(settings, name).dumps(value),
        max_age=max_age,
        path="/api",
        httponly=True,
        secure=settings.secure,
        samesite="lax",  # the cookie must survive the redirect from the WCA website
    )


def current_user(request: Request) -> int:
    session = _read(request.app.state.settings, request, "session", SESSION_SECONDS)
    if session is None:
        raise HTTPException(401, "login_required")
    return session["id"]


User = Annotated[int, Depends(current_user)]
router = APIRouter()


@router.get("/login")
def login(request: Request) -> RedirectResponse:
    settings = request.app.state.settings
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    query = urlencode(
        {
            "client_id": settings.wca_client_id,
            "redirect_uri": settings.redirect_uri,
            "response_type": "code",
            "scope": "public",
            "state": state,
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
            "code_challenge_method": "S256",
        }
    )
    response = RedirectResponse(f"{WCA}/oauth/authorize?{query}", 302)
    _write(settings, response, "login", {"state": state, "verifier": verifier}, LOGIN_SECONDS)
    return response


@router.get("/callback")
def callback(
    request: Request, code: str = "", state: str = "", error: str = ""
) -> RedirectResponse:
    settings = request.app.state.settings
    pending = _read(settings, request, "login", LOGIN_SECONDS)
    if pending is None or not secrets.compare_digest(pending["state"].encode(), state.encode()):
        return _finish(settings, "login_failed")
    if error or not code:
        return _finish(settings, "login_cancelled" if error == "access_denied" else "login_failed")
    try:
        me = _fetch_me(request.app.state.http, settings, code, pending["verifier"])
        user_id, status = int(me["id"]), me.get("delegate_status")
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
        log.warning("WCA login failed: %s", type(e).__name__)
        return _finish(settings, "login_failed")
    if status not in DELEGATE_STATUSES:
        return _finish(settings, "not_delegate")
    response = _finish(settings)
    _write(settings, response, "session", {"id": user_id}, SESSION_SECONDS)
    return response


def _fetch_me(http: httpx.Client, settings: Settings, code: str, verifier: str) -> dict:
    token = http.post(
        f"{WCA}/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": settings.wca_client_id,
            "client_secret": settings.wca_client_secret,
            "redirect_uri": settings.redirect_uri,
            "code": code,
            "code_verifier": verifier,
        },
    )
    token.raise_for_status()
    me = http.get(
        f"{WCA}/api/v0/me", headers={"Authorization": f"Bearer {token.json()['access_token']}"}
    )
    me.raise_for_status()
    return me.json()["me"]


def _finish(settings: Settings, error: str | None = None) -> RedirectResponse:
    response = RedirectResponse(f"{settings.base_url}/" + (f"?error={error}" if error else ""), 302)
    response.delete_cookie("login", path="/api")
    return response


@router.post("/logout", status_code=204)
def logout() -> Response:
    response = Response(status_code=204)
    response.delete_cookie("session", path="/api")
    return response


@router.get("/me")
def me(user: User) -> dict:
    return {"id": user}
