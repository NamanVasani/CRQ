"""Build the Stage 5 tidy table: one row per CVE with NVD + KEV + EPSS facts (S5-T1).

Run:  .venv/bin/python -m ml.build_dataset            (uses files already in ml/data/raw)
      .venv/bin/python -m ml.build_dataset --download (downloads first, see ml/download.py)

Outputs (ignored by Git, rebuilt by this script):
- ml/data/processed/cves.parquet          one row per CVE (rejected CVEs left out)
- ml/data/processed/epss_monthly.parquet  one row per monthly EPSS snapshot: KEV vs non-KEV
- ml/data/processed/epss_kev_history.parquet  one row per (KEV CVE, month): its EPSS that month

The build is deterministic: the same raw files always give the same tables.
"""
import argparse
import csv
import gzip
import io
import json
import re
import sys
from pathlib import Path

import pandas as pd

from ml import download

HERE = Path(__file__).resolve().parent
RAW = HERE / "data" / "raw"
OUT = HERE / "data" / "processed"
CVSS_ORDER = ["cvssMetricV31", "cvssMetricV30", "cvssMetricV40", "cvssMetricV2"]
CVSS_LABEL = {"cvssMetricV31": "3.1", "cvssMetricV30": "3.0", "cvssMetricV40": "4.0", "cvssMetricV2": "2.0"}
CWE_RE = re.compile(r"^CWE-\d+$")


def _english(items):
    for item in items or []:
        if item.get("lang") == "en":
            return item.get("value", "")
    return ""


def best_cvss(metrics):
    """Newest CVSS version available; NVD's own ('Primary') score wins over a vendor's."""
    for key in CVSS_ORDER:
        entries = (metrics or {}).get(key) or []
        if not entries:
            continue
        entry = next((e for e in entries if e.get("type") == "Primary"), entries[0])
        data = entry.get("cvssData", {})
        severity = data.get("baseSeverity") or entry.get("baseSeverity")
        return CVSS_LABEL[key], data.get("baseScore"), (severity or "").upper() or None, data.get("vectorString")
    return None, None, None, None


def cwes(weaknesses):
    """Real CWE ids in a stable order ('NVD-CWE-Other' and 'NVD-CWE-noinfo' are not real types)."""
    found = []
    for weakness in weaknesses or []:
        for item in weakness.get("description", []):
            value = item.get("value", "")
            if CWE_RE.match(value) and value not in found:
                found.append(value)
    return found


def first_cpe(configurations):
    """Vendor and product of the first CPE listed, e.g. ('microsoft', 'windows_10')."""
    for config in configurations or []:
        for node in config.get("nodes", []):
            for match in node.get("cpeMatch", []):
                parts = match.get("criteria", "").split(":")
                if len(parts) > 5:
                    return parts[3], parts[4]
    return None, None


def parse_nvd_item(item):
    cve = item["cve"]
    version, score, severity, vector = best_cvss(cve.get("metrics"))
    weakness = cwes(cve.get("weaknesses"))
    vendor, product = first_cpe(cve.get("configurations"))
    refs = cve.get("references") or []
    return {
        "cve_id": cve["id"],
        "published": cve.get("published"),
        "last_modified": cve.get("lastModified"),
        "vuln_status": cve.get("vulnStatus"),
        "description": _english(cve.get("descriptions")),
        "cvss_version": version,
        "cvss_score": score,
        "cvss_severity": severity,
        "cvss_vector": vector,
        "cwe": weakness[0] if weakness else None,
        "cwe_all": ";".join(weakness) or None,
        "nvd_vendor": vendor,
        "nvd_product": product,
        "n_references": len(refs),
        "has_exploit_ref": any("Exploit" in (r.get("tags") or []) for r in refs),
    }


