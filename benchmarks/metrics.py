"""Codex JSONL accounting and matched comparisons. No model calls or tokenizer."""

from collections import Counter, defaultdict
import json
from math import comb
from statistics import median


TOOL_TYPES = {'command_execution', 'mcp_tool_call', 'tool_call', 'web_search',
              'collab_tool_call', 'file_change', 'image_generation'}
COUNTERS = ('input_tokens', 'output_tokens', 'cached_input_tokens',
            'uncached_input_tokens', 'reasoning_output_tokens')


def valid_count(value):
    return type(value) is int and value >= 0


def parse_trace(stdout, skill, variant, delivery):
    """Retain observable spend even on CLI errors, truncation and multiple turns."""
    usage, messages, errors = [], [], []
    tools = {}
    completed = 0
    for line in stdout.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
            kind = event['type']
            if kind in ('turn.completed', 'turn.failed'):
                usage.append(event.get('usage') or {})
                completed += kind == 'turn.completed'
            if kind in ('turn.failed', 'error'):
                errors.append(str(event.get('message') or event.get('error') or kind)[:300])
            if kind not in ('item.started', 'item.completed'):
                continue
            item = event['item']
            if item['type'] in TOOL_TYPES:
                tools[item.get('id', len(tools))] = item
            if (kind == 'item.completed' and item['type'] == 'agent_message'
                    and item.get('phase') != 'commentary'):
                if not isinstance(item['text'], str):
                    raise ValueError
                messages.append(item['text'])
        except (KeyError, TypeError, ValueError):
            errors.append('malformed CLI event')

    if completed != 1:
        errors.append(f'expected one completed turn, saw {completed}')
    row = {}
    usage = [u if isinstance(u, dict) else {} for u in usage]
    for key in ('input_tokens', 'output_tokens', 'cached_input_tokens', 'reasoning_output_tokens'):
        values = [u.get(key) for u in usage]
        if usage and all(valid_count(v) for v in values):
            row[key] = sum(values)
        elif key != 'reasoning_output_tokens':
            row[key] = None
    for u in usage:
        if valid_count(u.get('cached_input_tokens')) and valid_count(u.get('input_tokens')):
            if u['cached_input_tokens'] > u['input_tokens']:
                row['cached_input_tokens'] = None
                errors.append('invalid cached input counter')
    inc, cached = row['input_tokens'], row['cached_input_tokens']
    row['uncached_input_tokens'] = inc - cached if None not in (inc, cached) else None
    row['observed_tokens'] = sum(u[k] for u in usage for k in ('input_tokens', 'output_tokens')
                                 if valid_count(u.get(k)))
    row['total_tokens'] = row['observed_tokens'] if None not in (inc, row['output_tokens']) else None
    if row['total_tokens'] is None:
        errors.append('incomplete token usage')

    commands = [t for t in tools.values() if t['type'] == 'command_execution']
    row['tool_calls'] = len(tools)
    row['command_items'] = len(commands)
    row['command_output_bytes'] = sum(len(t['aggregated_output'].encode('utf-8', 'replace'))
                                      for t in commands if isinstance(t.get('aggregated_output'), str))
    row['failed_tools'] = sum(t.get('status') == 'failed' or t.get('exit_code') not in (0, None)
                              for t in tools.values())
    names = [t['command'] for t in commands if isinstance(t.get('command'), str)]
    row['repeated_commands'] = len(names) - len(set(names))
    # A path mention or failed read is insufficient. Require this version's actual text.
    read = any(t.get('exit_code') == 0 and t.get('status') != 'failed'
               and 'opticredit/skill.md' in str(t.get('command')).lower().replace('\\', '/')
               and skill.strip() in str(t.get('aggregated_output')).replace('\r\n', '\n')
               for t in commands)
    row['skill_read_in_command_trace'] = read
    if variant == 'baseline':
        row['activation'] = 'unexpected_read' if read else 'control'
        if read:
            errors.append('OptiCredit read in control')
    elif delivery == 'inline':
        row['activation'] = 'inline_supplied'
    else:
        row['activation'] = 'read_confirmed' if read else 'unverified'
    row['completed'] = completed == 1 and bool(messages and messages[-1].strip())
    if errors:
        row['error'] = ' | '.join(errors[:3])
    return row, messages[-1] if messages else ''


