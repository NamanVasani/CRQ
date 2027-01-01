# Very old entries that NVD lists for "every version"

Code: `app/intel/unbounded.py` · used by every screen, report and the "Mark done" check.

## The problem

NVD (the public US vulnerability list) has old entries that say "every version is affected" and never say where it was fixed.
Example: CVE-2007-2627 for WordPress. Taken literally, an owner who installed the newest WordPress was still told "Update
needed", for ever. Hiding such entries, or calling the program safe, would be wrong too.

## What CRQ says

Such an entry becomes **"can't be confirmed for your version"**:

- the program reads "No known problems found, but 1 very old entry can't be confirmed" (**Partly checked**, grey), with the number
  of the entry. It is **never** "Checked – no known problems", and the insurer report lists it under "not everything could be checked";
- it is not counted in the ₹ figure, and it does not block "Mark done", because there is nothing the owner could install;
- nothing in this rule can turn a result into "not affected".

## The rule

There is no list of CVE numbers. ALL three must be known for certain:

1. CISA's list of problems attackers use now is loaded, not empty and at most 30 days old, and the entry is not on it (nor stored
   as attacked before);
2. every rule of the entry says "every version" without any bound, or the entry names a release CRQ can't compare (PHP "pl1");
3. the installed version is at or above the **bar**: the lowest version that *fixed* a problem numbered at least **5 years** after the
   entry, and that is newer than every version named by the entries numbered before that.

An OLDER installed version still has the entry as a real problem, and so does a NEWER entry for "every version" (no fix exists yet).

Why the second half of 3: a late number can describe an old release. CVE-2025-25226 was fixed in Joomla 3.4.0, from 2015.
Why 5 years: with 10, a fully updated Windows Server would always show entries that Microsoft fixed in monthly updates. With less, a
problem that is really still open could be set aside too early.

## Every input, and what happens when it is missing, unreadable, tied or old

| Input | When it is not certain | Result |
|---|---|---|
| CISA's list | never downloaded, empty, unreadable, older than 30 days, dated in the future | no entry is set aside |
| CISA's list changes | also when one entry replaces another | every system is checked again at the next calculation |
| Year of the entry | not a normal CVE number, before 1999, in the future | the entry stays a problem; it also proves nothing for others |
| The fix that proves the age | no end, unreadable end, "up to and including", one exact version | not used as proof |
| Two rules share the newest version | one of them says it is affected | not used as proof, in any row order |
| A late number for an old release | lower than versions named earlier | not used as proof |
| Entry with both "every version" and a bound | contradictory | stays a problem |
| Installed version | missing or unreadable | "could not be checked" |
| Installed version | rough ("6.8") | the lowest version it can stand for must pass the bar |

One input can't be seen in the data: a number reserved years before it was published. That is one more reason why the answer is
"can't be confirmed" and never "safe". A release an early entry names in letters ("pl1") can't raise the bar, because it can't be compared.

Tests: `tests/test_trust_results.py`, including random lists (softening never makes anything safe, never touches an attacked entry,
and the order of the rows changes nothing).

## Entries it affects today (for review)

From 188 saved NVD copies of 1 January 2027. None is on CISA's list. "From" is the bar.

**In the live database**

| Product | From | Entries |
|---|---|---|
| WordPress | 4.4.0 | CVE-2007-2627 |
| Drupal | 7.102 | CVE-2008-0462, CVE-2009-1047, CVE-2009-3156, CVE-2009-3479, CVE-2009-4066 |
| Drupal | 8.3.4 | CVE-2012-2339 |
| Joomla | 1.7.2 | CVE-2006-1957 |
| Joomla | 3.4.0 | CVE-2008-6852, CVE-2009-1499, CVE-2010-2679 |
| Joomla | 3.9.15 | CVE-2015-4654 |
| phpBB | 3.2.4 | CVE-2007-5173, CVE-2007-5688 |
| macOS | 10.4.8 | CVE-1999-0590, CVE-2001-0102 |
| MediaWiki (unreadable release) | 1.17.1 | CVE-2005-1888 |
| MediaWiki (unreadable release) | 1.28.1 | CVE-2011-0003, CVE-2011-0047 |

**Other products in the add list**

| Product | From | Entries |
|---|---|---|
| Google Chrome | 56.0.2924.76 | CVE-2012-4929, CVE-2012-4930 (the "CRIME" attack on old TLS compression) |
| PHP | 7.0.3 | CVE-2007-3205, CVE-2006-3017 (unreadable release) |
| Firefox | 7.0 to 85.0 | 17 entries from 2003 to 2016, and 15 that name an unreadable release (2004 to 2007) |
| Thunderbird | 38.0.1 | 11 entries from 2009 |
| OpenSSH | 7.2 | CVE-2007-2768, CVE-2008-3844 |
| Opera | 54 and 57 | CVE-2003-1561, CVE-2008-3172, CVE-2008-7297, CVE-2009-1599, CVE-2010-0653 |
| cPanel | 11.52.0.13 | CVE-2006-0763, CVE-2006-2825, CVE-2008-6927, CVE-2009-2275 |
| Windows Server 2022 | 10.0.20348.4648 | 21 entries from 2021 |
| FortiClient / AnyConnect | 6.4.3 / 4.8.00826 | CVE-2015-7362 / CVE-2014-3314 |
| MongoDB / PAN-OS / SonicOS | 4.0.11 / 11.2.5 / 8.0.3-8011 | CVE-2014-8180 / CVE-2020-2035 / CVE-2018-5281 |
| Apex One | 2019.13140 | CVE-2019-18189 |
| Photoshop (unreadable release) | 22.3 | CVE-2006-0525 |

Not affected by the rule, because it is recent: CVE-2026-45585 (Windows 11 24H2) still counts.
