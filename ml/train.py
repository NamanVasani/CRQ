"""Train the Stage 6 exploit-prediction model and save it (S6-T5).

Run:  .venv/bin/python -m ml.train --evaluate     train + print metrics next to the baselines

Outputs in ml/models/ (the model file and score list are ignored by Git; metrics.json is kept):
- crq_model.txt     the LightGBM model trained on the training period (for evaluation)
- metrics.json      version, data dates, chosen settings, tuning table, test metrics (all models),
                    bootstrap vs EPSS, calibration, SHAP, the model without n_references
- calibration.png   the calibration plot
"""
import argparse
import json
import sys
import time
from pathlib import Path

from ml import evaluate, labels, metrics, model, pipeline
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
    report["seconds"] = round(time.time() - start, 1)
    return report, data, fitted


def save_report(report, out=MODELS):
    clean = {k: v for k, v in report.items() if k != "seconds"}
    (Path(out) / "metrics.json").write_text(json.dumps(clean, indent=1, sort_keys=True, default=str) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--evaluate", action="store_true", help="print the metrics table next to the baselines")
    args = parser.parse_args(argv)
    report, _, _ = run()
    save_report(report)
    print(f"Model {report['model_version']}: trained on CVEs published {report['dates']['train_start']} → "
          f"{report['dates']['train_end']}, tested on {report['dates']['test_start']} → {report['dates']['test_end']}")
    print(f"Chosen settings: {report['settings']} · {report['n_features']} features · {report['seconds']} s")
    if args.evaluate:
        print(metrics.table(report["results"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
