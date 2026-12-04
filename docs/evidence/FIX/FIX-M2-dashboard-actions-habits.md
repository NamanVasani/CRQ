# FIX-M2: Dashboard, Action Plan and Security Habits for real owners

How we checked: the app ran on a random port with a fresh, empty database. We signed up as two owners and used the
three screens in a hidden browser (desktop 1280px and phone 390px), clicking every button:

- **CA office**: 6 people, ₹2 crore; TallyPrime, Gmail, Windows 10, WordPress 6.4.2, AnyDesk.
- **Clinic**: 25 people, ₹8 crore; custom clinic software, Microsoft 365, Windows 11, FortiGate (FortiOS 7.0.12),
  WhatsApp Business, Razorpay.
- **Demo company** (`CRQ_SEED_DEMO=on`).

## Problems found (before)

| # | Screen | What was wrong |
|---|--------|----------------|
| 1 | Dashboard | With no systems at all it still showed "Medium risk, ₹4.2 lakh a year" and bars, as if CRQ knew the business. ![](FIX-M2-before-dashboard-no-systems.png) |
| 2 | Dashboard | "Expected loss this year" was written twice on the same card. |
| 3 | Dashboard | "Biggest risk: Ransomware ₹1.9 lakh" sat next to a bigger "Other risks ₹5 lakh" bar. The two cards disagreed about what was biggest. |
| 4 | Dashboard | "Quickest win" picked the task with the fewest hours ("automatic updates", saving ₹17,000). Free 2-step login saved ₹82,000 and was not shown. It also did not match the top of the Action Plan. |
| 5 | Action Plan | Every business got the same 5 general tasks. Windows 10 had no task (its maker stopped fixes), and neither did FortiOS 7.0, which is out of support with 9 holes attackers are using. AnyDesk, Tally and AnyDesk versions, WhatsApp, Razorpay and the custom clinic software had none either. |
| 6 | Action Plan | When a software task did appear (e.g. "Update FortiOS"), it was last on the list and showed "Saves ₹0". |
| 7 | Action Plan | "Details for your IT person" repeated the same sentence and gave no steps an owner can follow. |
| 8 | Action Plan | The "Mark done" message appeared at the bottom of the list, off screen. The page also showed old numbers when you came back to it. |
| 9 | Habits | Questions never answered showed "No" as already chosen. ![](FIX-M2-before-habits-phone.png) |
| 10 | Habits | The only feedback was "Saved." at the very bottom of a long page. On a phone you never saw it. |
| 11 | Habits | There were no questions about payment safety (fake "our bank details changed" emails, a second person approving payments). |
| 12 | Habits | It used technical words: EDR, "compliance (not counted in ₹ yet)". |
| 13 | All three | A long "What is this? / What should I do here?" box sat at the top of every screen. |

## Fixed (after)

- **Empty Dashboard**: before any system is added, it shows only "Add your systems to see your risk", one button and
  the Getting started list. ![](FIX-M2-after-dashboard-no-systems.png)
- **One set of numbers**: the "Do this first" card is always the Action Plan's first task. "Where the risk is" ranks
  systems and named risks (Ransomware, Payment fraud, …) in one list, so "Biggest risk" is always the first bar. The
  expected loss is shown once, and it is the same as "Risk now" on the Action Plan. The habits score is the same on the
  Dashboard and on Habits (tested in the browser). ![](FIX-M2-after-dashboard-ca.png)
- **Action Plan built from the business's own systems**. Each task has a title, why it matters, cost, time, ₹ saved
  and 3–6 "How to do it" steps:
  - CA office: Upgrade Windows 10 (PC Health Check → free Windows 11, or ESU); Update WordPress (backup → Dashboard →
    Updates → plugins); Lock down AnyDesk (unattended password, 2FA, whitelist); find the TallyPrime / AnyDesk
    version; Gmail 2-step login steps for admin.google.com. ![](FIX-M2-after-actions-ca.png)
  - Clinic: Upgrade FortiOS 7.0.12 to 7.4+ (through the IT person or Fortinet partner); WhatsApp two-step PIN;
    Razorpay dashboard 2-step login; questions to ask the maker of the custom clinic software; Microsoft 365 security
    defaults steps. ![](FIX-M2-after-actions-clinic-phone.png)
  - Both: phone to confirm changed bank details, and a second person to approve payments.
  - Tasks for out-of-support software, or for holes attackers are using now, are marked **Urgent** and come first.
- **₹ saved now makes sense**. A task that fixes known holes or adds a protection uses the planner's saving, as
  before. A task about one system that the planner cannot price uses that system's expected loss, split between its
  open tasks. The payment checks get half of the "Payment fraud" risk, split between the two; this rule of thumb is
  written in `app/calibration_sources.json`.
- **Mark done** shows "Saving…" and then "✓ Done" above the list. Habit tasks (including the payment ones) and Security
  Habits remain one answer. Pages reload fresh when you open them.
- **Budget** works. When nothing fits it says "Nothing fits in ₹X. Try a bigger amount."
- **Security Habits**: 16 plain questions, including the 2 new payment questions. A question you have not answered
  shows nothing chosen and says "Not answered yet". Each answer shows "Saving…" and then "✓ Saved. Your score is now
  N / 100" right under the question. ![](FIX-M2-after-habits.png)
- The help box on these three screens is folded into one "What is this page? (help)" line.

## Tests

- `tests/test_fix_m2.py`: tasks specific to each persona; the empty state; numbers that agree between screens; Mark
  done ↔ Habits; payment questions and the "not answered" state; a Hypothesis check of the score rule.
- `tests/test_fix_m2_browser.py`: Playwright for both personas at 1280px and 390px, covering the empty state, Do
  this first = first task, Biggest risk = first bar, the steps, Mark done, Yes/No/Not sure feedback, the same score
  on the Dashboard, and no sideways scrolling on a phone.

## Not fixed here

- The risk model still gives a system with many actively exploited holes (FortiOS) a small yearly loss
  (about ₹25,000) compared with ransomware or phishing. That is how the model is built. The plan now puts such tasks
  first as **Urgent** anyway.
