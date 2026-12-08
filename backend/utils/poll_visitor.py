"""Signed browser identity for public voting."""
import hashlib
import hmac
import os
import re
import secrets

from fastapi import HTTPException, Request, Response

from utils.auth import JWT_SECRET


COOKIE_NAME = "hp_poll_voter"
COOKIE_MAX_AGE = 365 * 24 * 60 * 60
COOKIE_PATH = "/api/polls"
LEGACY_HOME_COOKIE_PATH = "/api/polls/home"
POLL_HEADER = "X-Humorpedia-Poll"


def _digest(purpose: str, token: str) -> str:
    value = f"humorpedia-poll-{purpose}-v1:{token}".encode("utf-8")
    return hmac.new(JWT_SECRET.encode("utf-8"), value, hashlib.sha256).hexdigest()


def set_poll_cache_headers(response: Response, *, authorization: bool = False) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    vary = f"Cookie, {POLL_HEADER}, Sec-Fetch-Site"
    response.headers["Vary"] = f"{vary}, Authorization" if authorization else vary


def browser_poll_voter(request: Request, response: Response, *, surface: str) -> str | None:
    same_origin = request.headers.get("Sec-Fetch-Site") in (None, "same-origin")
    if request.headers.get(POLL_HEADER) != surface or not same_origin:
        if request.method != "GET":
            raise HTTPException(status_code=403, detail="Голосование доступно с сайта")
        return None

    # Browsers send the longer-path cookie first. Starlette keeps the last
    # value, which preserves the shared identity if both paths are present.
    value = request.cookies.get(COOKIE_NAME, "")
    token, separator, signature = value.partition(".")
    # v2 stores a server-derived voter digest rather than a browser-provided token.
    # The legacy token still maps to exactly the same voter and existing votes.
    legacy = bool(re.fullmatch(r"[A-Za-z0-9_-]{43}", token))
    current = bool(re.fullmatch(r"[0-9a-f]{64}", token))
    purpose = "cookie" if legacy else "identity-cookie"
    valid = bool(separator and (legacy or current) and re.fullmatch(r"[0-9a-f]{64}", signature) and
                 hmac.compare_digest(signature, _digest(purpose, token)))
    if request.method != "GET" and not valid:
        raise HTTPException(status_code=401, detail="Обновите опрос и попробуйте снова")

    # Only a home URL receives cookies issued with the previous narrow path.
    cookie_count = sum(part.partition('=')[0].strip() == COOKIE_NAME
                       for part in request.headers.get('Cookie', '').split(';'))
    migrate_home_cookie = surface == "home" and request.method == "GET" and (legacy or cookie_count > 1)
    voter = token
    if not valid or legacy or migrate_home_cookie:
        secure = os.environ.get("ENVIRONMENT") == "production"
        if not valid or legacy:
            voter = _digest("voter", token if valid else secrets.token_urlsafe(32))
            response.set_cookie(COOKIE_NAME, f"{voter}.{_digest('identity-cookie', voter)}",
                                max_age=COOKIE_MAX_AGE, httponly=True, secure=secure,
                                samesite="strict", path=COOKIE_PATH)
        if migrate_home_cookie:
            response.delete_cookie(COOKIE_NAME, path=LEGACY_HOME_COOKIE_PATH, secure=secure,
                                   httponly=True, samesite="strict")
    return "anon-poll:" + voter
