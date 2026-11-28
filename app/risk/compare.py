"""Compare two frozen snapshots (S7-T5): "this month vs last month", ₹ change per asset, and why.

compare(old, new) reads only the two stored snapshots (never the live data), so the answer never
changes later. For each asset: expected loss per year in each snapshot and the ₹ change; assets only
in one snapshot are marked "added" or "removed". The reasons come from the stored inputs: CVEs that
appeared or went away, a changed loss estimate, criticality, internet exposure or λ override,
changed control answers and scenario values. If the seed, number of simulated years or model version
differ, that is said too, because part of the change is then random wobble or a rule change.
"""
import json

FIELDS = (("loss_low_inr", "loss low"), ("loss_likely_inr", "loss likely"), ("loss_high_inr", "loss high"),
          ("criticality_tier", "criticality"), ("internet_facing", "internet-facing"), ("lambda_override", "your λ override"))


def _rupees(value):
    from app.risk.explain import rupees
    return rupees(value)


def asset_reasons(old, new):
    reasons = []
    gone, came = sorted(set(old["cves"]) - set(new["cves"])), sorted(set(new["cves"]) - set(old["cves"]))
    if came:
        reasons.append("new CVE(s): " + ", ".join(came))
    if gone:
        reasons.append("CVE(s) no longer counted (fixed or removed): " + ", ".join(gone))
    for cve in sorted(set(old["cves"]) & set(new["cves"])):
        if old["cves"][cve] != new["cves"][cve]:
            reasons.append(f"{cve}: {old['cves'][cve].replace('_', ' ')} → {new['cves'][cve].replace('_', ' ')}")
    for field, name in FIELDS:
        if old.get(field) != new.get(field):
            reasons.append(f"{name}: {old.get(field)} → {new.get(field)}")
    return reasons


def threat_reasons(old_inputs, new_inputs, cves):
    reasons = []
    for cve in sorted(cves):
        a, b = old_inputs["intel"].get(cve), new_inputs["intel"].get(cve)
        if a and b and a != b:
            changes = [f"{key} {a.get(key)} → {b.get(key)}" for key in ("epss", "cvss", "kev") if a.get(key) != b.get(key)]
            reasons.append(f"{cve} threat data changed: " + ", ".join(changes))
    return reasons


def compare(old_row, new_row):
    old_in, new_in = json.loads(old_row.inputs), json.loads(new_row.inputs)
    old_res, new_res = json.loads(old_row.results), json.loads(new_row.results)
    old_assets = {a["id"]: a for a in old_res["assets"]}
    new_assets = {a["id"]: a for a in new_res["assets"]}
    old_items, new_items = {a["id"]: a for a in old_in["assets"]}, {a["id"]: a for a in new_in["assets"]}
    from app.risk.controls import control_factors
    old_cve = control_factors(old_in["controls"]).get("cve", {}).get("lambda", 1.0)
    new_cve = control_factors(new_in["controls"]).get("cve", {}).get("lambda", 1.0)
    rows = []
    for asset_id in sorted(set(old_assets) | set(new_assets)):
        before, after = old_assets.get(asset_id), new_assets.get(asset_id)
        status = "added" if before is None else "removed" if after is None else "in both"
        old_ale, new_ale = (before or {}).get("ale", 0.0), (after or {}).get("ale", 0.0)
        reasons = []
        if status == "in both":
            reasons = asset_reasons(old_items[asset_id], new_items[asset_id])
            reasons += threat_reasons(old_in, new_in, set(old_items[asset_id]["cves"]) & set(new_items[asset_id]["cves"]))
            # The "cve" control factor multiplies every asset's λ (unless the user overrides λ).
            if old_cve != new_cve and new_items[asset_id].get("lambda_override") is None:
                reasons.append(f"your protections changed: CVE λ × {old_cve:g} → × {new_cve:g}")
        rows.append({"id": asset_id, "name": (after or before)["name"], "status": status,
                     "before": old_ale, "after": new_ale, "change": round(new_ale - old_ale, 2),
                     "reasons": reasons or (["no input changed"] if status == "in both" else [f"asset {status}"])})
    rows.sort(key=lambda row: (-abs(row["change"]), row["name"]))
    old_scen = {i["key"]: i for i in old_res["scenarios"]["items"]}
    scenarios = [{"key": item["key"], "name": item["name"], "before": old_scen.get(item["key"], {}).get("ale", 0.0),
                  "after": item["ale"], "change": round(item["ale"] - old_scen.get(item["key"], {}).get("ale", 0.0), 2)}
                 for item in new_res["scenarios"]["items"]]
    notes = []
    if old_row.seed != new_row.seed or old_row.iterations != new_row.iterations:
        notes.append(f"Different random setup (seed {old_row.seed} → {new_row.seed}, {old_row.iterations:,} → {new_row.iterations:,} years): "
                     "part of every change is random wobble (see the ± of each total).")
    if old_row.model_version != new_row.model_version:
        notes.append(f"Different model version ({old_row.model_version} → {new_row.model_version}): part of the change comes from the rules.")
    if old_in["controls"] != new_in["controls"]:
        notes.append("Your protections (controls) changed between the two snapshots; they change every asset's CVE risk.")
    if old_in["scenarios"] != new_in["scenarios"]:
        notes.append("Your values for the risks that are not software bugs changed.")
    if old_row.input_hash == new_row.input_hash and old_row.seed == new_row.seed and old_row.iterations == new_row.iterations:
        notes.append("Same inputs and same random setup: the numbers are identical (nothing changed).")
    total_before, total_after = old_res["total"]["ale"], new_res["total"]["ale"]
    change = round(total_after - total_before, 2)
    word = "up" if change > 0 else "down" if change < 0 else "unchanged"
    return {"from": {"id": old_row.id, "created_at": old_row.created_at}, "to": {"id": new_row.id, "created_at": new_row.created_at},
            "headline": f"Expected loss per year {word}: {_rupees(total_before)} → {_rupees(total_after)} "
                        f"({'+' if change > 0 else '−' if change < 0 else '±'}{_rupees(abs(change))})",
            "total": {"before": total_before, "after": total_after, "change": change},
            "cve": {"before": old_res["cve"]["ale"], "after": new_res["cve"]["ale"], "change": round(new_res["cve"]["ale"] - old_res["cve"]["ale"], 2)},
            "other": {"before": old_res["scenarios"]["total"]["ale"], "after": new_res["scenarios"]["total"]["ale"],
                      "change": round(new_res["scenarios"]["total"]["ale"] - old_res["scenarios"]["total"]["ale"], 2)},
            "assets": rows, "scenarios": scenarios, "notes": notes,
            "check": "asset changes + scenario changes = total change"}
