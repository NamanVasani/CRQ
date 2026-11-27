"""S5-T1: the dataset builder turns raw NVD + KEV + EPSS files into one tidy row per CVE.

Uses tiny hand-made raw files in a temporary folder: no network, no real data.
"""
import datetime as dt
import gzip
import json

import pandas as pd
import pytest

from ml import build_dataset, download


def nvd_item(cve_id, published, status="Analyzed", metrics=None, cwe=None, cpe=None, refs=()):
    return {"cve": {
        "id": cve_id, "published": published, "lastModified": published, "vulnStatus": status,
        "descriptions": [{"lang": "es", "value": "hola"}, {"lang": "en", "value": f"bug {cve_id}"}],
        "metrics": metrics or {},
        "weaknesses": [{"source": "nvd", "type": "Primary", "description": [{"lang": "en", "value": c} for c in (cwe or [])]}],
        "configurations": [{"nodes": [{"cpeMatch": [{"criteria": cpe}]}]}] if cpe else [],
        "references": [{"url": "https://x", "tags": list(t)} for t in refs],
    }}


def v31(score, severity, kind="Primary"):
    return {"type": kind, "cvssData": {"baseScore": score, "baseSeverity": severity, "vectorString": f"CVSS:3.1/x{score}"}}


def write_raw(raw, epss_days=("2024-01-01", "2024-02-01")):
    (raw / "nvd").mkdir(parents=True)
    (raw / "kev").mkdir()
    (raw / "epss").mkdir()
    items = [
        nvd_item("CVE-2023-0001", "2023-03-01T10:00:00.000", metrics={"cvssMetricV31": [v31(5.0, "MEDIUM", "Secondary"), v31(9.8, "CRITICAL")],
                 "cvssMetricV2": [{"type": "Primary", "baseSeverity": "HIGH", "cvssData": {"baseScore": 7.5}}]},
                 cwe=["NVD-CWE-Other", "CWE-79", "CWE-79", "CWE-20"], cpe="cpe:2.3:a:acme:web:1.0:*:*:*:*:*:*:*",
                 refs=[("Exploit", "Third Party Advisory"), ("Patch",)]),
        nvd_item("CVE-2023-0002", "2023-06-15T00:00:00.000", metrics={"cvssMetricV2": [{"type": "Primary", "baseSeverity": "LOW", "cvssData": {"baseScore": 2.1}}]}),
        nvd_item("CVE-2023-0003", "2023-07-01T00:00:00.000", status="Rejected"),
        nvd_item("CVE-2024-0004", "2024-01-10T00:00:00.000", cwe=["NVD-CWE-noinfo"]),
    ]
    with gzip.open(raw / "nvd" / "nvdcve-2.0-2023.json.gz", "wt") as handle:
        json.dump({"vulnerabilities": items[:3]}, handle)
    with gzip.open(raw / "nvd" / "nvdcve-2.0-2024.json.gz", "wt") as handle:
        json.dump({"vulnerabilities": items[3:]}, handle)
    kev = {"catalogVersion": "2024.02.02", "vulnerabilities": [
        {"cveID": "CVE-2023-0001", "dateAdded": "2023-03-11", "vendorProject": "Acme", "product": "Web", "knownRansomwareCampaignUse": "Known"},
        {"cveID": "CVE-2024-0004", "dateAdded": "2024-01-20", "vendorProject": "Other", "product": "App", "knownRansomwareCampaignUse": "Unknown"},
        {"cveID": "CVE-2019-9999", "dateAdded": "2022-01-01", "vendorProject": "Old", "product": "Thing", "knownRansomwareCampaignUse": "Unknown"},
    ]}
    (raw / "kev" / "known_exploited_vulnerabilities.json").write_text(json.dumps(kev))
    # oldest style: no comment line, no percentile column
    with gzip.open(raw / "epss" / f"epss_scores-{epss_days[0]}.csv.gz", "wt") as handle:
        handle.write("cve,epss\nCVE-2023-0001,0.5\nCVE-2023-0002,0.01\n")
    with gzip.open(raw / "epss" / f"epss_scores-{epss_days[1]}.csv.gz", "wt") as handle:
        handle.write("#model_version:v2023.03.01,score_date:2024-02-01T00:00:00+0000\ncve,epss,percentile\n"
                     "CVE-2023-0001,0.9,0.99\nCVE-2023-0002,0.02,0.4\nCVE-2024-0004,0.3,0.95\n")


@pytest.fixture
def built(tmp_path):
    raw, out = tmp_path / "raw", tmp_path / "out"
    write_raw(raw)
    stats = build_dataset.build(raw, out)
    return stats, pd.read_parquet(out / "cves.parquet").set_index("cve_id"), out


def test_one_row_per_cve_and_rejected_left_out(built):
    stats, table, _ = built
    assert list(table.index) == ["CVE-2023-0001", "CVE-2023-0002", "CVE-2024-0004"]
    assert table.index.is_unique
    assert stats["nvd_records"] == 4 and stats["rejected"] == 1 and stats["rows"] == 3
    assert stats["published_from"] == pd.Timestamp("2023-03-01") and stats["published_to"] == pd.Timestamp("2024-01-10")


def test_cvss_prefers_newest_version_and_nvd_primary(built):
    _, table, _ = built
    row = table.loc["CVE-2023-0001"]
    assert (row.cvss_version, row.cvss_score, row.cvss_severity) == ("3.1", 9.8, "CRITICAL")
    old = table.loc["CVE-2023-0002"]
    assert (old.cvss_version, old.cvss_score, old.cvss_severity) == ("2.0", 2.1, "LOW")
    assert pd.isna(table.loc["CVE-2024-0004"].cvss_score)


