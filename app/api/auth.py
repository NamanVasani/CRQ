"""Accounts API (S7-T1): the login page, sign up, log in, log out and "who am I".

GET  /login              the login / sign-up page (public)
GET  /api/auth/status    is sign-up open? (public; the login page asks)
POST /api/auth/signup    {"email", "password", "invite" (optional), and (R1-B, optional, ignored with an invite) "business_name",
                          "sector", "employees", "turnover_inr"} → account created and logged in (public, rate limited)
                         S7-T2: with a valid invite code sign-up works even when it is closed, and the
                         new account joins the invite's org with the invite's role.
POST /api/auth/login     {"email", "password"} → logged in (public, rate limited)
                         S7-T9: with 2FA on, the answer is {"two_factor": true} and only a short-lived
                         "half logged in" cookie (crq_2fa) that opens nothing but the next call.
POST /api/auth/login/2fa {"code"} 6-digit app code or a recovery code → logged in (public, rate limited)
POST /api/auth/logout    ends this browser's session
GET  /api/auth/me        the logged-in user

S7-T9 two-factor log-in (any logged-in person, for their own account):
GET  /api/auth/2fa          on or off, recovery codes left
POST /api/auth/2fa/setup    a new secret: QR code (drawn locally) + the secret as text; 2FA is NOT on yet
POST /api/auth/2fa/enable   {"code"} the first code from the app → 2FA on + 10 recovery codes (shown once)
POST /api/auth/2fa/disable  {"password", "code"} → 2FA off

SEC-T1:
POST /api/auth/password     {"current", "new"} → your new password; all your sessions end and this browser
                            gets a fresh one (wrong current passwords count like wrong log-ins)

Log-in and sign-up only accept JSON (Content-Type: application/json): a plain HTML form on
another website can't send that, which blocks "login CSRF".
"""
import ipaddress
import os

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from app.auth import accounts, orgs, ratelimit, twofactor
from app.demo import public as public_demo
from app.auth.middleware import CSRF_COOKIE, PENDING_COOKIE, SESSION_COOKIE
from app.config import WEB_DIR
from app.customer import profile
from app.db.models import Org, User
from app.risk.settings import write_setting
from app.db.session import engine

router = APIRouter()
WRONG_LOGIN = "e-mail or password is wrong"
WRONG_CODE = "this code is wrong or was already used; type the newest code from your app, or a recovery code"
NO_PENDING = "your log-in step expired or is missing; type your e-mail and password again"


def trusted_proxies():
    """Deep test: the reverse proxies CRQ trusts (CRQ_TRUSTED_PROXIES or TRUSTED_PROXIES: comma-separated IPs or
    networks, e.g. "127.0.0.1, 10.0.0.0/8"). Empty by default: X-Forwarded-For is then never believed."""
    text = os.getenv("CRQ_TRUSTED_PROXIES") or os.getenv("TRUSTED_PROXIES") or ""
    networks = []
    for part in text.split(","):
        try:
            networks.append(ipaddress.ip_network(part.strip(), strict=False))
        except ValueError:
            continue
    return networks


def _trusted(address, networks):
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(ip in network for network in networks)


def client_ip(request):
    """The real client's IP for rate limits. Behind a trusted proxy, the right-most X-Forwarded-For address that is not
    itself a trusted proxy (a client can put anything at the left of the header, so only what our proxies added counts).
    From any other address the header is ignored and the socket address is used."""
    peer = request.client.host if request.client else "unknown"
    networks = trusted_proxies()
    if not networks or not _trusted(peer, networks):
        return peer
    hops = [hop.strip() for hop in request.headers.get("x-forwarded-for", "").split(",") if hop.strip()]
    for hop in reversed(hops):
        try:
            ipaddress.ip_address(hop)
        except ValueError:
            return peer   # a broken header: don't guess
        if not _trusted(hop, networks):
            return hop
    return hops[0] if hops else peer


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
    if request.cookies.get(PENDING_COOKIE):   # S7-T9: the half-logged-in cookie is done
        response.delete_cookie(PENDING_COOKIE, path="/", secure=secure, httponly=True, samesite="strict")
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
        status = {"signup_open": accounts.signup_open(db)}
    if (hint := public_demo.login_hint()) is not None:   # S9-T3: the shared demo log-in, fictional data only
        status["demo_login"] = hint
    return status


