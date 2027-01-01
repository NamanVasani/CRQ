# Front-end review (1 January 2027)

Every page and state was opened and looked at in a real browser at 1440x900, 1280x720 and 390x844 (phone), twice:
with a copy of the real data (53 systems, 109 open steps) and with a brand-new empty account. For each screen the
question was: *what is this for, what should the owner do next, and is that obvious in 5 seconds?*

Severity: **High** = an owner gets stuck or is misled. **Medium** = slows them down or confuses. **Low** = polish.
The "Result" column is filled in after the fix; "Not fixed" always says why.

## 1. The people who use CRQ, and whether the old screens worked for them

| Who | What they need | Before | After |
|---|---|---|---|
| New owner, zero systems | One clear first step | ❌ two competing orange/dark buttons, no idea of the steps | ✅ 3 numbered steps, one button |
| New owner, just added software | To be taken to the result | ❌ "Added ✓" and then nothing | ✅ a "You have N systems" bar with "See my risk" and "See what to fix first" |
| New owner who used the questions | To see what was added | ❌ those systems were in no list on any screen except the first 5 on the Dashboard | ✅ result names how many were added; the Dashboard opens the full list |
| Returning owner | What changed, what is next | ❌ the same first fix shown three times; "Largest ₹ share" looked like a second first step | ✅ one "Do this first" with the reason |
| Owner on a phone | Read and tap without side-scrolling | ❌ status column cut off in two tables; a 25,500 px Action Plan; IT report 59 px too wide | ✅ tables become cards; long lists fold |
| IT person | Exact versions and problem numbers | ✅ had them | ✅ still there, under "Details" and in the IT report |
| Many systems (53) | Overview first, all on request | ❌ everything open at once | ✅ first 10, then "Show all" |
| A few systems (1-5) | No clutter | ✅ | ✅ |
| Zero systems on other pages | Told where to start | ❌ "Risk now ₹0", "Then, system by system" over nothing | ✅ one message with a link |
| Does not know the versions | How to find and enter them | ❌ "click Edit on …" (there is no Edit) and a button called "Mark done" | ✅ "Add version" opens the box that asks for it |
| No turnover given | To know the figure is for a typical size | ❌ a faint link, no reason | ✅ says what is missing and why it matters |
| CRQ cannot be reached | To be told, and a way to retry | ❌ blank Dashboard, Alerts and Action Plan | ✅ a message and "Try again" |

## 2. Findings

### Sign in and create account
| # | Problem | Severity | Fix |
|---|---|---|---|
| L1 | An old "e-mail or password is wrong" stayed on screen after switching to Create account | Medium | Cleared on switching |
| L2 | Errors were black, lower-case and said "wait 614 seconds" | Medium | Red, full sentences, minutes |
| L3 | The password rule was far below the password box | Medium | Directly under the box |
| L4 | The promise used "₹X", "Y", "₹W" | Medium | Three plain lines about what CRQ does (no invented figures) |
| L5 | Title "Check my risk — free" did not say it creates an account | Low | "Create your account" |

### Dashboard
| # | Problem | Severity | Fix |
|---|---|---|---|
| D1 | Empty account: "See action plan" (orange) competed with "Go to My Business"; "Updated today" with nothing to update | High | Only one button; 3 steps |
| D2 | The same first fix appeared three times; "Largest ₹ share", usually another system, sat above it | High | "Do this first" leads, with why; the largest share is a small line below |
| D3 | Importance and status pills were both orange, so "Critical" looked like an alarm | High | Importance is a neutral outline; colour means status only |
| D4 | "See all 53 systems" went to a tab that lists only the CSV ones (50) | High | Opens the full list in place |
| D5 | Nothing said why to add business details | Medium | Says what is missing and what it changes |
| D6 | Blank page when CRQ cannot be reached | High | Message and "Try again" |
| D7 | "Known holes", "weaknesses", "problems" were used for the same thing | Medium | One word everywhere: problem |

