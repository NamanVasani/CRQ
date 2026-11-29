"""Optional crash reports to Sentry (S9-T4), with NO personal data.

OFF unless SENTRY_DSN is set (in .env or the environment). The DSN is the address of YOUR Sentry project
(free plan); it is a setting, read at start, never stored in Git, the image or the logs.

What is sent: the error type, the message and the code lines where it happened (with personal data removed),
CRQ's version and mode. What is NEVER sent (switched off in the SDK AND removed again by scrub() below, in
case a future SDK version changes its defaults):
  - who: user, e-mail addresses, IP addresses, the computer's name;
  - cookies, request headers, request bodies (passwords, uploaded inventories), URL query strings;
  - variables from the code (they can hold customer data), database queries, AI prompts and answers.
E-mail and IP addresses inside error messages are replaced with [email] / [ip].

Check it (after adding SENTRY_DSN to .env):   .venv/bin/python -m app.monitoring --test
"""
import ipaddress
import logging
import os
import re
import sys

from app.config import DATA_MODE, LOGGER_NAME

log = logging.getLogger(LOGGER_NAME)

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
IPV6_CANDIDATE = re.compile(r"(?<![\w:])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?![\w:])")
# Parts of a request that are kept (they say WHAT was called, not WHO called it).
REQUEST_KEEP = {"method", "url"}
SAFE_HEADERS = {"user-agent", "content-type", "accept"}
# Everything else at the top level of an event that can carry personal data is dropped.
DROP_KEYS = ("user", "server_name", "extra", "modules", "breadcrumbs_extra")

# The SDK's own switches (sentry-sdk 3: data_collection): collect nothing about people.
DATA_COLLECTION = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "off"}},
    "http_bodies": [],
    "url_query_params": {"mode": "off"},
    "stack_frame_variables": False,
    "database_query_data": False,
    "queues": False,
    "gen_ai": {"inputs": False, "outputs": False},
    "mcp": {"inputs": False, "outputs": False},
    "graphql": {"document": False, "variables": False},
}


def dsn():
    from app.auth.secretbox import env_setting
    return env_setting("SENTRY_DSN")


def _ipv6(match):
    try:
        ipaddress.IPv6Address(match.group(0))
    except ValueError:   # e.g. a time like 13:45:08 is left alone
        return match.group(0)
    return "[ip]"


def clean_text(text):
    """Replace e-mail and IP addresses in a piece of text."""
    if not isinstance(text, str):
        return text
    return IPV6_CANDIDATE.sub(_ipv6, IPV4.sub("[ip]", EMAIL.sub("[email]", text)))


def _clean_frames(container):
    for frame in ((container or {}).get("stacktrace") or {}).get("frames") or []:
        frame.pop("vars", None)
        for key in ("context_line", "pre_context", "post_context"):
            if isinstance(frame.get(key), list):
                frame[key] = [clean_text(line) for line in frame[key]]
            elif key in frame:
                frame[key] = clean_text(frame[key])


def scrub(event, hint=None):
    """before_send: remove personal data from one error report. Always returns the cleaned event."""
    for key in DROP_KEYS:
        event.pop(key, None)
    request = event.get("request")
    if isinstance(request, dict):
        kept = {k: request[k] for k in REQUEST_KEEP if k in request}
        if "url" in kept:
            kept["url"] = clean_text(str(kept["url"]).split("?")[0])
        headers = request.get("headers") or {}
        if isinstance(headers, dict):
            safe = {k: v for k, v in headers.items() if k.lower() in SAFE_HEADERS}
            if safe:
                kept["headers"] = safe
        event["request"] = kept
    for exception in (event.get("exception") or {}).get("values") or []:
        exception["value"] = clean_text(exception.get("value"))
        _clean_frames(exception)
    for thread in (event.get("threads") or {}).get("values") or []:
        _clean_frames(thread)
    if "message" in event:
        event["message"] = clean_text(event["message"])
    logentry = event.get("logentry")
    if isinstance(logentry, dict):
        logentry["message"] = clean_text(logentry.get("message"))
        logentry["formatted"] = clean_text(logentry.get("formatted"))
        logentry.pop("params", None)
    contexts = event.get("contexts")
    if isinstance(contexts, dict):
        for name in list(contexts):
            if name not in ("runtime", "os", "trace"):
                contexts.pop(name)
    crumbs = event.get("breadcrumbs")
    values = crumbs.get("values") if isinstance(crumbs, dict) else crumbs
    for crumb in values or []:
        scrub_breadcrumb(crumb)
    return event


def scrub_breadcrumb(crumb, hint=None):
    """before_breadcrumb: the trail of what happened before an error, without personal data."""
    crumb["message"] = clean_text(crumb.get("message"))
    crumb.pop("data", None)
    return crumb


def options(dsn_value, transport=None):
    """Everything passed to sentry_sdk.init (kept in one place so tests can check it)."""
    chosen = {
        "dsn": dsn_value,
        "environment": "public-demo" if os.getenv("CRQ_PUBLIC_DEMO", "").strip().lower() in ("on", "1", "true", "yes")
                       else DATA_MODE,
        "release": os.getenv("CRQ_RELEASE") or None,
        "server_name": "crq",                 # never the computer's name
        "data_collection": DATA_COLLECTION,
        "before_send": scrub,
        "before_breadcrumb": scrub_breadcrumb,
        "traces_sample_rate": None,           # errors only, no performance tracing
        "auto_session_tracking": False,
        "send_client_reports": False,
        "max_request_body_size": "never",
    }
    if transport is not None:
        chosen["transport"] = transport
    return chosen


def init_error_reporting(transport=None):
    """Switch Sentry on when SENTRY_DSN is set. Returns True when it is on."""
    value = dsn()
    if not value:
        return False
    try:
        import sentry_sdk
    except ImportError:
        log.warning("SENTRY_DSN is set but the sentry-sdk package is missing: run pip install -r requirements.txt")
        return False
    try:
        sentry_sdk.init(**options(value, transport))
    except Exception as problem:   # a wrong DSN must never stop CRQ from starting
        log.warning("Sentry error reporting is off: %s", problem.__class__.__name__)
        return False
    log.info("Sentry error reporting is on (no personal data is sent)")
    return True


def send_test_error():
    """For Naman's check: one harmless test error, sent and flushed. Returns the event id or None."""
    import sentry_sdk
    try:
        raise RuntimeError("CRQ Sentry test: if you can read this, error reporting works (no personal data)")
    except RuntimeError as problem:
        event_id = sentry_sdk.capture_exception(problem)
    sentry_sdk.flush(timeout=10)
    return event_id


def main(argv, transport=None):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if "--test" not in argv:
        print("usage: python -m app.monitoring --test")
        return 2
    if not init_error_reporting(transport):
        print("Sentry is off: put SENTRY_DSN=... in .env first (see docs/evidence/S9/S9-T4-sentry.md)")
        return 1
    event_id = send_test_error()
    print(f"Test error sent to Sentry (event id {event_id}). Open your Sentry project → Issues.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
