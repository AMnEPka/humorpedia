"""Signed browser identity for public voting on the homepage."""
import hashlib
import hmac
import os
import secrets

from fastapi import HTTPException, Request, Response

from utils.auth import JWT_SECRET


COOKIE_NAME = "hp_poll_voter"
COOKIE_MAX_AGE = 365 * 24 * 60 * 60


def _digest(purpose: str, token: str) -> str:
    value = f"humorpedia-poll-{purpose}-v1:{token}".encode("utf-8")
    return hmac.new(JWT_SECRET.encode("utf-8"), value, hashlib.sha256).hexdigest()


def home_poll_voter(request: Request, response: Response) -> str | None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Cookie"
    value = request.cookies.get(COOKIE_NAME, "")
    token, separator, signature = value.partition(".")
    valid = bool(separator and len(token) == 43 and len(signature) == 64 and
                 signature.isascii() and hmac.compare_digest(signature, _digest("cookie", token)))
    from_home = (request.headers.get("X-Humorpedia-Poll") == "home" and
                 request.headers.get("Sec-Fetch-Site") in (None, "same-origin"))
    if not from_home:
        if request.method != "GET":
            raise HTTPException(status_code=403, detail="Голосование доступно с сайта")
        return None
    if request.method != "GET" and not valid:
        raise HTTPException(status_code=401, detail="Обновите опрос и попробуйте снова")
    if not valid:
        token = secrets.token_urlsafe(32)
        response.set_cookie(COOKIE_NAME, f"{token}.{_digest('cookie', token)}",
                            max_age=COOKIE_MAX_AGE, httponly=True,
                            secure=os.environ.get("ENVIRONMENT") == "production",
                            samesite="strict", path="/api/polls/home")
    return "anon-poll:" + _digest("voter", token)
