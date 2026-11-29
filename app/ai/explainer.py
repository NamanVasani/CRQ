"""Plain-words explanations of one weakness on one asset (S8-T3).

explain(org_id, asset_id, cve_id) returns 2–3 sentences a business owner can read, made from FACTS
that CRQ already has (nothing is looked up elsewhere), each with its source:
    asset, software, the CVE, CRQ's label and why, KEV status, EPSS, CVSS, the asset's ₹ figures.

1. The template sentence is always built first: fixed words + the facts. Always correct.
2. If the local AI is on (app.ai.ollama), it is asked to say the same in plainer words, using ONLY the
   facts. Its answer goes through the number guard (app.ai.guard): one number that isn't in the facts
   and the whole answer is rejected; the template is shown instead.
3. The result (AI text, or the rejection) is cached in the explanations table, keyed by a fingerprint
   of the facts. New numbers after a refresh → a new fingerprint → a new explanation. When the AI is
   off or not running, the template is shown and nothing is cached (the AI can try again later).
The ₹ figures themselves always come from the risk engine, never from the AI.
"""
import hashlib
import json
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import guard, ollama
from app.clock import utcnow
from app.config import ITERATIONS
from app.db.models import CVEIntel, Explanation, Finding, Software
from app.risk.convergence import format_inr, indian_digits

PROMPT_VERSION = "s8-t4-v1"   # S8-T4: the full number guard (earlier rejections are re-checked)
LANGUAGES = ("en",)
MAX_SENTENCES = 4
MAX_CHARS = 700


class NotFound(Exception):
    pass


def _engine():
    from app.services import assessment   # here: tests point assessment.engine at a temporary database
    return assessment.engine


def inr(value):
    """₹ in whole rupees with Indian grouping, plus the lakh / crore short form: "₹2,10,038 (about ₹2.1 lakh)"."""
    whole = f"₹{indian_digits(value)}"
    short = format_inr(value)
    return whole if short == whole else f"{whole} (about {short})"


def percent(value):
    return f"{value * 100:.1f}%"


LABEL_TEXT = {
    "affected": "affected: the installed version is inside the affected range",
    "possibly_affected": "possibly affected",
    "unknown": "unknown: the version isn't known, so CRQ can't rule it out (never counted as safe)",
    "not_affected": "not affected: the installed version is outside the affected range",
    "hand-typed": "listed by you for this software",
}


