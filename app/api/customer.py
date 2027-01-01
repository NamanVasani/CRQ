"""Customer UI v2 API (V2-P1 onwards): plain answers for small-business owners.

GET  /api/v2/summary              Dashboard "Am I safe?": risk level, ₹ expected loss, 3 cards
GET  /api/v2/profile              the business profile (turnover band) and the band choices
PUT  /api/v2/profile              any of {"turnover_band", "turnover_inr", "sector", "employees", "records_band", "payments"} (analyst)
GET  /api/v2/business/questions   the My Business wizard: questions, pick-lists, loss sizes (by turnover when known)
POST /api/v2/business/wizard      {"answers": {...}, "losses": {...}} → self-reported assets (analyst)
GET  /api/v2/actions?budget=…     V2-P2 Action Plan: ranked to-do list (task, cost, time, ₹ saved), optional budget
PUT  /api/v2/actions/done         {"key", "done": true/false}: tick a task off or put it back (analyst); updates → 409
POST /api/v2/actions/version      {"key", "version", "save_anyway"}: Mark done on an update = the real new version (analyst)
POST /api/v2/whatif               WF-1 {"keys": [open task keys]} → expected loss if those tasks were done
GET  /api/v2/habits               V2-P2 habit answers (shown as Action Plan tasks since merge-habits): 16 yes/no questions, score /100, ₹ per yes
PUT  /api/v2/habits               {"answers": {key: true/false}} (analyst)
GET  /api/v2/alerts               V2-P3 this organisation's alerts in plain words (CVE ID kept for Details)
PUT  /api/v2/alerts/resolved      WF-1 {"id", "resolved": true/false}: Dismiss an alert (Resolved tab) or bring it back (analyst)
GET  /api/v2/reports              V2-P3 progress over time (saved checks) and compliance readiness bars
GET  /api/v2/reports/sent         WF-1 "Sent before": the reports this business opened, newest first
GET  /summary                     V2-P3 the 1-page owner summary, print-ready (browser "Save as PDF")
GET  /summary?for=insurer         FIX-M3 the separate insurer / bank report (profile, controls yes/no, software, incidents)
GET  /api/v2/insurer              FIX-M3 the three extra insurer questions and their answers
PUT  /api/v2/insurer              {"remote_access", "payment_checks", "incidents": true/false/null, "incidents_note"} (analyst)
POST /api/v2/account/delete       FIX-M3 {"business_name"} owner: erase this business and its people, then log out
Every route reads and changes only the logged-in user's organisation; changes are in the audit log.
"""
from fastapi import APIRouter, Body, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.orm import Session

from app.auth import ratelimit
from app.auth.scope import need
from app.auth.middleware import CSRF_COOKIE, SESSION_COOKIE
from app.customer import actions, business, confirm, compliance, habits, insurer, owner_report, profile, summary
from app.customer.alerts import is_resolved, plain_alerts, watching
from app.inventory.validation import parse_amount
from app.db.session import engine
from app.risk.settings import read_settings, write_setting
from app.services import audit
from app.services.assessment import recalculate_risk

router = APIRouter(prefix="/api/v2")
page_router = APIRouter()   # /summary (a page, not JSON)


@router.get("/summary")
def dashboard_summary(request: Request):
    scope = need(request)
    with Session(engine) as db:
        return summary.summary(db, scope.org_id)


def profile_view(db, org_id):
    """R1-B: the business profile (name, exact turnover, band, sector, people, records) and the pick-lists."""
    from app.db.models import Org
    org = db.get(Org, org_id)
    stored = read_settings(db, org_id, profile.PREFIX).get("payments")
    payments = [key for key in PAYMENT_METHODS if isinstance(stored, list) and key in stored]
    return {**profile.org_profile(db, org_id), "business_name": org.name if org else "",
            "turnover_used": profile.turnover_of(profile.org_profile(db, org_id)), **profile.choices(),
            "payments": payments, "payment_methods": [{"key": k, "label": v} for k, v in PAYMENT_METHODS.items()]}


# WF-1: how the business takes and sends money (Settings · Business profile). Stored with the profile; it does not
# change the ₹ model, it tells the owner (and the insurer report reader) which payment risks apply.
PAYMENT_METHODS = {"upi": "UPI / QR code", "netbanking": "Net banking (NEFT / RTGS)", "cards": "Card machine or online card payments",
                   "gateway": "Online payment gateway (Razorpay, PayU…)", "cash": "Cash or cheque only"}