def business_answers(data):
    """R1-B: the sign-up questions (all optional): business name, sector, people, yearly turnover in ₹.
    Returns ({"name": …, "profile": {…}}, errors)."""
    if not isinstance(data, dict):
        return {}, []
    answers, errors = {}, []
    name = data.get("business_name")
    if name not in (None, ""):
        clean_name, errors = orgs.check_name(name if isinstance(name, str) else "")
        if errors:
            errors = ["business name must be 1 to 120 characters"]
        answers["name"] = clean_name
    clean, problems = profile.check_profile({key: data[key] for key in ("sector", "employees", "turnover_inr", "turnover_band")
                                           if key in data})
    answers["profile"] = {key: value for key, value in clean.items() if value is not None}
    return answers, errors + problems


def save_business(db, user, business):
    """R1-B: name the new owner's organisation after the business and store its profile (only for its owner)."""
    for org in orgs.user_orgs(db, user.id):
        if org["role"] != "owner":
            continue
        if business.get("name"):
            db.get(Org, org["id"]).name = business["name"]
        for key, value in business.get("profile", {}).items():
            write_setting(db, org["id"], profile.PREFIX + key, value)
    db.commit()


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
    business, errors = business_answers(data) if not invite else ({}, [])   # R1-B: onboarding questions
    if errors:
        return JSONResponse({"ok": False, "errors": errors}, status_code=422)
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
        if business:
            save_business(db, user, business)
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
        if twofactor.is_on(user):
            # S7-T9: password right, code still missing. This session opens nothing (accounts.session_user).
            token, _, _ = accounts.start_session(db, user, pending=True)
            response = JSONResponse({"ok": True, "two_factor": True,
                                     "message": "type the 6-digit code from your authenticator app (or a recovery code)"})
            response.set_cookie(PENDING_COOKIE, token, max_age=accounts.PENDING_MINUTES * 60, httponly=True,
                                samesite="strict", secure=secure_cookies(request), path="/")
            return response
        record_for_each_org(db, user, "account.login", {"ip": ip})
        token, csrf, _ = accounts.start_session(db, user)
        return logged_in_response(request, {"ok": True, "email": user.email}, 200, token, csrf)


def failed_code(db, user, ip, where):
    """S7-T9: a wrong 2FA code counts towards the limit and goes into the audit log."""
    ratelimit.failed_codes.add(user.id)
    record_for_each_org(db, user, "account.2fa_failed", {"ip": ip, "where": where})


def code_wait(ip, user_id):
    return max(ratelimit.login_tries.wait_seconds(ip), ratelimit.failed_codes.wait_seconds(user_id))


def code_of(data):
    code = data.get("code") if isinstance(data, dict) else None
    return code if isinstance(code, str) else ""


@router.post("/api/auth/login/2fa")
def login_code(request: Request, data: dict = Body(...)):
    """Second log-in step (S7-T9): the half-logged-in cookie + a 6-digit code or a recovery code."""
    if not is_json(request):
        return JSONResponse({"ok": False, "errors": ["send JSON"]}, status_code=415)
    ip = client_ip(request)
    with Session(engine) as db:
        user, pending = accounts.pending_user(db, request.cookies.get(PENDING_COOKIE))
        if user is None:
            return JSONResponse({"ok": False, "errors": [NO_PENDING]}, status_code=401)
        if wait := code_wait(ip, user.id):
            return too_many(wait)
        ratelimit.login_tries.add(ip)
        used = twofactor.use_code(db, user, code_of(data))
        if used is None:
            failed_code(db, user, ip, "login")
            return JSONResponse({"ok": False, "errors": [WRONG_CODE]}, status_code=401)
        ratelimit.failed_codes.clear(user.id)
        db.delete(pending)   # a fresh session token after the second step (no session fixation)
        db.commit()
        if used == "recovery":
            record_for_each_org(db, user, "account.2fa_recovery_used", {"ip": ip, "codes_left": twofactor.recovery_left(db, user.id)})
        record_for_each_org(db, user, "account.login", {"ip": ip, "two_factor": used})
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


def current_account(request, db):
    user = getattr(request.state, "user", None)
    return db.get(User, user["id"]) if user else None


