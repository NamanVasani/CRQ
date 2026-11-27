"""Train the Stage 6 exploit-prediction model and save it (S6-T5, S6-T8).

Run:  .venv/bin/python -m ml.train                  ONE command: raw files -> dataset -> model -> metrics,
                                                    then compares the metrics with ml/models/metrics.json
      .venv/bin/python -m ml.train --evaluate       same, and prints the table next to the baselines
      .venv/bin/python -m ml.train --reuse-dataset  skip rebuilding cves.parquet from the raw files

The raw files come from `python -m ml.download` (Stage 5). Exit code 1 when a metric moved more
than TOLERANCE from the saved reference (the run's metrics are still saved, so Git shows the change).

Outputs in ml/models/ (the model file and score list are ignored by Git; metrics.json is kept):
- crq_model.txt     the LightGBM model trained on the training period (for evaluation)
- metrics.json      version, data dates, chosen settings, tuning table, test metrics (all models),
                    bootstrap vs EPSS, calibration, SHAP, the model without n_references
- calibration.png   the calibration plot
- crq_model_scores.csv.gz  the model CRQ uses (S6-T7): retrained on every CVE whose label is known,
                    WITHOUT n_references (the risky feature, model card 6.3), scoring every CVE
"""
import argparse
import csv
import gzip
import json
import sys
import time
from pathlib import Path

from ml import build_dataset, evaluate, labels, metrics, model, pipeline, split
from ml.features import FeatureBuilder

MODELS = Path(__file__).resolve().parent / "models"


def evaluate_model(data, settings=None, use_references=True):
    """Fit features + LightGBM on the training period; score the test period.

    Returns (test probabilities, info dict, fitted objects)."""
    train, test, history = data["train"], data["test"], data["cves"]
    builder = FeatureBuilder(use_references=use_references).fit(train)
    X_train, names = builder.transform(train, history)
    X_test, _ = builder.transform(test, history)
    y = train["label"].to_numpy()
    fitted, calibrator, best, tuning = model.train(X_train, y, train["published"], settings)
    probability = calibrator(model.raw_score(fitted, X_test))
    info = {"settings": best, "tuning": tuning, "calibration": calibrator.to_dict(), "n_features": len(names)}
    return probability, info, {"model": fitted, "builder": builder, "names": names, "X_test": X_test}


def run(processed=pipeline.PROCESSED, raw=pipeline.RAW, out=MODELS, settings=None, log=print, as_of=None):
    start = time.time()
    data = pipeline.load(processed, raw, as_of=as_of)
    log(f"Data: {len(data['train']):,} training CVEs ({int(data['train']['label'].sum())} positives), "
        f"{len(data['test']):,} test CVEs ({int(data['test']['label'].sum())} positives)")
    results = pipeline.baseline_results(data)
    probability, info, fitted = evaluate_model(data, settings)
    y = data["test"]["label"].to_numpy()
    results = {"CRQ model (LightGBM)": metrics.evaluate(y, probability), **results}
    data["model_probability"] = probability
    epss = data["baseline_scores"]["EPSS (on prediction date)"]
    groups = evaluate.calibration_bins(y, probability)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    evaluate.plot_calibration(groups, out / "calibration.png")
    without_refs, _, _ = evaluate_model(data, [info["settings"]], use_references=False)
    info["evaluation"] = {
        "pr_auc_vs_epss": evaluate.paired_bootstrap(y, probability, epss),
        "calibration_bins": groups,
        "top_group_calibration": evaluate.top_group_calibration(y, probability),
        "shap_top_features": evaluate.shap_importance(fitted["model"], fitted["X_test"], fitted["names"]),
        "without_n_references": metrics.evaluate(y, without_refs),
    }
    dates = {k: (f"{v:%Y-%m-%d}" if hasattr(v, "strftime") else v) for k, v in data["dates"].items()}
    report = {"model_version": model.MODEL_VERSION, "label": f"in KEV within {labels.N_DAYS} days of publication",
              "dates": dates, "label_summary": data["summary"], "epss_missing_on_prediction_date": data["epss_missing"],
              **info, "results": results}
    fitted["model"].booster_.save_model(str(out / "crq_model.txt"))
    report["deployed"] = deploy(data, info["settings"], out)
    report["seconds"] = round(time.time() - start, 1)
    return report, data, fitted


SCORES_FILE = "crq_model_scores.csv.gz"


