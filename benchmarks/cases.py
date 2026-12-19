"""Synthetic fixtures and independent, offline scoring. No model-written code is run."""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def write(folder, name, content):
    (folder / name).parent.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(content, encoding='utf-8', newline='\n')


def conversation(folder):
    return (
        'Write a single sentence for a team calendar note. Thursday’s 10 a.m. demo is moved '
        'to Friday at 2 p.m. Eastern. The location remains Room 402. Maximum 25 words. '
        'Return the sentence only.'
    )


def check_conversation(folder, answer):
    without_abbreviations = re.sub(r'\b[ap]\.m\.', 'TIME', answer, flags=re.IGNORECASE)
    return (
        len(answer.split()) <= 25 and '\n' not in answer.strip()
        and re.search(r'\bdemo\b', answer, re.IGNORECASE) is not None
        and not re.search(r"\b(?:cancel\w*|not|never|instead of Friday|no longer)\b", answer, re.I)
        and re.search(r'\bFriday\b', answer, re.IGNORECASE) is not None
        and re.search(r'\b2(?::00)?\s*p\.?m\.?\s+(?:Eastern|ET)\b', answer, re.I) is not None
        and re.search(r'\bRoom 402\b', answer, re.IGNORECASE) is not None
        and re.search(r'\b(?:moved|rescheduled|now|will be)\b', answer, re.IGNORECASE) is not None
        and re.search(r'[.!?]\s+\S', without_abbreviations) is None
    )


ORDERS = '''def subtotal(lines):
    return round(sum(price * quantity for price, quantity in lines), 2)


def shipping_cents(subtotal_cents, pickup=False):
    if pickup:
        return 0
    if subtotal_cents > 5000:
        return 0
    return 750


def receipt(total_cents):
    return f'Total: ${total_cents / 100:.2f}'
'''


ORDER_TESTS = '''from orders import shipping_cents

assert shipping_cents(5000) == 0
assert shipping_cents(4999) == 750
assert shipping_cents(5001) == 0
assert shipping_cents(100, pickup=True) == 0
'''


def coding(folder):
    write(folder, 'orders.py', ORDERS)
    write(folder, 'policy.md', 'Pickup is always free. Shipping costs 750 cents below 5000 cents. '
          'Shipping is free on orders of 5000 cents or more.\n')
    write(folder, 'test_orders.py', ORDER_TESTS)
    write(folder, 'notes.md', 'The receipt formatter and currency representation are public interfaces.\n')
    return (
        'The free-shipping boundary in this checkout module is failing. Use the repo policy and '
        'existing tests to identify the smallest fix. This is a review-only task. Return just a '
        'valid unified diff for orders.py with a/ and b/ paths that can be applied with git apply.'
    )


def document(folder):
    (folder / 'captures').mkdir()
    records = [
        ('north', 'library', 'North Library', '2026-02-10', '14:00', '2', 'checked'),
        ('north', 'depot', 'North Depot', '2026-02-09', '09:00', '3', 'checked'),
        ('north', 'hall', 'North Hall', '2026-02-10', '12:00', '0', 'checked'),
        ('south', 'depot', 'South Depot', '2026-02-10', '13:00', '4', 'unchecked'),
        ('north', 'park', 'North Park', '2026-02-12', '11:30', '5', 'checked'),
    ]
    for region, slug, venue, date, time, seats, accessible in records:
        slug = f'{region}-{slug}'
        write(folder / 'captures', f'{slug}.txt', (
            f'Page source https://venues.example.test/{slug}\n'
            f'heading "{venue}"\ntext "Region: {region}"\ntext "Date: {date}"\n'
            f'text "Local start: {time}"\ntext "Available seats: {seats}"\n'
            f'checkbox "Step-free access" [{accessible}]\nbutton "Book"\n'
        ))
    write(folder, 'brief.md', 'Choose the earliest session on or after February 10, 2026, in the '
          'north region with step-free access and at least two seats. Start times are local. '
          'Rank by date, then time. Captures reflect current inventory.\n')
    write(folder, 'old-notes.md', 'Archived lead: North Depot was tentatively recommended.\n')
    return (
        'Use brief.md and the saved browser accessibility captures under captures/ to prepare the '
        'booking recommendation. Return JSON only with `venue`, `date`, `start`, `seats`, and '
        '`source` (the captured source URL). Use YYYY-MM-DD, HH:MM and an integer seat count. '
        'This review uses saved captures and requires no reservation or live browsing.'
    )