def read_nvd(raw):
    rows = []
    for path in sorted((raw / "nvd").glob("nvdcve-2.0-*.json.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            rows += [parse_nvd_item(item) for item in json.load(handle).get("vulnerabilities", [])]
    frame = pd.DataFrame(rows)
    if frame.empty:
        raise SystemExit(f"No NVD files in {raw / 'nvd'}; run with --download first.")
    # A CVE can appear twice only if feeds overlap; keep the most recently modified copy.
    frame = frame.sort_values(["cve_id", "last_modified"]).drop_duplicates("cve_id", keep="last")
    return frame


def read_kev(raw):
    data = json.loads((raw / "kev" / "known_exploited_vulnerabilities.json").read_text(encoding="utf-8"))
    rows = [{
        "cve_id": v["cveID"],
        "kev_date_added": v.get("dateAdded"),
        "kev_vendor": v.get("vendorProject"),
        "kev_product": v.get("product"),
        "kev_ransomware": (v.get("knownRansomwareCampaignUse") or "").lower() == "known",
    } for v in data.get("vulnerabilities", [])]
    frame = pd.DataFrame(rows, columns=["cve_id", "kev_date_added", "kev_vendor", "kev_product", "kev_ransomware"])
    frame["kev_date_added"] = pd.to_datetime(frame["kev_date_added"])
    return frame.sort_values(["cve_id", "kev_date_added"]).drop_duplicates("cve_id"), data.get("catalogVersion")


def read_epss_file(path):
    """One EPSS daily file -> (model_version, DataFrame[cve_id, epss, percentile]).

    Files start with an optional '#model_version:...,score_date:...' line, then a header.
    The oldest files have no percentile column; it is then left empty.
    """
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        text = handle.read()
    model = None
    lines = text.splitlines()
    while lines and lines[0].startswith("#"):
        for part in lines.pop(0).lstrip("#").split(","):
            if part.startswith("model_version:"):
                model = part.split(":", 1)[1]
    frame = pd.read_csv(io.StringIO("\n".join(lines)), dtype={"cve": str})
    frame = frame.rename(columns={"cve": "cve_id"})
    if "percentile" not in frame:
        frame["percentile"] = float("nan")
    return model, frame[["cve_id", "epss", "percentile"]]


def epss_files(raw):
    return sorted((raw / "epss").glob("epss_scores-*.csv.gz"))


def build(raw=RAW, out=OUT):
    nvd = read_nvd(raw)
    total_nvd = len(nvd)
    nvd = nvd[nvd["vuln_status"] != "Rejected"].copy()
    kev, kev_version = read_kev(raw)
    table = nvd.merge(kev, on="cve_id", how="left")
    table["published"] = pd.to_datetime(table["published"]).dt.tz_localize(None).dt.normalize()
    table["last_modified"] = pd.to_datetime(table["last_modified"]).dt.tz_localize(None)
    table["year"] = table["published"].dt.year
    table["in_kev"] = table["kev_date_added"].notna()
    table["kev_ransomware"] = table["kev_ransomware"].astype("boolean").fillna(False).astype(bool)
    table["days_to_kev"] = (table["kev_date_added"] - table["published"]).dt.days

    # EPSS: newest snapshot per CVE plus the first month it was scored.
    files = epss_files(raw)
    snapshots, kev_history, monthly = {}, [], []
    kev_dates = kev.set_index("cve_id")["kev_date_added"]
    for path in files:
        day = pd.Timestamp(path.name.removeprefix("epss_scores-").removesuffix(".csv.gz"))
        model, scores = read_epss_file(path)
        scores = scores.assign(date=day)
        snapshots[day] = scores
        added = scores["cve_id"].map(kev_dates)
        known = added.notna() & (added <= day)  # in KEV on that day
        rank = scores["epss"].rank(pct=True)
        monthly.append({
            "date": day, "model_version": model, "n_scored": len(scores),
            "n_kev_known": int(known.sum()),
            "median_epss_kev": float(scores.loc[known, "epss"].median()) if known.any() else None,
            "median_epss_other": float(scores.loc[~known, "epss"].median()),
            "share_kev_in_top10pct": float((rank[known] > 0.9).mean()) if known.any() else None,
            "share_kev_epss_over_0_1": float((scores.loc[known, "epss"] > 0.1).mean()) if known.any() else None,
        })
        kev_history.append(scores[added.notna()].assign(kev_date_added=added[added.notna()]))
    if snapshots:
        latest_day = max(snapshots)
        latest = snapshots[latest_day].rename(columns={"epss": "epss_latest", "percentile": "epss_percentile_latest"})
        table = table.merge(latest[["cve_id", "epss_latest", "epss_percentile_latest"]], on="cve_id", how="left")
        table["epss_latest_date"] = latest_day
        first = pd.concat(snapshots.values()).sort_values("date").drop_duplicates("cve_id")
        table = table.merge(first[["cve_id", "date"]].rename(columns={"date": "epss_first_date"}), on="cve_id", how="left")
    else:
        latest_day = None
        for column in ["epss_latest", "epss_percentile_latest", "epss_latest_date", "epss_first_date"]:
            table[column] = None

    columns = ["cve_id", "published", "year", "last_modified", "vuln_status", "cvss_version", "cvss_score",
               "cvss_severity", "cvss_vector", "cwe", "cwe_all", "nvd_vendor", "nvd_product", "n_references",
               "has_exploit_ref", "in_kev", "kev_date_added", "days_to_kev", "kev_vendor", "kev_product",
               "kev_ransomware", "epss_latest", "epss_percentile_latest", "epss_latest_date", "epss_first_date",
               "description"]
    table = table[columns].sort_values("cve_id").reset_index(drop=True)
    out.mkdir(parents=True, exist_ok=True)
    table.to_parquet(out / "cves.parquet", index=False)
    pd.DataFrame(monthly, columns=["date", "model_version", "n_scored", "n_kev_known", "median_epss_kev",
                                   "median_epss_other", "share_kev_in_top10pct", "share_kev_epss_over_0_1"]
                 ).to_parquet(out / "epss_monthly.parquet", index=False)
    history = pd.concat(kev_history) if kev_history else pd.DataFrame(columns=["cve_id", "epss", "percentile", "date", "kev_date_added"])
    history.sort_values(["cve_id", "date"]).reset_index(drop=True).to_parquet(out / "epss_kev_history.parquet", index=False)
    return {
        "nvd_records": total_nvd,
        "rejected": total_nvd - len(nvd),
        "rows": len(table),
        "published_from": table["published"].min(),
        "published_to": table["published"].max(),
        "kev_entries": len(kev),
        "kev_catalog_version": kev_version,
        "kev_matched": int(table["in_kev"].sum()),
        "kev_not_in_nvd": sorted(set(kev["cve_id"]) - set(table["cve_id"])),
        "epss_snapshots": len(files),
        "epss_latest_date": latest_day,
        "with_epss": int(table["epss_latest"].notna().sum()),
        "with_cvss": int(table["cvss_score"].notna().sum()),
        "with_cwe": int(table["cwe"].notna().sum()),
    }


def report(stats):
    return "\n".join([
        f"NVD records read:     {stats['nvd_records']:,} (rejected and left out: {stats['rejected']:,})",
        f"Rows in cves.parquet: {stats['rows']:,} (one per CVE)",
        f"Published from {stats['published_from']:%Y-%m-%d} to {stats['published_to']:%Y-%m-%d}",
        f"KEV entries: {stats['kev_entries']:,} (catalog {stats['kev_catalog_version']}); "
        f"matched to NVD rows: {stats['kev_matched']:,}; not in NVD: {len(stats['kev_not_in_nvd'])}",
        f"EPSS monthly snapshots: {stats['epss_snapshots']} (latest {stats['epss_latest_date']:%Y-%m-%d})"
        if stats["epss_latest_date"] is not None else "EPSS monthly snapshots: 0",
        f"Rows with EPSS: {stats['with_epss']:,} · with CVSS: {stats['with_cvss']:,} · with a CWE: {stats['with_cwe']:,}",
    ])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--download", action="store_true", help="download the raw files first")
    args = parser.parse_args(argv)
    if args.download and download.main() != 0:
        print("Some downloads failed; building from what is there.")
    print(report(build()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