@router.get("/profile")
def get_profile(request: Request):
    scope = need(request)
    with Session(engine) as db:
        return profile_view(db, scope.org_id)


@router.put("/profile")
def set_profile(request: Request, data: dict = Body(...)):
    scope = need(request, "analyst")
    data = dict(data)
    payments = data.pop("payments", None)
    if payments is not None and (not isinstance(payments, list) or any(p not in PAYMENT_METHODS for p in payments)):
        return JSONResponse({"ok": False, "errors": ["choose payment methods from the list"]}, status_code=422)
    clean, errors = profile.check_profile(data)   # R1-B: any of turnover_band, turnover_inr, sector, employees, records_band
    if errors:
        return JSONResponse({"ok": False, "errors": errors}, status_code=422)
    with Session(engine) as db:
        before = profile.org_profile(db, scope.org_id)
        for key, value in clean.items():
            write_setting(db, scope.org_id, profile.PREFIX + key, value)
        after = profile.org_profile(db, scope.org_id)
        if profile.turnover_of(after) != profile.turnover_of(before):   # deep test: default ₹ sizes follow the turnover
            business.rescale_defaults(db, scope.org_id, before, after)
        if payments is not None:
            write_setting(db, scope.org_id, profile.PREFIX + "payments", sorted(set(payments)) or None)
        db.commit()
        if profile.org_profile(db, scope.org_id) != before:
            recalculate_risk(db, org_id=scope.org_id)   # RISK-T2: the turnover cap changes the numbers
        view = profile_view(db, scope.org_id)
    audit.record(scope, "profile.change", ", ".join(clean) or "nothing", clean)
    return {"ok": True, **view}


@router.get("/business/questions")
def business_questions(request: Request):
    scope = need(request)
    with Session(engine) as db:
        return business.public_questions(profile.org_profile(db, scope.org_id))


@router.post("/business/wizard")
def business_wizard(request: Request, data: dict = Body(...)):
    scope = need(request, "analyst")
    with Session(engine) as db:
        result = business.apply_wizard(db, scope.org_id, data)
        if result["created"]:
            recalculate_risk(db, org_id=scope.org_id)
    if result["created"]:
        audit.record(scope, "business.wizard", ", ".join(result["created"])[:200],
                     {"answers": data.get("answers"), "losses": data.get("losses")})
    return JSONResponse(result, status_code=200 if result["ok"] else 422)


# ---------- V2-P2: Action Plan ----------
@router.get("/actions")
def action_plan(request: Request, budget: str = ""):
    scope = need(request)
    amount = None
    if budget.strip():
        errors = []
        amount = parse_amount("budget", budget, errors)
        if amount is None or amount < 0:
            return JSONResponse({"ok": False, "errors": errors or ["the budget must be ₹0 or more"]}, status_code=422)
    with Session(engine) as db:
        return {"ok": True, **actions.action_plan(db, scope.org_id, None if amount is None else round(amount))}


@router.put("/actions/done")
def action_done(request: Request, data: dict = Body(...)):
    scope = need(request, "analyst")
    key, done = data.get("key"), data.get("done")
    if not isinstance(key, str) or not isinstance(done, bool):
        return JSONResponse({"ok": False, "errors": ["send {\"key\": task, \"done\": true or false}"]}, status_code=422)
    with Session(engine) as db:
        problem = actions.mark(db, scope.org_id, key, done)
        if problem == confirm.NEEDS_VERSION:
            return JSONResponse({"ok": False, "code": "needs_version", "errors": [problem]}, status_code=409)
        if problem:
            return JSONResponse({"ok": False, "errors": [problem]}, status_code=404)
        db.commit()
        if key.startswith(("control:", "update:", "upgrade:")):
            recalculate_risk(db, org_id=scope.org_id)   # a protection changes every asset's numbers; fix-8: an update its system's
    audit.record(scope, "action.done" if done else "action.undone", key[:200], {"done": done})
    return {"ok": True}


