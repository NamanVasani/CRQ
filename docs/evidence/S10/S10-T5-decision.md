# S10-T5 evidence: the next-step decision

**Date:** 2 December 2026 · **Branch:** `s10-t5-decision`

## Status: ⏳ waiting for Naman (you decide)

[`docs/research/decision.md`](../../research/decision.md) holds the evidence table (from interviews and pilots), a
rule of thumb for charging, the 5 options (A charge with Razorpay · B keep free · C open source · D portfolio for a
job · E continue later) with when to choose each, and a blank "my decision" section.

**No payment set-up was made.** There is no Razorpay account, key or code in CRQ (golden rule 5: payment only if
someone wants to pay). If you pick A, you sign up yourself; Claude then adds a payment link without storing any card
data or keys in Git.

## Tests

`tests/test_research.py` (+1): all 5 options are listed, the decision is still open, and no payment key
(`rzp_live_` / `rzp_test_`) exists in the app code (the word "Razorpay" only appears as software a business may run, in the catalogue).

## Gate G10 (not passed; waiting for Naman)

- [ ] At least 2 real users have used CRQ
- [ ] Feedback from interviews and pilots is recorded
- [ ] The top problems are fixed
- [ ] The next-step decision is made and written down
