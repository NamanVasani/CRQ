"""Build the local review from the canonical task plan; standard library only."""
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def read_plan():
    text = (ROOT / "COMPLETION_PLAN.md").read_text()
    pattern = r"^### Phase (\d+) — (.+?) · (\d+)–(\d+) hours\n(.*?)(?=^### Phase |^## Budget and schedule)"
    phases = []
    for match in re.finditer(pattern, text, re.M | re.S):
        number, title, low, high, body = match.groups()
        tasks = []
        task_pattern = (r"^- \[([ xX])\] \*\*(P\d+-T\d{2}) · (.+?)\*\* — \*\*Owner:\*\* (.+?)\.\n"
                        r"  - \*\*Work:\*\* (.+?)\n  - \*\*Done when:\*\* (.+?)(?=\n)")
        for task in re.finditer(task_pattern, body, re.M):
            state, ident, name, owner, work, check = task.groups()
            tasks.append(dict(done=state.lower() == "x", id=ident, title=name, owner=owner, work=work, check=check))
        gates = [dict(done=state.lower() == "x", id=ident, check=check)
                 for state, ident, check in re.findall(r"^- \[([ xX])\] \*\*(P\d+-G\d{2})\*\* — (.+)$", body, re.M)]
        def field(label):
            found = re.search(r"^\*\*" + re.escape(label) + r":\*\* (.+)$", body, re.M)
            return found.group(1) if found else ""
        phases.append(dict(number=int(number), title=title, low=int(low), high=int(high), tasks=tasks, gates=gates,
                           outcome=field("Outcome"), dependencies=field("Depends on"), deliverables=field("Deliverables"),
                           cost=field("Required purchases"), reduces=field("Errors reduced"), rollback=field("If verification fails")))
    return text, phases


def inline(text, source=ROOT / "COMPLETION_PLAN.md"):
    escaped = html.escape(text)
    def link(match):
        label, href = match.groups()
        href = html.unescape(href)
        if not href.startswith(("https://", "http://", "#")):
            href = os.path.relpath(source.parent / href, DOCS)
        return '<a href="' + html.escape(href, quote=True) + '">' + label + '</a>'
    escaped = re.sub(r"\[([^]]+)\]\(([^)]+)\)", link, escaped)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    return re.sub(r"\b(P\d+-[TG]\d{2})\b", r'<a href="#\1" data-ref="\1">\1</a>', escaped)


def prose(text, source=ROOT / "COMPLETION_PLAN.md"):
    """Small safe renderer for the documentation constructs used by this report."""
    chunks = []
    for block in re.split(r"\n\s*\n", text.strip()):
        if not block:
            continue
        if block.startswith("```mermaid"):
            continue  # Rendered as the flow strip above the architecture text.
        if block.startswith("```"):
            code = block.split("\n", 1)[1].rsplit("```", 1)[0]
            chunks.append("<pre><code>" + html.escape(code.strip()) + "</code></pre>")
        elif block.startswith("- "):
            chunks.append("<ul>" + "".join("<li>" + inline(row[2:], source) + "</li>" for row in block.splitlines() if row.startswith("- ")) + "</ul>")
        elif re.match(r"^#{1,4} ", block):
            chunks.append("<h3>" + inline(block.lstrip("# "), source) + "</h3>")
        else:
            chunks.append("<p>" + inline(block.replace("\n", " "), source) + "</p>")
    return "\n".join(chunks)


