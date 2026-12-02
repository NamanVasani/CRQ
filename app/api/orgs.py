"""Organisations API (S7-T2): your orgs, switching, people, roles and invites.

GET    /api/orgs                              your orgs and the one you are looking at
POST   /api/orgs                              {"name"} a new org; you become its owner and switch to it
POST   /api/orgs/switch                       {"org_id"} look at another org you belong to
PUT    /api/orgs/current                      {"name"} rename (owner)
GET    /api/orgs/current/members              people and roles (owner)
PUT    /api/orgs/current/members/{user_id}    {"role"} change a role (owner; the last owner stays owner)
DELETE /api/orgs/current/members/{user_id}    remove someone (owner; not the last owner)
DELETE /api/orgs/current/members/{user_id}/2fa  S7-T9: switch off someone's 2FA after a lost phone (owner; not
                                              your own: for yourself use a recovery code). Audited.
GET    /api/orgs/current/invites              invites, without their codes (owner)
POST   /api/orgs/current/invites              {"role"} a one-time invite code, shown once (owner)
DELETE /api/orgs/current/invites/{invite_id}  cancel an unused invite (owner)
POST   /api/invites/accept                    {"code"} join the org of an invite (any logged-in user)
"""
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth import orgs, twofactor
from app.auth.scope import Scope, need
from app.db.models import Org, User, UserSession
from app.db.session import engine
from app.services import audit

router = APIRouter()


def logged_in_user(request):
    user = getattr(getattr(request, "state", None), "user", None)
    if not user:
        return None
    return user


def who(user, org_id):
    """The audit log's "who" for a route without a role check."""
    return Scope(user_id=user["id"], email=user["email"], org_id=org_id, role=user.get("role") or "")


def failed(errors, status=422):
    return JSONResponse({"ok": False, "errors": errors}, status_code=status)


def switch_session(db, request, org_id):
    user = logged_in_user(request)
    row = db.get(UserSession, user["session"]) if user.get("session") else None
    if row is not None:
        row.org_id = org_id
        db.commit()


@router.get("/api/orgs")
def my_orgs(request: Request):
    user = logged_in_user(request)
    if user is None:
        return failed(["log in first"], 401)
    with Session(engine) as db:
        return {"current": user.get("org_id"), "role": user.get("role"), "orgs": orgs.user_orgs(db, user["id"])}


@router.post("/api/orgs")
def new_org(request: Request, data: dict = Body(...)):
    user = logged_in_user(request)
    if user is None:
        return failed(["log in first"], 401)
    with Session(engine) as db:
        org, errors = orgs.create_org(db, user["id"], (data or {}).get("name") if isinstance(data, dict) else None)
        if errors:
            return failed(errors)
        switch_session(db, request, org.id)
        audit.record(who(user, org.id), "org.create", org.name)
        return JSONResponse({"ok": True, "org": {"id": org.id, "name": org.name, "role": "owner"}}, status_code=201)


@router.post("/api/orgs/switch")
def switch_org(request: Request, data: dict = Body(...)):
    user = logged_in_user(request)
    if user is None:
        return failed(["log in first"], 401)
    org_id = data.get("org_id") if isinstance(data, dict) else None
    with Session(engine) as db:
        if isinstance(org_id, bool) or not isinstance(org_id, int) or orgs.role_of(db, user["id"], org_id) is None:
            return failed(["organisation not found"], 404)   # the same answer whether it exists or not
        switch_session(db, request, org_id)
    return {"ok": True, "current": org_id}


@router.put("/api/orgs/current")
def rename_org(request: Request, data: dict = Body(...)):
    scope = need(request, "owner")
    name, errors = orgs.check_name(data.get("name") if isinstance(data, dict) else None)
    if errors:
        return failed(errors)
    with Session(engine) as db:
        org = db.get(Org, scope.org_id)
        old, org.name = org.name, name
        db.commit()
    audit.record(scope, "org.rename", name, {"name": [old, name]})
    return {"ok": True, "name": name}


@router.get("/api/orgs/current/members")
def org_members(request: Request):
    scope = need(request, "owner")
    with Session(engine) as db:
        return {"members": orgs.members(db, scope.org_id)}


