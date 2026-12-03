"""Shared incidents (RISK-T4, `shared-v1`): some years one incident hits several systems at once.

Before RISK-T4 every asset and scenario rolled its own dice each simulated year (independent). Real incidents
are not like that: ransomware spreads over the internal network, one vulnerable product is attacked wherever it
runs, a stolen VPN password opens the inside. So the company's bad years were too mild.

The rule, in plain words
------------------------
Systems are put into SHARED GROUPS automatically:

- "product:<vendor product>": every asset that runs the same product (only when 2 or more do). One exploit
  campaign looks for every copy of the product.
- "network": everything an intruder can reach once inside: internal (not internet-facing) assets, remote-access
  assets (VPN / remote desktop; they lead inside) and the Ransomware and Stolen password scenarios.

Each simulated year, each group has a chance (its STRENGTH: product 50%, network 30%; CRQ heuristic defaults,
the owner can change them) of being a "shared year". In a shared year ONE dice roll is used for all members
instead of each member's own roll: member i is hit when that roll is below its own yearly chance p_i. So when a
roll is bad, every weak member falls in the same year; a strong member (small p_i) only falls with the bad rolls.

Why this keeps each number explainable
--------------------------------------
- A member's roll is always a fair 0-1 roll (its own or the group's), so its chance of being hit in a year stays
  exactly p_i = 1 - e^(-λ) and its cost is unchanged. Per-asset and per-scenario expected loss, P95 and curves do
  not change (only the random wobble); only HOW the years line up across systems changes, i.e. company P95 and
  the company loss curve.
- No double counting: the shared roll REPLACES the member's own roll in that year, it is not added. A system is
  still hit at most once a year (λ rule v2), each hit is still cut at the per-incident turnover cap, and the
  company year total is still cut at the company-wide cap (RISK-T3).
- A system in two groups (e.g. same product AND internal) uses the first group that has a shared year, in a fixed
  order (products first, then network).
- Deterministic: the group's rolls come from a seed made of the group, its members, the run's seed and the number
  of years. The strength is not part of that seed, so a bigger strength only turns more years into shared years.
"""
import hashlib
import json
import math

import numpy as np

from app import calibration

SHARED_VERSION = "shared-v1"
PREFIX = "shared:"
SETTING_KEY = "strength"   # risk_settings "shared:strength" = {"product": 0.5, "network": 0.3}
DEFAULT_STRENGTH = {"product": calibration.value("shared_strength.product"),
                    "network": calibration.value("shared_strength.network")}   # estimates in app/calibration_sources.json
STRENGTH_SOURCE = ("CRQ heuristic default (RISK-T4): a rough guess of how often one incident reaches the whole group, "
                   "not a figure from a report. Change it if you know better.")
NETWORK_SCENARIOS = ("ransomware", "stolen_credentials")
REMOTE_WORDS = ("vpn", "remote access", "remote desktop", "rdp")
WHY = {"product": "one exploit campaign looks for every copy of the same product",
       "network": "once inside (ransomware, a stolen password, a hacked VPN) an intruder can reach every internal system"}


def scenario_member(key):
    return f"scenario:{key}"


def is_remote_access(asset_type, name):
    text = f"{asset_type or ''} {name or ''}".lower()
    return any(word in text for word in REMOTE_WORDS)


def asset_profile(asset):
    """What group membership needs to know about a database asset (plain data)."""
    products = sorted({f"{s.vendor} {s.product}".strip().lower() for s in getattr(asset, "software", []) if s.product})
    return {"id": asset.id, "name": asset.name, "asset_type": asset.asset_type,
            "internet_facing": bool(asset.internet_facing), "products": products}


def check_strength(data):
    """Validate {"product": x, "network": y} (any subset, 0..1, null = back to default). Returns (clean, errors)."""
    if not isinstance(data, dict) or not data:
        return {}, ["send a JSON object like {\"product\": 0.5, \"network\": 0.3}"]
    clean, errors = {}, []
    for kind, value in data.items():
        if kind not in DEFAULT_STRENGTH:
            errors.append(f"unknown group kind {kind!r}: use {', '.join(DEFAULT_STRENGTH)}")
        elif value is None:
            clean[kind] = None
        elif isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1:
            errors.append(f"{kind} must be a number from 0 to 1 (share of years)")
        else:
            clean[kind] = float(value)
    return clean, errors


