"""S8-T5: make the 10 review samples per language (English, Hindi, Gujarati) for a native speaker.

Uses ONLY the fictional demo company, on a TEMPORARY database, with the real public threat data and the
LOCAL AI (Ollama). Per language: the 5 demo weaknesses explained by the local AI (numbers checked) and
by the fixed template = 10 samples. Writes a Markdown table with an empty "acceptable?" column.

    DATABASE_URL=sqlite:////tmp/crq-samples.db .venv/bin/python docs/build_language_samples.py out.md
It refuses to run on the real evergreen.db.
"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if "evergreen.db" in os.getenv("DATABASE_URL", "evergreen.db"):
    sys.exit("Set DATABASE_URL to a temporary database: this script never touches evergreen.db")

from app.ai import explainer, ollama  # noqa: E402
from app.db.seed import seed_assets  # noqa: E402
from app.services import assessment  # noqa: E402


def main(out):
    seed_assets()
    problems = assessment.refresh_risk()
    data = assessment.dashboard_payload(1)
    pairs = [(a["id"], a["name"], c["cve_id"]) for a in data["assets"] for c in a["cves"]][:5]
    lines = [f"Model: `{ollama.model()}` (local) · threat data problems: {problems or 'none'}", ""]
    for language in explainer.LANGUAGES:
        lines += [f"### {explainer.LANGUAGE_NAMES[language]}", "",
                  "| # | Weakness | Written by | Text | Acceptable? (yes / no) | Notes |", "|---|---|---|---|---|---|"]
        number = 0
        for asset_id, name, cve in pairs:
            start = time.time()
            said = explainer.explain(1, asset_id, cve, language)
            seconds = time.time() - start
            built = explainer.build_facts(1, asset_id, cve, data)
            template = explainer.template_text(built["facts"], built["label"], language)
            by = (f"local AI ({seconds:.0f} s)" if said["source"] == "ai" else f"template: {said['note']}")
            for writer, text in (("AI" if said["source"] == "ai" else "(AI not used) " + by, said["text"]), ("template", template)):
                number += 1
                lines.append(f"| {number} | {cve} · {name} | {writer if writer != 'AI' else by} | {text.replace('|', '/')} | | |")
            print(language, cve, said["source"], f"{seconds:.0f}s", said["note"] or "", flush=True)
        lines.append("")
    Path(out).write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
