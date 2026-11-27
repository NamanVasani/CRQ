"""A small synthetic CVE table for Stage 6 tests (no network, no real data).

Shaped like ml/data/processed/cves.parquet. About 3% of CVEs reach KEV; network-reachable
"remote code execution" bugs from vendor "acme" are much more likely to, so a model can learn.
"""
import gzip

import numpy as np
import pandas as pd

AS_OF = pd.Timestamp("2026-11-27")


def snapshot_days(start="2021-06-01", end="2026-11-01"):
    return list(pd.date_range(start, end, freq="MS"))


def cve_table(n=3000, seed=7):
    rng = np.random.default_rng(seed)
    published = pd.Timestamp("2021-06-01") + pd.to_timedelta(rng.integers(0, 365 * 5 + 150, n), unit="D")
    vendors = rng.choice(["acme", "globex", "initech", "umbrella", None], n, p=[.2, .25, .25, .2, .1])
    network = rng.random(n) < 0.6
    rce = rng.random(n) < 0.3
    vectors = [f"CVSS:3.1/AV:{'N' if net else 'L'}/AC:L/PR:N/UI:{'N' if r else 'R'}/S:U/C:H/I:H/A:{'H' if r else 'N'}"
               for net, r in zip(network, rce)]
    score = np.where(rce, 9.8, 5.5) - rng.random(n)
    risk = 0.005 + 0.12 * (network & rce) + 0.08 * ((vendors == "acme") & network)
    exploited = rng.random(n) < risk
    delay = rng.integers(-10, 600, n)
    kev = pd.Series(pd.NaT, index=range(n), dtype="datetime64[us]")
    kev[exploited] = (published + pd.to_timedelta(delay, unit="D"))[exploited]
    words = np.where(rce, "remote code execution allows attacker to run arbitrary code", "information disclosure in log viewer")
    frame = pd.DataFrame({
        "cve_id": [f"CVE-{p.year}-{i:05d}" for i, p in enumerate(published)],
        "published": published.astype("datetime64[us]"),
        "year": published.year,
        "last_modified": published.astype("datetime64[us]"),
        "vuln_status": "Analyzed",
        "cvss_version": "3.1",
        "cvss_score": score.round(1),
        "cvss_severity": np.where(rce, "CRITICAL", "MEDIUM"),
        "cvss_vector": vectors,
        "cwe": rng.choice(["CWE-79", "CWE-787", "CWE-22", None], n),
        "cwe_all": None,
        "nvd_vendor": vendors,
        "nvd_product": [f"{v}_app" if v else None for v in vendors],
        "n_references": rng.integers(1, 12, n),
        "has_exploit_ref": exploited & (rng.random(n) < 0.7),
        "in_kev": kev.notna().to_numpy(),
        "kev_date_added": kev.to_numpy(),
        "days_to_kev": (kev - pd.Series(published)).dt.days.to_numpy(),
        "kev_vendor": np.where(exploited, "Vendor", None),
        "kev_product": np.where(exploited, "Product", None),
        "kev_ransomware": False,
        "epss_latest": np.where(exploited, 0.7, 0.01),
        "epss_percentile_latest": np.nan,
        "epss_latest_date": pd.Timestamp("2026-11-01"),
        "epss_first_date": pd.NaT,
        "description": [f"{w} in {v or 'a'} product" for w, v in zip(words, vendors)],
    })
    frame["cwe_all"] = frame["cwe"]
    return frame.sort_values("cve_id").reset_index(drop=True)


def write_epss_raw(raw, table, seed=3):
    """Monthly EPSS files for the synthetic table: exploited CVEs tend to score higher."""
    rng = np.random.default_rng(seed)
    (raw / "epss").mkdir(parents=True, exist_ok=True)
    for day in snapshot_days():
        rows = table[table["published"] <= day]
        hot = rows["kev_date_added"].notna().to_numpy()
        scores = np.clip(rng.random(len(rows)) * np.where(hot, 0.5, 0.05), 0.0001, 1)
        body = "\n".join(f"{c},{s:.5f},0.5" for c, s in zip(rows["cve_id"], scores))
        with gzip.open(raw / "epss" / f"epss_scores-{day:%Y-%m-%d}.csv.gz", "wt") as handle:
            handle.write("#model_version:v2023.03.01,score_date:x\ncve,epss,percentile\n" + body + "\n")
