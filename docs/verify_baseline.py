"""Reproduce the architecture review without network access or production DB writes.

HISTORICAL (7 Nov 2026): this script targets the ORIGINAL single-file main.py.
Since S1-T1 (22 Nov 2026) the code lives in app/, so run it against the original
source kept in backups/2026-11-19-original/source/. The R01–R11 checks move into
tests/ during Stage 1 (S1-T4 onwards).

Original instructions — run from that source folder: .venv/bin/python docs/verify_baseline.py
This is a diagnostic snapshot, not a release acceptance suite. ISSUE means an
observed problem, not a passing product test. No source or dependency is changed.
"""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
results = []


def record(name, status, detail):
    results.append({"check": name, "status": status, "detail": detail})


def asset(cves, impact=1000):
    return SimpleNamespace(
        id="review-fixture", criticality_tier="critical",
        business_impact_usd=impact, internet_facing=True,
        software_stack=json.dumps([{"cve_ids": cves}]),
    )


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def review():
    original = digest(ROOT / "evergreen.db")
    with tempfile.TemporaryDirectory(prefix="crq-architecture-review-") as folder:
        os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(folder) / "review.db")
        import main as m
        import numpy as np
        from sqlalchemy import select
        from sqlalchemy.orm import Session

        record("runtime", "OBSERVED", sys.version.split()[0])
        for filename in ("test_risk.py", "test_local_port.py"):
            completed = subprocess.run(
                [sys.executable, str(ROOT / filename)], cwd=str(ROOT),
                capture_output=True, text=True, check=False,
            )
            record(filename, "PASS" if completed.returncode == 0 else "FAIL",
                   (completed.stdout + completed.stderr).strip())

        # Any accidental request during the probes is blocked. All DB work is
        # against the temporary database selected BEFORE importing main.
        with patch.object(m.urllib.request, "urlopen", side_effect=AssertionError("network disabled")):
            m.seed_assets()
            with Session(m.engine) as db:
                seeded = db.scalars(select(m.Asset)).all()
                cves = sorted({cve for row in seeded for cve in m.asset_cves(row)})
                record("seed inventory", "PASS", {"assets": len(seeded), "unique_cves": len(cves)})
            with patch.object(m, "collect_live_intel", return_value=({}, None, {}, ["fixture: all feeds offline"])):
                errors = m.refresh_risk()
            with Session(m.engine) as db:
                intel = db.scalars(select(m.CVEIntel)).all()
                record("first start without feeds", "OBSERVED", {
                    "refresh_completed": True, "errors": errors,
                    "stored_epss": sorted({row.epss for row in intel}),
                    "stored_cvss": sorted({row.cvss for row in intel}),
                    "stored_kev": sorted({row.kev for row in intel}),
                    "limitation": "missing data becomes 0/false; unknown is not preserved",
                })

            cv = "CVE-2021-44228"
            intel = {cv: SimpleNamespace(epss=.2, cvss=10., kev=True)}
            one = m.quantify_risk(asset([cv]), intel)
            repeat = m.quantify_risk(asset([cv]), intel)
            duplicate = m.quantify_risk(asset([cv, cv]), intel)
            record("identical inputs repeat", "PASS" if one == repeat else "FAIL", one == repeat)
            record("duplicate CVE changes probability", "ISSUE", {
                "single": one["vulnerability"], "duplicate": duplicate["vulnerability"],
            })
            try:
                m.quantify_risk(asset([], 0), {})
                record("zero business impact", "OBSERVED", "accepted")
            except Exception as exc:
                record("zero business impact", "ISSUE", type(exc).__name__)
            negative = m.quantify_risk(asset([], -1000), {})
            record("negative business impact", "ISSUE", {"ale": negative["ale"]})
            empty = m.quantify_risk(asset([]), {})
            record("no known CVEs", "OBSERVED", {
                "vulnerability": empty["vulnerability"], "ale": empty["ale"],
                "limitation": "implicit 1% floor; no explicit residual-risk assumption",
            })
            payload_v4 = {"vulnerabilities": [{"cve": {"metrics": {
                "cvssMetricV40": [{"cvssData": {"baseScore": 9.3}}],
            }}}]}
            with patch.object(m, "http_json", return_value=payload_v4):
                record("CVSS v4-only source", "ISSUE", {"source_score": 9.3, "parsed_score": m.fetch_cvss(cv)})

            fixture = ({c: .2 for c in cves}, {cv: "2021-12-10"}, {c: 9. for c in cves}, [])
            with patch.object(m, "collect_live_intel", return_value=fixture):
                m.refresh_risk()
            with Session(m.engine) as db:
                row = db.get(m.CVEIntel, cv)
                row.updated_at = "2000-01-01T00:00:00+00:00"
                db.commit()
            with patch.object(m, "collect_live_intel", return_value=({}, None, {}, ["fixture: offline"])):
                m.refresh_risk()
            with Session(m.engine) as db:
                row = db.get(m.CVEIntel, cv)
                record("failed refresh freshness", "ISSUE", {
                    "old_data_retained": row.epss == .2,
                    "old_timestamp_overwritten": row.updated_at != "2000-01-01T00:00:00+00:00",
                })
                rows = db.scalars(select(m.Asset)).all()
                anchors = {r.id: r.ale for r in rows}
                old_curve = {r.id: r.exceedance_curve for r in rows}
            m.apply_drift({"common": 1., "shocks": {key: 0. for key in anchors}}, anchors)
            with Session(m.engine) as db:
                rows = db.scalars(select(m.Asset)).all()
                changed = [r.id for r in rows if r.ale != anchors[r.id]]
                record("drift distribution consistency", "ISSUE", {
                    "assets_with_changed_ale": len(changed),
                    "all_curves_unchanged": all(r.exceedance_curve == old_curve[r.id] for r in rows),
                })
                before = db.get(m.CVEIntel, "CVE-2023-34362").epss
            m.apply_event({"template": 0, "factor": 1.2, "detail": 100, "at": 1.},
                          {key: 1. for key in anchors}, anchors, 1)
            with Session(m.engine) as db:
                after = db.get(m.CVEIntel, "CVE-2023-34362").epss
                record("demo modifies source intelligence", "ISSUE", {"before": before, "after": after})
            m.poll_status.update(state="degraded", errors=["fixture: offline"])
            record("health during feed failure", "OBSERVED", m.health())

            # Disjoint 4%-frequency losses: each marginal P95 is zero, but
            # portfolio P95 is 100. This disproves addition of quantiles.
            a = np.zeros(1000)
            b = np.zeros(1000)
            a[:40] = 100
            b[40:80] = 100
            record("portfolio P95 counterexample", "ISSUE", {
                "sum_of_asset_p95": float(np.percentile(a, 95) + np.percentile(b, 95)),
                "p95_of_portfolio_samples": float(np.percentile(a + b, 95)),
                "code": "main.py dashboard_payload adds individual p95 values",
            })

            async def realtime_probes():
                class JoiningSocket:
                    async def send_json(self, payload):
                        m.clients.add(object())
                        await asyncio.sleep(0)
                m.clients.clear()
                m.clients.add(JoiningSocket())
                try:
                    await m.broadcast({})
                    record("connection joins during broadcast", "OBSERVED", "no exception")
                except Exception as exc:
                    record("connection joins during broadcast", "ISSUE", type(exc).__name__ + ": " + str(exc))
                finally:
                    m.clients.clear()
                m.poll_status["last_poll"] = "2000-01-01T00:00:00+00:00"
                await m.push_dashboard()
                record("push changes feed timestamp", "ISSUE", {
                    "last_poll": m.poll_status["last_poll"], "network_requests": 0,
                })

                class FailedSocket:
                    async def accept(self):
                        pass
                    async def send_json(self, payload):
                        raise RuntimeError("fixture: initial send failed")
                sock = FailedSocket()
                try:
                    await m.websocket_updates(sock)
                except RuntimeError:
                    record("failed initial socket send", "ISSUE", {"client_retained": sock in m.clients})
                finally:
                    m.clients.clear()
            asyncio.run(realtime_probes())
        m.engine.dispose()

    unchanged = original == digest(ROOT / "evergreen.db")
    record("original database preserved", "PASS" if unchanged else "FAIL", {"sha256": original, "unchanged": unchanged})
    source_files = ["main.py", "index.html", "assets.json", "run.py", "requirements.txt", "test_risk.py", "test_local_port.py"]
    print(json.dumps({
        "scope": "Offline diagnostic probes, not production certification or live-feed verification",
        "source_sha256": {name: digest(ROOT / name) for name in source_files},
        "observations": results,
        "summary": {state: sum(item["status"] == state for item in results) for state in ("PASS", "ISSUE", "OBSERVED", "FAIL")},
    }, indent=2))
    return 1 if any(r["status"] == "FAIL" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(review())
