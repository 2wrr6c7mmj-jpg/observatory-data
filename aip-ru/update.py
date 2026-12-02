"""Re-read the parts of the Russian AIP that NOTAM Watch uses, once per AIRAC cycle.

The saved extract (DIR/ru-aip.json) and the cycle already read (DIR/state.json)
live on the aip-ru branch. Nothing is fetched until a new AIRAC effective date
has passed. Then only the seven ENR documents listed in build.DOCUMENTS are
downloaded (about 42 MB in all, one at a time), turned into text with
pdftotext, parsed with parse/*.py and cut down by build.py. The extract is
replaced only when it passes build.check() against the saved one; a failure
keeps the saved extract and the cycle is tried again on the next run.

Usage: update.py --dir DIR [--today YYYY-MM-DD] [--force] [--check]
  --check  only print due=true/false (for the workflow) and exit
"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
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
    cycle = airac_on_or_before(today).isoformat()
    return force or (state or {}).get('checkedCycle') != cycle, cycle


def fetch(url, dest):
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    with urllib.request.urlopen(req, timeout=300) as r, open(dest, 'wb') as f:
        shutil.copyfileobj(r, f)
    with open(dest, 'rb') as f:
        if f.read(5) != b'%PDF-':
            raise ValueError('not a PDF: ' + url)


def run(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def write_json(path, doc, compact=True):
    with open(path + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, **({'separators': (',', ':')} if compact else {'indent': 1}))
        f.write('\n')
    os.replace(path + '.tmp', path)


def main(argv):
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
        print('AIRAC cycle %s already read.' % cycle)
        return 0
    previous = load(data_path)
    work = tempfile.mkdtemp(prefix='aip-ru-')
    try:
        pdf, txt, tables = (os.path.join(work, d) for d in ('pdf', 'text', 'tables'))
        for name, rel in build.DOCUMENTS.items():
            src = os.path.join(pdf, rel.replace('.txt', '.pdf'))
            dst = os.path.join(txt, rel)
            os.makedirs(os.path.dirname(src), exist_ok=True)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            fetch(BASE + rel.replace('.txt', '.pdf'), src)
            run(['pdftotext', '-layout', src, dst])
            time.sleep(PAUSE)
        os.makedirs(tables)
        p = lambda f: os.path.join(HERE, 'parse', f)
        e = lambda rel: os.path.join(txt, rel)
        t = lambda f: os.path.join(tables, f)
        run([sys.executable, p('parse_enr5.py'), t('areas.json'), e('enr5/enr5.1.txt'), e('enr5/enr5.5.txt')])
        run([sys.executable, p('parse_enr41.py'), e('enr4/enr4.1.txt'), t('navaids.json')])
        run([sys.executable, p('parse_enr3.py'), t('routes.json')] + [e('enr3/%s.txt' % n) for n in ('enr3.1.1', 'enr3.1.2', 'enr3.2', 'enr3.3')])
        doc_tables = {n: load(t(n + '.json')) for n in ('areas', 'routes', 'navaids')}
        texts = {name: open(e(rel), encoding='utf-8', errors='replace').read() for name, rel in build.DOCUMENTS.items()}
        doc = build.build(doc_tables, texts, retrieved=today.isoformat())
        build.check(doc, previous)
    except Exception as error:  # keep the saved extract; try again next run
        print('::error::Russian AIP not updated: %s' % (str(error)[:300] or type(error).__name__))
        return 1
    finally:
        shutil.rmtree(work, ignore_errors=True)

    same = previous and {k: v for k, v in previous.items() if k != 'retrieved'} == {k: v for k, v in doc.items() if k != 'retrieved'}
    if not same:
        write_json(data_path, doc)
    reached = doc['airac']['effective'] >= cycle
    late = (today - dt.date.fromisoformat(cycle)).days >= GRACE_DAYS
    state = {'checkedCycle': cycle if (reached or late) else state.get('checkedCycle'),
             'lastRead': today.isoformat(), 'airac': doc['airac'], 'counts': doc['counts']}
    write_json(state_path, state, compact=False)
    print('AIRAC AMDT %s (effective %s)%s; cycle %s %s.' % (
        doc['airac']['amdt'], doc['airac']['effective'], ' unchanged' if same else ' saved',
        cycle, 'read' if state['checkedCycle'] == cycle else 'not yet published; will try again'))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
