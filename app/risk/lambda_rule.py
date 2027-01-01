"""The λ (lambda) rule v3: how often CRQ expects a successful break-in on one asset (S4-T1, v2 RISK-T2, v3 deep test).

Written down openly, with a version number, and explained in docs/lambda_rule.md. Every factor
says where it comes from. The user can replace the result for an asset (an "override").

    λ = calibration × base rate (criticality) × internet factor × KEV factor × end-of-life factor × chance an attempt succeeds
    chance of a break-in this year = 1 - e^(-λ), never above MAX_YEARLY_CHANCE

- base rate: attack attempts per year by criticality tier (CRQ default, carried over from the demo);
- internet factor ×1.5 when the asset is reachable from the internet;
- KEV factor ×2.5 when a counted break-in CVE is in CISA's Known Exploited Vulnerabilities list;
- end-of-life factor ×2 when any software on the asset is past its end-of-life date (R1-A);
- chance an attempt succeeds = 1 - Π(1 - weight × EPSS) over the asset's TOP_WEAKNESSES (3) highest
  weighted EPSS values only, kept between 1% and 95%;
- calibration (×0.02) brings a typical small firm's yearly chance of a significant incident near Cyentia
  IRIS 2025 (9.3% for a typical firm, ×0.6 for small ones); see app/calibration_sources.json.

v3 (deep test, Dec 2026):
- only the top 3 weaknesses count: listing 100 old CVEs no longer saturates every old web server at 95%;
- per-system cap: one system's yearly chance of a break-in is at most MAX_YEARLY_CHANCE (3%);
- denial-of-service-only CVEs (CVSS C:N/I:N/A:H, e.g. CVE-2023-44487 HTTP/2 Rapid Reset) are a separate
  downtime risk: they cost DOS_LOSS_SHARE (20%) of a full break-in, have no follow-on loss share of their
  own and never trigger the break-in KEV factor ("actively attacked");
- an internet-reachable, commonly attacked app (WordPress, GitLab, Drupal, Magento, …) whose version is
  unknown is not "safe": it counts as UNKNOWN_VERSION_CHANCE (30%) success chance ("version needed").

v2 (RISK-T2): each product counts once and at most one successful break-in per asset per year, chance 1 - e^(-λ).

HEURISTIC: EPSS is the chance a CVE is exploited in the NEXT 30 DAYS, not per year. CRQ uses it as
"how likely one attack attempt succeeds". That choice is a rule of thumb, labelled as such wherever λ is shown.

Weight per finding label: affected 1.0; possibly_affected 0.5; hand-typed CVEs 1.0.
"""
import math

from app import calibration

RULE_VERSION = "lambda-v3"

# CSV-1: "low" (an unimportant system) is attacked half as often as "medium"; existing data keeps its numbers.
BASE_RATE = {"critical": 1.2, "high": 0.6, "medium": 0.2, "low": 0.1}
INTERNET_FACTOR = 1.5
KEV_FACTOR = 2.5
EOL_FACTOR = 2.0   # R1-A: software past its end-of-life date gets no fixes, so break-ins are likelier
LABEL_WEIGHT = {"affected": 1.0, "possibly_affected": 0.5, "hand-typed": 1.0}
SUCCESS_MIN, SUCCESS_MAX = 0.01, 0.95
OVERRIDE_MAX = 365.0   # at most one successful attack per day; anything above is a typing mistake
TOP_WEAKNESSES = 3
CALIBRATION = calibration.value("lambda.calibration")
MAX_YEARLY_CHANCE = calibration.value("lambda.max_yearly_chance")
DOS_LOSS_SHARE = calibration.value("lambda.dos_loss_share")
UNKNOWN_VERSION_CHANCE = calibration.value("lambda.unknown_version_chance")

# Apps attackers go after again and again (many CISA KEV entries): an unknown version of these is risky.
COMMONLY_ATTACKED = ("wordpress", "gitlab", "drupal", "magento", "joomla", "confluence", "jira", "exchange",
                     "sharepoint", "prestashop", "opencart", "moodle", "jenkins", "teamcity", "vbulletin", "phpmyadmin",
                     "roundcube", "zimbra", "fortios", "fortigate", "citrix", "netscaler", "pulse", "ivanti", "sonicwall",
                     "tomcat", "weblogic", "struts", "coldfusion", "anydesk", "screenconnect", "moveit", "openfire")

