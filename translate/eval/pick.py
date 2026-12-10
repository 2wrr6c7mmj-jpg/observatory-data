"""Probe only. pick.py REPO_OR_SEARCH FILE_REGEX [MAX_BYTES]
REPO_OR_SEARCH is owner/name, or search:WORDS (the most downloaded GGUF repo matching WORDS that has a matching file).
Prints: repo revision file sha256 size (the largest matching file not over MAX_BYTES)."""
import json, re, sys, urllib.request


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'observatory-data probe'}), timeout=60) as r:
        return json.loads(r.read().decode('utf-8'))


def files(repo):
    info = get(f'https://huggingface.co/api/models/{repo}')
    rev = info['sha']
    tree = get(f'https://huggingface.co/api/models/{repo}/tree/{rev}?recursive=false')
    return rev, [(t['path'], (t.get('lfs') or {}).get('oid'), t.get('size', 0)) for t in tree if t.get('type') == 'file']


def main():
    target, pattern = sys.argv[1], re.compile(sys.argv[2])
    cap = int(sys.argv[3]) if len(sys.argv) > 3 else 1 << 62
    if target.startswith('search:'):
        found = get('https://huggingface.co/api/models?' + 'search=' + urllib.request.quote(target[7:]) + '&sort=downloads&limit=40')
        repos = [m['id'] for m in found if 'gguf' in m['id'].lower()]
        print('candidates: ' + ', '.join(repos), file=sys.stderr)
    else:
        repos = [target]
    for repo in repos:
        try:
            rev, fl = files(repo)
        except Exception as e:
            print(f'{repo}: {e}', file=sys.stderr)
            continue
        ok = sorted([f for f in fl if pattern.search(f[0]) and f[1] and f[2] <= cap], key=lambda f: -f[2])
        if ok:
            p, sha, size = ok[0]
            print(repo, rev, p, sha, size)
            return
    sys.exit('no matching file')


main()