def build_facts(org_id, asset_id, cve_id, data=None):
    """The facts about one asset × CVE of ONE organisation, each {"key", "name", "text", "value", "source"}.
    data: that org's dashboard data when the caller already has it (the same numbers the screen shows)."""
    from app.services.assessment import dashboard_payload
    data = data if data is not None and data.get("org_id") == org_id else dashboard_payload(org_id)
    asset = next((a for a in data["assets"] if a["id"] == asset_id), None)
    if asset is None:
        raise NotFound("asset not found")
    shown = next((c for c in asset["cves"] if c["cve_id"] == cve_id), None)
    with Session(_engine()) as db:
        finding = db.scalars(select(Finding).where(Finding.asset_id == asset_id, Finding.cve_id == cve_id)
                             .order_by(Finding.id)).first()
        if finding is None and shown is None:
            raise NotFound("this CVE is not linked to this asset")
        intel = db.get(CVEIntel, cve_id)
        if finding is not None:
            software = db.get(Software, finding.software_id)
            label, why = finding.label, finding.reason
        else:
            software = next((s for s in db.scalars(select(Software).where(Software.id.in_([s["id"] for s in asset["software"]])))
                             if cve_id in s.cve_list), None)
            label, why = "hand-typed", "you listed this CVE for this software (CRQ can't check its version automatically yet)"
        software_text = " ".join(p for p in ((software.vendor, software.product, software.version) if software else ()) if p) or "not known"
    epss = shown["epss"] if shown else (intel.epss if intel else None)
    cvss = shown["cvss"] if shown else (intel.cvss if intel else None)
    cvss_version = shown["cvss_version"] if shown else (intel.cvss_version if intel else None)
    kev = shown["kev"] if shown else bool(intel and intel.kev)
    kev_date = (intel.kev_date_added if intel else "") or ""
    feeds = {source: (feed.get("last_success_at") or "never")[:10] for source, feed in data["feeds"].items()}
    counted = label in ("affected", "possibly_affected", "hand-typed")
    exposure = ", ".join(p for p in (asset["asset_type"], "internet-facing" if asset["internet_facing"] else "internal",
                                     f"{asset['criticality_tier']} importance") if p)
    facts = [
        {"key": "asset", "name": "Asset", "text": f"{asset['name']} ({exposure})", "value": None, "source": "your inventory"},
        {"key": "software", "name": "Software", "text": software_text, "value": None, "source": "your inventory"},
        {"key": "cve", "name": "Weakness", "text": cve_id, "value": None, "source": "CVE list"},
        {"key": "label", "name": "CRQ's check", "text": f"{LABEL_TEXT[label]} ({why})", "value": None,
         "source": "CRQ version matcher (NVD ranges)" if finding is not None else "your inventory"},
        {"key": "kev", "name": "Attackers are using it now (CISA KEV list)",
         "text": (f"yes, on the list since {kev_date}" if kev_date else "yes") if kev else "no", "value": None,
         "source": f"CISA KEV, downloaded {feeds.get('kev', 'never')}"},
        {"key": "epss", "name": "Chance of being exploited in the next 30 days (EPSS)",
         "text": percent(epss) if epss is not None else "not known", "value": epss, "kind": "probability",
         "source": f"FIRST EPSS, downloaded {feeds.get('epss', 'never')}"},
        {"key": "cvss", "name": "Severity, out of 10 (CVSS)" + (f" version {cvss_version}" if cvss_version else ""),
         "text": f"{cvss:.1f}" if cvss is not None else "not known", "value": cvss, "kind": "plain",
         "source": f"NVD, downloaded {feeds.get('nvd', 'never')}"},
        {"key": "ale", "name": "Expected loss per year for this asset (all its weaknesses together)",
         "text": inr(asset["ale"]), "value": round(asset["ale"]), "kind": "money",
         "source": f"CRQ risk engine, {ITERATIONS:,} simulated years"},
        {"key": "p95", "name": "Bad-year loss for this asset (P95: 1 year in 20 is worse)",
         "text": inr(asset["p95"]), "value": round(asset["p95"]), "kind": "money", "source": f"CRQ risk engine, {ITERATIONS:,} simulated years"},
        {"key": "counted", "name": "This weakness is counted in the ₹ figures",
         "text": "yes" if counted else "no (listed under \"not assessed\")", "value": None, "source": "CRQ"},
    ]
    return {"asset_name": asset["name"], "label": label, "facts": facts}


def fact(facts, key):
    return next(f for f in facts if f["key"] == key)


def template_text(facts, label, language="en"):
    """Fixed sentences filled with the facts: always correct, used when the AI is off or rejected."""
    t = {f["key"]: f["text"] for f in facts}
    asset = t["asset"].split(" (")[0]
    verb = {"affected": "is affected by", "possibly_affected": "may be affected by",
            "unknown": "may be affected by", "not_affected": "is not affected by",
            "hand-typed": "is listed by you as affected by"}[label]
    first = f"{asset} runs {t['software']}, which {verb} {t['cve']}."
    if label == "unknown":
        first += " Its version isn't known, so CRQ can't rule it out."
    kev = (f" Attackers are already using this weakness ({t['kev'].removeprefix('yes, ')})." if t["kev"].startswith("yes")
           else " It is not on CISA's list of weaknesses being exploited right now.")
    if t["kev"] == "yes":
        kev = " Attackers are already using this weakness."
    scores = (f" The chance of it being exploited in the next 30 days is {t['epss']} (EPSS) and its severity is "
              f"{t['cvss']} out of 10 (CVSS).") if t["epss"] != "not known" or t["cvss"] != "not known" else \
             " Its exploitation chance and severity are not known yet."
    money = f" CRQ estimates this asset's expected loss at {t['ale']} a year, and {t['p95']} in a bad year."
    return first + kev + scores + money


