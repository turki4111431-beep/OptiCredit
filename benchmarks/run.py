"""Plan or explicitly run paired Codex CLI trials against synthetic inputs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
from threading import Lock
from time import monotonic
from uuid import uuid4

if __package__:
    from .cases import CASES, navigation_quality
    from .metrics import parse_trace, summarize
else:
    from cases import CASES, navigation_quality
    from metrics import parse_trace, summarize


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'opticredit'
SKILL_TEXT = (SKILL / 'SKILL.md').read_text(encoding='utf-8')
MODES = ('safe', 'balanced', 'ultra')
OVERHEAD = ROOT / 'benchmarks/overhead.json'


def prefix(variant, delivery):
    if variant == 'baseline':
        return ''
    if delivery == 'native':
        return f'Use $opticredit in {variant.title()} mode.\n\n'
    return f'Apply these instructions in {variant.title()} mode.\n\n{SKILL_TEXT}\n'


def instruction_sizes(encode=None):
    """Bind optional offline measurements to the exact skill and prompts."""
    texts = {'skill': SKILL_TEXT}
    for delivery in ('native', 'inline'):
        for variant in MODES:
            texts[f'{delivery}_{variant}_prefix'] = prefix(variant, delivery)
    digest = hashlib.sha256(json.dumps(texts, sort_keys=True).encode()).hexdigest()
    sizes = {'sha256': digest, 'bytes': {k: len(v.encode()) for k, v in texts.items()}}
    if encode:
        sizes['o200k_base'] = {k: len(encode(v)) for k, v in texts.items()}
    elif OVERHEAD.is_file():
        measured = json.loads(OVERHEAD.read_text(encoding='utf-8'))
        if measured.get('sha256') == digest:
            sizes['o200k_base'] = measured['o200k_base']
    return sizes


def source_id():
    digest = hashlib.sha256()
    for path in sorted([*SKILL.rglob('*'), *(ROOT / 'benchmarks').glob('*.py')]):
        if path.is_file():
            digest.update(path.relative_to(ROOT).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def make_plan(cases, modes, trials, seed):
    """Rotate a seeded permutation so every arm occupies every position per cycle."""
    rng = random.Random(seed)
    orders = {case: ['baseline', *modes] for case in cases}
    for arms in orders.values():
        rng.shuffle(arms)
    plan = []
    for i in range(trials):
        for case, arms in orders.items():
            offset = i % len(arms)
            plan.append({'case': case, 'trial': i + 1, 'order': arms[offset:] + arms[:offset]})
    return plan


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


def install(folder, variant, delivery):
    # Disable other installations with this name, including user-level copies.
    rules = ['{name="opticredit",enabled=false}']
    if variant != 'baseline' and delivery == 'native':
        target = folder / '.agents' / 'skills' / 'opticredit'
        shutil.copytree(SKILL, target)
        path = json.dumps((target / 'SKILL.md').as_posix(), ensure_ascii=False)
        rules.append('{path=' + path + ',enabled=true}')
    return 'skills.config=[' + ','.join(rules) + ']'


def command(folder, args, rules):
    cmd = [
        'codex', 'exec', '--ephemeral', '--ignore-user-config', '--no-subagents', '--json',
        '--sandbox', 'read-only', '--skip-git-repo-check', '--color', 'never', '--cd', str(folder),
        '--model', args.model, '-c', f'model_reasoning_effort="{args.reasoning}"',
        '-c', 'approval_policy="never"', '-c', rules,
    ]
    if os.name == 'nt':
        cmd.extend(['-c', 'windows.sandbox="unelevated"'])
    return cmd + ['-']


def probe(args):
    """Optional local discovery check. Discard the full prompt and any other skills."""
    result = {}
    for variant in ('baseline', 'balanced'):
        with fixture_directory(args.scratch) as folder:
            home = folder / 'empty-home'
            home.mkdir()
            rules = install(folder, variant, 'native')
            rendered = subprocess.run(
                ['codex', 'debug', 'prompt-input', '-c', rules, prefix(variant, 'native') + 'Test.'],
                cwd=folder, env=dict(os.environ, CODEX_HOME=str(home)), timeout=args.timeout,
                capture_output=True, check=True,
            )
            data = json.dumps(json.loads(rendered.stdout)).lower().replace('\\\\', '/')
            result[variant] = {'catalog_path': 'opticredit/skill.md' in data,
                               'body_visible': json.dumps(SKILL_TEXT.strip())[1:-1].lower() in data}
    print(json.dumps({'local_prompt_preview': result}, indent=2))
    return int(result['baseline']['catalog_path'] or not result['balanced']['catalog_path'])


def trial(case, variant, args):
    prepare, check = CASES[case]
    row = {'passes': False, 'completed': False, 'status': 'error', 'total_tokens': None,
           'activation': 'unknown'}
    start = monotonic()
    try:
        with fixture_directory(args.scratch) as folder:
            rules = install(folder, variant, args.delivery)
            prompt = prefix(variant, args.delivery) + prepare(folder)
            cli_start = monotonic()
            try:
                result = subprocess.run(command(folder, args, rules), input=prompt.encode(),
                                        cwd=folder, capture_output=True, timeout=args.timeout)
                stdout, exit_code = result.stdout, result.returncode
            except subprocess.TimeoutExpired as exc:
                stdout, exit_code = exc.stdout or b'', None
            row['cli_seconds'] = round(monotonic() - cli_start, 3)
            metrics, answer = parse_trace(stdout.decode('utf-8', 'replace'), SKILL_TEXT,
                                          variant, args.delivery)
            row.update(metrics, exit_code=exit_code)
            if case == 'navigation':
                row['quality'] = navigation_quality(answer)
            if exit_code is None:
                row.update(status='timeout', error=f'CLI exceeded {args.timeout}s')
            elif exit_code != 0:
                row.setdefault('error', result.stderr.decode('utf-8', 'replace')[-500:]
                               or f'CLI exit {exit_code}')
            elif 'error' not in row:
                row['passes'] = bool(row['completed'] and check(folder, answer))
                row['status'] = 'pass' if row['passes'] else 'check_failed'
    except Exception as exc:
        # Preserve measured usage if the checker or cleanup fails.
        row.update(status='error', passes=False, error=f'{type(exc).__name__}: {exc}'[:500])
    row['seconds'] = round(monotonic() - start, 3)
    return row


def persist(path, report):
    """One writer at a time. A crash leaves the previous complete JSON document."""
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='\n', dir=path.parent,
                                     prefix=path.name + '.', delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            json.dump(report, tmp, indent=2)
            tmp.write('\n')
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            tmp.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def load_run(args, spec):
    path = args.out
    if args.resume:
        report = json.loads(path.read_text(encoding='utf-8'))
        if report.get('spec') != spec:
            raise ValueError('resume refused: plan, settings, sources or tool versions differ')
        for r in report['rows']:
            if r['status'] == 'running':
                r.update(status='interrupted', error='interrupted after reservation, usage unknown')
        report.pop('summary', None)
    else:
        # Never overwrite an existing file (including historical results).
        path.touch(exist_ok=False)
        report = {'spec': spec, 'rows': [], 'sessions': []}
    report['sessions'].append({
        'starting_attempts': len(report['rows']), 'max_trials': args.max_trials,
        'max_tokens': args.max_tokens, 'accept_unknown': args.accept_unknown,
    })
    report['stop_reason'] = 'running'
    persist(path, report)
    return report


def execute(args, report):
    """Serialize arms within blocks. Reserve attempts durably before launching."""
    lock = Lock()
    rows, plan = report['rows'], report['spec']['plan']
    prior = len(rows) if args.accept_unknown else 0

    def reserve(block, variant):
        if report['stop_reason'] != 'running':
            return None
        previous = [r for r in rows if (r['case'], r['trial'], r['variant']) ==
                    (block['case'], block['trial'], variant)]
        if previous and (previous[-1]['status'] != 'check_failed' or len(previous) > args.retries):
            return None
        if len(rows) >= args.max_trials:
            report['stop_reason'] = 'max_trials'
            return None
        if sum(r.get('observed_tokens', 0) for r in rows) >= args.max_tokens:
            report['stop_reason'] = 'max_tokens'
            return None
        if any(r['status'] != 'running' and r['total_tokens'] is None for r in rows[prior:]):
            report['stop_reason'] = 'unknown_usage'
            return None
        row = {'case': block['case'], 'trial': block['trial'], 'variant': variant,
               'attempt': len(previous) + 1, 'status': 'running', 'passes': False,
               'completed': False, 'total_tokens': None}
        rows.append(row)
        persist(args.out, report)
        return row

    def run_block(block):
        for variant in block['order']:
            while True:
                with lock:
                    row = reserve(block, variant)
                if row is None:
                    break
                result = trial(block['case'], variant, args)
                with lock:
                    row.update(result)
                    if result['status'] in ('timeout', 'error'):
                        report['stop_reason'] = result['status']
                    persist(args.out, report)
                if row['status'] != 'check_failed':
                    break

    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        try:
            for _ in pool.map(run_block, plan):
                pass
        except BaseException:
            with lock:
                report['stop_reason'] = 'interrupted'
            raise

    if report['stop_reason'] == 'running':
        report['stop_reason'] = 'complete'
    report['summary'] = summarize(plan, rows)
    persist(args.out, report)
    return int(report['stop_reason'] != 'complete' or any(not r['passes'] for r in rows))


def positive(value):
    value = int(value)
    if value < 1:
        raise argparse.ArgumentTypeError('must be positive')
    return value


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--live', action='store_true', help='Spend usage on real Codex turns')
    action.add_argument('--dry-run', action='store_true', help='Print the plan only (default)')
    action.add_argument('--probe', action='store_true', help='Local Codex debug prompt preview')
    parser.add_argument('--model', help='Pin one available model (required for live runs)')
    parser.add_argument('--reasoning', choices=['minimal', 'low', 'medium', 'high', 'xhigh'],
                        default='medium', help='Same reasoning effort for every arm')
    parser.add_argument('--case', dest='cases', choices=[*CASES, 'all'], action='append',
                        help='Repeat to select cases (default conversation)')
    parser.add_argument('--mode', dest='modes', choices=[*MODES, 'all'], action='append',
                        help='Repeat to select modes (default balanced). Baseline is always included.')
    parser.add_argument('--delivery', choices=['native', 'inline'], default='native')
    parser.add_argument('--trials', type=positive, default=1, help='Paired repeats per case')
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--max-trials', type=positive, default=2,
                        help='Hard ceiling on all attempts, including retries and prior sessions')
    parser.add_argument('--max-tokens', type=positive, default=50000,
                        help='Stop launching at this many reported tokens (best effort)')
    parser.add_argument('--retries', type=int, default=0, help='Extra attempts after failed checks')
    parser.add_argument('--concurrency', type=positive, default=1, help='Concurrent blocks')
    parser.add_argument('--timeout', type=positive, default=180, help='Seconds per CLI invocation')
    parser.add_argument('--out', type=Path, help='New JSON checkpoint file, required for live runs')
    parser.add_argument('--resume', action='store_true', help='Continue a matching --out file')
    parser.add_argument('--accept-unknown', action='store_true',
                        help='Resume despite previously unmeasured attempts. Their costs stay unknown.')
    parser.add_argument('--scratch', type=Path, help='Existing parent directory for fixtures')
    args = parser.parse_args(argv)
    if args.retries < 0:
        parser.error('--retries must be nonnegative')
    if args.live and (not args.model or not args.model.strip() or not args.out):
        parser.error('--live requires --model and --out')
    if args.resume and not args.live:
        parser.error('--resume requires --live')
    if args.accept_unknown and not args.resume:
        parser.error('--accept-unknown requires --resume')
    if args.scratch and not args.scratch.is_dir():
        parser.error('--scratch must be a directory')
    args.cases = list(dict.fromkeys(args.cases or ['conversation']))
    args.modes = list(dict.fromkeys(args.modes or ['balanced']))
    if 'all' in args.cases:
        args.cases = list(CASES)
    if 'all' in args.modes:
        args.modes = list(MODES)
    return args


def main(argv=None):
    args = arguments(argv)
    if args.probe:
        return probe(args)
    spec = {key: getattr(args, key) for key in ('model', 'reasoning', 'seed', 'trials',
                                                'delivery', 'retries', 'concurrency', 'timeout')}
    plan = make_plan(args.cases, args.modes, args.trials, args.seed)
    spec.update(plan=plan, instructions=instruction_sizes(), source_id=source_id())
    if not args.live:
        n = sum(len(b['order']) for b in plan)
        print(json.dumps({'dry_run': True, 'initial_attempts': n,
                          'attempt_limit': min(n * (1 + args.retries), args.max_trials),
                          'max_observed_tokens': args.max_tokens, 'spec': spec}, indent=2))
        return 0
    spec['codex_cli'] = subprocess.check_output(['codex', '--version'], text=True, timeout=10).strip()
    spec['python'] = sys.version.split()[0]
    spec['platform'] = sys.platform
    if {'coding', 'debugging'}.intersection(args.cases):
        spec['git'] = subprocess.check_output(['git', '--version'], text=True, timeout=10).strip()
    report = load_run(args, spec)
    code = execute(args, report)
    print(json.dumps({'out': str(args.out), 'stop_reason': report['stop_reason'],
                      'summary': report['summary']}, indent=2))
    return code


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f'Benchmark error: {exc}')
