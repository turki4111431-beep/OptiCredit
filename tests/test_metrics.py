import json
import unittest

from benchmarks import metrics
from benchmarks.run import SKILL_TEXT, make_plan


def event(kind, **kwargs):
    return json.dumps({'type': kind, **kwargs}) + '\n'


def usage(**kwargs):
    return event('turn.completed', usage={'input_tokens': 10, 'output_tokens': 5, **kwargs})


def trace(raw, mode='balanced', delivery='native'):
    return metrics.parse_trace(raw, SKILL_TEXT, mode, delivery)[0]


class Trace(unittest.TestCase):
    def test_subsets_count_once(self):
        row = trace(usage(cached_input_tokens=7, reasoning_output_tokens=3))
        self.assertEqual(row['total_tokens'], 15)
        self.assertEqual(row['uncached_input_tokens'], 3)
        self.assertEqual(row['reasoning_output_tokens'], 3)
        self.assertIsNone(trace(usage())['uncached_input_tokens'])
        self.assertNotIn('reasoning_output_tokens', trace(usage()))

    def test_partial_or_invalid_cost(self):
        for val in (None, '4', -1, True):
            row = trace(usage(input_tokens=val))
            self.assertIsNone(row['total_tokens'])
            self.assertEqual(row['observed_tokens'], 5)
            self.assertIn('error', row)
        self.assertIn('error', trace(usage(cached_input_tokens=11)))
        self.assertEqual(trace(usage() + usage())['observed_tokens'], 30)
        self.assertIn('error', trace(usage() + usage()))
        self.assertIn('error', trace('unstructured\n' + usage()))

    def test_confirm_read_only_with_body_and_success(self):
        def command(code, output):
            return event('item.completed', item=dict(type='command_execution', exit_code=code,
                         command=r'Get-Content .agents\skills\opticredit\SKILL.md',
                         aggregated_output=output)) + usage()

        for data in (command(1, SKILL_TEXT), command(0, 'file exists'), usage()):
            self.assertEqual(trace(data)['activation'], 'unverified')
        data = command(0, SKILL_TEXT.replace('\n', '\r\n'))
        self.assertEqual(trace(data)['activation'], 'read_confirmed')
        self.assertIn('error', trace(data, 'baseline'))
        self.assertEqual(trace(usage(), delivery='inline')['activation'], 'inline_supplied')

    def test_count_tool_attempts_once(self):
        item = dict(type='command_execution', command='read', id='1')
        data = (event('item.started', item=item) +
                event('item.completed', item=dict(item, exit_code=1, status='failed')) +
                event('item.completed', item=dict(item, id='2', exit_code=0)) +
                event('item.completed', item=dict(type='mcp_tool_call', id='3')) +
                event('item.started', item=dict(type='web_search', id='4')) +
                event('item.completed', item=dict(type='agent_message', text='ok')) +
                event('item.completed', item=dict(type='agent_message', text='extra',
                                                  phase='commentary')) + usage())
        row, answer = metrics.parse_trace(data, SKILL_TEXT, 'baseline', 'native')
        self.assertTrue(row['completed'])
        self.assertEqual(answer, 'ok')
        self.assertEqual([row[k] for k in ('tool_calls', 'command_items', 'failed_tools',
                                          'repeated_commands')], [4, 2, 1, 1])


class Comparisons(unittest.TestCase):
    def test_interval_requires_enough_observations(self):
        self.assertNotIn('median_ci95', metrics.distribution(range(5), True))
        stats = metrics.distribution(range(6), True)
        self.assertEqual(stats['median_ci95'], [0, 5])
        self.assertEqual(stats['median'], 2.5)
        self.assertEqual(stats['mad'], 1.5)
        self.assertEqual(metrics.distribution(range(10), True)['median_ci95'], [1, 8])

    def test_failure_and_retry_costs_count_towards_cost_per_success(self):
        plan = make_plan(['coding'], ['safe'], 3, 44)

        def row(n, v, passed, tokens, attempt=1):
            return dict(case='coding', trial=n, variant=v, passes=passed, total_tokens=tokens,
                        observed_tokens=tokens, status='pass' if passed else 'check_failed',
                        attempt=attempt)

        rows = [row(1, 'baseline', True, 50), row(1, 'safe', False, 30),
                row(1, 'safe', True, 40, 2), row(2, 'safe', False, 5),
                row(2, 'baseline', True, 200), row(3, 'safe', True, 15)]
        summary = metrics.summarize(plan, rows)
        safe = summary['arms']['safe']
        self.assertEqual(safe['tokens_per_success'], 45)
        self.assertEqual(safe['retry_tokens'], 40)
        self.assertEqual(safe['failed_attempt_observed_tokens'], 35)
        self.assertEqual(safe['first_passes'], 1)
        pair = summary['paired_by_case'][0]
        self.assertEqual(pair['matched_net_tokens'], -20)
        self.assertEqual(pair['outcomes'], {'both_pass': 1, 'baseline_only_pass': 1,
                                            'incomplete': 1})
        rows[1]['total_tokens'] = None
        unknown = metrics.summarize(plan, rows)
        self.assertIsNone(unknown['arms']['safe']['tokens_per_success'])
        self.assertIsNone(unknown['paired_by_case'][0]['matched_net_tokens'])
