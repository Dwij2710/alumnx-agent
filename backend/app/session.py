"""A signed cookie gives each browser its own private user id, with no sign-up."""
import hashlib
import hmac
import uuid

from fastapi import Request, Response
from itsdangerous import BadSignature, URLSafeSerializer, URLSafeTimedSerializer

from .config import get_settings

COOKIE = "alumnx_session"
MAX_AGE = 180 * 24 * 3600


def _secret() -> str:
    secret = get_settings().session_secret.get_secret_value()
    if len(secret) < 32:
        raise RuntimeError("SESSION_SECRET is missing or too short")
    return secret


def current_user(request: Request, response: Response) -> uuid.UUID:
    signer = URLSafeSerializer(_secret(), salt="user")
    try:
        user_id = uuid.UUID(signer.loads(request.cookies.get(COOKIE, "")))
    except (BadSignature, ValueError, TypeError):
        user_id = uuid.uuid4()
    local = request.url.hostname in ("127.0.0.1", "localhost")
    response.set_cookie(COOKIE, signer.dumps(str(user_id)), max_age=MAX_AGE, httponly=True, samesite="lax", secure=not local)
    return user_id


ADMIN_COOKIE = "alumnx_dashboard"
ADMIN_HOURS = 12


def _admin_signer() -> URLSafeTimedSerializer:
    # Changing the dashboard password signs everyone out.
    password = get_settings().dashboard_password.get_secret_value()
    return URLSafeTimedSerializer(_secret(), salt=f"dashboard:{hashlib.sha256(password.encode()).hexdigest()}")


def sign_in(request: Request, response: Response, password: str) -> bool:
    expected = get_settings().dashboard_password.get_secret_value()
    if not expected or not hmac.compare_digest(password.encode(), expected.encode()):
        return False
    response.set_cookie(
        ADMIN_COOKIE, _admin_signer().dumps("ok"), max_age=ADMIN_HOURS * 3600, httponly=True, samesite="strict",
        secure=request.url.hostname not in ("127.0.0.1", "localhost"), path="/api/admin",
    )
    return True


def dashboard_is_open() -> bool:
    """Without a DASHBOARD_PASSWORD, anyone can see the dashboard. Alumnx asked for this during the Talent Hunt."""
    return not get_settings().dashboard_password.get_secret_value()


def is_admin(request: Request) -> bool:
    if dashboard_is_open():
        return True
    try:
        return _admin_signer().loads(request.cookies.get(ADMIN_COOKIE, ""), max_age=ADMIN_HOURS * 3600) == "ok"
    except BadSignature:
        return False


def visitor_key(request: Request) -> str:
    """A scrambled form of the visitor's address, so rate limits work without storing the address."""
    address = request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown")
    return hmac.new(_secret().encode(), address.encode(), hashlib.sha256).hexdigest()[:24]
