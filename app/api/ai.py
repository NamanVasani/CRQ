"""Plain-words explanations API (S8-T3).

GET  /api/ai/status    is the local AI on, running, and is its model installed? + your language
POST /api/ai/explain   {"asset_id", "cve_id", "language"?} → 2–3 plain sentences + the facts and their sources.
PUT  /api/ai/language  {"language": "en" | "hi" | "gu"}: your own language for explanations (S8-T5).
Any role may ask (it reads data; POST only because it may run the local AI and save the result).
Only the user's own organisation's assets can be explained; another org's asset is "not found".
"""
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from app.ai import explainer, ollama
from app.auth.scope import need

router = APIRouter()


@router.get("/api/ai/status")
def ai_status(request: Request):
    scope = need(request)
    return {**ollama.status(), "language": explainer.user_language(scope.user_id), "languages": explainer.LANGUAGE_NAMES}


@router.post("/api/ai/explain")
def ai_explain(request: Request, data: dict = Body(...)):
    scope = need(request)
    try:
        return explainer.explain(scope.org_id, str(data.get("asset_id", "")), str(data.get("cve_id", "")).strip().upper(),
                                 str(data.get("language") or explainer.user_language(scope.user_id)), scope=scope)
    except explainer.NotFound as problem:
        return JSONResponse({"error": str(problem)}, status_code=404)


@router.put("/api/ai/language")
def ai_language(request: Request, data: dict = Body(...)):
    scope = need(request)
    language = str(data.get("language", ""))
    try:
        explainer.set_user_language(scope.user_id, language)
    except explainer.NotFound as problem:
        return JSONResponse({"error": str(problem)}, status_code=422)
    from app.services import audit
    audit.record(scope, "account.language", scope.email, {"language": language})
    return {"ok": True, "language": language}
