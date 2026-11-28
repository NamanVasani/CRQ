"""Who is asking, for which organisation, with which role (S7-T2).

Every route that reads or changes customer data starts with `scope = need(request, "<role>")`:
- no logged-in user → 401;
- the user is in no organisation → 403;
- the user's role in the current org is weaker than needed → 403
  (viewer: read only; analyst: change data; owner: also people, invites and backups).
It returns the org id that EVERY query of that route must filter on.
"""
from dataclasses import dataclass

from fastapi import HTTPException

from app.auth.orgs import role_at_least


@dataclass(frozen=True)
class Scope:
    user_id: int
    email: str
    org_id: int
    role: str


def need(request, role="viewer"):
    user = getattr(getattr(request, "state", None), "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="log in first")
    if user.get("org_id") is None or user.get("role") is None:
        raise HTTPException(status_code=403, detail="you are not a member of any organisation; ask an owner for an invite")
    if not role_at_least(user["role"], role):
        raise HTTPException(status_code=403, detail=f"your role ({user['role']}) can't do this; it needs {role}")
    return Scope(user_id=user["id"], email=user["email"], org_id=user["org_id"], role=user["role"])