@router.post("/actions/version")
def action_version(request: Request, data: dict = Body(...)):
    """mark-done-confirm-version: {"key": update/upgrade/version task, "version": "2.4.62", "save_anyway": false,
    "replace_with": catalogue id of the product it was replaced by (Windows 10 → microsoft-windows-11), optional}. The ₹ drops only when the new version is really newer and safe (app.customer.confirm)."""
    scope = need(request, "analyst")
    key, version, anyway, replace_with = data.get("key"), data.get("version"), data.get("save_anyway", False), data.get("replace_with")
    if (not isinstance(key, str) or len(key) > 200 or not isinstance(anyway, bool)
            or not (replace_with is None or (isinstance(replace_with, str) and len(replace_with) <= 200))):
        return JSONResponse({"ok": False, "errors": ["send {\"key\": task, \"version\": text}"]}, status_code=422)
    who = str(scope.user_id)
    if wait := ratelimit.version_confirms.wait_seconds(who):
        return JSONResponse({"ok": False, "errors": [f"Too many tries. Please wait {wait} seconds."]}, status_code=429)
    ratelimit.version_confirms.add(who)
    with Session(engine) as db:
        status, result = confirm.confirm(db, scope.org_id, key, version, anyway, replace_with)
    if status == 200:
        audit.record(scope, "action.version", key[:200], {"version": result["version"], "safe": result["safe"]})
    return JSONResponse(result, status_code=status)


# ---------- WF-1: "What if I fix…" (the Action Plan's "when all done" figure) ----------
@router.post("/whatif")
def what_if(request: Request, data: dict = Body(...)):
    scope = need(request)
    keys = data.get("keys")
    if not isinstance(keys, list) or len(keys) > 200:
        return JSONResponse({"ok": False, "errors": ["send {\"keys\": [task keys]}"]}, status_code=422)
    with Session(engine) as db:
        result = actions.what_if(db, scope.org_id, keys)
    return JSONResponse(result, status_code=200 if result["ok"] else 422)


# ---------- V2-P2: habit answers (the Action Plan's habit tasks use the same store) ----------
@router.get("/habits")
def habits_view(request: Request):
    scope = need(request)
    with Session(engine) as db:
        return habits.habits_view(db, scope.org_id)


@router.put("/habits")
def habits_save(request: Request, data: dict = Body(...)):
    scope = need(request, "analyst")
    answers, errors = habits.check(data)
    if errors:
        return JSONResponse({"ok": False, "errors": errors}, status_code=422)
    with Session(engine) as db:
        if habits.save(db, scope.org_id, answers):
            db.commit()
            recalculate_risk(db, org_id=scope.org_id)
        db.commit()
        view = habits.habits_view(db, scope.org_id)
    audit.record(scope, "habits.change", "security habits", {"answers": answers})
    return {"ok": True, **view}


# ---------- V2-P3: Alerts, Reports & Compliance ----------
@router.get("/alerts")
def alerts_plain(request: Request):
    scope = need(request)
    from app.services.delivery import configured
    alerts = plain_alerts(scope.org_id)
    with Session(engine) as db:
        watched = watching(db, scope.org_id)
        resolved = set(read_settings(db, scope.org_id, RESOLVED_KEY).get("", []))
        resolved |= confirm.auto_resolved(db, scope.org_id)   # confirmed updates; reopen if the weakness is back
    for alert in alerts:   # fix-8: one alert per system; resolved when all of its weaknesses were dismissed
        alert["resolved"] = is_resolved(alert, resolved)
        del alert["members"]
    return {"alerts": alerts, "new": sum(1 for a in alerts if a["urgency"] == "Urgent" and not a["resolved"]),
            "watching": watched, "channels_ready": configured()}


RESOLVED_KEY = "alerts:resolved"


