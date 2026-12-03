"""Exports API (S7-T6): GET /api/export/{findings|results|inventory}.{csv|json}. Own organisation only, any role.
UI-W2: GET /api/export/all.json = the three JSON exports in one file ("Download all my data" in Settings)."""
import json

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
    if name == "all.json":
        parts = {kind: json.loads(export(engine, scope.org_id, kind, "json")[0]) for kind in KINDS}
        content, media, filename = json.dumps(parts, indent=2, ensure_ascii=False), "application/json", "crq-all-my-data.json"
        from app.services import audit
        audit.record(scope, "export.download", filename, {"bytes": len(content.encode("utf-8"))})
        return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    if what not in KINDS or fmt not in ("csv", "json"):
        return JSONResponse({"ok": False, "errors": [f"choose one of {', '.join(f'{k}.csv / {k}.json' for k in KINDS)} or all.json"]}, status_code=404)
    content, media, filename = export(engine, scope.org_id, what, fmt)
    from app.services import audit
    audit.record(scope, "export.download", filename, {"bytes": len(content.encode("utf-8"))})
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})
