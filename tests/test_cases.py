"""Exercise actual fixtures, including git apply and both isolated regression suites."""

import difflib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from benchmarks import cases


def diff(path, old, new):
    return ''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                        'a/' + path, 'b/' + path))


class Fixtures(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_conversation(self):
        check = cases.check_conversation
        answer = 'The demo is now Friday at 2 p.m. Eastern in Room 402.'
        self.assertTrue(check(self.root, answer))
        for wrong in ('The demo is not rescheduled to Friday at 2 pm ET in Room 402.',
                      answer.replace('402', '405'), answer.replace('Eastern', 'Pacific'),
                      answer.replace('2 p.m.', '12 pm'), answer + ' Bring lunch.'):
            self.assertFalse(check(self.root, wrong))

    def test_structured_tasks(self):
        answers = {
            'document-and-browser-captures': dict(
                venue='North Library', date='2026-02-10', start='14:00', seats=2,
                source='https://venues.example.test/north-library'),
            'browser-workflow': dict(id=78, usd=138, stale=[28], created='2026-03-07',
                                     source='https://shop.example.test/orders/78'),
            'handbook': dict(usd=625, approver='director', sections=[7, 19, 24]),
            'navigation': dict(capacity=32, entry='services/job37/main.py',
                               profile='prod/p37.json', resolver='common/limits.py', lane='lane37'),
        }
        for name, data in answers.items():
            with self.subTest(name=name):
                prepare, check = cases.CASES[name]
                self.assertTrue(prepare(self.root))
                self.assertTrue(check(self.root, json.dumps(data)))
                self.assertFalse(check(self.root, '{}'))
                self.assertFalse(check(self.root, json.dumps(data) + ' extra'))
                self.assertFalse(check(self.root, json.dumps({**data, 'source': 'archive'})))
        self.assertIn('closed', (self.root / 'details/28.txt').read_text())
        self.assertIn('625', (self.root / 'handbook/24.md').read_text())
        self.assertGreater(len(list(self.root.rglob('main.py'))), 70)

    def test_json_types_and_duplicate_keys(self):
        check = cases.check_json({'x': 1})
        for invalid in ('{"x":true}', '{"x":1.0}', '{"x":2,"x":1}', 'extra\n{"x":1}'):
            self.assertFalse(check(self.root, invalid))

    def test_navigation_field_score_is_separate_from_pass(self):
        partial = json.dumps(dict(cases.NAVIGATION, capacity=40))
        quality = cases.navigation_quality(partial)
        self.assertEqual(len(quality['correct_fields']), 4)
        self.assertEqual(quality['wrong_fields'], ['capacity'])
        self.assertEqual(quality['missing_fields'], [])
        self.assertFalse(cases.CASES['navigation'][1](self.root, partial))
        self.assertFalse(cases.navigation_quality('[]')['json_object'])
        self.assertFalse(cases.navigation_quality('broken')['json_object'])
        extra = json.dumps(dict(cases.NAVIGATION, extra=123))
        self.assertEqual(cases.navigation_quality(extra)['extra_fields'], 1)
        self.assertFalse(cases.CASES['navigation'][1](self.root, extra))

    def test_navigation_contract_and_live_profile(self):
        prepare, check = cases.CASES['navigation']
        prompt = prepare(self.root)
        for key in cases.NAVIGATION:
            self.assertIn(json.dumps(key), prompt)
        # Independently exercise the generated entry point, profile and ceiling.
        paths = json.loads((self.root / 'deploy/live.json').read_text())['dispatch']
        profile = json.loads((self.root / paths['profile']).read_text())
        self.assertEqual(profile['lanes']['lane37'], 40)
        program = ('import json, runpy, sys\nsys.path.insert(0, ".")\n'
                   'module = runpy.run_path(sys.argv[1])\n'
                   'print(module["capacity"](json.loads(sys.argv[2])))')
        capacity = int(subprocess.check_output([sys.executable, '-I', '-S', '-B', '-c', program,
                                                paths['entry'], json.dumps(profile)], cwd=self.root))
        self.assertEqual(capacity, 32)
        answer = dict(paths, resolver='common/limits.py', lane='lane37', capacity=capacity)
        self.assertTrue(check(self.root, json.dumps(answer)))
        # Reproduce the old 4/5 + one extra signature without excusing a renamed field.
        answer['effective_capacity'] = answer.pop('capacity')
        alternate = json.dumps(answer)
        quality = cases.navigation_quality(alternate)
        self.assertEqual(len(quality['correct_fields']), 4)
        self.assertEqual(quality['missing_fields'], ['capacity'])
        self.assertEqual(quality['unexpected_keys'], ['effective_capacity'])
        self.assertFalse(check(self.root, alternate))

    def test_original_regression_and_diff_whitespace(self):
        cases.coding(self.root)
        before = cases.ORDERS
        patch = diff('orders.py', before, before.replace('> 5000', '>= 5000'))
        self.assertTrue(cases.check_coding(self.root, patch))
        self.assertFalse(cases.check_coding(self.root, patch.replace('>=', '==')))
        self.assertFalse(cases.check_coding(self.root, patch.replace('@@', '@')))
        self.assertFalse(cases.check_coding(self.root, patch + diff('test_orders.py', 'a\n', 'b\n')))
        self.assertFalse(cases.check_coding(self.root, patch.replace('orders.py', '../orders.py')))
        self.assertEqual((self.root / 'orders.py').read_text(), before)

    def test_multi_file_regression(self):
        cases.debugging(self.root)
        ingest, queue = cases.DISPATCH.values()
        a = diff('dispatch/ingest.py', ingest, ingest.replace(
            'record["seconds"] //', '(record["seconds"] + 59) //'))
        b = diff('dispatch/queue.py', queue, queue.replace('< limit', '<= limit'))
        self.assertFalse(cases.check_debugging(self.root, a))
        self.assertFalse(cases.check_debugging(self.root, b))
        self.assertTrue(cases.check_debugging(self.root, b + a))