SOURCES = {
    "base_rate": "CRQ default (carried over from the original demo; not from a published report). Override it if you know better.",
    "internet_factor": "CRQ default: internet-facing systems are attacked more often. Rule of thumb.",
    "kev_factor": "CRQ default: CISA KEV means attackers already use this CVE in real attacks. Rule of thumb.",
    "eol_factor": "CRQ default (R1-A): software past its maker's end-of-life date (app/intel/eol_rules.json) gets no "
                  "security fixes, so every new weakness stays open. Rule of thumb (×2, below the KEV ×2.5, because no specific "
                  "attack is known yet).",
    "epss": "FIRST EPSS: chance of exploitation in the next 30 days (heuristic use, see note). Only the 3 highest count.",
    "weight": "CRQ rule v1: affected counts 1.0, possibly affected 0.5, hand-typed CVEs 1.0.",
    "calibration": "Adjusted to Cyentia IRIS 2025 (about 9% of firms have a significant incident a year): see calibration_sources.json.",
    "unknown_version": "CRQ rule of thumb (v3): a commonly attacked app with an unknown version is assumed to be behind on updates.",
    "probability": "CRQ rule v3: at most one successful break-in per asset per year; chance = 1 - e^(-λ), "
                   f"never above {MAX_YEARLY_CHANCE:.0%} for one system.",
}
CRQ_MODEL_NOTE = ("S6-T7 optional input is ON (CRQ_ML_MODEL=lambda): each CVE uses the higher of EPSS and the "
                  "CRQ model's chance; heuristic. Off by default.")
HEURISTIC_NOTE = ("Heuristic: EPSS is a 30-day chance, not a yearly one. CRQ uses the 3 highest as the chance that "
                  "one attack attempt succeeds, scaled to published yearly breach rates (Cyentia IRIS 2025).")

RULE = {
    "version": RULE_VERSION,
    "formula": f"λ = {CALIBRATION:g} (calibration) × base rate (criticality) × internet factor × KEV factor × end-of-life factor × "
               f"(1 - Π(1 - weight × EPSS) over the {TOP_WEAKNESSES} highest), success chance kept between {SUCCESS_MIN:.0%} and "
               f"{SUCCESS_MAX:.0%}; chance of a break-in this year = 1 - e^(-λ), at most {MAX_YEARLY_CHANCE:.0%} per system; "
               f"denial-of-service-only CVEs count as downtime ({DOS_LOSS_SHARE:.0%} of a break-in)",
    "base_rate": BASE_RATE, "internet_factor": INTERNET_FACTOR, "kev_factor": KEV_FACTOR, "eol_factor": EOL_FACTOR, "label_weight": LABEL_WEIGHT,
    "calibration": CALIBRATION, "max_yearly_chance": MAX_YEARLY_CHANCE, "top_weaknesses": TOP_WEAKNESSES,
    "dos_loss_share": DOS_LOSS_SHARE, "unknown_version_chance": UNKNOWN_VERSION_CHANCE,
    "sources": SOURCES, "heuristic_note": HEURISTIC_NOTE, "document": "docs/lambda_rule.md",
}


def is_dos_only(row):
    """True for a CVE that only knocks a system over (denial of service), never a break-in."""
    return bool(getattr(row, "dos_only", False))


def commonly_attacked(product):
    text = (product or "").lower()
    return any(word in text for word in COMMONLY_ATTACKED)


def version_needed(asset):
    """Commonly attacked apps on this internet-facing asset whose version is unknown (names), or []."""
    if hasattr(asset, "version_needed"):
        return list(asset.version_needed or [])
    if not getattr(asset, "internet_facing", False):
        return []
    return sorted({s.product for s in getattr(asset, "software", []) or []
                   if not getattr(s, "version", None) and commonly_attacked(getattr(s, "product", ""))})


