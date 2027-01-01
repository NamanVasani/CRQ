# Very old entries that NVD lists for "every version"

Code: `app/intel/unbounded.py` · used by every screen, report and the "Mark done" check.

## The problem

NVD (the public US vulnerability list) has old entries that say "every version is affected" and never say where it was fixed.
Example: CVE-2007-2627 for WordPress. Taken literally, no WordPress can ever be safe, not even one released 19 years later,
so an owner who installed the newest version was still told "Update needed". Hiding such entries would be wrong too.

## The rule

There is no list of CVE numbers. An entry is moved to **"can't be confirmed for your version"** only when ALL three are true:

1. every rule the entry has for the product says "every version", with no start and no end;
2. it is NOT on CISA's list of problems attackers use now;
3. the installed version was provably released at least **5 years after** the entry: the same product has another problem,
   numbered at least 5 years later, whose newest affected or fixed version is not newer than the installed version.

What happens then:

- it is not counted in the ₹ figure, and it does not block "Mark done";
- it is still shown, with its number, in the advice of a program that is otherwise "No known problems";
- an OLDER version of the same product still has it as a real problem;
- a NEWER entry for "every version" (no fix exists yet) still counts as a real problem.

Why 5 years: with 10, a fully updated Windows Server 2019 would always show 21 entries from 2019 and 2020 that Microsoft fixed
in monthly updates. With less than 5, a problem that is really still open could be set aside too early.

## Entries it affects today (for review)

Found in the NVD copies of 1 January 2027, for the products CRQ checks. None of them is on CISA's list.

| Product | Entries |
|---|---|
| WordPress | CVE-2007-2627 |
| Drupal | CVE-2008-0462 (and five more that only apply together with an extra module) |
| phpBB | CVE-2007-5173, CVE-2007-5688 |
| PHP | CVE-2007-3205 |
| Microsoft Exchange Server | CVE-1999-1322, CVE-2000-0216 |
| Microsoft Office | CVE-2004-0848, CVE-2005-2127, CVE-2006-1311, CVE-2006-1540, CVE-2006-4694, CVE-2007-3109, CVE-2007-3282 |
| Google Chrome | CVE-2012-4929, CVE-2012-4930 (the "CRIME" attack on old TLS compression) |
| Joomla | CVE-2006-1957, CVE-2008-6852, CVE-2009-1499, CVE-2010-2679, CVE-2015-4654 |
| Outlook | CVE-2000-0216 |
| Android | CVE-2011-0419 |
| macOS | CVE-1999-0590, CVE-2001-0102 |
| Windows Server 2019 | 21 entries from 2019 and 2020 |

Not affected by the rule, because it is recent: CVE-2026-45585 (Windows 11 24H2) still counts.

To list them again for a product: `app.intel.unbounded.soften(ranges_by_cve …)`; the softened rules carry `never_bounded`.

## The same proof for a release CRQ can't read

An old entry sometimes names one release in letters, such as PHP "pl1" in CVE-2006-3017, next to normal version numbers.
CRQ can't compare "pl1" and would say "1 could not be checked" for every PHP for ever. When rule 3 above proves that the
installed version is at least 5 years younger than the entry, it can't be that release, so the entry does not apply. An entry
that is younger, or a version that is not proven, still counts as "could not be checked".
Affects today: PHP CVE-2006-3017; MediaWiki CVE-2005-1888, CVE-2011-0003, CVE-2011-0047; Microsoft Office CVE-2006-0002,
CVE-2010-0243.
