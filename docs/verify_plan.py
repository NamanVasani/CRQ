"""Check documentation consistency, not implementation readiness; no network."""
import hashlib
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import unquote

from build_review import DOCS, ROOT, read_plan


class ReviewParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.tasks = []
        self.gates = []
        self.links = []
        self.meta = {}
        self.checkboxes = []
        self.external_assets = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        if 'data-task-id' in attrs:
            self.tasks.append(attrs['data-task-id'])
        if 'data-gate-id' in attrs:
            self.gates.append(attrs['data-gate-id'])
        if tag == 'a':
            self.links.append(attrs.get('href', ''))
        if tag == 'meta':
            self.meta[attrs.get('name')] = attrs.get('content')
        if tag == 'input' and attrs.get('type') == 'checkbox':
            self.checkboxes.append(attrs)
        if (tag in ('script', 'img', 'iframe') and attrs.get('src', '').startswith(('http:', 'https:'))) or (tag == 'link' and attrs.get('href', '').startswith(('http:', 'https:'))):
            self.external_assets.append(attrs)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify():
    plan, phases = read_plan()
    verification = (DOCS / 'VERIFICATION.md').read_text()
    checks = []
    def require(condition, label):
        if not condition:
            raise AssertionError(label)
        checks.append(label)

    require([p['number'] for p in phases] == list(range(1, 10)), 'Nine phases in dependency order')
    all_ids = set()
    for p in phases:
        num = p['number']
        require([t['id'] for t in p['tasks']] == [f'P{num}-T{i:02d}' for i in range(1, 11)], f'Phase {num}: ten ordered tasks')
        require([g['id'] for g in p['gates']] == [f'P{num}-G{i:02d}' for i in range(1, 4)], f'Phase {num}: three ordered gates')
        require(all(t['work'] and t['check'] and t['owner'] in ('Builder', 'You', 'You + builder') for t in p['tasks']), f'Phase {num}: task work, owner and completion evidence present')
        require(all(p[key] for key in ('outcome', 'dependencies', 'deliverables', 'reduces', 'rollback')), f'Phase {num}: outputs, dependencies, risk and rollback present')
        require('₹0' in p['cost'], f'Phase {num}: zero required service purchases')
        predecessors = re.findall(r'P\d+-G\d{2}', p['dependencies'])
        require(predecessors == ([] if num == 1 else [f'P{num-1}-G{i:02d}' for i in range(1, 4)]), f'Phase {num}: prerequisite gates resolve without forward dependency')
        all_ids.update(t['id'] for t in p['tasks'])
        all_ids.update(g['id'] for g in p['gates'])
    refs = set(re.findall(r'\bP\d+-[TG]\d{2}\b', plan + verification))
    require(refs <= all_ids, 'All Markdown task and gate references resolve')
    require(len(all_ids) == 117, '90 unique task IDs and 27 unique gate IDs')
    for prefix, total in [('R', 11), ('C', 15), ('W', 10)]:
        rows = re.findall(r'^- \*\*(' + prefix + r'\d{2}) — (.+)$', verification, re.M)
        require([row[0] for row in rows] == [f'{prefix}{i:02d}' for i in range(1, total + 1)], f'{prefix} coverage entries complete and unique')
        require(all(re.search(r'P\d+-T\d{2}', row[1]) and re.search(r'P\d+-G\d{2}', row[1]) for row in rows), f'{prefix} entries map to implementation tasks and acceptance gates')
    low, high = sum(p['low'] for p in phases), sum(p['high'] for p in phases)
    total_text = f'{low}–{high}'
    contingency_text = f'{math.ceil(low*1.2)}–{math.ceil(high*1.2)}'
    require((low, high) == (172, 264), 'Revised phase hours sum to 172–264')
    require(total_text in plan and contingency_text in plan and total_text in verification and contingency_text in verification, 'Effort and contingency totals agree across Markdown documents')
    report_path = DOCS / 'CRQ-review.html'
    report = report_path.read_text()
    parsed = ReviewParser()
    parsed.feed(report)
    require(parsed.meta.get('crq-plan-sha256') == digest(ROOT / 'COMPLETION_PLAN.md'), 'Visual review matches current plan hash')
    require(parsed.meta.get('crq-verification-sha256') == digest(DOCS / 'VERIFICATION.md'), 'Visual evidence matches current verification hash')
    require(parsed.tasks == [t['id'] for p in phases for t in p['tasks']], 'All 90 tasks rendered exactly once in order')
    require(parsed.gates == [g['id'] for p in phases for g in p['gates']], 'All 27 gates rendered exactly once in order')
    require(len(parsed.ids) == len(set(parsed.ids)), 'No duplicate HTML IDs')
    require(len(parsed.checkboxes) == 117 and all('disabled' in c for c in parsed.checkboxes), '117 read-only checklist controls')
    states = [item['done'] for p in phases for item in p['tasks'] + p['gates']]
    require(['checked' in c for c in parsed.checkboxes] == states, 'HTML completion states match canonical task/gate states')
    require(not parsed.external_assets and 'fetch(' not in report and 'new WebSocket(' not in report, 'Visual review has no external runtime assets or network client')
    for href in parsed.links:
        if href.startswith(('https://', 'http://')):
            continue
        if href.startswith('#'):
            require(unquote(href[1:]) in parsed.ids, 'HTML reference resolves: ' + href)
        else:
            require((DOCS / unquote(href.split('#')[0])).exists(), 'HTML local link resolves: ' + href)
    for path in (ROOT / 'COMPLETION_PLAN.md', DOCS / 'VERIFICATION.md', ROOT / 'ARCHITECTURE.md'):
        for href in re.findall(r'\]\(([^)]+)\)', path.read_text()):
            if not href.startswith(('http:', 'https:', '#')):
                require((path.parent / unquote(href.split('#')[0])).exists(), 'Markdown link resolves: ' + href)
    baseline = json.loads((DOCS / 'baseline-verification.json').read_text())
    require(all(digest(ROOT / name) == wanted for name, wanted in baseline['source_sha256'].items()), 'Recorded application/test source hashes unchanged')
    original = next(row['detail']['sha256'] for row in baseline['observations'] if row['check'] == 'original database preserved')
    require(digest(ROOT / 'evergreen.db') == original, 'Existing application database unchanged')
    require(baseline['summary'] == {'PASS': 5, 'ISSUE': 11, 'OBSERVED': 4, 'FAIL': 0}, 'Diagnostic counts match the findings described')
    node = shutil.which('node')
    require(node is not None, 'Node available for report JavaScript syntax validation')
    with tempfile.TemporaryDirectory(prefix='crq-plan-check-') as folder:
        for index, script in enumerate(re.findall(r'<script>(.*?)</script>', report, re.S)):
            path = Path(folder) / f'review-{index}.js'
            path.write_text(script)
            result = subprocess.run([node, '--check', str(path)], capture_output=True, text=True)
            require(result.returncode == 0, 'Report JavaScript syntax is valid: ' + result.stderr.strip())
    result = dict(status='PASS', scope='Documentation consistency only; implementation gates remain pending',
                  phases=9, tasks=90, gates=27, mapped_issues=11, clarified_requirements=15, workflows=10,
                  hours=[low, high], hours_with_contingency=[math.ceil(low*1.2), math.ceil(high*1.2)],
                  unique_checks=len(set(checks)), application_source_unchanged=True, database_unchanged=True)
    print(json.dumps(result, indent=2))
    return result


if __name__ == '__main__':
    verify()
