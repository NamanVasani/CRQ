# S8-T3 evidence: Ollama explainer (local AI)

**Date:** 29 November 2026 · **Branch:** `s8-t3-explainer`

## What was built

- **`app/ai/ollama.py`**: talks ONLY to Ollama on this computer (127.0.0.1 / localhost / ::1). Any other
  address is refused before connecting, so customer data can't reach an outside AI service by mistake.
  Settings in `.env`: `CRQ_AI=on|off` (default on), `CRQ_AI_MODEL` (default `gemma4:12b-it-qat`, already on
  your Mac), `CRQ_OLLAMA_URL`, `CRQ_AI_TIMEOUT` (120 s). Temperature 0 and a fixed seed: repeatable answers.
- **`app/ai/explainer.py`**: for one weakness (CVE) on one asset it collects the **facts**, each with its
  source, from the same dashboard data the screen shows: asset, software, CVE, CRQ's label and why, KEV,
  EPSS, CVSS, the asset's ₹ expected loss and bad year, and whether the CVE is counted in the ₹ figures.
  1. the **template** sentences are always made (fixed words + facts: always correct);
  2. the local AI is asked for 2–3 plain sentences using ONLY these facts;
  3. its answer is **checked**: every number must be in the facts (first, strict version of the guard;
     S8-T4 widens it), at most 4 sentences, and it may never call something "safe". Fail → template.
- **Cache (migration 0018, working downgrade):** table `explanations`, keyed by a fingerprint of the facts,
  so a refresh with new numbers makes a new explanation and old text is never shown for new numbers.
  When the AI is off or doesn't answer, nothing is cached (it can try again later).
- **API:** `POST /api/ai/explain`, `GET /api/ai/status`; any role; only your own org's assets
  (another org's asset → 404). Each AI run goes into the audit log (`explanation.generate`).
- **UI:** "In plain words" next to every CVE in the assets table and in a finding's details. The panel
  shows the text, who wrote it ("local AI … every number checked" or "Template text"), and the facts with
  their sources.
- **Report:** a new "In plain words" section for the top 5 weaknesses: the saved AI text, else the
  template. The report never waits for the AI.

## Real run (temporary database, fictional demo company, real public threat data, REAL local gemma)

```
AI status: {'enabled': True, 'model': 'gemma4:12b-it-qat', 'reachable': True, 'installed': True}
```

| Asset · CVE | Time | Result |
|---|---|---|
| Partner File Exchange · CVE-2023-34362 | 11.6 s | **AI**, numbers checked |
| Logistics Customer Portal · CVE-2021-44228 | 28.9 s | **AI**, numbers checked |
| Remote Access Gateway · CVE-2023-4966 | 34.0 s | **AI**, numbers checked |
| Corporate Email · CVE-2021-26855 | 120 s | template (the AI timed out) |
| Engineering Knowledge Base · CVE-2023-22515 | 120 s | template (the AI timed out) |
| Partner File Exchange again | 0.06 s | cached |

AI text (Partner File Exchange):
> Your critical Partner File Exchange system has a high-severity weakness with a 9.8 score that attackers
> are currently using. There is an 80.9% chance of this being exploited in the next 30 days, which could
> lead to a potential loss of ₹1,33,32,398 in a bad year. This is an urgent risk that requires immediate
> attention to protect your business.

Its facts and sources (every number above is in this list):
```
- Asset: Partner File Exchange (managed file transfer, internet-facing, critical importance)  (your inventory)
- Software: Progress MOVEit Transfer 2023.0.0  (your inventory)
- Weakness: CVE-2023-34362  (CVE list)
- Attackers are using it now (CISA KEV list): yes, on the list since 2023-06-02  (CISA KEV, downloaded 2026-11-29)
- Chance of being exploited in the next 30 days (EPSS): 80.9%  (FIRST EPSS, downloaded 2026-11-29)
- Severity, out of 10 (CVSS) version 3.1: 9.8  (NVD, downloaded 2026-11-29)
- Expected loss per year for this asset (all its weaknesses together): ₹61,66,207 (about ₹61.7 lakh)  (CRQ risk engine, 10,000 simulated years)
- Bad-year loss for this asset (P95: 1 year in 20 is worse): ₹1,33,32,398 (about ₹1.3 crore)  (CRQ risk engine, 10,000 simulated years)
- This weakness is counted in the ₹ figures: yes  (CRQ)
```

Template text (used when the AI timed out, Corporate Email):
> Corporate Email runs Microsoft Exchange Server 2019 CU8, which is listed by you as affected by
> CVE-2021-26855. Attackers are already using this weakness (on the list since 2021-11-03). The chance of
> it being exploited in the next 30 days is 100.0% (EPSS) and its severity is 9.1 out of 10 (CVSS). CRQ
> estimates this asset's expected loss at ₹14,71,953 (about ₹14.7 lakh) a year, and ₹36,07,636 (about
> ₹36.1 lakh) in a bad year.

**Honest note on speed:** on this Mac the 12B model took 12–34 s, and twice more than 120 s (the computer
was busy). The app still answered (template) and will try the AI again next time. If it is often slow,
a smaller model can be set with `CRQ_AI_MODEL`.

## Tests (`tests/test_explainer.py`, 13 tests, + 1 browser test, + 1 migration test)

The model is **always replaced** in tests; the shared test setup makes the real Ollama unreachable.
- facts use the dashboard's own numbers and every fact has a source;
- `CRQ_AI=off`: template, the model is never called; Ollama not running: template, nothing cached;
- AI text used, then cached (one model call), with temperature 0 / seed 42, and audited;
- the prompt contains only this finding's facts (no other assets or CVEs);
- an **invented number** (₹45 lakh, 97%) → rejected, template shown, not asked again;
- new numbers → new explanation; another org's asset → not found;
- a non-local `CRQ_OLLAMA_URL` is refused without connecting;
- markdown removed; "safe" claims and long answers rejected;
- API: a viewer can ask and sees the facts; the report shows "In plain words" without calling the AI and
  works with the AI off;
- browser: "In plain words" opens the panel with template text and sources;
- migration 0018: cache table created and dropped.

## Your check (Naman) ⏳ waiting for you

1. Open CRQ, press **In plain words** next to a CVE: an explanation appears (first time up to a minute).
2. Open the report: the "In plain words" section is there.
3. Stop Ollama (or set `CRQ_AI=off` in `.env` and restart): the button and report still work, with template text.

**Understand it:** why run the AI locally instead of using a big online AI?
(Customer asset lists and weaknesses are sensitive: a local model keeps them on your computer. It is also
₹0, works offline, and can't change behind your back. The trade-off is speed and quality, which is why
code checks its numbers and a template is always ready.)
