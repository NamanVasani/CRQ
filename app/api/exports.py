"""Exports API (S7-T6): GET /api/export/{findings|results|inventory}.{csv|json}. Own organisation only, any role."""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from app.auth.scope import need
from app.db.session import engine
from app.services.exports import export

router = APIRouter(prefix="/api/export")
KINDS = ("findings", "results", "inventory")


@router.get("/{name}")
def download(request: Request, name: str):
    scope = need(request)
    what, _, fmt = name.partition(".")
    if what not in KINDS or fmt not in ("csv", "json"):
        return JSONResponse({"ok": False, "errors": [f"choose one of {', '.join(f'{k}.csv / {k}.json' for k in KINDS)}"]}, status_code=404)
    content, media, filename = export(engine, scope.org_id, what, fmt)
    from app.services import audit
    audit.record(scope, "export.download", filename, {"bytes": len(content.encode("utf-8"))})
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})
