# S8-T1 evidence: daily KEV diff → alerts

**Date:** 29 November 2026 · **Branch:** `s8-t1-kev-diff`

## What was built

- **Migration 0016** (working downgrade): two new, empty tables.
  - `kev_catalog`: every CVE CRQ has seen on CISA's Known Exploited Vulnerabilities (KEV) list, with
    CISA's "date added" and when CRQ first saw it.
  - `alerts`: one row per organisation per newly listed CVE. The database's unique key
    (org, kind, CVE) makes a second copy of the same alert impossible.
- **`app/services/alerts.py`**, a new last step **"alerts"** in the daily refresh job:
  1. **diff:** today's KEV list (the copy the "scores" step just saved, so there is no second download)
     minus `kev_catalog` = the new entries;
  2. **match:** each new CVE against every organisation's findings;
  3. **alert:** ONE alert per organisation, written to that organisation's **audit log** too
     (`alert.create`, user "CRQ (automatic daily check)").
- **What matches** (unknown is never treated as safe):
  - `affected`, `possibly affected` and hand-typed CVEs: the ones that drive the ₹ risk;
  - `unknown` (the version isn't known): alerted, saying "version unknown: please check";
  - `not affected`: no alert.
- **The first run is a baseline:** it only remembers the list (1,808 entries today). Old entries are not
  "new", and the dashboard already marks them as KEV.
- **`GET /api/alerts`**: the organisation's own alerts, newest first; any role may read them.
- **UI card "Exploit alerts":** when, which weakness, which of your assets (with software and label), and
  since when it is on CISA's list.

No ₹ figure is part of an alert. Sending alerts by Telegram or e-mail is S8-T2.

## Real run (temporary database; real KEV list downloaded from CISA)

To show a "new" entry without waiting for CISA, the run deletes Log4Shell from the remembered list
after day 1, so day 2's diff finds it as new. Everything else is real.

```
KEV list downloaded: 1808 entries, released 2026-11-27T18:03:12.5733Z
day 1 (baseline): {'new_kev': 0, 'alerts': 0, 'baseline': True, 'errors': 0}
day 2: {'new_kev': ['CVE-2021-44228'], 'alerts': [1], 'baseline': False, 'errors': []}
day 2, run again: {'new_kev': [], 'alerts': [], 'baseline': False, 'errors': []}
{
 "cve_id": "CVE-2021-44228",
 "title": "CVE-2021-44228 is now on CISA's exploited list (KEV) and matches one of your assets",
 "date_added": "2021-12-10",
 "assets": [{"id": "EIS-WEB-01", "name": "Logistics Customer Portal",
             "software": ["Apache Log4j 2.14.1"], "label": "hand-typed", "label_text": "listed by you"}],
 "source": "CISA Known Exploited Vulnerabilities list, matched against your findings by CRQ"
}
```

## Tests (`tests/test_kev_diff.py`, 11 tests, + 1 migration test)

- the first run is a baseline: no alerts, the list is remembered;
- **a new KEV entry that matches → exactly one alert**; running again 3 more times adds none;
- a new entry that matches nothing → no alert;
- two orgs with the same software each get their own alert; each sees only its own; a third org sees none;
- "unknown" version alerts, "not affected" does not;
- with NVD ranges loaded, the match comes from the finding ("affected");
- the alert is in that org's audit log, not in another org's;
- the database refuses a second copy of an alert;
- in the daily job: no saved KEV list → a clear error, not a crash; then baseline, new entry, re-run → one alert;
- "alerts" is the last step of the job; the API needs a log-in and is read-only;
- migration 0016: one alert per org per CVE in the database; downgrade removes both tables, keeps the data.

```
.venv/bin/python -m pytest -v -k kev_diff   → 12 passed
```

## Your check (Naman) ⏳ waiting for you

```sh
.venv/bin/python -m pytest -v -k kev_diff   # a new KEV entry → exactly one alert
```

**Understand it:** why alert on *KEV* changes rather than on every new CVE?
(Tens of thousands of CVEs are published each year; most are never used by attackers. A CVE on KEV is
being used *right now*. Alerting only on those, and only when they match your own software, keeps
alerts rare and important, so people still read them.)
