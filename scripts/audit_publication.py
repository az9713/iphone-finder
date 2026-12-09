"""Check staged source (and optionally Git history) without printing secret values."""
import argparse
from pathlib import Path
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
PRIVATE_PARTS={'data','test-results','.venv','__pycache__','.env','.vscode','.idea'}
PRIVATE_NAMES={'HANDOFF.md','VALIDATION.md'}
RULES={
    'private-key':re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----'),
    'github-token':re.compile(rb'(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})'),
    'api-secret':re.compile(rb'(?:sk-[A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16})'),
    'credential-url':re.compile(rb'https?://[^\s/:@]+:[^\s/@]+@'),
    'personal-home-path':re.compile(rb'(?:[A-Za-z]:[\\/]+Users[\\/]+[^\s\\/]+|/(?:Users|home)/[^\s/]+)'),
    'email-address':re.compile(rb'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'),
    'literal-credential':re.compile(rb'''(?i)(?:api_key|secret_key|access_token|client_secret|password)\s*[:=]\s*["'][^"'\r\n]{12,}["']'''),
}


def git(*args):
    return subprocess.check_output(['git',*args],cwd=ROOT)


def inspect(path,content,where):
    findings=[]
    parts=Path(path).parts
    if any(p in PRIVATE_PARTS for p in parts) or Path(path).name in PRIVATE_NAMES:
        findings.append(f'{where}:{path}: private local file is tracked')
    for rule,pattern in RULES.items():
        for match in pattern.finditer(content):
            if rule=='email-address' and re.fullmatch(rb'[A-Za-z0-9+_.-]+@users\.noreply\.github\.com',match.group()):continue
            line=content[:match.start()].count(b'\n')+1
            findings.append(f'{where}:{path}:{line}: {rule}')
    return findings


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--history',action='store_true',help='Also check reachable commits and author/committer privacy')
    args=parser.parse_args()
    findings=[]
    paths=git('ls-files','--cached','-z').decode().split('\0')
    for path in filter(None,paths):findings.extend(inspect(path,git('show',':'+path),'index'))
    if args.history:
        seen=set()
        for commit in git('rev-list','--all').decode().split():
            emails=git('show','-s','--format=%ae%n%ce',commit).decode().splitlines()
            if not all(re.fullmatch(r'[A-Za-z0-9+_.-]+@users\.noreply\.github\.com',email) for email in emails):
                findings.append(f'{commit[:12]}: commit metadata uses a non-noreply email')
            entries=git('ls-tree','-r','-z',commit).split(b'\0')
            for entry in filter(None,entries):
                metadata,path_bytes=entry.split(b'\t',1)
                blob=metadata.split()[-1].decode();path=path_bytes.decode()
                if (path,blob) in seen:continue
                seen.add((path,blob))
                findings.extend(inspect(path,git('cat-file','blob',blob),commit[:12]))
    if findings:
        print('\n'.join(findings));print(f'Publication audit failed: {len(findings)} findings; values withheld.')
        return 1
    print(f'Publication audit passed for {len(list(filter(None,paths)))} staged paths'+(' and reachable Git history.' if args.history else '.'))
    print('Review context and example identifiers too; pattern checks do not guarantee absence of every secret or personal fact.')
    return 0


if __name__=='__main__':sys.exit(main())