def deploy(data, settings, out=MODELS):
    """Retrain on every usable CVE whose N days are over (no n_references) and score every CVE.

    Writes crq_model_scores.csv.gz: a '#' line with the version and dates, then cve_id,probability,in_range.
    in_range = 1 when the CVE was published on or after the first training date (older ones are extrapolation).
    Returns a summary for metrics.json.
    """
    rows = split.deploy_rows(data["labelled"], data["as_of"])
    builder = FeatureBuilder(use_references=False).fit(rows)
    X, _ = builder.transform(rows, data["cves"])
    fitted, calibrator, _, _ = model.train(X, rows["label"].to_numpy(), rows["published"], [settings])
    everything = data["cves"].sort_values("cve_id")
    probability = []
    for start in range(0, len(everything), 50_000):
        chunk = everything.iloc[start:start + 50_000]
        probability.extend(calibrator(model.raw_score(fitted, builder.transform(chunk, data["cves"])[0])))
    in_range = (everything["published"] >= rows["published"].min()).astype(int).to_numpy()
    info = {"version": f"{model.MODEL_VERSION}-deploy", "trained_on": f"{rows['published'].min():%Y-%m-%d} → {rows['published'].max():%Y-%m-%d}",
            "training_rows": len(rows), "training_positives": int(rows["label"].sum()), "kev_as_of": f"{data['as_of']:%Y-%m-%d}",
            "uses_n_references": False, "scored_cves": len(everything), "calibration": calibrator.to_dict()}
    Path(out).mkdir(parents=True, exist_ok=True)
    with gzip.open(Path(out) / SCORES_FILE, "wt", newline="") as handle:
        handle.write(f"#version:{info['version']},trained_on:{info['trained_on']},kev_as_of:{info['kev_as_of']}\n")
        writer = csv.writer(handle)
        writer.writerow(["cve_id", "probability", "in_range"])
        for cve, p, r in zip(everything["cve_id"], probability, in_range):
            writer.writerow([cve, f"{p:.6f}", int(r)])
    return info


def save_report(report, out=MODELS):
    clean = {k: v for k, v in report.items() if k != "seconds"}
    (Path(out) / "metrics.json").write_text(json.dumps(clean, indent=1, sort_keys=True, default=str) + "\n")


TOLERANCE = 0.005
CHECKED = ("pr_auc", "roc_auc", "recall@100", "recall@1000", "recall@top1pct", "brier")


def compare(reference, report, tolerance=TOLERANCE):
    """[(model, metric, saved, new, ok)] for every checked metric of every model in both reports."""
    rows = []
    for name, saved in (reference or {}).get("results", {}).items():
        new = report["results"].get(name, {})
        for key in CHECKED:
            a, b = saved.get(key), new.get(key)
            if a is None and b is None:
                continue
            ok = a is not None and b is not None and abs(a - b) <= tolerance
            rows.append((name, key, a, b, ok))
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--evaluate", action="store_true", help="print the metrics table next to the baselines")
    parser.add_argument("--reuse-dataset", action="store_true", help="use the existing cves.parquet")
    args = parser.parse_args(argv)
    if not args.reuse_dataset:
        print("Rebuilding the dataset from the raw files (ml/data/raw) …")
        print(build_dataset.report(build_dataset.build(pipeline.RAW, pipeline.PROCESSED)))
    saved = MODELS / "metrics.json"
    reference = json.loads(saved.read_text()) if saved.is_file() else None
    report, _, _ = run()
    save_report(report)
    print(f"Model {report['model_version']}: trained on CVEs published {report['dates']['train_start']} → "
          f"{report['dates']['train_end']}, tested on {report['dates']['test_start']} → {report['dates']['test_end']}")
    print(f"Chosen settings: {report['settings']} · {report['n_features']} features · {report['seconds']} s")
    print(f"CRQ uses {report['deployed']['version']} (trained on {report['deployed']['trained_on']}, "
          f"no n_references): {report['deployed']['scored_cves']:,} CVEs scored → ml/models/{SCORES_FILE}")
    if args.evaluate:
        print(metrics.table(report["results"]))
    if reference is None:
        print("No saved metrics to compare with; saved this run as the reference.")
        return 0
    rows = compare(reference, report)
    bad = [row for row in rows if not row[4]]
    if bad:
        for name, key, a, b, _ in bad:
            print(f"MOVED: {name} {key}: saved {a} → now {b} (tolerance ±{TOLERANCE})")
        return 1
    print(f"Reproduced: all {len(rows)} saved metrics match within ±{TOLERANCE}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
