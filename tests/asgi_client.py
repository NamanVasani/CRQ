"""A tiny in-process browser for tests (S7): sends requests straight into the CRQ app object.

No network and no port at all: each request is handed to the app as an ASGI message, exactly as
uvicorn would. Cookies are remembered between requests, like a browser does, so the whole path
(host check → login check → CSRF check → route) is tested.
"""
import asyncio
import json as jsonlib
from http.cookies import SimpleCookie
from urllib.parse import urlsplit


class Response:
    def __init__(self, status, headers, body):
        self.status, self.headers, self.body = status, headers, body

    def json(self):
        return jsonlib.loads(self.body)

    def header(self, name):
        return next((value for key, value in self.headers if key == name.lower()), None)


class Client:
    def __init__(self, app, host="127.0.0.1:8002", scheme="http"):
        self.app, self.host, self.scheme = app, host, scheme
        self.cookies = {}

    def _headers(self, extra):
        headers = {"host": self.host}
        if self.cookies:
            headers["cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        headers.update({k.lower(): v for k, v in (extra or {}).items()})
        return [(k.encode("latin-1"), v.encode("latin-1")) for k, v in headers.items()]

    def _remember(self, headers):
        for key, value in headers:
            if key != "set-cookie":
                continue
            jar = SimpleCookie()
            jar.load(value)
            for name, morsel in jar.items():
                if morsel["max-age"] == "0" or (morsel["expires"] and "1970" in morsel["expires"]) or morsel.value == "":
                    self.cookies.pop(name, None)
                else:
                    self.cookies[name] = morsel.value

    def request(self, method, path, json=None, body=b"", headers=None, csrf=True):
        """One request. csrf=True copies the crq_csrf cookie into X-CSRF-Token, as the page script does."""
        extra = dict(headers or {})
        if json is not None:
            body = jsonlib.dumps(json).encode()
            extra.setdefault("content-type", "application/json")
        if csrf and method not in ("GET", "HEAD") and "crq_csrf" in self.cookies:
            extra.setdefault("x-csrf-token", self.cookies["crq_csrf"])
        parts = urlsplit(path)
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
                 "scheme": self.scheme, "path": parts.path, "raw_path": parts.path.encode(), "root_path": "",
                 "query_string": parts.query.encode(), "headers": self._headers(extra),
                 "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8002), "state": {}}
        sent, chunks = [], [{"type": "http.request", "body": body, "more_body": False}]

        async def receive():
            return chunks.pop(0) if chunks else {"type": "http.disconnect"}

        async def send(message):
            sent.append(message)

        asyncio.run(self.app(scope, receive, send))
        start = next(m for m in sent if m["type"] == "http.response.start")
        headers_out = [(k.decode("latin-1").lower(), v.decode("latin-1")) for k, v in start.get("headers", [])]
        self._remember(headers_out)
        return Response(start["status"], headers_out, b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body"))

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, **kw):
        return self.request("POST", path, **kw)

    def put(self, path, **kw):
        return self.request("PUT", path, **kw)

    def delete(self, path, **kw):
        return self.request("DELETE", path, **kw)

    def websocket(self, path="/ws", headers=None):
        """Open the WebSocket, read what the app sends first, then hang up. Returns the app's messages."""
        scope = {"type": "websocket", "asgi": {"version": "3.0"}, "http_version": "1.1", "scheme": "ws",
                 "path": path, "raw_path": path.encode(), "root_path": "", "query_string": b"",
                 "headers": self._headers(headers), "client": ("127.0.0.1", 50000),
                 "server": ("127.0.0.1", 8002), "subprotocols": [], "state": {}}
        sent, steps = [], [{"type": "websocket.connect"}]

        async def receive():
            if steps:
                return steps.pop(0)
            await asyncio.sleep(0.05)
            return {"type": "websocket.disconnect", "code": 1000}

        async def send(message):
            sent.append(message)

        asyncio.run(asyncio.wait_for(self.app(scope, receive, send), 30))
        return sent

    def login(self, email, password):
        return self.post("/api/auth/login", json={"email": email, "password": password})

    def signup(self, email, password):
        return self.post("/api/auth/signup", json={"email": email, "password": password})