def test_cwe_vendor_and_references(built):
    _, table, _ = built
    row = table.loc["CVE-2023-0001"]
    assert row.cwe == "CWE-79" and row.cwe_all == "CWE-79;CWE-20"
    assert (row.nvd_vendor, row.nvd_product) == ("acme", "web")
    assert row.n_references == 2 and bool(row.has_exploit_ref)
    assert row.description == "bug CVE-2023-0001"
    assert pd.isna(table.loc["CVE-2024-0004"].cwe)  # placeholder ids are not real CWEs


def test_kev_join_and_days_to_kev(built):
    stats, table, _ = built
    row = table.loc["CVE-2023-0001"]
    assert bool(row.in_kev) and row.days_to_kev == 10 and bool(row.kev_ransomware) and row.kev_vendor == "Acme"
    assert not table.loc["CVE-2023-0002"].in_kev and pd.isna(table.loc["CVE-2023-0002"].days_to_kev)
    assert stats["kev_entries"] == 3 and stats["kev_matched"] == 2
    assert stats["kev_not_in_nvd"] == ["CVE-2019-9999"]


def test_epss_latest_first_and_monthly(built):
    stats, table, out = built
    assert table.loc["CVE-2023-0001"].epss_latest == 0.9
    assert table.loc["CVE-2023-0001"].epss_first_date == pd.Timestamp("2024-01-01")
    assert table.loc["CVE-2024-0004"].epss_first_date == pd.Timestamp("2024-02-01")
    assert stats["epss_snapshots"] == 2 and stats["with_epss"] == 3
    monthly = pd.read_parquet(out / "epss_monthly.parquet")
    assert list(monthly["model_version"].fillna("none")) == ["none", "v2023.03.01"]
    assert list(monthly["n_kev_known"]) == [1, 2]  # CVE-2024-0004 joined KEV on 2024-01-20
    history = pd.read_parquet(out / "epss_kev_history.parquet")
    assert len(history) == 3 and set(history["cve_id"]) == {"CVE-2023-0001", "CVE-2024-0004"}


def test_build_is_deterministic(tmp_path):
    raw = tmp_path / "raw"
    write_raw(raw)
    build_dataset.build(raw, tmp_path / "a")
    build_dataset.build(raw, tmp_path / "b")
    for name in ["cves.parquet", "epss_monthly.parquet", "epss_kev_history.parquet"]:
        pd.testing.assert_frame_equal(pd.read_parquet(tmp_path / "a" / name), pd.read_parquet(tmp_path / "b" / name))


def test_report_mentions_rows_and_dates(built):
    text = build_dataset.report(built[0])
    assert "Rows in cves.parquet: 3" in text and "2023-03-01 to 2024-01-10" in text


def test_missing_raw_data_gives_a_clear_message(tmp_path):
    (tmp_path / "nvd").mkdir()
    with pytest.raises(SystemExit, match="--download"):
        build_dataset.build(tmp_path, tmp_path / "out")


def test_download_plan_needs_no_network():
    items = download.plan(dt.date(2021, 7, 15))
    names = [name for _, name, _ in items]
    assert names[0] == "nvd/nvdcve-2.0-2002.json.gz" and "nvd/nvdcve-2.0-2021.json.gz" in names
    assert [n for n in names if n.startswith("epss/")] == [
        "epss/epss_scores-2021-05-01.csv.gz", "epss/epss_scores-2021-06-01.csv.gz", "epss/epss_scores-2021-07-01.csv.gz"]
    refresh = {name for _, name, again in items if again}
    assert refresh == {"nvd/nvdcve-2.0-2021.json.gz", "kev/known_exploited_vulnerabilities.json"}
    assert download.epss_days(dt.date(2021, 12, 31))[-1] == dt.date(2021, 12, 1)


def test_download_skips_existing_files(tmp_path, monkeypatch):
    fetched = []
    monkeypatch.setattr(download, "fetch", lambda url, target: fetched.append(target.name) or 1)
    monkeypatch.setattr(download.time, "sleep", lambda s: None)
    (tmp_path / "nvd").mkdir()
    (tmp_path / "nvd" / "nvdcve-2.0-2002.json.gz").write_bytes(b"x")
    assert download.main(tmp_path, dt.date(2003, 1, 1)) == 0
    assert fetched == ["nvdcve-2.0-2003.json.gz", "known_exploited_vulnerabilities.json"]


def test_download_tries_the_next_day_when_an_epss_file_is_missing(tmp_path, monkeypatch):
    tried = []

    def fake_fetch(url, target):
        tried.append(target.name)
        if target.name == "epss_scores-2021-05-01.csv.gz":
            raise OSError("403")
        return 1

    monkeypatch.setattr(download, "fetch", fake_fetch)
    monkeypatch.setattr(download.time, "sleep", lambda s: None)
    for year in range(2002, 2022):
        (tmp_path / "nvd").mkdir(exist_ok=True)
        (tmp_path / "nvd" / f"nvdcve-2.0-{year}.json.gz").write_bytes(b"x")
    assert download.main(tmp_path, dt.date(2021, 5, 20)) == 0
    assert tried.count("epss_scores-2021-05-01.csv.gz") == 3  # retried, then gave up on that day
    assert "epss_scores-2021-05-02.csv.gz" in tried
