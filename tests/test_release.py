import hashlib
import json
import re
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import release
from benchmarks import run


ROOT = release.ROOT
README = (ROOT / 'README.md').read_text(encoding='utf-8')
GUIDE = (ROOT / 'benchmarks/README.md').read_text(encoding='utf-8')


class Distribution(unittest.TestCase):
    def test_source_only_archive(self):
        self.assertEqual(release.ARCHIVE.read_bytes(), release.package())
        with ZipFile(release.ARCHIVE) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.namelist(), ['opticredit/' + f for f in release.FILES])
            for name in archive.namelist():
                self.assertEqual(archive.read(name), (ROOT / name).read_bytes())

    def test_documented_token_diagnostics_match_source(self):
        manifest = json.loads(run.OVERHEAD.read_text(encoding='utf-8'))
        self.assertEqual(run.instruction_sizes(), manifest)
        self.assertEqual(manifest['bytes']['skill'], len((run.SKILL / 'SKILL.md').read_bytes()))
        counts = manifest['o200k_base']
        for doc in (README, GUIDE):
            self.assertIn(f"{counts['skill']} tokens", doc)
        for mode in run.MODES:
            self.assertIn(f"prefix is {counts['native_' + mode + '_prefix']} tokens", GUIDE)
            self.assertIn(f"including the file is {counts['inline_' + mode + '_prefix']}", GUIDE)

    def test_relative_links_and_examples(self):
        for path, body in [(ROOT, README), (ROOT / 'benchmarks', GUIDE)]:
            for link in re.findall(r'\]\(([^)]+)\)', body):
                if not link.startswith('https://'):
                    self.assertTrue((path / link.split('#')[0]).exists(), link)
        for case in run.CASES:
            self.assertIn(f'| `{case}` |', GUIDE)
        for line in (README + '\n' + GUIDE).splitlines():
            if line.startswith('python benchmarks/run.py '):
                args = run.arguments(line.split()[2:])
                self.assertFalse(args.live and not args.model)
        for path in ('.agents/skills/', '.claude/skills/', '.github/skills/', '.cursor/skills/'):
            self.assertIn(path, README)

    def test_historical_data_and_negative_results(self):
        raw = (ROOT / 'benchmarks/results.json').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         '165b46211e56ead2629c9115c7eaa92c8f339c52c296f64064075b02df85d13b')
        rows = json.loads(raw)['rows']
        totals, successes = [], []
        for variant in ('baseline', 'balanced'):
            arm = [r for r in rows if r['variant'] == variant]
            values = [r['input_tokens'] + r['output_tokens'] for r in arm]
            totals.append(sum(values))
            successes.append(sum(r['passes'] for r in arm))
            for n in values + [sum(values)]:
                self.assertIn(f'{n:,}', GUIDE)
        self.assertEqual(successes, [2, 3])
        for doc in (GUIDE, README):
            self.assertIn(f'{(totals[1] / totals[0] - 1):.2%}', doc)

    def test_pilot_report_matches_all_attempts(self):
        pilot = json.loads((ROOT / 'benchmarks/navigation-pilot.json').read_text(encoding='utf-8'))
        spec = pilot['spec']
        self.assertEqual(spec['model'], 'gpt-6-sol')
        self.assertEqual(spec['reasoning'], 'medium')
        draft = GUIDE.split('```markdown\n')[1].split('```')[0]
        with patch.object(run, 'SKILL_TEXT', draft):
            self.assertEqual(run.instruction_sizes()['sha256'], spec['instructions']['sha256'])
        self.assertEqual(pilot['summary'], run.summarize(spec['plan'], pilot['rows']))
        spend = sum(row['total_tokens'] for row in pilot['rows'])
        self.assertIn(f'{spend:,} tokens', README)
        self.assertIn(f'{spend:,} tokens', GUIDE)
        self.assertIsNone(pilot['summary']['paired_by_case'][0]['matched_net_tokens'])
        for row in pilot['rows']:
            quality = row['quality']
            fields = f"{len(quality['correct_fields'])}/{quality['required']}"
            values = [row['variant'].title(), f"{row['input_tokens']:,}", f"{row['output_tokens']:,}",
                      f"{row['total_tokens']:,}", f"{row['seconds']:.3f} s", fields,
                      f"{int(row['passes'])}/1"]
            self.assertIn('| ' + ' | '.join(values) + ' |', README)
            self.assertEqual(row['cached_input_tokens'] + row['uncached_input_tokens']
                             + row['output_tokens'], row['total_tokens'])
            self.assertIn(f"{row['cli_seconds']:.3f}", GUIDE)
