# Calibration: where CRQ's loss figures come from (RISK-T5)

**Checked on:** 4 December 2026 · **Review by:** 4 December 2027 (revisit every year when the new reports come out)
· **Machine-readable file:** `app/calibration_sources.json` · **API:** `GET /api/v2/calibration`

Every number that sizes a loss, a frequency, a risk level or a task cost is read from the JSON file. Each one has a
**basis**:

| Basis | Meaning |
|---|---|
| sourced | taken directly from the named report |
| adjusted | derived from a named report by a written-down step (exchange rate, turnover scaling, share of incidents) |
| estimate | a CRQ rule of thumb; no public figure fits Indian SMEs. Reports named next to it are context only |

A test (`tests/test_risk_t5.py`) fails if a constant has no basis, if an *adjusted* or *sourced* value names no
report, if the code reads a value that is not in the file, or if a file value is not used.

**Honest summary:** no public report gives loss figures for Indian small businesses. The figures below are mostly
US / global, for larger firms, so CRQ **adjusts** them (turnover share, ₹ at about ₹88 per US$) or keeps a labelled
**estimate**. Nothing in this page is presented as measured for Indian SMEs.

## 1. Public figures used (verified on 4 December 2026)

| Report | Figure | Where | Fits Indian SMEs? |
|---|---|---|---|
| Cyentia IRIS 2025 | median incident = **0.65% of annual revenue** (2024); 95th percentile = 117% | p.16, Figure 11 | adjusted (US, publicly reported, bigger firms) |
| Cyentia IRIS 2025 | firms under $100M revenue: median **$357K**, 95th percentile **$9.1M** | p.16, Table 1 | no: such firms are far larger than an Indian SME |
| Cyentia IRIS 2025 | annual chance of a significant incident, typical firm: **9.3%** (2024) | p.11, Figure 6 | adjusted |
| Cyentia IRIS 2025 | relative chance: under $10M **0.60x**, $10M-$100M **0.67x** | p.34, Figure A2 | adjusted |
| Verizon DBIR 2025 (SMB snapshot) | ransomware in **88%** of SMB breaches (39% large) | p.6, p.13 | adjusted (global; SMB = under 1,000 staff) |
| Verizon DBIR 2025 | median ransom paid **$115,000**; 64% did not pay | p.6 | adjusted |
| Verizon DBIR 2025 (quoting FBI IC3) | BEC median ≈ **$50,000** | p.10 | context only (US victims) |
| Verizon DBIR 2025 | stolen credentials 33% of SMB breaches; errors 1% (SMB) vs 18% (large); third party in 30% | p.7, p.13 | context / adjusted |
| IBM Cost of a Data Breach 2025, India | average breach **₹22 crore** (INR 220 million, +13%); phishing 18% and supply chain 17% of ways in | IBM India newsroom, 7 Aug 2025 | context only (large organisations); per-record cost not in the release, **not verified** |
| Sophos State of Ransomware 2025, India | 53% paid; mean recovery $1.01M | press coverage | context only (100-5,000 staff); median payment reported two ways ($481,636 / $510,591), **not used** |
| CERT-In (Parliament answers) | 13.9 lakh incidents (2022), 15.9 lakh (2023) | Lok Sabha / Rajya Sabha | context only; the 2024 figure (20.4 lakh) seen only second-hand, **not verified** |

Cyentia IRIS and the DBIR SMB snapshot were read in the original PDFs; IBM from IBM's own newsroom; Sophos and
CERT-In only through press coverage (marked above).

## 2. What changed and how it was derived

| Constant | Before | After | Basis | Derivation |
|---|---|---|---|---|
| Small / Medium / Large, turnover known | 0.5% / 2% / 5% | **unchanged** | Small adjusted, others estimate | IRIS median 0.65% of revenue, rounded down (IRIS sees only bigger, reported incidents) |
| Typical turnover when none given | (implicit ₹1-5 crore) | ₹3 crore | estimate | middle band of the wizard |
| Small / Medium / Large, no turnover | ₹1 lakh / ₹5 lakh / ₹25 lakh | **₹1.5 lakh / ₹6 lakh / ₹15 lakh** | Small adjusted, others estimate | the same shares × ₹3 crore, so both rules agree |
| Risk level, no turnover | ₹5 lakh / ₹25 lakh | **₹3 lakh / ₹10 lakh** | estimate | 1% and 3% of ₹3 crore (₹9 lakh rounded); the old values did not match the 1%/3% rule |
| Risk level, turnover known | 1% / 3% | unchanged | estimate | one median IRIS incident (0.65%) stays Low |
| Ransomware λ | 0.1 (9.5% a year) | **0.06 (5.8%)** | adjusted | IRIS 9.3% × 0.60-0.67 × DBIR 88% = 4.9-5.5% a year; λ = −ln(1 − p) = 0.050-0.056, rounded up |
| Ransomware cost (low / likely / high) | ₹2L / ₹10L / ₹50L | **₹2L / ₹10L / ₹1 crore** | adjusted (high) | high = DBIR median ransom $115,000 × ₹88 ≈ ₹1 crore |
| Misconfiguration λ | 0.2 | **0.1** | adjusted | DBIR: mistakes are 1% of SMB breaches vs 18% in large firms |
| Phishing cost likely | ₹2 lakh | unchanged | adjusted | IRIS 0.65% × ₹3 crore = ₹1.95 lakh |
| Phishing λ, phishing high, stolen password, supplier breach | — | unchanged | estimate | no SME frequency or ₹ figure; DBIR / IBM shares are context |
| Caps (50% per incident, 100% per year) | — | unchanged | estimate | IRIS 95th percentile already exceeds a year's revenue |
| Action Plan task costs | — | unchanged | estimate | Indian prices not verified |

## 3. What stays estimate-only

Phishing frequency and its high cost, stolen-password and supplier-breach frequencies and costs, misconfiguration
cost, Medium / Large shares, all risk-level thresholds, both caps, all task costs, the ₹88 per US$ rate and the
₹3 crore typical turnover. No lost-laptop scenario exists in CRQ yet (the DBIR says lost and stolen assets are
falling); adding one would also be an estimate.

## 3b. R1-B: scaling to the business, and payment fraud

New source: **Indian incident reports (CRQ research 2026)**, public news reports of Indian SME incidents (BEC / UPI
losses ₹16,000 to ₹56 lakh, median ≈ ₹19.5 lakh; the I4C 2026 NAS advisory to CA firms). Used as *adjusted* (payment
fraud high cost) and as context for the sector and exposure factors. New constants (all *estimate* except the payment
fraud cost and the turnover exponent, which are *adjusted*): `scenario.payment_fraud.*`, `scale.*`
(reference 10 people, people exponents and range, turnover exponent 0.5 and range, sector, records, exposures, overall
λ range) and `size_default.*`. Phishing λ 0.6 → 0.5 (money tricks moved to payment fraud). The rules in plain words are
in `docs/v2_customer_rules.md` section 2d.

## 4. How to review (every year)

1. Read the new IRIS, DBIR (SMB snapshot), IBM (India), Sophos (India) and CERT-In figures.
2. Update `app/calibration_sources.json`: figures, page numbers, `checked_on`, `review_by`, and any derived value.
3. Run `pytest tests/test_risk_t5.py` (it checks every value is labelled and used), then the full suite.