SYSTEM = ("You explain cyber-risk findings to the owner of a small Indian business who is not technical. "
          "Write 2 or 3 short, plain sentences in English. No headings, lists, markdown or greetings. "
          "Use ONLY the facts given. Copy every number exactly as it is written in the facts; never calculate, "
          "round, convert or invent a number. If a fact says \"not known\", say it is not known. "
          "Never say the asset is safe. Say what the weakness means for the business and how urgent it is.")


def prompt_for(facts):
    lines = "\n".join(f"- {f['name']}: {f['text']}" for f in facts)
    return f"Facts:\n{lines}\n\nExplain this finding in 2 or 3 plain sentences."


def tidy(text):
    """Remove markdown and extra spaces the model may add."""
    text = re.sub(r"[*_#`>]+", "", text)
    text = re.sub(r"^\s*[-•]\s*", "", text, flags=re.MULTILINE)
    return re.sub(r"\s+", " ", text).strip()


def review(text, facts):
    """(ok, problems) for AI text: the number guard, plus length and an honesty check."""
    ok, problems = guard.check(text, facts)
    sentences = [s for s in re.split(r"(?<=[.!?।])\s+", text) if s.strip()]
    if len(sentences) > MAX_SENTENCES or len(text) > MAX_CHARS:
        problems.append("too long")
    if re.search(r"\b(is|are) (safe|secure|not at risk)\b", text, re.IGNORECASE):
        problems.append("calls something safe")
    return not problems, problems


def cache_key(org_id, asset_id, cve_id, language, model, facts):
    material = json.dumps([PROMPT_VERSION, org_id, asset_id, cve_id, language, model,
                           [(f["key"], f["text"]) for f in facts]], ensure_ascii=False)
    return hashlib.sha256(material.encode()).hexdigest()


def result(text, source, facts, language, model=None, note=None, cached=False, created_at=None):
    return {"text": text, "source": source, "model": model, "language": language, "note": note, "cached": cached,
            "created_at": created_at or utcnow(), "facts": facts,
            "source_text": (f"Written by the local AI ({model}) on this computer; every number checked against the facts"
                            if source == "ai" else "Template text: fixed sentences filled in by CRQ")}


def explain(org_id, asset_id, cve_id, language="en", generate=True, scope=None, data=None):
    """The explanation for one asset × CVE. generate=False never calls the AI (cached or template only)."""
    if language not in LANGUAGES:
        raise NotFound(f"language {language!r} is not available")
    built = build_facts(org_id, asset_id, cve_id, data)
    facts, label = built["facts"], built["label"]
    template = template_text(facts, label, language)
    if not ollama.enabled():
        return result(template, "template", facts, language, note="the local AI is switched off (CRQ_AI=off)")
    model = ollama.model()
    key = cache_key(org_id, asset_id, cve_id, language, model, facts)
    with Session(_engine()) as db:
        saved = db.get(Explanation, key)
        if saved is not None and saved.org_id == org_id:
            return result(saved.text, saved.source, json.loads(saved.facts), language, model, saved.note, True, saved.created_at)
    if not generate:
        return result(template, "template", facts, language, note="no AI explanation saved yet for these numbers")
    try:
        answer = tidy(ollama.generate(prompt_for(facts), SYSTEM))
    except ollama.AIUnavailable as problem:
        return result(template, "template", facts, language, note=str(problem))
    ok, problems = review(answer, facts)
    text, source = (answer, "ai") if ok else (template, "template")
    note = None if ok else "AI text rejected (" + "; ".join(problems) + "); template used"
    now = utcnow()
    with Session(_engine()) as db:
        if db.get(Explanation, key) is None:
            db.add(Explanation(key=key, org_id=org_id, asset_id=asset_id, cve_id=cve_id, language=language, model=model,
                               source=source, text=text, facts=json.dumps(facts, ensure_ascii=False), note=note, created_at=now))
            db.commit()
    if scope is not None:
        from app.services import audit
        audit.record(scope, "explanation.generate", f"{cve_id} on {built['asset_name']}",
                     {"model": model, "language": language, "accepted": ok, "problems": problems})
    return result(text, source, facts, language, model, note, False, now)
