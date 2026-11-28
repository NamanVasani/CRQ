"""Accounts API (S7-T1): the login page, sign up, log in, log out and "who am I".

GET  /login              the login / sign-up page (public)
GET  /api/auth/status    is sign-up open? (public; the login page asks)
POST /api/auth/signup    {"email", "password", "invite" (optional)} → account created and logged in (public, rate limited)
                         S7-T2: with a valid invite code sign-up works even when it is closed, and the
                         new account joins the invite's org with the invite's role.
POST /api/auth/login     {"email", "password"} → logged in (public, rate limited)
POST /api/auth/logout    ends this browser's session
GET  /api/auth/me        the logged-in user

Log-in and sign-up only accept JSON (Content-Type: application/json): a plain HTML form on
another website can't send that, which blocks "login CSRF".
"""
import os

from fastapi import APIRouter, Body, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from app.auth import accounts, orgs, ratelimit
from app.auth.middleware import CSRF_COOKIE, SESSION_COOKIE
from app.config import WEB_DIR
from app.db.session import engine

router = APIRouter()
WRONG_LOGIN = "e-mail or password is wrong"


def client_ip(request):
    return request.client.host if request.client else "unknown"


def is_json(request):
    return request.headers.get("content-type", "").split(";")[0].strip().lower() == "application/json"


def secure_cookies(request):
    """Secure flag: on when CRQ is reached over HTTPS, or when CRQ_COOKIE_SECURE=1 (e.g. behind HTTPS later).
    On plain http://127.0.0.1 some browsers drop Secure cookies, so it follows the connection."""
    return request.url.scheme == "https" or os.getenv("CRQ_COOKIE_SECURE", "").strip() == "1"


def logged_in_response(request, body, status, token, csrf):
    response = JSONResponse(body, status_code=status)
    age = accounts.SESSION_HOURS * 3600
    secure = secure_cookies(request)
    # HttpOnly: page scripts can't read the session cookie. SameSite=Strict: other websites can't send it.
    response.set_cookie(SESSION_COOKIE, token, max_age=age, httponly=True, samesite="strict", secure=secure, path="/")
    # The CSRF token is readable by CRQ's own script only (same-origin), which copies it into a header.
    response.set_cookie(CSRF_COOKIE, csrf, max_age=age, httponly=False, samesite="strict", secure=secure, path="/")
    return response


def too_many(wait):
    return JSONResponse({"ok": False, "errors": [f"too many tries; wait {wait} seconds and try again"]},
                        status_code=429, headers={"Retry-After": str(wait)})


def record_for_each_org(db, user, action, detail):
    """S7-T8: a log-in or sign-up appears in the audit log of every org the person belongs to."""
    from app.auth.scope import Scope
    from app.services import audit
    for org in orgs.user_orgs(db, user.id):
        audit.record(Scope(user_id=user.id, email=user.email, org_id=org["id"], role=org["role"]), action, user.email, detail)


def credentials(data):
    data = data if isinstance(data, dict) else {}
    return data.get("email"), data.get("password")


@router.get("/login", include_in_schema=False)
def login_page():
    return FileResponse(WEB_DIR / "login.html")


@router.get("/api/auth/status")
def auth_status():
    with Session(engine) as db:
        return {"signup_open": accounts.signup_open(db)}


@router.post("/api/auth/signup")
def signup(request: Request, data: dict = Body(...)):
    if not is_json(request):
        return JSONResponse({"ok": False, "errors": ["send JSON"]}, status_code=415)
    ip = client_ip(request)
    if wait := ratelimit.signup_tries.wait_seconds(ip):
        return too_many(wait)
    ratelimit.signup_tries.add(ip)
    email, password = credentials(data)
    invite = data.get("invite") if isinstance(data, dict) else None
    with Session(engine) as db:
        if invite and orgs.valid_invite(db, invite) is None:
            return JSONResponse({"ok": False, "errors": ["this invite code is wrong, used or expired; ask the owner for a new one"]},
                                status_code=403)
        if not invite and not accounts.signup_open(db):
            return JSONResponse({"ok": False, "errors": ["sign-up is closed; ask the owner of your organisation for an invite"]},
                                status_code=403)
        user, errors = accounts.create_user(db, email, password)
        if errors:
            return JSONResponse({"ok": False, "errors": errors}, status_code=422)
        invited = orgs.valid_invite(db, invite) if invite else None
        errors = orgs.place_new_user(db, user, invite)   # S7-T2: which org the new account belongs to
        if errors:
            return JSONResponse({"ok": False, "errors": errors}, status_code=422)
        record_for_each_org(db, user, "account.signup", {"invite": invited.id, "role": invited.role} if invited else {})
        token, csrf, _ = accounts.start_session(db, user)
        return logged_in_response(request, {"ok": True, "email": user.email}, 201, token, csrf)


@router.post("/api/auth/login")
def login(request: Request, data: dict = Body(...)):
    if not is_json(request):
        return JSONResponse({"ok": False, "errors": ["send JSON"]}, status_code=415)
    email, password = credentials(data)
    ip, key = client_ip(request), accounts.normal_email(email)[:accounts.MAX_EMAIL]
    if wait := max(ratelimit.login_tries.wait_seconds(ip), ratelimit.failed_logins.wait_seconds(key)):
        return too_many(wait)
    ratelimit.login_tries.add(ip)
    with Session(engine) as db:
        user = accounts.authenticate(db, email, password)
        if user is None:
            ratelimit.failed_logins.add(key)
            return JSONResponse({"ok": False, "errors": [WRONG_LOGIN]}, status_code=401)
        ratelimit.failed_logins.clear(key)
        record_for_each_org(db, user, "account.login", {"ip": ip})
        token, csrf, _ = accounts.start_session(db, user)
        return logged_in_response(request, {"ok": True, "email": user.email}, 200, token, csrf)


@router.post("/api/auth/logout")
def logout(request: Request):
    with Session(engine) as db:
        accounts.end_session(db, request.cookies.get(SESSION_COOKIE))
    response = JSONResponse({"ok": True})
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return response


@router.get("/api/auth/me")
def me(request: Request):
    user = getattr(request.state, "user", None)
    if user is None:
        return JSONResponse({"ok": False, "error": "log in first"}, status_code=401)
    with Session(engine) as db:
        mine = orgs.user_orgs(db, user["id"])
    current = next((org for org in mine if org["id"] == user.get("org_id")), None)
    return {"ok": True, "email": user["email"], "org": current, "orgs": mine}
