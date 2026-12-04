"""The λ (lambda) rule v2: how often CRQ expects a successful break-in on one asset (S4-T1, v2 in RISK-T2).

Written down openly, with a version number, and explained in docs/lambda_rule.md. Every factor
says where it comes from. The user can replace the result for an asset (an "override").

    λ = base rate (criticality) × internet factor × KEV factor × end-of-life factor × chance an attempt succeeds

- base rate: attack attempts per year by criticality tier (CRQ default, carried over from the demo);
- internet factor ×1.5 when the asset is reachable from the internet;
- KEV factor ×2.5 when any counted CVE is in CISA's Known Exploited Vulnerabilities list;
- end-of-life factor ×2 when any software on the asset is past its end-of-life date (R1-A);
- chance an attempt succeeds = 1 - Π(1 - weight × EPSS), kept between 1% and 95%.

v2 (RISK-T2, options B + D of docs/evidence/RISK/RISK-T1-wiki-figure.md):
- B, each product counts once: a product's chance is 1 - Π(1 - weight × EPSS) over ITS CVEs, and the asset
  combines its products the same way, 1 - Π(1 - product chance). A CVE is never added twice or summed.
  (Multiplying "chance of no success" per product and then across products gives exactly the same number
  as one 1 - Π over the asset's distinct CVEs, so the code computes it that way.)
- D, at most one successful break-in per asset per year: the simulation no longer draws a Poisson COUNT of
  breaches (λ = 4.3 used to mean 4 or 5 full losses of the same system in a year). It draws whether the
  asset is broken into this year, with chance  P = 1 - e^(-λ)  (always below 1; the chance a Poisson
  process with rate λ happens at least once). λ itself, the override and the controls work as before.

HEURISTIC: EPSS is the chance a CVE is exploited in the NEXT 30 DAYS, not per year. v1 does not
convert it to a yearly figure; it uses it as "how likely one attack attempt succeeds". That choice
is a rule of thumb (plan section 2.6), labelled as such wherever λ is shown.

Weight per finding label: affected 1.0; possibly_affected 0.5 (we are not sure it applies, so it
counts half); hand-typed CVEs of software CRQ can't check yet count 1.0 (as before, never dropped).
"""
import math

RULE_VERSION = "lambda-v2"

# CSV-1: "low" (an unimportant system) is attacked half as often as "medium"; existing data keeps its numbers.
BASE_RATE = {"critical": 1.2, "high": 0.6, "medium": 0.2, "low": 0.1}
INTERNET_FACTOR = 1.5
KEV_FACTOR = 2.5
EOL_FACTOR = 2.0   # R1-A: software past its end-of-life date gets no fixes, so break-ins are likelier
LABEL_WEIGHT = {"affected": 1.0, "possibly_affected": 0.5, "hand-typed": 1.0}
SUCCESS_MIN, SUCCESS_MAX = 0.01, 0.95
OVERRIDE_MAX = 365.0   # at most one successful attack per day; anything above is a typing mistake

SOURCES = {
    "base_rate": "CRQ default (carried over from the original demo; not from a published report). Override it if you know better.",
    "internet_factor": "CRQ default: internet-facing systems are attacked more often. Rule of thumb.",
    "kev_factor": "CRQ default: CISA KEV means attackers already use this CVE in real attacks. Rule of thumb.",
    "eol_factor": "CRQ default (R1-A): software past its maker's end-of-life date (app/intel/eol_rules.json) gets no "
                  "security fixes, so every new weakness stays open. Rule of thumb (×2, below the KEV ×2.5, because no specific "
                  "attack is known yet).",
    "epss": "FIRST EPSS: chance of exploitation in the next 30 days (heuristic use, see note).",
    "weight": "CRQ rule v1: affected counts 1.0, possibly affected 0.5, hand-typed CVEs 1.0.",
    "probability": "CRQ rule v2 (RISK-T2): at most one successful break-in per asset per year; chance = 1 - e^(-λ).",
}
CRQ_MODEL_NOTE = ("S6-T7 optional input is ON (CRQ_ML_MODEL=lambda): each CVE uses the higher of EPSS and the "
                  "CRQ model's chance; heuristic. Off by default.")
HEURISTIC_NOTE = ("Heuristic: EPSS is a 30-day chance, not a yearly one. CRQ v1 uses it as the chance that "
                  "one attack attempt succeeds; it is not converted to a yearly probability.")

RULE = {
    "version": RULE_VERSION,
    "formula": "λ = base rate (criticality) × internet factor × KEV factor × end-of-life factor × (1 - Π(1 - weight × EPSS)), "
               f"success chance kept between {SUCCESS_MIN:.0%} and {SUCCESS_MAX:.0%}; each product counted once; "
               "chance of a break-in this year = 1 - e^(-λ) (at most one per asset per year)",
    "base_rate": BASE_RATE, "internet_factor": INTERNET_FACTOR, "kev_factor": KEV_FACTOR, "eol_factor": EOL_FACTOR, "label_weight": LABEL_WEIGHT,
    "sources": SOURCES, "heuristic_note": HEURISTIC_NOTE, "document": "docs/lambda_rule.md",
}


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
    return float(min(max(1 - math.prod(1 - p for p in weighted_epss), SUCCESS_MIN), SUCCESS_MAX))


