"""Stand-ins for a logged-in browser when tests call route functions directly (S7-T2).

The login gate puts the user (with their org and role) in request.state.user; these do the same.
OWNER is the owner of organisation 1, which holds the seeded demo data (stored_db).
"""
from types import SimpleNamespace


def as_user(org_id=1, role="owner", user_id=1, email="owner@example.in"):
    return SimpleNamespace(state=SimpleNamespace(user={"id": user_id, "email": email, "org_id": org_id, "role": role}))


OWNER = as_user()
ANALYST = as_user(role="analyst", user_id=2, email="analyst@example.in")
VIEWER = as_user(role="viewer", user_id=3, email="viewer@example.in")
