"""Re-read the parts of the Russian AIP that NOTAM Watch uses, once per AIRAC cycle.

The saved extract (DIR/ru-aip.json) and what has been read (DIR/state.json)
live on the aip-ru branch. Nothing is fetched until a new AIRAC effective date
has passed. Then each of the seven ENR documents in build.DOCUMENTS is asked
for with the validators (ETag, Last-Modified) saved last time; the site answers
304 for a document that has not changed. Only the groups (build.GROUPS) with a
changed document are downloaded in full (one document at a time, 3 seconds
apart), turned into text with pdftotext and parsed with parse/*.py; the other
groups are taken over from the saved extract. The extract is replaced only when
it passes build.check() against the saved one.

A failure keeps the saved extract. It is tried again the next day, but after
MAX_FAILURES failures in one cycle the job waits for the next cycle.

Usage: update.py --dir DIR [--today YYYY-MM-DD] [--force] [--accept-drop] [--check]
  --check        only print due=true/false (for the workflow) and exit
  --force        read even if this cycle has been read or has failed too often
  --accept-drop  accept a table that shrank by more than build.MAX_DROP (a
                 person has confirmed that the AIP was reorganised)
"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402

BASE = 'https://www.caica.ru/common/AirInter/validaip/aip/enr/'
# A known AIRAC effective date; cycles are every 28 days from it.
AIRAC_EPOCH = dt.date(2026, 1, 22)
# The site may put a new cycle's pages up a few days late. After this many
# days the cycle counts as read even if no document moved to it.
GRACE_DAYS = 7
# After this many failed reads in one cycle, wait for the next cycle.
MAX_FAILURES = 3
USER_AGENT = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko)'
PAUSE = 3


def airac_on_or_before(day):
    return AIRAC_EPOCH + dt.timedelta(days=((day - AIRAC_EPOCH).days // 28) * 28)


def load(path, default=None):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def due(state, today, force=False):
    state = state or {}
    cycle = airac_on_or_before(today).isoformat()
    if force:
        return True, cycle
    failed = state.get('failures') or {}
    if failed.get('cycle') == cycle and failed.get('count', 0) >= MAX_FAILURES:
        return False, cycle
    return state.get('checkedCycle') != cycle, cycle


def pdf_url(rel):
    return BASE + rel.replace('.txt', '.pdf')


def fetch(url, dest, validators=None):
    """Download url to dest and return its validators. With validators, a 304 returns None."""
    headers = {'User-Agent': USER_AGENT}
    if validators:
        if validators.get('etag'):
            headers['If-None-Match'] = validators['etag']
        if validators.get('lastModified'):
            headers['If-Modified-Since'] = validators['lastModified']
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=300) as r, open(dest, 'wb') as f:
            shutil.copyfileobj(r, f)
            got = {'etag': r.headers.get('ETag'), 'lastModified': r.headers.get('Last-Modified')}
    except urllib.error.HTTPError as error:
        if error.code == 304 and validators:
            return None
        raise
    with open(dest, 'rb') as f:
        if f.read(5) != b'%PDF-':
            raise ValueError('not a PDF: ' + url)
    return {k: v for k, v in got.items() if v}


def run(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def write_json(path, doc, compact=True):
    with open(path + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, **({'separators': (',', ':')} if compact else {'indent': 1}))
        f.write('\n')
    os.replace(path + '.tmp', path)


def read_documents(work, previous, saved, fetcher=fetch, pause=PAUSE):
    """Fetch what changed. Returns (downloaded PDF paths by document, their validators, groups to rebuild)."""
    os.makedirs(work, exist_ok=True)
    paths, validators = {}, {}
    # Without a saved extract, or validators for every document, everything is read in full.
    known = previous is not None and all(saved.get(name) for name in build.DOCUMENTS)

    def get(name, conditional):
        dest = os.path.join(work, name.replace(' ', '_') + '.pdf')
        got = fetcher(pdf_url(build.DOCUMENTS[name]), dest, saved.get(name) if conditional else None)
        time.sleep(pause)
        if got is not None:
            paths[name], validators[name] = dest, got
        return got is not None

    changed = {name for name in build.DOCUMENTS if get(name, known)}
    groups = [g for g, names in build.GROUPS.items() if not known or changed & set(names)]
    # A changed group is parsed from all of its documents: fetch its unchanged ones in full.
    for g in groups:
        for name in build.GROUPS[g]:
            if name not in paths:
                get(name, False)
    return paths, validators, groups


def parse_groups(work, paths, groups):
    """pdftotext and the parsers for the groups to rebuild. Returns (tables, texts)."""
    txt = {}
    for name, pdf in paths.items():
        txt[name] = pdf[:-4] + '.txt'
        run(['pdftotext', '-layout', pdf, txt[name]])
    p = lambda f: os.path.join(HERE, 'parse', f)
    t = lambda f: os.path.join(work, f)
    if 'areas' in groups:
        run([sys.executable, p('parse_enr5.py'), t('areas.json'), txt['ENR 5.1'], txt['ENR 5.5']])
    if 'navaids' in groups:
        run([sys.executable, p('parse_enr41.py'), txt['ENR 4.1'], t('navaids.json')])
    if 'routes' in groups:
        run([sys.executable, p('parse_enr3.py'), t('routes.json')] + [txt[n] for n in build.GROUPS['routes']])
    tables = {g: load(t(g + '.json')) for g in groups}
    texts = {n: open(txt[n], encoding='utf-8', errors='replace').read() for g in groups for n in build.GROUPS[g]}
    return tables, texts


def main(argv, fetcher=fetch, pause=PAUSE, parser=parse_groups):
    args = list(argv)
    out_dir = args[args.index('--dir') + 1]
    today = dt.date.fromisoformat(args[args.index('--today') + 1]) if '--today' in args else dt.datetime.now(dt.timezone.utc).date()
    state_path, data_path = os.path.join(out_dir, 'state.json'), os.path.join(out_dir, 'ru-aip.json')
    state = load(state_path, {})
    is_due, cycle = due(state, today, '--force' in args)
    if '--check' in args:
        print('due=%s' % ('true' if is_due else 'false'))
        return 0
    if not is_due:
        failed = state.get('failures') or {}
        print('AIRAC cycle %s %s.' % (cycle, 'failed %d times; waiting for the next cycle' % failed.get('count', 0)
                                      if failed.get('cycle') == cycle else 'already read'))
        return 0
    previous = load(data_path)
    work = tempfile.mkdtemp(prefix='aip-ru-')
    try:
        paths, validators, groups = read_documents(work, previous, state.get('documents') or {}, fetcher, pause)
        if groups:
            tables, texts = parser(work, paths, groups)
            doc = build.build(tables, texts, retrieved=today.isoformat(), previous=previous)
            build.check(doc, previous, accept_drop='--accept-drop' in args)
        else:
            doc = previous
    except Exception as error:  # keep the saved extract
        failed = state.get('failures') or {}
        count = failed.get('count', 0) + 1 if failed.get('cycle') == cycle else 1
        state['failures'] = {'cycle': cycle, 'count': count, 'last': today.isoformat(), 'error': str(error)[:300]}
        write_json(state_path, state, compact=False)
        print('::error::Russian AIP not updated (%d/%d in cycle %s): %s%s' % (
            count, MAX_FAILURES, cycle, str(error)[:300] or type(error).__name__,
            '. No more tries until the next cycle (see README, aip-ru).' if count >= MAX_FAILURES else ''))
        return 1
    finally:
        shutil.rmtree(work, ignore_errors=True)

    strip = lambda d: {k: v for k, v in d.items() if k != 'retrieved'}
    same = previous is not None and strip(previous) == strip(doc)
    if not same:
        write_json(data_path, doc)
    reached = doc['airac']['effective'] >= cycle
    late = (today - dt.date.fromisoformat(cycle)).days >= GRACE_DAYS
    state = {'checkedCycle': cycle if (reached or late) else state.get('checkedCycle'),
             'lastRead': today.isoformat(), 'airac': doc['airac'], 'counts': doc['counts'],
             'documents': {**(state.get('documents') or {}), **validators}}
    write_json(state_path, state, compact=False)
    print('AIRAC AMDT %s (effective %s)%s; read again: %s; cycle %s %s.' % (
        doc['airac']['amdt'], doc['airac']['effective'], ' unchanged' if same else ' saved',
        ', '.join(groups) or 'nothing (all documents unchanged)', cycle,
        'read' if state['checkedCycle'] == cycle else 'not yet published; will try again'))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
