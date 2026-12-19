from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from benchmarks import run


def result(passed=True):
    return dict(passes=passed, completed=True, status='pass' if passed else 'check_failed',
                total_tokens=23, observed_tokens=23)


def cli_output():
    answer = 'The demo is now Friday at 2 p.m. Eastern in Room 402.'
    return (json.dumps(dict(type='item.completed', item=dict(type='agent_message', text=answer)))
            + '\n' + json.dumps(dict(type='turn.completed',
                                     usage=dict(input_tokens=20, output_tokens=3)))).encode()


class Runner(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.out = self.folder / 'attempts.json'
        self.args = ['--live', '--model', 'test-model', '--out', str(self.out),
                     '--scratch', str(self.folder)]

    def launch(self, *extra):
        with patch.object(run.subprocess, 'check_output', return_value='test version'), \
                redirect_stdout(io.StringIO()):
            code = run.main(self.args + list(extra))
        return code, json.loads(self.out.read_text())

    def test_no_implicit_usage_or_writes(self):
        with patch.object(run.subprocess, 'run') as process, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(run.main(['--out', str(self.out), '--case', 'all', '--mode', 'all',
                                       '--trials', '2']), 0)
        self.assertFalse(self.out.exists())
        process.assert_not_called()
        plan = json.loads(out.getvalue())
        self.assertEqual(plan['initial_attempts'], len(run.CASES) * 8)
        self.assertEqual(plan['attempt_limit'], 2)

    def test_reject_invalid_options(self):
        for bad in (['--live'], ['--live', '--dry-run'], ['--resume'], ['--accept-unknown'],
                    ['--timeout', '0'], ['--retries', '-1'], ['--max-trials', '0'],
                    ['--concurrency', '-2'], ['--max-tokens', '0'], ['--trials', '0']):
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                run.arguments(bad)

    def test_reproducible_rotation(self):
        blocks = run.make_plan(['coding'], run.MODES, 4, 12)
        self.assertEqual(blocks, run.make_plan(['coding'], run.MODES, 4, 12))
        for i in range(4):
            self.assertEqual({b['order'][i] for b in blocks}, {'baseline', *run.MODES})

    def test_real_runner_with_fake_jsonl(self):
        def fake_cli(cmd, *, cwd, input, **kwargs):
            self.assertEqual(json.loads(self.out.read_text())['rows'][-1]['status'], 'running')
            self.assertIn('test-model', cmd)
            self.assertIn('model_reasoning_effort="low"', cmd)
            self.assertIn('read-only', cmd)
            self.assertIn('--no-subagents', cmd)
            self.assertIn('--ignore-user-config', cmd)
            installed = cwd / '.agents/skills/opticredit/SKILL.md'
            self.assertEqual(installed.exists(), input.startswith(b'Use $opticredit'))
            if installed.exists():
                self.assertEqual(installed.read_text(), run.SKILL_TEXT)
            self.assertEqual(kwargs['timeout'], 15)
            return subprocess.CompletedProcess(cmd, 0, cli_output(), b'')

        with patch.object(run.subprocess, 'run', side_effect=fake_cli) as calls:
            code, report = self.launch('--mode', 'all', '--max-trials', '4', '--timeout', '15',
                                       '--reasoning', 'low')
        self.assertEqual(calls.call_count, 4)
        self.assertEqual(code, 0)
        self.assertEqual(report['stop_reason'], 'complete')
        self.assertEqual(report['summary']['arms']['ultra']['tokens_per_success'], 23)
        self.assertEqual(list(self.folder.iterdir()), [self.out])

    def test_inline_is_separate(self):
        with patch.object(run.subprocess, 'run', return_value=subprocess.CompletedProcess(
                [], 0, cli_output(), b'')) as cli:
            _, report = self.launch('--delivery', 'inline')
        inputs = [c.kwargs['input'].decode() for c in cli.call_args_list]
        self.assertEqual(sum(run.SKILL_TEXT in prompt for prompt in inputs), 1)
        self.assertEqual(report['summary']['arms']['balanced']['activation'], {'inline_supplied': 1})

    def test_timeout_keeps_observable_cost(self):
        timeout = subprocess.TimeoutExpired('codex', 1, output=cli_output())
        with patch.object(run.subprocess, 'run', side_effect=timeout):
            code, report = self.launch()
        self.assertEqual(code, 1)
        self.assertEqual(len(report['rows']), 1)
        self.assertEqual(report['rows'][0]['status'], 'timeout')
        self.assertEqual(report['rows'][0]['observed_tokens'], 23)
        self.assertFalse(report['rows'][0]['passes'])

    def test_caps_and_resume(self):
        with patch.object(run, 'trial', return_value=result()) as mock:
            code, report = self.launch('--max-tokens', '20')
            self.assertEqual((code, report['stop_reason']), (1, 'max_tokens'))
            self.assertEqual(mock.call_count, 1)
            with self.assertRaises(FileExistsError):
                self.launch()
            with self.assertRaises(ValueError):
                self.launch('--resume', '--reasoning', 'high')
            code, report = self.launch('--resume', '--max-trials', '1')
            self.assertEqual(report['stop_reason'], 'max_trials')
            self.assertEqual(mock.call_count, 1)
            code, report = self.launch('--resume')
            self.assertEqual(code, 0)
            self.assertEqual(mock.call_count, 2)
            self.launch('--resume')
            self.assertEqual(mock.call_count, 2)

    def test_hard_limit_across_workers(self):
        with patch.object(run, 'trial', return_value=result()) as mock:
            code, report = self.launch('--case', 'all', '--mode', 'all', '--concurrency', '3',
                                       '--max-trials', '5')
        self.assertEqual((code, mock.call_count, len(report['rows'])), (1, 5, 5))

    def test_failed_checks_retained_after_recovery(self):
        with patch.object(run, 'trial', side_effect=[result(False), result(), result()]):
            code, report = self.launch('--retries', '1', '--max-trials', '3')
        self.assertEqual(code, 1)
        self.assertEqual([r['attempt'] for r in report['rows']], [1, 2, 1])
        self.assertEqual(report['rows'][0]['status'], 'check_failed')

    def test_interrupted_attempt_never_silently_retried(self):
        with patch.object(run, 'trial', side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            self.launch()
        with patch.object(run, 'trial', return_value=result()) as mock:
            code, report = self.launch('--resume')
            self.assertEqual(report['rows'][0]['status'], 'interrupted')
            self.assertEqual(report['stop_reason'], 'unknown_usage')
            mock.assert_not_called()
            code, report = self.launch('--resume', '--accept-unknown')
            self.assertEqual(code, 1)
            self.assertEqual(mock.call_count, 1)
            self.assertNotEqual(report['rows'][0]['variant'], report['rows'][1]['variant'])
