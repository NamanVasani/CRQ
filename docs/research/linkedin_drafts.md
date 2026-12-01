# S10-T4 · LinkedIn post drafts (not posted)

**Status:** ⏳ waiting for Naman: rewrite in your own voice, then post. Claude never posts.

Every number below comes from the project's own evidence files (linked), so you can explain each one in an interview.
Before posting: replace every `[link]`, and check that the notebook / demo / landing page are really public
(Stage 5 and Stage 9 steps). No customer or pilot details, ever.

---

## Post 1 · The EDA findings (Stage 5)

Source: [`S5-T2-eda.md`](../evidence/S5/S5-T2-eda.md)

> Does a "Critical" CVSS score tell you what attackers actually use? I analysed 413,855 CVEs against the CISA
> Known Exploited Vulnerabilities (KEV) list and FIRST's EPSS scores to find out.
>
> 1. Only 0.44% of CVEs (about 1 in 229) are known to be exploited.
> 2. Patching every Critical and High CVE means patching 54% of all CVEs, and only 0.90% of those are in KEV.
>    Ranking the same number by EPSS catches 99% of KEV instead of 89%.
> 3. Attackers got faster: for CVEs published since 2022, the median time to a KEV listing is 7 days.
>
> Lesson for small teams: severity colours are not a patch plan. Likelihood matters.
> Notebook and data steps: [link]
>
> #cybersecurity #datascience #vulnerabilitymanagement

## Post 2 · My ML model vs EPSS (Stage 6)

Source: [`S6-T6-evaluation.md`](../evidence/S6/S6-T6-evaluation.md)

> I built a model to predict which CVEs will be exploited, using only free public data, and tested it honestly
> against EPSS (built by a team with paid attack data).
>
> Result: a tie within luck. PR-AUC 0.054 vs 0.047, but the 95% range of the difference crosses zero.
> And the model's small lead came from a risky feature (the number of reference links, which grows *after*
> attacks start). Without it, the model is slightly behind EPSS, so that's the version I ship.
>
> What I learned: a fair comparison (paired bootstrap, time-based split), calibration (my top scores were
> 2–3× too high), and that "my model lost" is still a useful, honest result.
>
> #machinelearning #cybersecurity #mlops

## Post 3 · The CRQ launch (Stage 9 / 10)

Sources: [`README.md`](../../README.md), [`S9-T5-landing.md`](../evidence/S9/S9-T5-landing.md)

> I built CRQ: cyber risk in ₹, not in colours, for small Indian businesses.
>
> - Import your computers and software from a CSV
> - See honest findings, including "unknown", with the evidence
> - Get a ₹ risk range you can click to explain
> - Pick the best fixes for your budget, and get a PDF in English, Hindi or Gujarati
> - Runs on your own machine; the AI explanations are local by default
>
> Built over 10 stages with 650+ automated tests, at ₹0 cost. [If true by then: "Tried by N pilot users, who
> taught me ___."]
> Demo: [link] · Video: [link]
>
> I'd love feedback from CAs, IT auditors and IT heads.
>
> #cybersecurity #startup #india

---

## Who each post is for

| Post | Interests recruiters | Interests customers |
|---|---|---|
| 1 · EDA | yes (data skills) | yes (the patching lesson) |
| 2 · ML vs EPSS | **most** (honest ML evaluation) | a little |
| 3 · Launch | yes (shipping a product) | **most** (what it does for them) |
