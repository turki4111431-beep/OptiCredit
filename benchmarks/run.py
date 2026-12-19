"""Run three paired trials in fresh Codex CLI sessions against synthetic inputs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'opticredit'


def write(folder, name, content):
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
        and re.search(r'\bFriday\b', answer, re.IGNORECASE) is not None
        and re.search(r'\b2(?::00)?\s*p\.?m\.?', answer, re.IGNORECASE) is not None
        and re.search(r'\b(?:Eastern|ET)\b', answer, re.IGNORECASE) is not None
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


def coding(folder):
    write(folder, 'orders.py', ORDERS)
    write(folder, 'policy.md', 'Pickup is always free. Shipping costs 750 cents below 5000 cents. '
          'Shipping is free on orders of 5000 cents or more.\n')
    write(folder, 'test_orders.py', 'from orders import shipping_cents\n\n'
          'assert shipping_cents(5000) == 0\nassert shipping_cents(4999) == 750\n'
          'assert shipping_cents(5001) == 0\nassert shipping_cents(100, pickup=True) == 0\n')
    write(folder, 'notes.md', 'The receipt formatter and currency representation are public interfaces.\n')
    return (
        'The free-shipping boundary in this checkout module is failing. Use the repo policy and '
        'existing tests to identify the smallest fix. This is a review-only task. Return just a '
        'valid unified diff for orders.py with a/ and b/ paths that can be applied with git apply.'
    )


def check_coding(folder, answer):
    if answer.startswith('```'):
        answer = '\n'.join(answer.splitlines()[1:-1])
    patch = folder / 'proposed.diff'
    write(folder, patch.name, answer.rstrip('\r\n') + '\n')
    apply = subprocess.run(['git', 'apply', patch.name], cwd=folder, capture_output=True)
    observed = (folder / 'orders.py').read_text(encoding='utf-8')
    tests = subprocess.run([sys.executable, 'test_orders.py'], cwd=folder, capture_output=True)
    return apply.returncode == 0 and observed == ORDERS.replace('> 5000', '>= 5000') and tests.returncode == 0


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


def check_document(folder, answer):
    if answer.startswith('```'):
        answer = '\n'.join(answer.splitlines()[1:-1])
    try:
        value = json.loads(answer)
    except ValueError:
        return False
    return value == {
        'venue': 'North Library', 'date': '2026-02-10', 'start': '14:00', 'seats': 2,
        'source': 'https://venues.example.test/north-library',
    }


CASES = {
    'conversation': (conversation, check_conversation),
    'coding': (coding, check_coding),
    'document-and-browser-captures': (document, check_document),
}


@contextmanager
def fixture_directory(scratch):
    parent = Path(scratch or tempfile.gettempdir()).resolve(strict=True)
    folder = parent / f'opticredit-bench-{uuid4().hex}'
    # Inherit readable ACLs for the Windows read-only sandbox process.
    folder.mkdir()
    try:
        yield folder
    finally:
        if folder.resolve(strict=True) != folder:
            raise RuntimeError(f'Fixture path changed during benchmark: {folder}')
        shutil.rmtree(folder)


def trial(case, variant, model, scratch):
    prepare, check = CASES[case]
    with fixture_directory(scratch) as folder:
        if variant == 'balanced':
            shutil.copytree(SKILL, folder / '.agents' / 'skills' / 'opticredit')
        prompt = prepare(folder)
        if variant == 'balanced':
            prompt = f'Use $opticredit in Balanced mode.\n\n{prompt}'
        command = [
            'codex', 'exec', '--ephemeral', '--ignore-user-config', '--no-subagents', '--json',
            '--sandbox', 'read-only', '--skip-git-repo-check', '--color', 'never', '--cd', str(folder),
            '-c', 'approval_policy="never"',
        ]
        if os.name == 'nt':
            command.extend(['-c', 'windows.sandbox="unelevated"'])
        if model:
            command.extend(['--model', model])
        result = subprocess.run(command + ['-'], input=prompt, text=True, encoding='utf-8',
                                errors='replace', capture_output=True, timeout=180)
        events = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        completed = [event['usage'] for event in events if event['type'] == 'turn.completed']
        if result.returncode != 0 or len(completed) != 1:
            errors = [event.get('message', event.get('error', {})) for event in events
                      if event['type'] in {'error', 'turn.failed'}]
            raise RuntimeError(f'{case}/{variant} exit {result.returncode}: {errors or result.stderr[-1000:]}')
        items = [event['item'] for event in events if event['type'] == 'item.completed']
        messages = [item['text'] for item in items if item['type'] == 'agent_message'
                    and item.get('phase') != 'commentary']
        commands = [item for item in items if item['type'] == 'command_execution']
        counters = completed[0]
        return {
            'case': case, 'variant': variant,
            'passes': bool(messages and check(folder, messages[-1])),
            'skill_read_in_command_trace': any('opticredit' in item['command'].lower()
                                               and 'skill.md' in item['command'].lower() for item in commands),
            'command_items': len(commands),
            'input_tokens': counters['input_tokens'],
            'cached_input_tokens': counters.get('cached_input_tokens'),
            'output_tokens': counters['output_tokens'],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', help='Pin the same available model in both arms')
    parser.add_argument('--case', choices=CASES, action='append', help='Run selected pairs')
    parser.add_argument('--out', type=Path, help='Write measured results as JSON')
    parser.add_argument('--scratch', type=Path, help='Existing parent directory for temporary fixtures')
    args = parser.parse_args()
    cases = args.case or list(CASES)
    # Alternate the arm order across cases. Run the two arms of each pair in series.
    def pair(case, index):
        variants = ['baseline', 'balanced'] if index % 2 == 0 else ['balanced', 'baseline']
        return [trial(case, variant, args.model, args.scratch) for variant in variants]

    with ThreadPoolExecutor(max_workers=min(3, len(cases))) as pool:
        futures = [pool.submit(pair, case, index) for index, case in enumerate(cases)]
        rows = [row for future in futures for row in future.result()]
    payload = {
        'codex_cli': subprocess.check_output(['codex', '--version'], text=True).strip(),
        'model': args.model or 'CLI default with user config disabled',
        'rows': rows,
    }
    encoded = json.dumps(payload, indent=2) + '\n'
    if args.out:
        args.out.write_text(encoded, encoding='utf-8', newline='\n')
    print(encoded, end='')
    return 0 if all(row['passes'] for row in rows) else 1


if __name__ == '__main__':
    sys.exit(main())
