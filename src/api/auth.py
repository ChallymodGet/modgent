"""
Who is making the request.

Local mode has one user and no sign-in. Hosted mode requires a session token
from the sign-in provider: an RS256 JWT, checked against the provider's
public keys (JWKS), issuer, expiry, and the origins allowed to use it. Any
failure is a 401. Nothing here is provider-specific beyond those settings.
"""
from functools import lru_cache

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.api.config import settings
from src.api.models import LOCAL_USER

_bearer = HTTPBearer(auto_error=False)
# Small clock differences between the provider and this server.
_LEEWAY_SECONDS = 10


@lru_cache(maxsize=1)
def _jwks_client() -> jwt.PyJWKClient:
    return jwt.PyJWKClient(settings.auth_jwks_url, cache_keys=True, lifespan=3600)


def _unauthorized(detail: str = "Sign in to continue.") -> HTTPException:
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def verify_token(token: str) -> str:
    """Returns the user id in a valid session token, or raises a 401."""
    try:
        key = _jwks_client().get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            issuer=settings.auth_issuer,
            leeway=_LEEWAY_SECONDS,
            options={"require": ["exp", "iat", "iss", "sub"], "verify_aud": False},
        )
    except jwt.PyJWTError:
        raise _unauthorized("Your session is invalid or has expired. Sign in again.")

    allowed = settings.auth_authorized_parties
    if allowed and claims.get("azp") not in allowed:
        raise _unauthorized("This session was issued for a different site.")

    user_id = str(claims["sub"]).strip()
    # "local" is reserved for the single-user install's own rows.
    if not user_id or user_id == LOCAL_USER:
        raise _unauthorized()
    return user_id


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> str:
    if settings.app_mode == "local":
        return LOCAL_USER
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized()
    return verify_token(credentials.credentials)