def asset_lambda(asset, cve_labels, intel, risk_multiplier=1.0, controls=None):
    """λ for one asset with every step explained.

    cve_labels: {cve_id: "affected" | "possibly_affected" | "hand-typed"} (app.db.models.asset_cve_labels).
    controls: the "cve" entry of app.risk.controls.control_factors ({"lambda": x, "applied": [...]}), S4-T3.
    Returns {"version", "tef", "vulnerability", "lef", "probability", "rule_lef", "override", "steps", "cves", "text", "note"}.
    lef is the λ actually used: the override when the user set one, else the rule's value.
    probability (v2) = 1 - e^(-lef): the chance this asset is broken into at least once this year.
    """
    known = [cve for cve in cve_labels if cve in intel]
    weighted = [LABEL_WEIGHT[cve_labels[cve]] * intel[cve].epss for cve in known]
    vulnerability = success_chance(weighted)
    kev = any(intel[cve].kev for cve in known)
    base = BASE_RATE[asset.criticality_tier]
    internet = INTERNET_FACTOR if asset.internet_facing else 1.0
    kev_factor = KEV_FACTOR if kev else 1.0
    from app.intel.eol import asset_ended   # here: app.intel imports the risk package
    ended = asset_ended(asset)
    eol_factor = EOL_FACTOR if ended else 1.0
    tef = base * internet * kev_factor * eol_factor * risk_multiplier
    control = (controls or {}).get("lambda", 1.0)
    rule_lef = tef * vulnerability * control
    override = check_override(getattr(asset, "lambda_override", None))
    lef = override * risk_multiplier if override is not None else rule_lef
    steps = [
        {"name": f"base rate ({asset.criticality_tier})", "value": base, "source": SOURCES["base_rate"]},
        {"name": "internet-facing" if asset.internet_facing else "internal only", "value": internet, "source": SOURCES["internet_factor"]},
        {"name": "a CVE is in KEV" if kev else "no CVE in KEV", "value": kev_factor, "source": SOURCES["kev_factor"]},
        *([{"name": "out of support: " + ", ".join(ended), "value": eol_factor, "source": SOURCES["eol_factor"]}] if ended else []),
        {"name": "chance an attempt succeeds (from EPSS, heuristic)", "value": round(vulnerability, 4), "source": SOURCES["epss"]},
    ]
    if any(getattr(intel[cve], "crq_model", None) is not None for cve in known):
        steps[-1]["source"] = SOURCES["epss"] + " " + CRQ_MODEL_NOTE
    for applied in (controls or {}).get("applied", []):
        steps.append({"name": f"control: {applied['text']}", "value": applied["factor"], "source": applied["source"]})
    if risk_multiplier != 1.0:
        steps.append({"name": "demo drift (simulated, demo mode only)", "value": risk_multiplier, "source": "demo simulation"})
    parts = [f"{base:g} ({asset.criticality_tier})"]
    if asset.internet_facing:
        parts.append(f"{INTERNET_FACTOR:g} (internet-facing)")
    if kev:
        parts.append(f"{KEV_FACTOR:g} (KEV)")
    if ended:
        parts.append(f"{EOL_FACTOR:g} (out of support)")
    parts.append(f"{vulnerability:.2f} (success chance from EPSS, heuristic)")
    parts += [f"{a['factor']:g} ({a['control'].replace('_', ' ')} control)" for a in (controls or {}).get("applied", [])]
    text = f"λ = {' × '.join(parts)} = {rule_lef:.3g} per year"
    if override is not None:
        text += f"; overridden by the user to {override:g} ({getattr(asset, 'lambda_override_reason', None) or 'no reason given'})"
    probability = annual_probability(lef)
    text += f"; chance of a successful break-in this year = 1 - e^(-{lef:.3g}) = {probability:.1%} (at most once a year)"
    return {
        "version": RULE_VERSION, "tef": tef, "vulnerability": vulnerability, "lef": lef, "probability": probability, "rule_lef": rule_lef,
        "override": override, "steps": steps, "eol": ended, "text": text, "note": HEURISTIC_NOTE,
        "cves": [finding_lambda(asset, cve_labels[cve], intel[cve], controls) | {"cve_id": cve} for cve in known],
    }


def finding_lambda(asset, label, intel_row, controls=None):
    """λ for one finding, as if it were the asset's only CVE, with the sentence that explains it."""
    weight = LABEL_WEIGHT[label]
    base = BASE_RATE[asset.criticality_tier]
    internet = INTERNET_FACTOR if asset.internet_facing else 1.0
    kev = KEV_FACTOR if intel_row.kev else 1.0
    chance = success_chance([weight * intel_row.epss])
    applied = (controls or {}).get("applied", [])
    value = base * internet * kev * chance * (controls or {}).get("lambda", 1.0)
    parts = [f"{base:g} ({asset.criticality_tier})"]
    if asset.internet_facing:
        parts.append(f"{INTERNET_FACTOR:g} (internet-facing)")
    if intel_row.kev:
        parts.append(f"{KEV_FACTOR:g} (KEV)")
    weight_text = f" × {weight:g} ({label.replace('_', ' ')})" if weight != 1.0 else ""
    model = getattr(intel_row, "crq_model", None)   # S6-T7: only in CRQ_ML_MODEL=lambda mode
    source = (f"higher of EPSS {intel_row.raw_epss:.2f} and CRQ model {model:.2f}" if model is not None
              else "EPSS")
    parts.append(f"{chance:.2f} ({source} {intel_row.epss:.2f}{weight_text}, heuristic)" if model is not None
                 else f"{chance:.2f} (EPSS {intel_row.epss:.2f}{weight_text}, heuristic)")
    parts += [f"{a['factor']:g} ({a['control'].replace('_', ' ')} control)" for a in applied]
    return {"label": label, "weight": weight, "epss": intel_row.epss, "kev": bool(intel_row.kev),
            "lambda": round(value, 4), "version": RULE_VERSION,
            "text": f"λ = {value:.2g} because {' × '.join(parts)}"}
