#!/usr/bin/env python3
"""Check releasable files for credentials, private paths and runtime data.

Defense in depth, not a replacement for Gitleaks or a human release review.
Only filenames and line numbers are reported; matched values are never printed.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = {'.dockerignore', '.env.example', '.gitattributes', '.gitignore',
              'Dockerfile', 'LICENSE', 'VERSION', 'SECURITY.md', 'CONTRIBUTING.md',
              'THIRD_PARTY_NOTICES.md', 'CHANGELOG.md', 'README.md', 'INSTALL-WINDOWS.txt',
              'requirements.txt', 'requirements-web.txt', 'docker-entrypoint.sh',
              'compose.yaml', 'compose.gpu.yaml', 'compose.image.yaml', 'compose.image.gpu.yaml'}
DIRECTORIES = {'demo', 'docs', 'static', 'templates', 'tests', 'tools', '.github'}
RULES = [
    ('private key', re.compile(r'-----BEGIN (?:RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----')),
    ('provider credential', re.compile(r'(?:sk-[A-Za-z0-9_-]{24,}|gh[pousr]_[A-Za-z0-9]{25,}|github_pat_[A-Za-z0-9_]{30,})')),
    ('cloud credential', re.compile(r'(?:AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,})')),
    ('personal Linux path', re.compile(r'/(?:root|home)/(?!anime(?:/|\b))[A-Za-z0-9_.-]+')),
    ('personal Windows path', re.compile(r'[A-Za-z]:[\\/]Users[\\/][A-Za-z0-9_.-]+')),
    ('private network address', re.compile(r'\b(?:10(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}|100\.(?:[6-9]\d|1[01]\d|12[0-7])(?:\.\d{1,3}){2})\b')),
    ('private mesh hostname', re.compile(r'\b[a-zA-Z0-9.-]+\.ts\.net\b')),
]


def allowed(name):
    p = Path(name)
    if p.is_absolute() or '..' in p.parts:
        return False
    if any(part in {'.git', '__pycache__', 'node_modules', '.venv', 'dist', 'state', 'media', 'models'} for part in p.parts):
        return False
    if p.name in {'auth.json', '.env', 'anthropic-key'} or p.suffix.lower() in {'.pem', '.key', '.sqlite3', '.log', '.tar', '.gz', '.zip'}:
        return False
    if len(p.parts) == 1:
        return name in ROOT_FILES or p.suffix == '.py'
    return p.parts[0] in DIRECTORIES


def files(root=ROOT):
    # The allowlist also works in a GitHub source ZIP with no .git directory.
    return sorted(p for p in root.rglob('*') if p.is_file() and allowed(p.relative_to(root).as_posix()))


def audit(root=ROOT):
    findings=[]
    selected=files(root)
    for p in selected:
        name=p.relative_to(root).as_posix()
        if p.is_symlink():
            findings.append(dict(file=name,line=0,rule='symlink in release'));continue
        if p.suffix.lower() in {'.png','.jpg','.jpeg','.mp4'}:
            continue  # Binary assets require a separate visual/metadata review.
        try:text=p.read_text(encoding='utf-8')
        except UnicodeError:
            findings.append(dict(file=name,line=0,rule='unexpected binary file'));continue
        for number,line in enumerate(text.splitlines(),1):
            for label,rule in RULES:
                if rule.search(line):findings.append(dict(file=name,line=number,rule=label))
    return dict(files_checked=len(selected),findings=findings,
                binary_review_required=True,scope='allowlisted release tree; no credential stores read')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--json',action='store_true')
    args=parser.parse_args();result=audit(args.root)
    if args.json:print(json.dumps(result,indent=2))
    else:
        print(f"Checked {result['files_checked']} releasable files; {len(result['findings'])} findings")
        for f in result['findings']:print(f"{f['file']}:{f['line']}: {f['rule']}")
    return 1 if result['findings'] else 0


if __name__=='__main__':raise SystemExit(main())