def check_override(value):
    """A user's λ override: None (no override) or a finite number from 0 to OVERRIDE_MAX. Raises ValueError."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("λ override must be a number")
    if not 0 <= value <= OVERRIDE_MAX:
        raise ValueError(f"λ override must be between 0 and {OVERRIDE_MAX:g} attacks per year")
    return float(value)


def annual_probability(lam):
    """v2: the chance of at least one successful break-in in a year, 1 - e^(-λ). Between 0 and 1 (below 1 for any finite λ)."""
    return float(-math.expm1(-max(0.0, float(lam))))


def success_chance(weighted_epss):
    """1 - Π(1 - p) over the TOP_WEAKNESSES highest values only, kept between 1% and 95%."""
    top = sorted(weighted_epss, reverse=True)[:TOP_WEAKNESSES]
    return float(min(max(1 - math.prod(1 - p for p in top), SUCCESS_MIN), SUCCESS_MAX))


def capped_probability(lam):
    """The chance of at least one hit this year, 1 - e^(-λ), never above MAX_YEARLY_CHANCE."""
    return min(annual_probability(lam), MAX_YEARLY_CHANCE)


def _lambda_of(probability):
    return -math.log1p(-probability) if probability < 1 else OVERRIDE_MAX


def asset_lambda(asset, cve_labels, intel, risk_multiplier=1.0, controls=None, explain=True):
    """λ for one asset with every step explained.

    cve_labels: {cve_id: "affected" | "possibly_affected" | "hand-typed"} (app.db.models.asset_cve_labels).
    controls: the "cve" entry of app.risk.controls.control_factors ({"lambda": x, "applied": [...]}), S4-T3.
    explain=False leaves the per-CVE sentences out ("cves": []): only the texts, every number is the same.
    Returns {"version", "tef", "vulnerability", "lef", "probability", "impact", "rule_lef", "override", "steps", "cves",
    "text", "note"}. lef is the λ actually used (its 1 - e^(-lef) is the capped yearly chance); impact is the share of
    a full break-in that one hit costs on average (below 1 when part of the risk is downtime only, v3).
    """
    known = [cve for cve in cve_labels if cve in intel]
    breach = [cve for cve in known if not is_dos_only(intel[cve])]
    dos = [cve for cve in known if is_dos_only(intel[cve])]
    weighted = [LABEL_WEIGHT[cve_labels[cve]] * intel[cve].epss for cve in breach]
    vulnerability = success_chance(weighted)
    unknown = version_needed(asset)
    if unknown and vulnerability < UNKNOWN_VERSION_CHANCE:
        vulnerability = UNKNOWN_VERSION_CHANCE
    kev = any(intel[cve].kev for cve in breach)
    base = BASE_RATE[asset.criticality_tier]
    internet = INTERNET_FACTOR if asset.internet_facing else 1.0
    kev_factor = KEV_FACTOR if kev else 1.0
    from app.intel.eol import asset_ended   # here: app.intel imports the risk package
    ended = asset_ended(asset)
    eol_factor = EOL_FACTOR if ended else 1.0
    tef = CALIBRATION * base * internet * kev_factor * eol_factor * risk_multiplier
    control = (controls or {}).get("lambda", 1.0)
    breach_lef = tef * vulnerability * control
    p_breach = capped_probability(breach_lef)
    p_dos = 0.0
    if dos:
        dos_kev = KEV_FACTOR if any(intel[cve].kev for cve in dos) else 1.0
        dos_chance = success_chance([LABEL_WEIGHT[cve_labels[cve]] * intel[cve].epss for cve in dos])
        p_dos = capped_probability(CALIBRATION * base * internet * dos_kev * risk_multiplier * dos_chance * control)
    rule_probability = min(1 - (1 - p_breach) * (1 - p_dos), MAX_YEARLY_CHANCE)
    rule_lef = _lambda_of(rule_probability)
    impact = (p_breach + p_dos * DOS_LOSS_SHARE) / (p_breach + p_dos) if p_breach + p_dos > 0 else 1.0
    override = check_override(getattr(asset, "lambda_override", None))
    lef = override * risk_multiplier if override is not None else rule_lef
    if override is not None:
        impact = 1.0
    steps = [
        {"name": "calibration to published yearly breach rates", "value": CALIBRATION, "source": SOURCES["calibration"]},
        {"name": f"base rate ({asset.criticality_tier})", "value": base, "source": SOURCES["base_rate"]},
        {"name": "internet-facing" if asset.internet_facing else "internal only", "value": internet, "source": SOURCES["internet_factor"]},
        {"name": "a CVE is in KEV" if kev else "no break-in CVE in KEV", "value": kev_factor, "source": SOURCES["kev_factor"]},
        *([{"name": "out of support: " + ", ".join(ended), "value": eol_factor, "source": SOURCES["eol_factor"]}] if ended else []),
        {"name": ("version needed: " + ", ".join(unknown) + " (assumed behind on updates)") if unknown and vulnerability == UNKNOWN_VERSION_CHANCE
         else "chance an attempt succeeds (top 3 weaknesses, EPSS, heuristic)", "value": round(vulnerability, 4),
         "source": SOURCES["unknown_version"] if unknown and vulnerability == UNKNOWN_VERSION_CHANCE else SOURCES["epss"]},
    ]
    if any(getattr(intel[cve], "crq_model", None) is not None for cve in known):
        steps[-1]["source"] = SOURCES["epss"] + " " + CRQ_MODEL_NOTE
    for applied in (controls or {}).get("applied", []):
        steps.append({"name": f"control: {applied['text']}", "value": applied["factor"], "source": applied["source"]})
    if risk_multiplier != 1.0:
        steps.append({"name": "demo drift (simulated, demo mode only)", "value": risk_multiplier, "source": "demo simulation"})
    parts = [f"{CALIBRATION:g} (calibration)", f"{base:g} ({asset.criticality_tier})"]
    if asset.internet_facing:
        parts.append(f"{INTERNET_FACTOR:g} (internet-facing)")
    if kev:
        parts.append(f"{KEV_FACTOR:g} (KEV)")
    if ended:
        parts.append(f"{EOL_FACTOR:g} (out of support)")
    parts.append(f"{vulnerability:.2f} (success chance, top {TOP_WEAKNESSES} weaknesses, heuristic)")
    parts += [f"{a['factor']:g} ({a['control'].replace('_', ' ')} control)" for a in (controls or {}).get("applied", [])]
    text = f"λ = {' × '.join(parts)} = {breach_lef:.3g} per year"
    if p_breach >= MAX_YEARLY_CHANCE:
        text += f" (capped: one system's yearly chance is at most {MAX_YEARLY_CHANCE:.0%})"
    if dos:
        text += f"; plus a downtime-only risk ({len(dos)} denial-of-service CVE(s)): {p_dos:.1%} a year at {DOS_LOSS_SHARE:.0%} of the cost"
    if override is not None:
        text += f"; overridden by the user to {override:g} ({getattr(asset, 'lambda_override_reason', None) or 'no reason given'})"
    probability = annual_probability(lef) if override is not None else rule_probability
    text += f"; chance of a hit this year = {probability:.1%} (at most once a year)"
    return {
        "version": RULE_VERSION, "tef": tef, "vulnerability": vulnerability, "lef": lef, "probability": probability,
        "impact": impact, "breach_probability": probability if override is not None else min(p_breach, rule_probability),
        "rule_lef": rule_lef, "override": override, "steps": steps, "eol": ended, "text": text,
        "note": HEURISTIC_NOTE, "dos_only": dos, "version_needed": unknown,
        "cves": [finding_lambda(asset, cve_labels[cve], intel[cve], controls, ended) | {"cve_id": cve} for cve in known] if explain else [],
    }


def finding_lambda(asset, label, intel_row, controls=None, ended=None):
    """λ for one finding, as if it were the asset's only CVE, with the sentence that explains it (same factors as asset_lambda)."""
    weight = LABEL_WEIGHT[label]
    base = BASE_RATE[asset.criticality_tier]
    internet = INTERNET_FACTOR if asset.internet_facing else 1.0
    kev = KEV_FACTOR if intel_row.kev else 1.0
    if ended is None:
        from app.intel.eol import asset_ended
        ended = asset_ended(asset)
    eol = EOL_FACTOR if ended and not is_dos_only(intel_row) else 1.0
    chance = success_chance([weight * intel_row.epss])
    applied = (controls or {}).get("applied", [])
    value = CALIBRATION * base * internet * kev * eol * chance * (controls or {}).get("lambda", 1.0)
    parts = [f"{CALIBRATION:g} (calibration)", f"{base:g} ({asset.criticality_tier})"]
    if asset.internet_facing:
        parts.append(f"{INTERNET_FACTOR:g} (internet-facing)")
    if intel_row.kev:
        parts.append(f"{KEV_FACTOR:g} (KEV)")
    if eol != 1.0:
        parts.append(f"{EOL_FACTOR:g} (out of support)")
    weight_text = f" × {weight:g} ({label.replace('_', ' ')})" if weight != 1.0 else ""
    model = getattr(intel_row, "crq_model", None)   # S6-T7: only in CRQ_ML_MODEL=lambda mode
    parts.append(f"{chance:.2f} (higher of EPSS {intel_row.raw_epss:.2f} and CRQ model {model:.2f} {intel_row.epss:.2f}{weight_text}, heuristic)"
                 if model is not None else f"{chance:.2f} (EPSS {intel_row.epss:.2f}{weight_text}, heuristic)")
    parts += [f"{a['factor']:g} ({a['control'].replace('_', ' ')} control)" for a in applied]
    text = f"λ = {value:.2g} because {' × '.join(parts)}"
    if is_dos_only(intel_row):
        text += f"; denial of service only: counts as downtime ({DOS_LOSS_SHARE:.0%} of a break-in)"
    return {"label": label, "weight": weight, "epss": intel_row.epss, "kev": bool(intel_row.kev),
            "dos_only": is_dos_only(intel_row), "lambda": round(value, 4), "version": RULE_VERSION, "text": text}
