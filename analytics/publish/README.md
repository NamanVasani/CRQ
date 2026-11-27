# Which software holes really get exploited? An EDA of 400,000+ CVEs

A data analysis of every public CVE (NVD), the CISA KEV list of holes confirmed exploited in the wild, and monthly FIRST EPSS scores.

**Main question:** is CVSS severity a good guide to what attackers actually exploit? The notebook answers 6 questions, each with a chart and a number.

## Run it yourself (free, about 15 minutes)

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m ml.build_dataset --download   # about 330 MB of public data into ml/data/
.venv/bin/jupyter notebook analytics/01_cve_eda.ipynb
```

## Data sources (all public, no account needed)

- NVD CVE feeds: https://nvd.nist.gov/vuln/data-feeds
- CISA Known Exploited Vulnerabilities: https://www.cisa.gov/known-exploited-vulnerabilities-catalog
- FIRST EPSS: https://www.first.org/epss/

This product uses data from the NVD API but is not endorsed or certified by the NVD.

## Author

Naman Vasani