def need_account(request, db):
    account = current_account(request, db)
    if account is None:
        raise HTTPException(status_code=401, detail="log in first")
    return account


@router.get("/api/auth/2fa")
def two_factor_status(request: Request):
    with Session(engine) as db:
        return {"ok": True, **twofactor.status(db, need_account(request, db))}


@router.post("/api/auth/2fa/setup")
def two_factor_setup(request: Request):
    with Session(engine) as db:
        account = need_account(request, db)
        setup = twofactor.start_setup(db, account)
        if setup is None:
            return JSONResponse({"ok": False, "errors": ["2FA is already on; switch it off first to move it to a new phone"]}, status_code=409)
        return {"ok": True, **setup,
                "note": "Scan the QR code (or type the secret) in your authenticator app, then type the 6-digit code it shows."}


@router.post("/api/auth/2fa/enable")
def two_factor_enable(request: Request, data: dict = Body(...)):
    ip = client_ip(request)
    with Session(engine) as db:
        account = need_account(request, db)
        if twofactor.is_on(account):
            return JSONResponse({"ok": False, "errors": ["2FA is already on"]}, status_code=409)
        if not account.totp_pending:
            return JSONResponse({"ok": False, "errors": ["start the setup first"]}, status_code=409)
        if wait := code_wait(ip, account.id):
            return too_many(wait)
        ratelimit.login_tries.add(ip)
        codes = twofactor.confirm_setup(db, account, code_of(data))
        if codes is None:
            failed_code(db, account, ip, "setup")
            return JSONResponse({"ok": False, "errors": ["this code is wrong; type the 6-digit code your app shows now"]}, status_code=422)
        ratelimit.failed_codes.clear(account.id)
        record_for_each_org(db, account, "account.2fa_on", {"ip": ip})
        return {"ok": True, "recovery_codes": codes,
                "note": "Save these 10 recovery codes now (print them or keep them in a password manager). "
                        "Each works once if you lose your phone. They will not be shown again."}


@router.post("/api/auth/2fa/disable")
def two_factor_disable(request: Request, data: dict = Body(...)):
    ip = client_ip(request)
    password = data.get("password") if isinstance(data, dict) else None
    with Session(engine) as db:
        account = need_account(request, db)
        if not twofactor.is_on(account):
            return JSONResponse({"ok": False, "errors": ["2FA is not on"]}, status_code=409)
        if wait := max(code_wait(ip, account.id), ratelimit.failed_logins.wait_seconds(account.email)):
            return too_many(wait)
        ratelimit.login_tries.add(ip)
        if not accounts.check_password(account, password):
            ratelimit.failed_logins.add(account.email)
            return JSONResponse({"ok": False, "errors": ["the password is wrong"]}, status_code=403)
        used = twofactor.use_code(db, account, code_of(data))
        if used is None:
            failed_code(db, account, ip, "switch off")
            return JSONResponse({"ok": False, "errors": [WRONG_CODE]}, status_code=403)
        ratelimit.failed_codes.clear(account.id)
        twofactor.switch_off(db, account)
        record_for_each_org(db, account, "account.2fa_off", {"ip": ip, "code": used})
        return {"ok": True, "enabled": False}


@router.post("/api/auth/password")
def change_password(request: Request, data: dict = Body(...)):
    """SEC-T1: change your own password (the current one is required)."""
    ip = client_ip(request)
    data = data if isinstance(data, dict) else {}
    with Session(engine) as db:
        account = need_account(request, db)
        if wait := max(ratelimit.login_tries.wait_seconds(ip), ratelimit.failed_logins.wait_seconds(account.email)):
            return too_many(wait)
        ratelimit.login_tries.add(ip)
        errors = accounts.change_password(db, account, data.get("current"), data.get("new"))
        if errors == ["the current password is wrong"]:
            ratelimit.failed_logins.add(account.email)
            return JSONResponse({"ok": False, "errors": errors}, status_code=403)
        if errors:
            return JSONResponse({"ok": False, "errors": errors}, status_code=422)
        record_for_each_org(db, account, "account.password_change", {"ip": ip})
        token, csrf, _ = accounts.start_session(db, account)
        return logged_in_response(request, {"ok": True, "email": account.email}, 200, token, csrf)