@router.put("/alerts/resolved")
def alert_resolved(request: Request, data: dict = Body(...)):
    """WF-1 Alerts "Dismiss": {"id": alert id, "resolved": true/false} moves it to (or out of) the Resolved tab.
    fix-8: the id is a grouped alert ("kev:<system>"); every weakness in it is dismissed together."""
    scope = need(request, "analyst")
    alert_id, resolved = data.get("id"), data.get("resolved")
    if not isinstance(alert_id, str) or not alert_id or not isinstance(resolved, bool):
        return JSONResponse({"ok": False, "errors": ["send {\"id\": alert id, \"resolved\": true or false}"]}, status_code=422)
    found = next((alert for alert in plain_alerts(scope.org_id, limit=5000) if alert["id"] == alert_id), None)
    if found is None:
        return JSONResponse({"ok": False, "errors": ["no such alert"]}, status_code=404)
    members = set(found["members"])
    with Session(engine) as db:
        done = set(read_settings(db, scope.org_id, RESOLVED_KEY).get("", []))
        if resolved:
            done |= members
        else:   # bring back: its weaknesses, and any whole stored alert dismissed before fix-8
            done -= members | {int(m.split(":", 1)[0]) for m in members}
            auto = {k: v for k, v in (read_settings(db, scope.org_id, confirm.AUTO_KEY).get("", {}) or {}).items()
                    if k not in members}
            write_setting(db, scope.org_id, confirm.AUTO_KEY, auto or None)
        write_setting(db, scope.org_id, RESOLVED_KEY, sorted(done, key=str) or None)
        db.commit()
    audit.record(scope, "alert.resolved" if resolved else "alert.reopened", str(alert_id))
    return {"ok": True}


@router.get("/reports")
def reports(request: Request):
    scope = need(request)
    with Session(engine) as db:
        answers = habits.answers_of(db, scope.org_id)
        from app.intel import certin
        info = certin.status(db)
        return {"progress": owner_report.progress(db, scope.org_id), "compliance": compliance.readiness(answers),
                "certin": {**info, "line": certin.status_line(info)}}


REPORT_NAMES = {"summary": "Owner summary", "insurer": "Insurer / bank report", "report": "IT detail report"}


@router.get("/reports/sent")
def reports_sent(request: Request):
    """WF-1: every time someone in this business opened a report (owner summary, IT detail, insurer), newest first."""
    scope = need(request)
    rows = [row for row in audit.entries(scope.org_id, limit=500) if row["action"] == "report.opened"][:20]
    return {"sent": [{"report": REPORT_NAMES.get(row["target"], row["target"]), "by": row["user"], "at": row["at"]} for row in rows]}


@page_router.get("/summary", include_in_schema=False)
def owner_summary(request: Request, for_: str = Query("", alias="for")):
    scope = need(request)
    audit.record(scope, "report.opened", "insurer" if for_ == "insurer" else "summary")
    if for_ == "insurer":
        with Session(engine) as db:
            return HTMLResponse(insurer.render(insurer.insurer_data(db, scope.org_id, scope.email)))
    with Session(engine) as db:
        data = owner_report.owner_data(db, scope.org_id, scope.email)
    return HTMLResponse(owner_report.render(data))


# ---------- FIX-M3: insurer questions and account deletion ----------
def insurer_view(db, org_id):
    return {"answers": insurer.answers_of(db, org_id), "questions": insurer.QUESTIONS}


@router.get("/insurer")
def insurer_questions(request: Request):
    scope = need(request)
    with Session(engine) as db:
        return insurer_view(db, scope.org_id)


@router.put("/insurer")
def insurer_save(request: Request, data: dict = Body(...)):
    scope = need(request, "analyst")
    clean, errors = insurer.check(data)
    if errors:
        return JSONResponse({"ok": False, "errors": errors}, status_code=422)
    with Session(engine) as db:
        insurer.save(db, scope.org_id, clean)
        db.commit()
        view = insurer_view(db, scope.org_id)
    audit.record(scope, "insurer.answers", ", ".join(clean) or "nothing", {k: v for k, v in clean.items() if k != "incidents_note"})
    return {"ok": True, **view}


@router.post("/account/delete")
def delete_account(request: Request, data: dict = Body(...)):
    from app.auth.deletion import delete_org, same_name
    from app.db.models import Org
    scope = need(request, "owner")
    with Session(engine) as db:
        org = db.get(Org, scope.org_id)
        name = org.name if org else ""
    if not same_name((data or {}).get("business_name") if isinstance(data, dict) else None, name):
        return JSONResponse({"ok": False, "errors": [f"type the business name exactly: {name}"]}, status_code=422)
    audit.record(scope, "account.delete", name, {"by": scope.email})   # kept: the audit log is append-only
    result = delete_org(engine, scope.org_id)
    response = JSONResponse({"ok": True, **result})
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return response
