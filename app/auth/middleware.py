"""The gate in front of every page, API call and WebSocket (S7-T1).

For every request, in this order:
1. Host check: only the addresses CRQ is meant to be reached at (default 127.0.0.1 and localhost;
   add more with CRQ_ALLOWED_HOSTS in .env). This blocks "DNS rebinding" tricks.
2. Origin check: a request that changes data, or opens the WebSocket, must come from CRQ's own page.
3. Public paths (the login page, log-in / sign-up calls, the 2FA code step of the log-in, static files, /health/live, /health/ready)
   pass without an account. Everything else needs a valid session cookie:
   pages redirect to /login; API and /health calls get 401; the WebSocket is closed (code 4401).
4. A request that changes data (S7-T2: viewers can't, except their own session / orgs / invites) (POST / PUT / PATCH / DELETE) must send the session's CSRF token in
   the X-CSRF-Token header. The page's own script (static/js/auth.js) adds it; another website can't
   read it, so it can't forge one.
   S9-T3: in the public online demo (CRQ_PUBLIC_DEMO=on) some changes are switched off for everyone
   (sign-up, 2FA, alert channels, backups, orgs, invites; see app/demo/public.py).
5. Security headers on every answer (no framing, no MIME sniffing, a strict Content-Security-Policy).
6. SEC-T1: a request body may be at most MAX_BODY_BYTES (2 MB), checked BEFORE the log-in check, so nobody
   (logged in or not) can fill the server's memory with one huge request. The CSV import has its own 1 MB limit.

The logged-in user is put in request.state.user for the routes.
"""
import json
import os
import secrets
from http.cookies import SimpleCookie

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth import accounts
from app.demo import public as public_demo
from app.db.session import engine

SESSION_COOKIE = "crq_session"
CSRF_COOKIE = "crq_csrf"
PENDING_COOKIE = "crq_2fa"   # S7-T9: half logged in (password right, 2FA code missing); opens nothing
CSRF_HEADER = "x-csrf-token"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
MAX_BODY_BYTES = 2_000_000   # SEC-T1: the largest request body CRQ reads (JSON or CSV)
PUBLIC_PATHS = {"/login", "/api/auth/login", "/api/auth/login/2fa", "/api/auth/signup", "/api/auth/status", "/health/live", "/health/ready"}
PUBLIC_PREFIXES = ("/static/",)
# S7-T2: changes any logged-in person may make (their own session, orgs and invites). Every other change
# needs the analyst or owner role; viewers are refused here already, before the route even reads the body.
VIEWER_CHANGES = {"/api/auth/logout", "/api/orgs", "/api/orgs/switch", "/api/invites/accept",
                  "/api/auth/2fa/setup", "/api/auth/2fa/enable", "/api/auth/2fa/disable",   # S7-T9: your own 2FA
                  "/api/auth/password",   # SEC-T1: your own password
                  # S8-T2: where YOUR alerts go (your own inbox / Telegram chat)
                  "/api/alerts/channels/email", "/api/alerts/channels/telegram", "/api/alerts/channels/telegram/link",
                  "/api/alerts/channels/telegram/link/check", "/api/alerts/channels/email/test", "/api/alerts/channels/telegram/test",
                  "/api/ai/explain", "/api/ai/language"}   # S8-T3: explaining only reads data; S8-T5: your own language


def allowed_hosts():
    extra = [h.strip().lower() for h in os.getenv("CRQ_ALLOWED_HOSTS", "").split(",") if h.strip()]
    return {"127.0.0.1", "localhost", *extra}


def host_name(host):
    """'127.0.0.1:8002' -> '127.0.0.1'; '[::1]:8002' -> '::1'."""
    host = (host or "").strip().lower()
    if host.startswith("["):
        return host[1:].split("]")[0]
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def is_public(path):
    return path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES)


def cookies_of(headers):
    jar = SimpleCookie()
    try:
        jar.load(headers.get("cookie", ""))
    except Exception:   # a broken cookie header counts as no cookie
        return {}
    return {name: morsel.value for name, morsel in jar.items()}


def lookup_user(token):
    with Session(engine) as db:
        return accounts.session_user(db, token)


