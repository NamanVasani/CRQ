"""Exports (S7-T6): your data is yours. Findings and results as CSV (for Excel) and JSON (for other
tools), and the inventory in the same CSV format the import reads, so it can be loaded back.

CSV INJECTION: a spreadsheet runs a cell that starts with = + - @ (or a tab / carriage return) as a
formula. A booby-trapped asset name like =HYPERLINK("http://evil", "click") could then act when the
file is opened. safe_cell() puts an apostrophe in front of such TEXT cells, which Excel and other
spreadsheets show as plain text. Numbers are written as numbers. The CSV import removes that one
apostrophe again (app.inventory.csv_import.unescape_cell), so an export re-imports exactly.

CSV files start with a UTF-8 marker (BOM) so Excel shows ₹ and Indian names correctly.
Every export contains only the user's own organisation.
"""
import csv
import io

from sqlalchemy.orm import Session

from app.intel.findings import list_findings
from app.inventory.csv_import import COLUMNS
from app.inventory.editing import list_inventory

DANGEROUS_START = ("=", "+", "-", "@", "\t", "\r")
FINDING_COLUMNS = ("asset_id", "asset_name", "software", "cve_id", "label", "reason", "version", "nvd_product",
                   "ranges", "source", "data_date", "checked_at", "lambda")
RESULT_COLUMNS = ("kind", "id", "name", "expected_loss_per_year_inr", "plus_minus_inr", "bad_year_p95_inr",
                  "typical_year_p50_inr", "lambda_per_year", "cves", "loss_low_inr", "loss_likely_inr", "loss_high_inr")


def safe_cell(value):
    """A CSV cell that a spreadsheet will never run as a formula."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        return value
    text = str(value)
    return "'" + text if text.startswith(DANGEROUS_START) else text


def to_csv(columns, rows):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([safe_cell(row.get(column)) for column in columns])
    return "﻿" + out.getvalue()


def findings_rows(db, org_id):
    rows = []
    for f in list_findings(db, org_id, include_not_affected=True):
        evidence = f["evidence"]
        rows.append({"asset_id": f["asset_id"], "asset_name": f["asset_name"], "software": f["software"], "cve_id": f["cve_id"],
                     "label": f["label"], "reason": evidence["reason"], "version": evidence["version"],
                     "nvd_product": evidence["product"], "ranges": " | ".join(evidence["ranges"]), "source": evidence["source"],
                     "data_date": evidence["data_date"], "checked_at": evidence["checked_at"],
                     "lambda": (evidence.get("lambda") or {}).get("lambda")})
    return rows


def results_rows(org_id):
    from app.services.assessment import dashboard_payload   # here: assessment imports the engine
    data = dashboard_payload(org_id)
    rows = [{"kind": "asset", "id": a["id"], "name": a["name"], "expected_loss_per_year_inr": a["ale"], "plus_minus_inr": a["ale_error"],
             "bad_year_p95_inr": a["p95"], "typical_year_p50_inr": a["p50"], "lambda_per_year": round(a["lef"], 6),
             "cves": " ".join(c["cve_id"] for c in a["cves"]), "loss_low_inr": a["loss_low_inr"],
             "loss_likely_inr": a["loss_likely_inr"], "loss_high_inr": a["loss_high_inr"]} for a in data["assets"]]
    rows += [{"kind": "scenario", "id": s["key"], "name": s["name"], "expected_loss_per_year_inr": s["ale"], "plus_minus_inr": s["ale_error"],
              "bad_year_p95_inr": s["p95"], "typical_year_p50_inr": s["p50"], "lambda_per_year": s["lambda"],
              "loss_low_inr": s["loss_used"][0], "loss_likely_inr": s["loss_used"][1], "loss_high_inr": s["loss_used"][2]}
             for s in data["scenarios"]["items"]]
    rows.append({"kind": "total", "id": "cve", "name": "Software weaknesses (CVE), whole company",
                 "expected_loss_per_year_inr": data["aggregate_ale"], "plus_minus_inr": data["aggregate_ale_error"],
                 "bad_year_p95_inr": data["aggregate_p95"], "typical_year_p50_inr": data["aggregate_p50"]})
    rows.append({"kind": "total", "id": "other", "name": "Risks that are not software bugs",
                 "expected_loss_per_year_inr": data["scenarios"]["total"]["ale"], "plus_minus_inr": data["scenarios"]["total"]["ale_error"],
                 "bad_year_p95_inr": data["scenarios"]["total"]["p95"], "typical_year_p50_inr": data["scenarios"]["total"]["p50"]})
    meta = {"organisation": data["company"], "generated_at": data["generated_at"], "iterations": data["iterations"],
            "data_mode": data["data_mode"], "feeds": {k: v["last_success_at"] for k, v in data["feeds"].items()}}
    return rows, meta


def inventory_rows(db, org_id):
    """One row per asset + program, exactly the import template's columns (an asset without software: one row)."""
    rows = []
    for asset in list_inventory(db, org_id):
        base = {"asset_name": asset["name"], "asset_type": asset["asset_type"], "criticality": asset["criticality_tier"],
                "internet_facing": "yes" if asset["internet_facing"] else "no", "owner": asset["owner"],
                "loss_low_inr": asset["loss_low_inr"], "loss_likely_inr": asset["loss_likely_inr"], "loss_high_inr": asset["loss_high_inr"]}
        for software in asset["software"] or [None]:
            rows.append({**base, **({"vendor": software["vendor"], "product": software["product"], "version": software["version"]}
                                    if software else {})})
    return rows


def export(engine, org_id, what, fmt):
    """(content, media type, file name) for findings / results / inventory as csv / json."""
    import json
    from app.clock import utcnow
    with Session(engine) as db:
        if what == "findings":
            rows, meta, columns = findings_rows(db, org_id), {}, FINDING_COLUMNS
        elif what == "results":
            rows, meta = results_rows(org_id)
            columns = RESULT_COLUMNS
        else:
            rows, meta, columns = inventory_rows(db, org_id), {}, COLUMNS
    name = f"crq-{what}.{fmt}"
    if fmt == "csv":
        return to_csv(columns, rows), "text/csv; charset=utf-8", name
    body = {"export": what, "exported_at": utcnow(), **({"about": meta} if meta else {}), "rows": rows}
    return json.dumps(body, ensure_ascii=False, indent=1), "application/json", name
