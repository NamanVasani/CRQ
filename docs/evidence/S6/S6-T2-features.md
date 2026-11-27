# S6-T2 evidence: features without leakage

**Date:** 28 November 2026 · **Branch:** `s6-t2-features`

## What was built

- `ml/features.py`:
  - `LEAKAGE_CHECKLIST`: every column of `cves.parquet` is listed as used or left out, with the reason.
  - `FeatureBuilder`: learns the CWE list (top 40) and the description words (TF-IDF, up to 2,000 words) from the **training rows only**, then turns any CVE rows into numbers.
  - Point-in-time popularity: for each CVE, how many earlier CVEs and earlier KEV entries its vendor and product had, counting only events dated **strictly before** the CVE's publication.
- `tests/test_ml_features.py`: 7 tests, 4 of them leakage checks.
- New free dev packages in `requirements-dev.txt`: scikit-learn (TF-IDF, logistic regression, metrics) and LightGBM (the main model, S6-T5). CRQ itself does not need them.

## The features (78 numbers + 2,000 words)

| Group | Features |
|---|---|
| CVSS | score (or "missing"), version (2.0 / 3.0 / 3.1 / 4.0), vector parts AV, AC, PR, UI, S, C, I, A (CVSS 2 and 4 vectors mapped to CVSS 3 letters) |
| Weakness | top-40 CWE ids, "other CWE", "no CWE", number of CWEs |
| Popularity (point-in-time) | earlier CVEs and earlier KEV entries of the same vendor and product (log scale), "no vendor yet" |
| References | number of reference links (log scale), medium risk, see below |
| Text | description length, TF-IDF of description words |

On the real data: 139,523 usable CVEs × 2,078 features in about 12 seconds.
Missing values among usable CVEs: no vendor 16.5%, no CWE 7.0%, no CVSS 0.1%.

## Leakage checklist
| Column | Decision | Why |
|---|---|---|
| `cve_id` | ❌ left out | an id, not a fact about the bug |
| `published` | ✅ used | only to order time and for point-in-time counts; not a feature itself |
| `year` | ❌ left out | the test years are newer than every training year; the model can't learn them |
| `last_modified` | ❌ left out | LEAK: changes after publication, often because of exploitation news |
| `vuln_status` | ❌ left out | LEAK: today's NVD backlog status, not the status at prediction time |
| `cvss_version` | ✅ used | set when NVD or the vendor scores the CVE, usually within days (medium risk: may be added or rescored later) |
| `cvss_score` | ✅ used | same as cvss_version (medium risk) |
| `cvss_severity` | ❌ left out | just a banding of cvss_score, adds nothing |
| `cvss_vector` | ✅ used | the attack vector, complexity, privileges, user interaction and impact parts (medium risk, as above) |
| `cwe` | ✅ used | weakness type; set at analysis time (medium risk: may be added later) |
| `cwe_all` | ✅ used | only the count of CWEs |
| `nvd_vendor` | ✅ used | only through point-in-time popularity counts (medium risk: NVD adds CPEs during analysis) |
| `nvd_product` | ✅ used | only through point-in-time popularity counts (medium risk, as above) |
| `n_references` | ✅ used | number of links (medium risk: links are added over time and NVD keeps no dates; S6-T6 measures the model without it) |
| `has_exploit_ref` | ❌ left out | LEAK: an 'Exploit' link is often added months later, after attacks start |
| `in_kev` | ❌ left out | LEAK: this is the answer |
| `kev_date_added` | ❌ left out | LEAK: this is the answer (used only to build the label and past-KEV counts) |
| `days_to_kev` | ❌ left out | LEAK: this is the answer |
| `kev_vendor` | ❌ left out | LEAK: only filled for CVEs that are in KEV |
| `kev_product` | ❌ left out | LEAK: only filled for CVEs that are in KEV |
| `kev_ransomware` | ❌ left out | LEAK: only filled for CVEs that are in KEV |
| `epss_latest` | ❌ left out | LEAK: today's EPSS uses later attack data; EPSS is a baseline to beat, not an input |
| `epss_percentile_latest` | ❌ left out | LEAK: same as epss_latest |
| `epss_latest_date` | ❌ left out | LEAK: same as epss_latest |
| `epss_first_date` | ❌ left out | not about the bug |
| `description` | ✅ used | the text written at publication (TF-IDF words); rarely rewritten later |

**Medium risk** means: known at prediction time for most CVEs, but NVD's feed shows today's value
and keeps no history, so a few CVEs may have had it filled or changed later. These are listed in the
model card's weaknesses, and S6-T6 re-measures the model without `n_references`.

## The leakage tests

```
$ .venv/bin/python -m pytest -v -k leakage
tests/test_ml_features.py::test_leakage_checklist_covers_every_dataset_column PASSED
tests/test_ml_features.py::test_leakage_left_out_columns_do_not_change_the_features PASSED
tests/test_ml_features.py::test_leakage_counts_use_only_the_past PASSED
tests/test_ml_features.py::test_leakage_words_and_cwes_learned_from_training_rows_only PASSED
```

1. Every dataset column has a decision.
2. Scrambling every left-out column (KEV, EPSS, exploit links …) changes **nothing** in the features.
3. Adding future CVEs and KEV entries to the history changes **nothing** for earlier CVEs.
4. Words and CWE ids that appear only in test rows are **not** in the feature list.

## Your check (Naman) ⏳ waiting for you

```sh
.venv/bin/python -m pytest -v -k leakage
```

**Understand it:** why is "a reference link to an exploit, added 2 years later" a leak?
(Because at prediction time that link did not exist yet. The model would learn "exploit link →
exploited", which is only true after the fact, and it could never use that on a brand-new CVE.)