def security_headers(host, scheme):
    """SEC-T1: no 'unsafe-inline' for styles either (CRQ has no inline styles; Chart.js sets sizes through the DOM,
    which CSP allows). HSTS only over HTTPS: on plain http://127.0.0.1 it would be ignored or, worse, stick."""
    socket_scheme = "wss" if scheme == "https" else "ws"
    policy = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
              f"connect-src 'self' {socket_scheme}://{host}; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")
    headers = [(b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"),
               (b"referrer-policy", b"same-origin"), (b"content-security-policy", policy.encode()),
               (b"cross-origin-opener-policy", b"same-origin"), (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
               (b"cache-control", b"no-store")]
    if scheme == "https":
        headers.append((b"strict-transport-security", b"max-age=31536000"))
    return headers


class AuthMiddleware:
    """Pure ASGI middleware, so it guards the WebSocket as well as normal requests."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        path, method = scope.get("path", ""), scope.get("method", "GET")
        scheme = scope.get("scheme", "http").replace("ws", "http")
        host = headers.get("host", "")
        websocket = scope["type"] == "websocket"

        if host_name(host) not in allowed_hosts():
            return await self.refuse(scope, receive, send, 400, "unknown host")
        origin = headers.get("origin")
        if (websocket or method in UNSAFE_METHODS) and origin is not None and origin != f"{scheme}://{host}":
            return await self.refuse(scope, receive, send, 403, "request from another website refused")

        if public_demo.enabled() and (why := public_demo.blocked(method, path)):   # S9-T3
            return await self.refuse(scope, receive, send, 403, f"switched off in the public demo: {why}")

        if not websocket:
            receive = await self.limited_body(headers, receive)
            if receive is None:
                return await self.refuse(scope, receive, send, 413, f"request is bigger than {MAX_BODY_BYTES // 1_000_000} MB")

        extra = security_headers(host, scheme)
        if is_public(path):
            return await self.app(scope, receive, self.with_headers(send, extra))

        user = await run_in_threadpool(lookup_user, cookies_of(headers).get(SESSION_COOKIE))
        if user is None:
            if websocket:
                return await send({"type": "websocket.close", "code": 4401})
            if path.startswith(("/api/", "/health")) or method != "GET":
                return await self.refuse(scope, receive, send, 401, "log in first")
            return await self.redirect(send, "/login", extra)
        if method in UNSAFE_METHODS and not secrets.compare_digest(headers.get(CSRF_HEADER, ""), user["csrf"]):
            return await self.refuse(scope, receive, send, 403, "missing or wrong CSRF token; reload the page")
        if method in UNSAFE_METHODS and path not in VIEWER_CHANGES and user.get("role") not in ("analyst", "owner"):
            return await self.refuse(scope, receive, send, 403, f"your role ({user.get('role') or 'none'}) can't change data")
        scope.setdefault("state", {})["user"] = user
        await self.app(scope, receive, self.with_headers(send, extra))

    @staticmethod
    async def limited_body(headers, receive):
        """SEC-T1: read the body up to MAX_BODY_BYTES and hand it on; None when it is bigger.

        A too-big Content-Length is refused without reading anything. Otherwise the body is read in pieces
        and refused as soon as it passes the limit (a wrong or missing Content-Length can't get round it)."""
        length = headers.get("content-length")
        if length is not None and (not length.strip().isdigit() or int(length) > MAX_BODY_BYTES):
            return None
        chunks, size = [], 0
        while True:
            message = await receive()
            if message["type"] != "http.request":
                chunks.append(message)
                break
            size += len(message.get("body", b""))
            if size > MAX_BODY_BYTES:
                return None
            chunks.append(message)
            if not message.get("more_body"):
                break

        async def replay():
            return chunks.pop(0) if chunks else await receive()
        return replay

    @staticmethod
    def with_headers(send, extra):
        async def sender(message):
            if message["type"] == "http.response.start":
                names = {name.lower() for name, _ in message.get("headers", [])}
                message["headers"] = list(message.get("headers", [])) + [h for h in extra if h[0] not in names]
            await send(message)
        return sender

    @staticmethod
    async def refuse(scope, receive, send, status, message):
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 4400 + (status % 100)})
        body = json.dumps({"ok": False, "error": message}).encode()
        # SEC-T1: refusals carry the same protective headers as every other answer
        protect = [h for h in security_headers("", scope.get("scheme", "http")) if h[0] != b"content-security-policy"]
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                                (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"), *protect]})
        await send({"type": "http.response.body", "body": body})

    @staticmethod
    async def redirect(send, location, extra):
        await send({"type": "http.response.start", "status": 303,
                    "headers": [(b"location", location.encode()), (b"content-length", b"0")] + extra})
        await send({"type": "http.response.body", "body": b""})
