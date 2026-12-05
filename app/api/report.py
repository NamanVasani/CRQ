"""The report (S7-T4): GET /report (print-ready page; Cmd+P → Save as PDF) and GET /api/report (the same as JSON).

?budget=2,00,000 adds the budget planner's best plan. Any role may read it; only the user's own org.
No paid PDF service: the browser makes the PDF.
"""
from app.services import audit
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.ai.explainer import user_language   # S8-T5: "In plain words" in the reader's language
from app.auth.scope import need
from app.inventory.validation import parse_amount
from app.services.report import render_html, report_data

router = APIRouter()


def budget_of(text):
    errors = []
    amount = parse_amount("budget", text, errors) if text else None
    return (round(amount) if amount is not None else None), errors


@router.get("/report", include_in_schema=False)
def report_page(request: Request, budget: str = ""):
    scope = need(request)
    amount, errors = budget_of(budget)
    if errors:
        return HTMLResponse(f"<p>{errors[0]}</p>", status_code=422)
    audit.record(scope, "report.opened", "report")
    return HTMLResponse(render_html(report_data(scope.org_id, amount, scope.email, user_language(scope.user_id))))


@router.get("/api/report")
def report_json(request: Request, budget: str = ""):
    scope = need(request)
    amount, errors = budget_of(budget)
    if errors:
        return JSONResponse({"ok": False, "errors": errors}, status_code=422)
    return report_data(scope.org_id, amount, scope.email, user_language(scope.user_id))
