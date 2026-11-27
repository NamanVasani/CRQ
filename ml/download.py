"""Download the raw public data for the Stage 5 dataset (S5-T1).

Run:  .venv/bin/python -m ml.download
Files land in ml/data/raw/ (ignored by Git). Files already present are skipped,
except the current NVD year and the KEV list, which change every day.

Sources (all free, no account, no key):
- NVD yearly CVE feeds (JSON 2.0)  https://nvd.nist.gov/feeds/json/cve/2.0/
- CISA KEV catalogue               https://www.cisa.gov/known-exploited-vulnerabilities-catalog
- FIRST EPSS daily scores          https://www.first.org/epss/data_stats
  We keep one EPSS snapshot per month (the 1st) instead of every day: enough
  to see the trend, and about 60 files instead of about 1,700.
"""
import datetime as dt
import sys
import time
import urllib.request
from pathlib import Path

RAW = Path(__file__).resolve().parent / "data" / "raw"
NVD_FEED = "https://nvd.nist.gov/feeds/json/cve/2.0/nvdcve-2.0-{year}.json.gz"
KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
EPSS_URL = "https://epss.empiricalsecurity.com/epss_scores-{day}.csv.gz"
FIRST_NVD_YEAR = 2002
EPSS_START = dt.date(2021, 5, 1)  # EPSS public scores begin mid-April 2021
USER_AGENT = "crq-eda-dataset-builder"


def nvd_years(today):
    return list(range(FIRST_NVD_YEAR, today.year + 1))


def epss_days(today):
    """The 1st of every month from EPSS_START up to today."""
    days, d = [], EPSS_START
    while d <= today:
        days.append(d)
        d = dt.date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return days


EPSS_SPARE_DAYS = 3  # a few daily EPSS files are missing (e.g. 2024-12-01): then try the next day


def plan(today):
    """(url, file name, always refresh?) for every raw file."""
    items = [(NVD_FEED.format(year=y), f"nvd/nvdcve-2.0-{y}.json.gz", y == today.year) for y in nvd_years(today)]
    items.append((KEV_URL, "kev/known_exploited_vulnerabilities.json", True))
    items += [(EPSS_URL.format(day=d.isoformat()), f"epss/epss_scores-{d.isoformat()}.csv.gz", False) for d in epss_days(today)]
    return items


def spare_epss(name):
    """Next days to try when a monthly EPSS file is missing: epss/epss_scores-2024-12-02.csv.gz, ..."""
    day = dt.date.fromisoformat(name.removeprefix("epss/epss_scores-").removesuffix(".csv.gz"))
    days = [day + dt.timedelta(days=n) for n in range(1, EPSS_SPARE_DAYS + 1)]
    return [(EPSS_URL.format(day=d.isoformat()), f"epss/epss_scores-{d.isoformat()}.csv.gz") for d in days]


def fetch_with_retry(url, target, tries=3):
    for attempt in range(1, tries + 1):
        try:
            return fetch(url, target)
        except Exception:
            if attempt == tries:
                raise
            time.sleep(5 * attempt)


def fetch(url, target):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as answer:
        data = answer.read()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(target)
    return len(data)


def main(raw=RAW, today=None):
    today = today or dt.date.today()
    failed = []
    for url, name, refresh in plan(today):
        candidates = [(url, name)] + (spare_epss(name) if name.startswith("epss/") else [])
        if not refresh and any((raw / n).exists() for _, n in candidates):
            continue
        for url, name in candidates:
            try:
                size = fetch_with_retry(url, raw / name)
                print(f"got {name} ({size / 1e6:.1f} MB)", flush=True)
                break
            except Exception as error:  # one missing day must not stop the rest
                print(f"missing {name}: {error}", flush=True)
            finally:
                time.sleep(1)  # be polite to the free servers
        else:
            failed.append(candidates[0][1])
    print(f"done; {len(failed)} failed" + (f": {failed}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
