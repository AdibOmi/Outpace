"""Single-user login: one password (APP_PASSWORD), a signed session cookie.

With APP_PASSWORD unset, auth is disabled — convenient on localhost; the
/api/status endpoint reports it so the UI can warn.
"""
import base64
import hashlib
import hmac
import time

from fastapi import HTTPException, Request, Response

import settings

COOKIE = "outpace_session"


def enabled() -> bool:
    return bool(settings.APP_PASSWORD)


def _sign(payload: str) -> str:
    return hmac.new(settings.SESSION_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()


def make_token(now: float | None = None) -> str:
    expires = int((now or time.time()) + settings.SESSION_DAYS * 86400)
    payload = f"v1:{expires}"
    return base64.urlsafe_b64encode(f"{payload}:{_sign(payload)}".encode()).decode()


def valid_token(token: str | None, now: float | None = None) -> bool:
    if not token:
        return False
    try:
        version, expires, signature = base64.urlsafe_b64decode(token.encode()).decode().split(":")
    except (ValueError, UnicodeDecodeError):
        return False
    payload = f"{version}:{expires}"
    return (
        version == "v1"
        and hmac.compare_digest(signature, _sign(payload))
        and int(expires) > (now or time.time())
    )


def check_password(password: str) -> bool:
    if not enabled():
        return True
    return hmac.compare_digest(password.encode(), settings.APP_PASSWORD.encode())


def set_cookie(response: Response, request: Request) -> None:
    response.set_cookie(
        COOKIE,
        make_token(),
        max_age=settings.SESSION_DAYS * 86400,
        httponly=True,
        samesite="lax",
        secure=settings.COOKIE_SECURE or request.url.scheme == "https",
    )


def clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE)


def is_authenticated(request: Request) -> bool:
    return not enabled() or valid_token(request.cookies.get(COOKIE))


def require_auth(request: Request) -> None:
    """FastAPI dependency for every protected route."""
    if not is_authenticated(request):
        raise HTTPException(status_code=401, detail="Not signed in")
