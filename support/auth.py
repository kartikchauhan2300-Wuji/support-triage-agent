"""Signed, expiring, scoped bearer tokens (JWT, HS256)."""

import os
import time

import jwt
from dotenv import load_dotenv
from mcp.server.auth.provider import AccessToken

from support import config

SCOPE_TICKETS = "tickets:write"
SCOPE_OPS = "ops:notify"
SCOPE_EMAIL = "email:request"
ALL_SCOPES = (SCOPE_TICKETS, SCOPE_OPS, SCOPE_EMAIL)

ALGORITHM = "HS256"
MIN_SECRET_LENGTH = 32


def load_secret() -> str:
    load_dotenv(config.SERVER_ENV_FILE)
    secret = os.getenv("JWT_SECRET", "")
    if len(secret) < MIN_SECRET_LENGTH:
        raise RuntimeError("JWT_SECRET is missing or too short. Run: python issue_token.py")
    return secret


def issue_token(secret: str, client_id: str, scopes: list[str], ttl_seconds: int) -> str:
    unknown = set(scopes) - set(ALL_SCOPES)
    if unknown:
        raise ValueError(f"Unknown scopes: {', '.join(sorted(unknown))}")
    now = int(time.time())
    claims = {
        "iss": config.TOKEN_ISSUER,
        "aud": config.TOKEN_AUDIENCE,
        "sub": client_id,
        "scope": " ".join(scopes),
        "iat": now,
        "exp": now + ttl_seconds,
    }
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


class JWTVerifier:
    """Implements the MCP SDK's TokenVerifier protocol."""

    def __init__(self, secret: str) -> None:
        self._secret = secret

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=[ALGORITHM],
                audience=config.TOKEN_AUDIENCE,
                issuer=config.TOKEN_ISSUER,
                options={"require": ["exp", "iat", "sub", "aud", "iss"]},
            )
        except jwt.InvalidTokenError:
            return None
        return AccessToken(
            token=token,
            client_id=claims["sub"],
            subject=claims["sub"],
            scopes=str(claims.get("scope", "")).split(),
            expires_at=claims["exp"],
            resource=config.TOKEN_AUDIENCE,
            claims=claims,
        )