@router.put("/api/orgs/current/members/{user_id}")
def set_member_role(request: Request, user_id: int, data: dict = Body(...)):
    scope = need(request, "owner")
    with Session(engine) as db:
        role = data.get("role") if isinstance(data, dict) else None
        errors = orgs.change_role(db, scope.org_id, user_id, role)
        if errors:
            return failed(errors, 404 if errors == ["member not found"] else 422)
        audit.record(scope, "member.role", next(m["email"] for m in orgs.members(db, scope.org_id) if m["user_id"] == user_id), {"role": role})
        return {"ok": True, "members": orgs.members(db, scope.org_id)}


@router.delete("/api/orgs/current/members/{user_id}")
def remove_member(request: Request, user_id: int):
    scope = need(request, "owner")
    with Session(engine) as db:
        email = next((m["email"] for m in orgs.members(db, scope.org_id) if m["user_id"] == user_id), None)
        errors = orgs.remove_member(db, scope.org_id, user_id)
        if errors:
            return failed(errors, 404 if errors == ["member not found"] else 422)
        audit.record(scope, "member.remove", email)
        return {"ok": True, "members": orgs.members(db, scope.org_id)}


@router.delete("/api/orgs/current/members/{user_id}/2fa")
def reset_member_two_factor(request: Request, user_id: int):
    """S7-T9: a member lost their phone (and their recovery codes). They log in with the password only
    afterwards and should set 2FA up again. Only members of the owner's CURRENT org can be reset."""
    scope = need(request, "owner")
    if user_id == scope.user_id:
        return failed(["you can't reset your own 2FA here; log in with a recovery code and switch 2FA off in Security"], 403)
    with Session(engine) as db:
        if orgs.role_of(db, user_id, scope.org_id) is None:
            return failed(["member not found"], 404)   # the same answer for people in other orgs
        # SEC-T1: 2FA protects the whole account, in every org. An owner of org B must not be able to switch
        # it off for someone who is also in org A (e.g. A's owner who once accepted an invite to B).
        if any(orgs.role_of(db, scope.user_id, org["id"]) != "owner" for org in orgs.user_orgs(db, user_id)):
            return failed(["this person is also in another organisation you don't own; an owner of every "
                           "organisation they belong to must do this (or they use a recovery code)"], 403)
        member = db.get(User, user_id)
        was_on = twofactor.is_on(member)
        twofactor.switch_off(db, member)
        audit.record(scope, "member.2fa_reset", member.email, {"was_on": was_on})
        return {"ok": True, "members": orgs.members(db, scope.org_id)}


@router.get("/api/orgs/current/invites")
def org_invites(request: Request):
    scope = need(request, "owner")
    with Session(engine) as db:
        return {"invites": orgs.list_invites(db, scope.org_id)}


@router.post("/api/orgs/current/invites")
def create_invite(request: Request, data: dict = Body(...)):
    scope = need(request, "owner")
    with Session(engine) as db:
        code, invite, errors = orgs.create_invite(db, scope.org_id, data.get("role") if isinstance(data, dict) else None, scope.user_id)
        if errors:
            return failed(errors)
        audit.record(scope, "invite.create", f"invite #{invite.id}", {"role": invite.role, "expires_at": invite.expires_at})
        return JSONResponse({"ok": True, "code": code, "invite": orgs.invite_view(invite),
                             "note": f"Give this code to the person once. It works one time, for {orgs.INVITE_DAYS} days."},
                            status_code=201)


@router.delete("/api/orgs/current/invites/{invite_id}")
def cancel_invite(request: Request, invite_id: int):
    scope = need(request, "owner")
    with Session(engine) as db:
        if not orgs.revoke_invite(db, scope.org_id, invite_id):
            return failed(["invite not found"], 404)
    audit.record(scope, "invite.cancel", f"invite #{invite_id}")
    return {"ok": True}


@router.post("/api/invites/accept")
def accept_invite(request: Request, data: dict = Body(...)):
    user = logged_in_user(request)
    if user is None:
        return failed(["log in first"], 401)
    code = data.get("code") if isinstance(data, dict) else None
    with Session(engine) as db:
        invite = orgs.valid_invite(db, code)
        errors = orgs.accept_invite(db, user["id"], code)
        if errors:
            return failed(errors)
        audit.record(who(user, invite.org_id), "invite.accept", user["email"], {"role": invite.role, "invite": invite.id})
    return {"ok": True}