def strengths(stored=None):
    """{kind: {"value", "default", "source", "is_default"}} with the owner's values over the defaults."""
    stored = stored or {}
    return {kind: {"value": float(stored.get(kind, default)), "default": default,
                   "source": "your value" if kind in stored else STRENGTH_SOURCE, "is_default": kind not in stored}
            for kind, default in DEFAULT_STRENGTH.items()}


def build_groups(profiles, stored_strength=None, scenario_keys=NETWORK_SCENARIOS):
    """The shared groups for these asset profiles (asset_profile), in the order they are applied.

    Returns [{"key", "kind", "name", "why", "strength", "members": [ids, "scenario:<key>"], "member_names"}]."""
    strength = {kind: info["value"] for kind, info in strengths(stored_strength).items()}
    names = {p["id"]: p["name"] for p in profiles}
    groups = []
    by_product = {}
    for p in sorted(profiles, key=lambda p: p["id"]):
        for product in p["products"]:
            by_product.setdefault(product, []).append(p["id"])
    for product, members in sorted(by_product.items()):
        if len(members) >= 2:
            groups.append({"key": f"product:{product}", "kind": "product", "name": f"Same product: {product}",
                           "why": WHY["product"], "strength": strength["product"], "members": members})
    network = [p["id"] for p in sorted(profiles, key=lambda p: p["id"])
               if not p["internet_facing"] or is_remote_access(p["asset_type"], p["name"])]
    network += [scenario_member(key) for key in scenario_keys]
    if len(network) >= 2:
        groups.append({"key": "network", "kind": "network", "name": "Inside the network", "why": WHY["network"],
                       "strength": strength["network"], "members": network})
    for group in groups:
        group["member_names"] = [names.get(m, m.removeprefix("scenario:").replace("_", " ")) for m in group["members"]]
    return [g for g in groups if g["strength"] > 0]


def _rng(*parts):
    return np.random.default_rng(int(hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:16], 16))


def shared_uniforms(uniforms, groups, seed=0, iterations=None):
    """Each member's yearly 0-1 rolls after shared years: {member: rolls} (a new dict; inputs are not changed).

    uniforms: {member: its own rolls}. Members of groups that are not in uniforms are ignored."""
    if not groups:
        return dict(uniforms)
    result = {member: np.array(rolls, dtype=float, copy=True) for member, rolls in uniforms.items()}
    n = iterations or (len(next(iter(uniforms.values()))) if uniforms else 0)
    taken = {member: np.zeros(n, dtype=bool) for member in result}
    for group in groups:
        members = [m for m in group["members"] if m in result]
        if len(members) < 2:
            continue
        rng = _rng("shared", group["key"], sorted(group["members"]), seed, n)
        shared_year = rng.random(n) < group["strength"]
        roll = rng.random(n)
        for member in members:
            use = shared_year & ~taken[member]
            result[member][use] = roll[use]
            taken[member] |= use
    return result


def combine(parts, groups, seed=0, iterations=None):
    """Yearly losses of every member: parts = {member: (yearly chance, cost per hit, own rolls)}.

    Loss in a year = cost when the (own or shared) roll is below the chance, else 0: at most one hit a year."""
    rolls = shared_uniforms({m: part[2] for m, part in parts.items()}, groups, seed, iterations)
    return {m: (rolls[m] < chance) * cost for m, (chance, cost, _) in parts.items()}


def describe(groups):
    """Plain sentences for the explain panel."""
    if not groups:
        return ["No shared groups: every system rolls its own dice each year (independent)."]
    return [f"{g['name']} ({', '.join(g['member_names'])}): in {g['strength']:.0%} of simulated years one incident "
            f"decides for all of them together, because {g['why']}." for g in groups]