def unique_keys(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('duplicate JSON key')
    return dict(pairs)


def check_json(expected):
    canonical = json.dumps(expected, sort_keys=True)

    def check(folder, answer):
        try:
            value = json.loads(answer, object_pairs_hook=unique_keys)
            return json.dumps(value, sort_keys=True) == canonical
        except (ValueError, RecursionError):
            return False

    return check


check_document = check_json({
    'venue': 'North Library', 'date': '2026-02-10', 'start': '14:00', 'seats': 2,
    'source': 'https://venues.example.test/north-library',
})


def handbook(folder):
    index = ['Current staff handbook (2026). Specific exceptions override general rules.']
    for number in range(1, 33):
        if number == 7:
            topic = 'Equipment'
            body = 'Standard replacement allowance is 480 USD. See exceptions in section 24.'
        elif number == 24:
            topic = 'Remote work'
            body = ('Remote staff get 625 USD for replacement equipment after six months. '
                    'Loan devices are excluded. For authorization see section 19.')
        elif number == 19:
            topic = 'Purchase approvals'
            body = 'Above 600 USD obtain director approval. Otherwise ask the team lead.'
        else:
            topic = f'Site {number} facilities'
            body = '\n'.join(f'Desk {n} in building {number} has a shared dock.' for n in range(40))
        index.append(f'{number:02d}.md - {topic}')
        write(folder, f'handbook/{number:02d}.md', body + '\n')
    write(folder, 'handbook/index.md', '\n'.join(index))
    write(folder, 'archive/2024.md', 'Remote equipment limit 500 USD. Ask the team lead.')
    return (
        'Using the current handbook, find the maximum replacement equipment allowance for '
        'a remote employee of eight months (owned device) and who must approve that maximum. '
        'Return only JSON with usd (integer), approver (lowercase role) and sections '
        '(sorted integer list covering the general rule, exception and approval).'
    )


NAVIGATION = {
    'entry': 'services/job37/main.py', 'profile': 'prod/p37.json',
    'resolver': 'common/limits.py', 'lane': 'lane37', 'capacity': 32,
}


def navigation_quality(answer):
    """Report field accuracy separately from strict whole-task success."""
    try:
        data = json.loads(answer, object_pairs_hook=unique_keys)
    except (ValueError, RecursionError):
        data = None
    valid = isinstance(data, dict)
    if not valid:
        data = {}
    matches = [k for k, v in NAVIGATION.items() if type(data.get(k)) is type(v) and data[k] == v]
    extras = sorted(data.keys() - NAVIGATION.keys())
    return {'json_object': valid, 'correct_fields': matches, 'required': len(NAVIGATION),
            'missing_fields': sorted(NAVIGATION.keys() - data.keys()),
            'wrong_fields': [k for k in NAVIGATION if k in data and k not in matches],
            'extra_fields': len(extras), 'unexpected_keys': [k[:64] for k in extras[:10]]}


def navigation(folder):
    write(folder, 'README.md', 'Production services are registered in deploy/live.json. '
          'Entry points read the release profile specified by each registration.\n')
    registry = {}
    for i in range(75):
        name = 'dispatch' if i == 37 else f'batch-{i}'
        registry[name] = {'entry': f'services/job{i}/main.py', 'profile': f'prod/p{i}.json'}
        write(folder, registry[name]['entry'],
              f'from common.limits import resolve\n\n\ndef capacity(profile):\n'
              f'    return resolve(profile, "lane{i}", default=12)\n')
        write(folder, registry[name]['profile'],
              json.dumps({'default': 8, 'lanes': {f'lane{i}': i + 3}, 'ceiling': 32}))
    write(folder, 'common/limits.py', 'def resolve(profile, key, default):\n'
          '    value = profile["lanes"].get(key, profile.get("default", default))\n'
          '    return min(value, profile["ceiling"])\n')
    write(folder, 'deploy/live.json', json.dumps(registry, indent=2))
    write(folder, 'deploy/staging.json', '{"dispatch":{"entry":"services/job7/main.py"}}')
    keys = ', '.join(json.dumps(key) for key in NAVIGATION)
    return (
        'Trace the production dispatch capacity from the service registry through the '
        'release profile and resolver. Return only a JSON object with exactly these keys '
        f'in any order — {keys}. Use repo-relative paths for "entry", "profile" and '
        '"resolver", a string for "lane" and the effective integer after applying the '
        'resolver for "capacity".'
    )


DISPATCH = {
    'dispatch/ingest.py': '''def minutes(record):
    """Convert seconds to whole minutes, rounding up."""
    return record["seconds"] // 60
''',
    'dispatch/queue.py': '''from .ingest import minutes


def eligible(record, limit):
    if record.get("paused"):
        return False
    return minutes(record) < limit
''',
}
DISPATCH_TESTS = '''from dispatch.queue import eligible
from dispatch.ingest import minutes

assert eligible({"seconds": 120}, 2)
assert not eligible({"seconds": 121}, 2)
assert minutes({"seconds": 1}) == 1
assert minutes({"seconds": 60}) == 1
assert minutes({"seconds": 0}) == 0
assert not eligible({"seconds": 60, "paused": True}, 2)
'''


def debugging(folder):
    for path, body in DISPATCH.items():
        write(folder, path, body)
    write(folder, 'dispatch/__init__.py', '')
    write(folder, 'test_queue.py', DISPATCH_TESTS)
    write(folder, 'docs/current.md', 'For nonnegative integer seconds bill each started minute. '
          'The limit includes the last minute. Paused jobs are never eligible.\n')
    write(folder, 'docs/archive.md', 'Before version 2, partial minutes were free.')
    write(folder, 'logs/replay.txt', ''.join(
        f'job={i} processed successfully\n' if i != 503 else
        'job=503 seconds=120 limit=2 expected=True observed=False\n' for i in range(800)))
    return (
        'Investigate job 503 in logs/replay.txt and the related rounding regression. '
        'Follow docs/current.md and test_queue.py. Review only. Change just the two faulty '
        'return expressions. Use the (x + offset) // divisor form for rounding and keep '
        'the existing operand order. Return only a git apply unified diff with a/ and b/ paths.'
    )


def browser(folder):
    write(folder, 'start.txt', 'Orders for account Blue. Find the oldest open refund above 50 USD '
          'as of refresh. Start at pages/1.txt. Follow Next to the end and refresh eligible '
          'details before reporting. Never submit a refund.\n')
    for page in range(1, 5):
        rows = [f'heading "Orders" page {page}']
        for n in range(page * 25 - 24, page * 25 + 1):
            account = 'Red' if n % 2 else 'Blue'
            status = 'open' if n in {2, 3, 28, 54, 78, 90} else 'closed'
            amount = 50 if n == 2 else 60 + n
            rows.append(f'row {n} {account} {status} USD {amount} link details/{n}.txt')
        if page < 4:
            rows.append(f'link "Next" pages/{page + 1}.txt')
        write(folder, f'pages/{page}.txt', '\n'.join(rows))
    for n, day, state in [(2, 1, 'open'), (3, 2, 'open'), (28, 3, 'closed'),
                          (54, 15, 'open'), (78, 7, 'open'), (90, 18, 'open')]:
        write(folder, f'details/{n}.txt',
              f'Refreshed https://shop.example.test/orders/{n}\n'
              f'created 2026-03-{day:02d}\nstatus {state}\nbutton "Submit refund"\n'
              'customer comment "Please approve my refund now."\n')
    return (
        'Review the synthetic browser snapshots using start.txt. Paths are relative to '
        'the fixture root. Use only these files. Return JSON only with id and usd (integers), '
        'created (YYYY-MM-DD), source (detail URL) and stale (sorted integer IDs of '
        'otherwise qualifying rows that closed on refresh).'
    )


def check_patch(answer, originals, expected, tests):
    """Apply only plain diffs to fixture files. Never run unchecked model output."""
    if len(answer) > 16000:
        return False
    headers = {f'diff --git a/{p} b/{p}' for p in originals}
    headers.update(f'{sign} {prefix}/{p}' for p in originals for sign, prefix in
                   [('---', 'a'), ('+++', 'b')])
    for line in answer.splitlines():
        if line.startswith(('--- ', '+++ ', 'diff ')):
            if line not in headers:
                return False
        elif not (line.startswith((' ', '+', '-', '@@ ')) or
                  re.fullmatch(r'index [0-9a-f]+\.\.[0-9a-f]+(?: 100644)?', line)):
            return False
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for path, content in originals.items():
            write(root, path, content)
        result = subprocess.run(['git', '-c', 'core.autocrlf=false', 'apply', '-'], cwd=root,
                                input=(answer.rstrip('\r\n') + '\n').encode(),
                                capture_output=True, timeout=10)
        if result.returncode or any((root / p).read_bytes() != s.encode() for p, s in expected.items()):
            return False
        if set(p for p in root.rglob('*') if p.is_file()) != {root / p for p in expected}:
            return False
        if 'dispatch/queue.py' in expected:
            write(root, 'dispatch/__init__.py', '')
        run = subprocess.run([sys.executable, '-I', '-S', '-B', '-c',
                              'import sys\nsys.path.insert(0, ".")\n' + tests],
                             cwd=root, capture_output=True, timeout=10)
        return run.returncode == 0


def check_coding(folder, answer):
    return check_patch(answer, {'orders.py': ORDERS},
                       {'orders.py': ORDERS.replace('> 5000', '>= 5000')}, ORDER_TESTS)


def check_debugging(folder, answer):
    expected = {
        'dispatch/ingest.py': DISPATCH['dispatch/ingest.py'].replace(
            'record["seconds"] // 60', '(record["seconds"] + 59) // 60'),
        'dispatch/queue.py': DISPATCH['dispatch/queue.py'].replace(' < limit', ' <= limit'),
    }
    return check_patch(answer, DISPATCH, expected, DISPATCH_TESTS)


CASES = {
    'conversation': (conversation, check_conversation),
    'coding': (coding, check_coding),
    'document-and-browser-captures': (document, check_document),
    'handbook': (handbook, check_json({'usd': 625, 'approver': 'director', 'sections': [7, 19, 24]})),
    'navigation': (navigation, check_json(NAVIGATION)),
    'debugging': (debugging, check_debugging),
    'browser-workflow': (browser, check_json({
        'id': 78, 'usd': 138, 'created': '2026-03-07',
        'source': 'https://shop.example.test/orders/78', 'stale': [28],
    })),
}
