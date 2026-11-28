"""Backups from the screen (S7-T7): list, make one now, run a restore drill on a copy.

A backup holds the whole installation (every organisation), so only an OWNER OF THE FIRST
ORGANISATION (the installation owner) may use these. Files stay on this computer; nothing is
downloaded or uploaded. Restoring is done from the command line while CRQ is stopped (app.backup).
"""
from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse

from app import backup
from app.auth.scope import need
from app.config import sqlite_file
from app.db.session import engine

router = APIRouter(prefix="/api/backups")
INSTALLATION_ORG = 1


def installation_owner(request):
    scope = need(request, "owner")
    if scope.org_id != INSTALLATION_ORG:
        raise HTTPException(status_code=403, detail="backups cover every organisation; only the installation owner can make them")
    return scope


@router.get("")
def backups(request: Request):
    installation_owner(request)
    return {"folder": str(backup.backup_dir()), "keep": backup.KEEP, "backups": backup.list_backups()}


@router.post("")
def make_backup(request: Request):
    scope = installation_owner(request)
    meta = backup.create(source=sqlite_file(engine.url.render_as_string(hide_password=False)))
    drilled = backup.drill(backup.backup_dir() / meta["file"])   # every new backup is restored once, on a copy
    from app.services import audit
    audit.record(scope, "backup.create", meta["file"], {"drill_ok": drilled["ok"], "deleted_old": meta["deleted"]})
    return JSONResponse({"ok": drilled["ok"], "file": meta["file"], "deleted": meta["deleted"], "drill": drilled}, status_code=201)


@router.post("/drill")
def drill(request: Request, data: dict = Body(default={})):
    installation_owner(request)
    name = (data or {}).get("file") if isinstance(data, dict) else None
    if name is not None and (not isinstance(name, str) or not backup.NAME.match(name) or not (backup.backup_dir() / name).is_file()):
        return JSONResponse({"ok": False, "errors": ["backup not found"]}, status_code=404)
    try:
        return backup.drill(backup.backup_dir() / name if name else None)
    except RuntimeError as problem:
        return JSONResponse({"ok": False, "errors": [str(problem)]}, status_code=404)