### My Business
| # | Problem | Severity | Fix |
|---|---|---|---|
| B1 | No next step after adding anything | High | Bar with two links |
| B2 | Questions sat in a small scrolling box, hiding half of them | High | All visible, two columns on a wide screen |
| B3 | "Excel/CSV" but only .csv is accepted; no word about columns | High | Says .csv, how to get one from Excel, and a sample file |
| B4 | Threat check spoke in NVD / CISA KEV / EPSS | High | Plain sentences |
| B5 | "Install the latest update for this program" while the Action Plan knew the exact version | Medium | Shows the Action Plan's own task, with a link to it |
| B6 | Status column cut off on phones | High | One card per system |
| B7 | "Checked" looked like "Actively attacked" in wording from place to place | Low | Same status words as the Dashboard |

### Action Plan
| # | Problem | Severity | Fix |
|---|---|---|---|
| A1 | "0 of 109 tasks done" beside about 55 rows | High | Counts what the list shows: systems and habits |
| A2 | 13,600 px long (25,500 on a phone) | High | Next 10 systems, then "Show N more"; reasons open with the steps |
| A3 | Steps said "click Edit on …" and "type the new version in My Business"; neither exists | High | "Press Mark done and choose the new version" |
| A4 | "118 known weakness(es)", "problem(s)" | Medium | Plain words, real plurals |
| A5 | "Find which version" had a button "Mark done" | Medium | "Add version" |
| A6 | "Then, system by system" over an empty list; "Risk now ₹0" for an empty account | Medium | Hidden |
| A7 | The printed checklist left out the folded steps | High | Everything is opened for printing |
| A8 | Page took 2.3 s or more to work out | High | See section 4 |
| A9 | Blank when CRQ cannot be reached | High | Message and "Try again" |

### Alerts
| # | Problem | Severity | Fix |
|---|---|---|---|
| T1 | Could be read as "your business is under attack" | High | One line at the top: seen worldwide, not at your business |
| T2 | Cards labelled "Reminder" had titles saying "today" | Medium | "today" removed from titles; the label says how urgent it is |
| T3 | Every card repeated its title as a sentence plus "On the CISA list…" | Medium | Said once at the top |
| T4 | "Show me how" went to the top of the Action Plan, not to the system | High | Opens that system |
| T5 | No counts on the tabs, 40+ cards open, blank while loading or offline | Medium | Counts, first 10, messages |

### Reports
| # | Problem | Severity | Fix |
|---|---|---|---|
| R1 | "Every number is labelled: sourced, adjusted or estimate." | Medium | Removed; replaced by a link to How we calculate |
| R2 | Three large empty dashed "preview" boxes | Medium | Removed |
| R3 | The "not a certificate" note twice | Low | Once |
| R4 | "Sent before" listed reports that were only opened | High (untrue) | "Reports you opened" |
| R5 | Insurer report: "Answer now" led nowhere; three insurer questions and the customer-records question had no screen at all | High | A "Questions insurers ask" card on Reports |
| R6 | Owner summary: "click Save today's check" (no such button); IT report: "Show advanced details" (gone) | Medium | Removed |
| R7 | "task(s)", "program(s)", "answer(s)" in the reports | Low | Real plurals |
| R8 | IT report 59 px wider than a phone | Medium | Tables scroll inside their own box |

### How we calculate
| # | Problem | Severity | Fix |
|---|---|---|---|
| H1 | "× 10,000 years =", "FAIR method", "Sourced / Adjusted / Estimate" with no explanation | Medium | Three plain sentences and a key under the table |
| H2 | "Your estimate" when 1 of 53 costs was typed | High (untrue) | "Partly yours" |
| H3 | Table cut off on phones | Medium | Cards |

### Settings (wording only, as decided)
| # | Problem | Severity | Fix |
|---|---|---|---|
| S1 | "…attackers use a hole in my software" | Low | "Email me when software I use is being attacked" |
| S2 | In-app alerts switch is always on and cannot be changed | Low | Says "(always on)" |

### Everywhere
| # | Problem | Severity | Fix |
|---|---|---|---|
| E1 | Yellow sidebar box: "NVD, EPSS, CISA KEV, CERT-In (partial…)" | Medium | "Threat data checked in the last day", details one click away |
| E2 | "Add your details in Settings" was not a link | Low | Link |
| E3 | The browser tab title never changed | Low | Names the page |
| E4 | Tabs could not be moved with the arrow keys | Medium | Arrow keys, Home and End |
| E5 | Text of 11-12 px in several places | Medium | 13 px or larger |
