# Customer UI v2: the rules behind the plain answers

The customer screens (Dashboard, My Business, Action Plan, Security Habits, Alerts, Reports & Compliance,
Settings) show **answers, not maths**. They use the same engines as the expert screens; this page lists every
rule of thumb they add, so anyone can check or change them. All are CRQ rules of thumb for Indian small and
medium businesses (SMEs), **not measured figures**.

## 1. Risk level: Low / Medium / High (`app/customer/profile.py`)

Expected loss this year = software-weakness risk (sum of every asset's expected loss) + the other risks
(phishing, ransomware, stolen password, …), the same two totals the expert view shows.

| Turnover known? | Low | Medium | High |
|---|---|---|---|
| Yes (band chosen in My Business) | below 1% of turnover | 1% to below 3% | 3% or more |
| No | below ₹5 lakh a year | ₹5 lakh to below ₹25 lakh | ₹25 lakh or more |

Why: about 1% of turnover can usually be absorbed from normal profit; 3% or more wipes out a large part of a
year's profit for a typical SME (net margins of roughly 3-10%). Without a turnover, a typical small business of
₹1-5 crore turnover is assumed (1% and 3% of about ₹3 crore are close to ₹5 lakh and ₹25 lakh, rounded to
easy numbers on the cautious side). Each band counts as one turnover: under ₹40 lakh = ₹25 lakh,
₹40 lakh-₹1.5 crore = ₹1 crore, ₹1.5-5 crore = ₹3 crore, ₹5-50 crore = ₹20 crore, over ₹50 crore = ₹75 crore.
The screen always shows which rule was used.

## 2. "If this stopped or leaked, what would it cost you?" (`app/customer/business.py`)

| Answer | Likely cost | Range used by the model (low - high) |
|---|---|---|
| Small | ₹1 lakh | ₹25,000 - ₹3 lakh |
| Medium | ₹5 lakh | ₹1.25 lakh - ₹15 lakh |
| Large | ₹25 lakh | ₹6.25 lakh - ₹75 lakh |
| My own amount X | X | X/4 - 3X |
| Not sure | no estimate yet | (the data-quality list asks again later) |

Small ≈ a few days of lost sales or a small clean-up; Medium ≈ weeks of disruption, paid recovery work and unhappy
customers; Large ≈ a serious data leak or ransomware with long downtime, legal and customer costs. The range is
wide on the high side on purpose: cyber losses are skewed (most incidents are small, a few are very big).

The wizard never guesses a software version (same rule as since S2-T6): a product is saved with "version
unknown" unless the answer names one (e.g. Windows 11), and unknown is never treated as safe.

## 3. Action Plan tasks: typical cost and time (`app/customer/actions.py`)

| Task | One-time cost | Work |
|---|---|---|
| Update a program with known weaknesses | ₹5,000 (an IT person's time) | about 2 hours |
| Turn on 2-step login (MFA) | ₹0 (free in Gmail / Microsoft 365) | about 1 day |
| Switch on automatic security updates | ₹0 | about 2 hours |
| Offline backup + test restore | ₹15,000 (drive + time) | about 1 day |
| Staff security / fake-email training | ₹10,000 | about half a day |
| Modern antivirus (EDR) everywhere | ₹40,000 (≈ ₹2,000 a device, 20 devices) | about 2 days |

"₹ saved a year" is the budget planner's saving of that task alone (same random years before and after).
"Quickest fix" = the task with the least work that still saves money.
