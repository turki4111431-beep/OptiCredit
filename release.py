"""Build or verify the small, deterministic OptiCredit distribution."""

import argparse
from io import BytesIO
import json
import re
from zipfile import ZipFile, ZipInfo

from benchmarks.run import OVERHEAD, ROOT, SKILL, SKILL_TEXT, instruction_sizes


ARCHIVE = ROOT / 'opticredit.zip'
FILES = ('LICENSE', 'SKILL.md', 'agents/openai.yaml')


def validate():
    """Check this project's simple, single-line subset of Agent Skills frontmatter."""
    found = {p.relative_to(SKILL).as_posix() for p in SKILL.rglob('*') if p.is_file()}
    if found != set(FILES) or any(p.is_symlink() for p in SKILL.rglob('*')):
        raise ValueError(f'Unexpected skill layout. Expected only {FILES}')
    if (ROOT / 'LICENSE').read_bytes() != (SKILL / 'LICENSE').read_bytes():
        raise ValueError('The two MIT licenses differ')
    if not (ROOT / 'LICENSE').read_text(encoding='utf-8').startswith('MIT License\n'):
        raise ValueError('Expected MIT license')
    if (SKILL / 'agents/openai.yaml').read_text(encoding='utf-8').strip() != (
            'interface:\n  display_name: OptiCredit'):
        raise ValueError('Check the OpenAI display metadata')
    header = re.fullmatch(r'---\nname: ([a-z0-9]+(?:-[a-z0-9]+)*)\ndescription: '
                          r'([^\n]+)\nlicense: MIT\n---\n\n(.*)', SKILL_TEXT, re.S)
    if not header or header[1] != SKILL.name or len(header[1]) > 64:
        raise ValueError('Invalid skill name or frontmatter')
    if not 1 <= len(header[2].strip()) <= 1024 or ': ' in header[2] or ' #' in header[2]:
        raise ValueError('Invalid plain-text skill description')
    if not all(f'**{mode}**' in header[3] for mode in ('Safe', 'Balanced', 'Ultra')):
        raise ValueError('Missing mode instructions')


def package():
    validate()
    buffer = BytesIO()
    with ZipFile(buffer, 'w') as archive:
        for name in FILES:
            # Stored entries, stable timestamps and POSIX permissions on every OS.
            info = ZipInfo(f'opticredit/{name}')
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, (SKILL / name).read_bytes())
    return buffer.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--check', action='store_true', help='Verify only (default)')
    group.add_argument('--build', action='store_true', help='Rebuild opticredit.zip')
    parser.add_argument('--measure', action='store_true', help='Refresh offline tokenizer counts')
    args = parser.parse_args()
    data = package()
    if args.measure:
        if not args.build:
            parser.error('--measure requires --build')
        import tiktoken
        if tiktoken.__version__ != '0.12.0':
            parser.error('Use tiktoken==0.12.0 for comparable counts')
        counts = instruction_sizes(tiktoken.get_encoding('o200k_base').encode)
        OVERHEAD.write_text(json.dumps(counts, indent=2) + '\n', encoding='utf-8', newline='\n')
    if 'o200k_base' not in instruction_sizes():
        parser.error('Skill or prompts changed. Run python release.py --build --measure')
    if args.build:
        ARCHIVE.write_bytes(data)
    if not ARCHIVE.exists() or ARCHIVE.read_bytes() != data:
        parser.error('Archive missing or stale. Run python release.py --build')
    print(f'{ARCHIVE.name} matches all {len(FILES)} source files ({len(data)} bytes).')


if __name__ == '__main__':
    main()