def distribution(values, interval=False):
    """Exact distribution-free interval for the median of independent paired deltas."""
    values = sorted(v for v in values if v is not None)
    n = len(values)
    if not n:
        return {'n': 0}
    mid = median(values)
    result = {'n': n, 'median': mid, 'min': values[0], 'max': values[-1]}
    if n >= 2:
        result['mad'] = median(abs(v - mid) for v in values)
    if interval and n >= 6:
        tail = 0
        for i in range(n // 2):
            tail += comb(n, i)
            if 40 * tail > 2 ** n:
                break
            result['median_ci95'] = [values[i], values[-1 - i]]
    return result


def cost(rows):
    if not rows or any(r.get('total_tokens') is None for r in rows):
        return None
    return sum(r['total_tokens'] for r in rows)


def arm_summary(groups):
    rows = [r for group in groups for r in group]
    passed = sum(group[-1]['passes'] for group in groups)
    retries = [r for r in rows if r['attempt'] > 1]
    total = cost(rows)
    result = {
        'tasks_attempted': len(groups), 'passes': passed,
        'first_passes': sum(g[0]['passes'] for g in groups),
        'attempts': len(rows), 'retries': len(retries),
        'statuses': dict(Counter(r['status'] for r in rows)),
        'activation': dict(Counter(r.get('activation', 'unknown') for r in rows)),
        'observed_tokens': sum(r.get('observed_tokens', 0) for r in rows),
        'unknown_cost_attempts': sum(r.get('total_tokens') is None for r in rows),
        'tokens_per_success': total / passed if passed and total is not None else None,
        'retry_tokens': cost(retries) if retries else 0,
        'failed_attempt_observed_tokens': sum(r.get('observed_tokens', 0) for r in rows
                                              if not r['passes']),
        'task_tokens': distribution(cost(g) for g in groups),
        'elapsed_seconds': round(sum(r.get('seconds', 0) for r in rows), 3),
    }
    for key in (*COUNTERS, 'tool_calls', 'command_items', 'command_output_bytes',
                'failed_tools', 'repeated_commands'):
        if any(key in r for r in rows):
            result[key] = sum(r[key] for r in rows) if all(key in r and r[key] is not None
                                                           for r in rows) else None
    return result


def summarize(plan, rows):
    """Compare assignments, including all retries. Never pair across cases or repeats."""
    groups = defaultdict(list)
    for row in rows:
        if row['status'] != 'running':
            groups[row['case'], row['trial'], row['variant']].append(row)
    variants = sorted(set(plan[0]['order']))
    arms = {v: arm_summary([g for (_, _, mode), g in groups.items() if mode == v])
            for v in variants}
    paired = []
    for case in dict.fromkeys(p['case'] for p in plan):
        for v in variants:
            if v == 'baseline':
                continue
            outcomes, deltas = Counter(), []
            for block in plan:
                if block['case'] != case:
                    continue
                left = groups[case, block['trial'], 'baseline']
                right = groups[case, block['trial'], v]
                if not left or not right:
                    outcomes['incomplete'] += 1
                elif left[-1]['passes'] and right[-1]['passes']:
                    if cost(left) is None or cost(right) is None:
                        outcomes['both_pass_unknown_cost'] += 1
                    else:
                        outcomes['both_pass'] += 1
                        deltas.append(cost(left) - cost(right))
                elif left[-1]['passes']:
                    outcomes['baseline_only_pass'] += 1
                elif right[-1]['passes']:
                    outcomes['mode_only_pass'] += 1
                else:
                    outcomes['both_fail'] += 1
            paired.append({'case': case, 'variant': v, 'outcomes': dict(outcomes),
                           'matched_saving_tokens': distribution(deltas, interval=True),
                           'matched_net_tokens': sum(deltas) if deltas else None})
    return {'arms': arms, 'paired_by_case': paired}
