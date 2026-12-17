"""V2-P3: compliance READINESS bars for DPDP Act 2023, CERT-In Directions and ISO 27001 basics.

Each framework lists a few plain requirements, each mapped to one habit question (V2-P2; shown as Action Plan tasks).
Readiness = requirements whose habit is answered "yes" ÷ all its requirements listed here.
This is a READINESS INDICATOR from the owner's own answers, NOT a certification, an audit or legal advice:
the real laws and the standard ask for much more (written policies, evidence, contracts, an audit).
References (public): Digital Personal Data Protection Act 2023 (sections 5, 6, 8); CERT-In Directions under
section 70B(6) of the IT Act, 28 April 2022; ISO/IEC 27001:2022 Annex A control themes.
"""
DISCLAIMER = ("Readiness indicator from your own habit answers in the Action Plan, not a certification, audit or legal advice. "
              "The law and the standard ask for more (written policies, records, contracts, an audit).")

FRAMEWORKS = (
    {"key": "dpdp", "name": "DPDP Act 2023 (personal data)",
     "what": "India's Digital Personal Data Protection Act: how you collect, keep and protect customers' personal data.",
     "items": (("customer_data", "Know what personal data you hold, where it is and who can see it"),
               ("privacy_notice", "Tell people what data you collect and why, and get consent (sections 5-6)"),
               ("mfa", "Reasonable security safeguards: strong 2-step login (section 8(5))"),
               ("offline_backups", "Reasonable security safeguards: data can be restored after an attack (section 8(5))"),
               ("own_accounts", "Each person uses their own login, so access can be traced"),
               ("leavers", "People who leave lose access to personal data at once"),
               ("incident_plan", "Ready to inform the Data Protection Board and affected people of a breach (section 8(6))"))},
    {"key": "certin", "name": "CERT-In guidelines (cyber incidents)",
     "what": "CERT-In Directions of April 2022 for every organisation in India, plus its basic security advice.",
     "items": (("report_6h", "Report serious cyber incidents to CERT-In within 6 hours"),
               ("logs", "Keep computer and network logs for 180 days"),
               ("incident_plan", "Have a contact person and a plan for incidents"),
               ("patching", "Install security fixes for known weaknesses promptly"),
               ("mfa", "Use 2-step login for email and remote access"),
               ("edr", "Protect every computer against malware"))},
    {"key": "iso27001", "name": "ISO 27001 basics",
     "what": "The best-known international security standard; these are a few of its basic controls (Annex A).",
     "items": (("own_accounts", "Identity management: one login per person (A.5.16)"),
               ("leavers", "Access rights removed when people leave (A.5.18)"),
               ("admin_rights", "Limited administrator rights (A.8.2)"),
               ("mfa", "Secure authentication (A.8.5)"),
               ("edr", "Protection against malware (A.8.7)"),
               ("patching", "Management of technical weaknesses (A.8.8)"),
               ("offline_backups", "Information backup (A.8.13)"),
               ("logs", "Logging (A.8.15)"),
               ("wifi", "Network security (A.8.20)"),
               ("training", "Security awareness training (A.6.3)"),
               ("incident_plan", "Incident management planning (A.5.24)"),
               ("customer_data", "Privacy and protection of personal data (A.5.34)"))},
)


def level_words(percent):
    return "Mostly ready" if percent >= 80 else "Partly ready" if percent >= 50 else "Early stage"


def readiness(answers):
    """{"frameworks": [{key, name, what, percent, words, met: [...], missing: [...]}], "disclaimer"}."""
    result = []
    for framework in FRAMEWORKS:
        met = [text for key, text in framework["items"] if answers.get(key)]
        missing = [text for key, text in framework["items"] if not answers.get(key)]
        percent = round(100 * len(met) / len(framework["items"]))
        result.append({"key": framework["key"], "name": framework["name"], "what": framework["what"], "percent": percent,
                       "words": level_words(percent), "met": met, "missing": missing})
    return {"frameworks": result, "disclaimer": DISCLAIMER}
