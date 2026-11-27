"""S5-T2: the EDA notebook runs top to bottom, and every question has a chart, a number and a takeaway slot.

Runs the notebook in-process (no Jupyter kernel, no ports, no network) on a small synthetic dataset.
"""
import re
from pathlib import Path

import nbformat
import numpy as np
import pandas as pd
import pytest

from analytics import run_notebook
from tests.test_ml_dataset import write_raw
from ml import build_dataset

NOTEBOOK = Path(__file__).resolve().parent.parent / "analytics" / "01_cve_eda.ipynb"


def synthetic_data(folder, n=4000, seed=7):
    """Shaped like the real build output, with made-up values."""
    rng = np.random.default_rng(seed)
    published = pd.Timestamp("2015-01-01") + pd.to_timedelta(rng.integers(0, 11 * 365, n), unit="D")
    in_kev = rng.random(n) < 0.05
    added = published + pd.to_timedelta(rng.integers(-5, 900, n), unit="D")
    score = rng.uniform(1, 10, n).round(1)
    severity = pd.cut(score, [0, 3.9, 6.9, 8.9, 10], labels=["LOW", "MEDIUM", "HIGH", "CRITICAL"]).astype(str)
    cves = pd.DataFrame({
        "cve_id": [f"CVE-{p.year}-{i:05d}" for i, p in enumerate(published)],
        "published": published, "year": published.year.astype("int32"),
        "cvss_version": rng.choice(["3.1", "3.0", "2.0"], n), "cvss_score": score, "cvss_severity": severity,
        "cwe": rng.choice(["CWE-79", "CWE-787", "CWE-502", None], n),
        "nvd_vendor": rng.choice(["acme", None], n),
        "in_kev": in_kev, "kev_date_added": pd.Series(added).where(in_kev),
        "kev_vendor": pd.Series(rng.choice(["Microsoft", "Cisco", "Apple", "Acme"], n)).where(in_kev),
        "epss_latest": np.clip(rng.random(n) * 0.1 + in_kev * 0.5, 0, 1),
    })
    cves["days_to_kev"] = (cves.kev_date_added - cves.published).dt.days
    folder.mkdir(parents=True)
    cves.to_parquet(folder / "cves.parquet")
    days = pd.date_range("2021-05-01", "2025-11-01", freq="MS")
    pd.DataFrame({
        "date": days, "model_version": [None] * 10 + ["v2022.01.01"] * 13 + ["v2023.03.01"] * (len(days) - 23),
        "n_scored": 1000, "n_kev_known": 50, "median_epss_kev": np.linspace(0.1, 0.5, len(days)),
        "median_epss_other": 0.01, "share_kev_in_top10pct": np.linspace(0.5, 0.8, len(days)),
        "share_kev_epss_over_0_1": np.linspace(0.4, 0.7, len(days)),
    }).to_parquet(folder / "epss_monthly.parquet")
    kev = cves[cves.in_kev]
    history = pd.DataFrame([{"cve_id": c, "epss": 0.2, "percentile": 0.9, "date": d, "kev_date_added": a}
                            for c, a in zip(kev.cve_id, kev.kev_date_added) for d in days[::6]])
    history.to_parquet(folder / "epss_kev_history.parquet")


def stdout_of(cell):
    return "".join(o.get("text", "") for o in cell.outputs if o.output_type == "stream")


@pytest.fixture
def executed(tmp_path, monkeypatch):
    synthetic_data(tmp_path / "data")
    monkeypatch.setenv("CVE_EDA_DATA", str(tmp_path / "data"))
    return run_notebook.run(NOTEBOOK, save=False)


def test_notebook_runs_top_to_bottom(executed):
    code = [c for c in executed.cells if c.cell_type == "code"]
    assert [c.execution_count for c in code] == list(range(1, len(code) + 1))
    assert "CVEs, published 2015-" in stdout_of(code[0])


def test_each_question_has_a_chart_a_number_and_a_takeaway_slot(executed):
    cells = executed.cells
    starts = [i for i, c in enumerate(cells) if c.cell_type == "markdown" and re.match(r"## Q\d\.", c.source)]
    assert len(starts) == 6
    for i in starts:
        code, takeaway = cells[i + 1], cells[i + 2]
        assert code.cell_type == "code"
        assert any(o.output_type == "display_data" and "image/png" in o.data for o in code.outputs), cells[i].source[:6]
        assert re.search(r"\d", stdout_of(code)), cells[i].source[:6]
        assert takeaway.cell_type == "markdown" and "Takeaway (Naman" in takeaway.source


def test_notebook_also_runs_on_a_real_build_of_tiny_raw_files(tmp_path, monkeypatch):
    """Columns produced by ml.build_dataset are the ones the notebook reads."""
    write_raw(tmp_path / "raw")
    build_dataset.build(tmp_path / "raw", tmp_path / "out")
    synthetic_data(tmp_path / "data")
    real = pd.read_parquet(tmp_path / "out" / "cves.parquet")
    fake = pd.read_parquet(tmp_path / "data" / "cves.parquet")
    assert set(fake.columns) <= set(real.columns)
    for name in ["epss_monthly.parquet", "epss_kev_history.parquet"]:
        assert set(pd.read_parquet(tmp_path / "data" / name).columns) <= set(pd.read_parquet(tmp_path / "out" / name).columns)


def test_committed_notebook_has_outputs_and_no_absolute_paths():
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    code = [c for c in notebook.cells if c.cell_type == "code"]
    assert all(c.outputs for c in code), "run analytics.run_notebook before committing"
    text = nbformat.writes(notebook)
    assert "/Users/" not in text and "CVE_EDA_DATA=" not in text


def test_runner_reports_a_broken_cell(tmp_path):
    broken = nbformat.v4.new_notebook(cells=[nbformat.v4.new_code_cell("x = 1"), nbformat.v4.new_code_cell("1 / 0")])
    path = tmp_path / "broken.ipynb"
    nbformat.write(broken, path)
    with pytest.raises(ZeroDivisionError):
        run_notebook.run(path)