def section(text, title):
    match = re.search(r"^## " + re.escape(title) + r"\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return match.group(1).strip() if match else ""


def build():
    plan, phases = read_plan()
    verification = (DOCS / "VERIFICATION.md").read_text()
    baseline = json.loads((DOCS / "baseline-verification.json").read_text())
    assert len(phases) == 9
    assert all(len(p["tasks"]) == 10 and len(p["gates"]) == 3 for p in phases)
    low, high = sum(p["low"] for p in phases), sum(p["high"] for p in phases)
    padded = (math.ceil(low * 1.2), math.ceil(high * 1.2))
    task_count = sum(len(p["tasks"]) for p in phases)
    done_count = sum(t["done"] for p in phases for t in p["tasks"])
    cards = []
    for p in phases:
        rows = []
        for t in p["tasks"]:
            rows.append(f'''<li class="check-item task" id="{t['id']}" tabindex="-1" data-task-id="{t['id']}">
<div class="check-title"><input type="checkbox" disabled {'checked' if t['done'] else ''} aria-label="{t['id']} recorded complete"><strong>{t['id']} · {html.escape(t['title'])}</strong></div>
<p class="owner">Owner: {html.escape(t['owner'])}</p><p>{inline(t['work'])}</p><p class="done"><b>Done when:</b> {inline(t['check'])}</p></li>''')
        gates = ''.join(f'''<li class="check-item gate" id="{g['id']}" tabindex="-1" data-gate-id="{g['id']}"><div class="check-title"><input type="checkbox" disabled {'checked' if g['done'] else ''} aria-label="{g['id']} recorded complete"><strong>{g['id']}</strong></div><p>{inline(g['check'])}</p></li>''' for g in p['gates'])
        cards.append(f'''<details data-phase="{p['number']}" id="phase-{p['number']}" {'open' if p['number'] == 1 else ''}>
<summary><span class="phase-number">{p['number']:02d}</span><span>{html.escape(p['title'])}<small>10 tasks · 3 gates · ₹0 required service spend</small></span><span class="hours">{p['low']}–{p['high']} h</span></summary>
<div class="phase-body"><p>{inline(p['outcome'])}</p><p class="muted"><b>Depends on:</b> {inline(p['dependencies'])}</p><p><b>Deliverables:</b> {inline(p['deliverables'])}</p>
<ol class="tasks">{''.join(rows)}</ol><h3>Acceptance gates</h3><ul class="gates">{gates}</ul>
<div class="phase-exit"><p><b>Errors addressed:</b> {inline(p['reduces'])}</p><p><b>If verification fails:</b> {inline(p['rollback'])}</p></div></div></details>''')
    issues = ''.join('<tr><td>' + html.escape(item['check']) + '</td><td>' + html.escape(json.dumps(item['detail'], ensure_ascii=False)) + '</td></tr>' for item in baseline['observations'] if item['status'] == 'ISSUE')
    workflow = section(plan, 'How to execute this plan')
    workflow_html = ''.join('<p>' + inline(re.sub(r'^\d+\. ', '', row)) + '</p>' for row in workflow.split('\n\n'))
    architecture = section(plan, 'Target architecture')
    methodology = section(plan, 'Risk methodology to implement')
    budget = section(plan, 'Budget and schedule')
    vsource = DOCS / 'VERIFICATION.md'
    mappings = prose(section(verification, 'Known-issue traceability'), vsource)
    gaps = prose(section(verification, 'Gaps made explicit in the second review'), vsource)
    coverage = prose(section(verification, 'Full-workflow coverage'), vsource)
    digest = hashlib.sha256(plan.encode()).hexdigest()
    vdigest = hashlib.sha256(verification.encode()).hexdigest()
    css = '''
:root{color-scheme:light;--ink:#193139;--muted:#52686e;--paper:#fbfcfa;--line:#d7e0dc;--accent:#16674e;--pale:#eef5f0}*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.7 system-ui,-apple-system,sans-serif}main{max-width:1120px;margin:auto;padding:36px 26px}h1{font-size:29px;line-height:1.25;margin:9px 0 16px}h2{font-size:22px;margin:26px 0 12px}h3{font-size:16px;margin:22px 0 8px}p{margin:8px 0 14px}.eyebrow,.muted,small,.owner{color:var(--muted)}.eyebrow{font-size:12px;letter-spacing:.1em;text-transform:uppercase}.budget{padding:16px 20px;border-left:3px solid var(--accent);background:var(--pale);margin:22px 0}.budget strong{color:var(--accent);font-size:19px}.budget p{margin:6px 0}.metrics{display:flex;gap:30px;flex-wrap:wrap;margin:24px 0}.metrics b{display:block;font-size:23px}.metrics span{font-size:13px;color:var(--muted)}nav{display:flex;gap:8px;flex-wrap:wrap;border-bottom:1px solid var(--line);padding-bottom:12px}button,input[type=search]{font:inherit;border:1px solid var(--line);border-radius:4px;background:transparent;color:var(--ink);padding:8px 12px}button{cursor:pointer;font-size:14px}button[aria-pressed=true]{background:var(--ink);color:white;border-color:var(--ink)}button:focus-visible,summary:focus-visible,a:focus-visible,input:focus-visible{outline:3px solid var(--accent);outline-offset:3px}[hidden]{display:none!important}.toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:18px 0}.toolbar label{font-size:13px}.toolbar input{flex:1;min-width:180px}.help{border-bottom:1px solid var(--line);padding:12px 0;margin:18px 0}.help summary{font-weight:600}details[data-phase]{border-top:1px solid var(--line)}details[data-phase]:last-of-type{border-bottom:1px solid var(--line)}summary{cursor:pointer;padding:15px 0}details[data-phase]>summary{display:flex;align-items:center;gap:14px;list-style:none}details[data-phase]>summary:before{content:'+';color:var(--accent);width:15px}details[data-phase][open]>summary:before{content:'−'}.phase-number{color:var(--muted);font-size:13px}summary small{display:block;font-size:12px;font-weight:400}summary>span:nth-last-child(2){font-weight:600}.hours{margin-left:auto;white-space:nowrap;font-size:13px;color:var(--muted)}.phase-body{padding:0 0 20px 40px}.tasks,.gates{list-style:none;padding:0}.task{padding:20px 0;border-top:1px solid var(--line)}.task p{margin:5px 0 9px}.check-title{display:flex;align-items:baseline;gap:10px}.check-title input{accent-color:var(--accent)}.owner{font-size:12px;margin-left:24px!important}.done{border-left:2px solid var(--accent);padding:6px 12px;background:var(--pale)}.gates{border-top:1px solid var(--line);border-bottom:1px solid var(--line);padding:10px 0}.gate{padding:10px 0}.gate p{margin-left:24px}.phase-exit{font-size:14px;color:var(--muted)}.flow{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:20px 0}.flow div{border:1px solid var(--line);padding:16px}.flow b{display:block}.flow span{font-size:13px;color:var(--muted)}table{border-collapse:collapse;width:100%;font-size:14px}th,td{padding:12px 10px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}td{overflow-wrap:anywhere}th{font-size:12px;text-transform:uppercase}.table-wrap{overflow:auto}a{color:var(--accent);text-underline-offset:3px}code{background:var(--pale);padding:2px 4px;font-size:.9em}pre{padding:18px;background:var(--pale);overflow:auto;font-size:12px;line-height:1.6}pre code{padding:0}li{margin:7px 0}footer{border-top:1px solid var(--line);margin-top:30px;padding-top:18px;font-size:13px;color:var(--muted)}@media(max-width:600px){main{padding:22px 16px}h1{font-size:24px}.phase-body{padding-left:8px}summary{gap:8px!important}.hours{font-size:11px}.metrics{gap:18px}.metrics b{font-size:19px}}@media print{nav,.toolbar,.help,#search-status{display:none!important}main{max-width:none;padding:0}section[hidden],details[hidden],.check-item[hidden]{display:block!important}.task,.gate{break-inside:avoid}body{font-size:11px}.budget,.done{background:white}}
'''
    script = '''
const phaseNodes=Array.from(document.querySelectorAll('[data-phase]'));
document.querySelectorAll('[data-tab]').forEach(button=>button.addEventListener('click',()=>{
  document.querySelectorAll('[data-tab]').forEach(item=>{const active=item===button;item.setAttribute('aria-pressed',String(active));document.getElementById(item.dataset.tab).hidden=!active;});
}));
const search=document.getElementById('task-search');
function filterTasks(){
  const query=search.value.trim().toLowerCase();let tasks=0,gates=0;
  phaseNodes.forEach(phase=>{
    const phaseMatch=phase.querySelector('summary').textContent.toLowerCase().includes(query);let visible=0;
    phase.querySelectorAll('.check-item').forEach(item=>{const show=!query||phaseMatch||item.textContent.toLowerCase().includes(query);item.hidden=!show;if(show){visible++;if(item.dataset.taskId)tasks++;else gates++;}});
    phase.hidden=visible===0;if(query&&visible)phase.open=true;
  });
  document.getElementById('search-status').textContent=`${tasks} tasks · ${gates} gates shown. Checkboxes reflect the Markdown plan and are read-only.`;
}
search.addEventListener('input',filterTasks);filterTasks();
document.getElementById('expand').addEventListener('click',()=>phaseNodes.forEach(item=>{if(!item.hidden)item.open=true;}));
document.getElementById('collapse').addEventListener('click',()=>phaseNodes.forEach(item=>item.open=false));
document.querySelectorAll('[data-ref]').forEach(link=>link.addEventListener('click',event=>{event.preventDefault();const target=document.getElementById(link.dataset.ref);if(!target)return;document.querySelector('[data-tab="phases"]').click();search.value='';filterTasks();target.closest('[data-phase]').open=true;target.scrollIntoView({block:'start'});target.focus({preventScroll:true});}));
let printState=[];
window.addEventListener('beforeprint',()=>{printState=Array.from(document.querySelectorAll('section, details, .check-item')).map(node=>({node,hidden:node.hidden,open:node.open}));printState.forEach(({node})=>{node.hidden=false;if(node.tagName==='DETAILS')node.open=true;});});
window.addEventListener('afterprint',()=>printState.forEach(({node,hidden,open})=>{node.hidden=hidden;if(node.tagName==='DETAILS')node.open=open;}));
'''
    page = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="crq-plan-sha256" content="{digest}"><meta name="crq-verification-sha256" content="{vdigest}">
<title>CRQ — Phase and task checklist</title><style>{css}</style></head><body><main>
<header><div class="eyebrow">CRQ · task-level review · 7 November 2026</div><h1>Your path from demo to complete local application</h1>
<p>Nine phases with ordered work, clear ownership and verifiable completion criteria. The architecture remains local at <code>127.0.0.1:8002</code>.</p>
<div class="budget"><strong>₹0 required software, API and hosting fees</strong><p>Use your existing computer and storage. Hardware, electricity, internet, development tools you choose and your time still have costs. Public always-on hosting is outside this scope.</p></div>
<div class="metrics"><div><b>{task_count} tasks</b><span>{done_count} recorded complete</span></div><div><b>27 gates</b><span>Acceptance requires evidence</span></div><div><b>{padded[0]}–{padded[1]} hours</b><span>Estimate including contingency</span></div><div><b>11 issues</b><span>Reproduced; not yet repaired</span></div></div></header>
<nav aria-label="Review sections">{''.join(f'<button type="button" data-tab="{ident}" aria-controls="{ident}" aria-pressed="{str(i==0).lower()}">{name}</button>' for i,(ident,name) in enumerate([('phases','Phases and tasks'),('architecture','Architecture'),('evidence','Evidence and coverage'),('cost','Cost and schedule')]))}</nav>
<section id="phases"><h2>Work through tasks, then close the phase gates</h2><p>All implementation work is pending. Every task has an owner, concrete work and a check. Complete a phase’s three gates before starting the next phase.</p>
<details class="help"><summary>How to use this checklist</summary>{workflow_html}</details>
<div class="toolbar"><label for="task-search">Find a task</label><input id="task-search" type="search" placeholder="Task ID, topic or owner"><button type="button" id="expand">Expand all</button><button type="button" id="collapse">Collapse all</button></div><p id="search-status" class="muted" aria-live="polite"></p>
{''.join(cards)}<p class="muted">Base estimate: {low}–{high} hours. Including roughly 20% contingency: {padded[0]}–{padded[1]} hours. Testing and protection begin early; the final phase consolidates release evidence.</p></section>
<section id="architecture" hidden><h2>One local application, explicit responsibilities</h2><div class="flow"><div><b>Browser</b><span>Local interface and saved-run views</span></div><div><b>FastAPI</b><span>Validated, protected contracts</span></div><div><b>Services and jobs</b><span>One bounded execution owner</span></div><div><b>NumPy + SQLite</b><span>Annual samples and versioned evidence</span></div></div>{prose(architecture)}<h2>Risk methodology and its limits</h2>{prose(methodology)}</section>
<section id="evidence" hidden><h2>Baseline findings and task coverage</h2><p>Rechecked against the same application source and a temporary database: three original checks pass; the same 11 issue observations remain. The original database is unchanged.</p><div class="table-wrap"><table><thead><tr><th>Diagnostic case</th><th>Observed result</th></tr></thead><tbody>{issues}</tbody></table></div>
<h2>Each known issue has a repair and a gate</h2>{mappings}<h2>What the second review added</h2>{gaps}<h2>Whole-workflow coverage</h2>{coverage}
<p class="muted">These mappings verify plan coverage, not future implementation. No live API availability, clean install, migration, application browser behavior or performance claim has been certified by this review.</p><p><a href="VERIFICATION.md">Verification record</a> · <a href="baseline-verification.json">Baseline evidence</a> · <a href="verify_baseline.py">Reproduce baseline probes</a></p></section>
<section id="cost" hidden><h2>Required purchases and realistic effort</h2>{prose(budget)}</section>
<footer><a href="../COMPLETION_PLAN.md">Authoritative phase/task plan</a> · <a href="VERIFICATION.md">Evidence and limitations</a><p>Generated from the two Markdown documents. All runtime assets are embedded and no network requests are made. A plan cannot guarantee zero defects or perfectly accurate future financial losses.</p></footer>
</main><script>{script}</script></body></html>'''
    (DOCS / 'CRQ-review.html').write_text(page)
    print(f'Built CRQ-review.html: {len(phases)} phases, {task_count} tasks, 27 gates, {low}–{high} base hours.')


if __name__ == '__main__':
    build()
