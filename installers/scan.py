"""Looks for API keys, passwords and personal data before anything is published.

    python installers/scan.py              the files git would publish
    python installers/scan.py --history    also every file of every past commit

It prints where, never what. It ends with an error if it finds something.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BINARY = {'.png', '.jpg', '.ico', '.ttf', '.icns', '.pdf', '.zip', '.jar', '.apk', '.bc1', '.sat', '.bin'}
RULES = {
    'known key format': r'(?:sk-[A-Za-z0-9_\-]{20,}|AIza[\w\-]{30,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|AKIA[A-Z0-9]{16}|[ps]k\.eyJ[\w\-.]+|xox[bap]-[\w\-]{10,}|eyJ[\w\-]{15,}\.[\w\-]{10,}\.[\w\-]+|PLAK\w{20,}|-----BEGIN [A-Z ]*PRIVATE KEY)',
    'key in an address': r'(?i)[?&](?:api_?key|key|token|appid|access_token|subscription-key|sig)=[A-Za-z0-9_\-]{12,}',
    'key assigned in the code': r'''(?i)\b(?:api_?key|secret|token|passw(?:or)?d|client_secret|access_key)\w*["']?\s*[:=]\s*["'][A-Za-z0-9_\-+/=]{16,}["']''',
    '32 or 40 hexadecimal characters': r'(?<![\w/#@])(?:[0-9a-f]{32}|[0-9a-f]{40})(?!\w)',
    'user and password in an address': r'https?://[^/\s:"\'`$]+:[^/\s@"\'`$]+@',
    'e-mail address': r'(?<![\w@])[\w.+\-]+@(?!example|users\.noreply)[a-z0-9\-]+\.(?:com|org|net|mx|edu|io)\b',
    'folder of a person': r'(?i)\b[a-z]:[\\/]+users[\\/]+(?!public|runner)\w+|/Users/(?!runner)\w+/|/home/(?!runner|pyodide)\w+/',
}
# invented values that the tests need
ALLOWED = {'abcdef0123456789abcdef0123456789', 'notarealkey0123456789abcdef012345'}
SKIP = re.compile(r'(^|/)(web/lib/|LICENSE$|OFL-1\.1\.txt$)')


def git(*a):
    return subprocess.run(['git', *a], cwd=ROOT, capture_output=True, check=True).stdout


def look(name, data, found):
    if Path(name).suffix.lower() in BINARY or SKIP.search(name):
        return
    t = data.decode('utf-8', 'replace')
    for a in ALLOWED:
        t = t.replace(a, '')
    for rule, r in RULES.items():
        for m in re.finditer(r, t):
            found.add(f'{name}:{t.count(chr(10), 0, m.start()) + 1}  {rule}')


def main():
    found, n = set(), 0
    for f in git('ls-files', '-z', '--cached', '--others', '--exclude-standard').decode().split('\0'):
        if f and (ROOT / f).is_file():
            look(f, (ROOT / f).read_bytes(), found)
            n += 1
    if '--history' in sys.argv:
        seen = set()
        for line in git('rev-list', '--objects', '--all').decode().splitlines():
            h, _, f = line.partition(' ')
            if f and h not in seen and Path(f).suffix.lower() not in BINARY and git('cat-file', '-t', h).strip() == b'blob':
                seen.add(h)
                look(f, git('cat-file', 'blob', h), found)
        print(len(seen), 'files in the history')
        for line in git('log', '--all', '--format=%ae%n%ce').decode().split():
            if not line.endswith(('@users.noreply.github.com', '@github.com')):
                found.add('a commit shows a private e-mail address')
    print(n, 'files;', 'nothing sensitive found' if not found else f'{len(found)} findings')
    print(*sorted(found), sep='\n')
    return bool(found)


if __name__ == '__main__':
    sys.exit(main())
