"""Cut the part of the Russian AIP that NOTAM Watch draws from, and check it.

Input: the tables the parsers in parse/ make from ENR 5.1/5.5 (areas), ENR 4.1
(radio aids) and ENR 3.1.1/3.1.2/3.2/3.3 (routes and the points on them), plus
the text of those documents for their AIRAC amendment numbers and page dates.
Output: one small JSON (schema ru-aip-1) with only what lies east of 95E or
west of 160W, which covers the Khabarovsk, Magadan, Yakutsk and Irkutsk FIRs
the collector reads.

Coordinates stay as published (PZ-90.11, a few metres from WGS-84). Arcs and
ellipses are already turned into rings by the parser; such rings are marked
"i" (interpolated). A ring with an edge "along the state border" drawn as a
straight line between its two published ends is marked "b".

Usage: build.py OUT.json TABLES_DIR TEXT_DIR [--previous PREV.json] [--retrieved YYYY-MM-DD]
Exit status 1 and a message when the result fails a check; OUT is then not written.
"""
import json
import os
import re
import sys

SCHEMA = 'ru-aip-1'
# Documents read, and the text file each comes from (under TEXT_DIR).
DOCUMENTS = {
    'ENR 3.1.1': 'enr3/enr3.1.1.txt', 'ENR 3.1.2': 'enr3/enr3.1.2.txt', 'ENR 3.2': 'enr3/enr3.2.txt',
    'ENR 3.3': 'enr3/enr3.3.txt', 'ENR 4.1': 'enr4/enr4.1.txt',
    'ENR 5.1': 'enr5/enr5.1.txt', 'ENR 5.5': 'enr5/enr5.5.txt',
}
# Which tables each document feeds. A group whose documents did not change can
# be taken over from the previous extract without reading them again.
GROUPS = {
    'areas': ['ENR 5.1', 'ENR 5.5'],
    'routes': ['ENR 3.1.1', 'ENR 3.1.2', 'ENR 3.2', 'ENR 3.3'],
    'navaids': ['ENR 4.1'],
}
# Below these the parse has gone wrong, whatever the previous version held.
FLOORS = {'areas': 400, 'routes': 300, 'points': 2000, 'navaids': 60}
# A new version may not lose more than this share of any table.
MAX_DROP = 0.10
KIND = {'P': 'P', 'R': 'R', 'D': 'D', 'U': 'U'}
MONTHS = {m: i for i, m in enumerate('JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split(), 1)}


def east(lon):
    return lon >= 95 or lon <= -160


def r5(x):
    return round(x, 5)


def ll(p):
    return [r5(p[0]), r5(p[1])]


def doc_version(text):
    """Newest 'AIRAC AMDT nn/yy' and newest page date (DD MON YY) in a document's text."""
    am = re.findall(r'AIRAC AMDT (\d{2})/(\d{2})', text)
    dates = re.findall(r'\b(\d{2}) (JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC) (\d{2})\b', text)
    amdt = max(am, key=lambda a: (a[1], a[0])) if am else None
    date = max(dates, key=lambda d: (d[2], MONTHS[d[1]], d[0])) if dates else None
    return {'amdt': '%s/%s' % amdt if amdt else None,
            'date': '20%s-%02d-%s' % (date[2], MONTHS[date[1]], date[0]) if date else None}


def amdt_key(amdt):
    nn, yy = amdt.split('/')
    return (int(yy), int(nn))


def build(tables, texts, retrieved=None, previous=None):
    """tables: the parser outputs; texts: {document: text}. Returns the ru-aip-1 document.

    A group (GROUPS) missing from `tables` is taken over from `previous`,
    with the versions of its documents, so only changed documents need reading.
    """
    docs = {name: doc_version(text) for name, text in texts.items()}
    for group, names in GROUPS.items():
        if group not in tables:
            if not previous:
                raise ValueError('no tables and no previous extract for ' + group)
            for name in names:
                docs[name] = previous['documents'][name]
    docs = {name: docs[name] for name in DOCUMENTS}
    known = [d for d in docs.values() if d['amdt']]
    if len(known) != len(DOCUMENTS):
        raise ValueError('no AIRAC amendment found in ' + ', '.join(n for n, d in docs.items() if not d['amdt']))
    amdt = max((d['amdt'] for d in known), key=amdt_key)
    effective = max(d['date'] for d in known if d['date'])

    areas = {}
    for a in tables.get('areas', []):
        poly = a.get('polygon')
        g = a.get('geometry') or {}
        if not poly or not g:
            continue
        if not east(sum(p[1] for p in poly) / len(poly)):
            continue
        m = re.match(r'U[A-Z]([PRDU])', a['id'])
        rec = {'k': KIND[m.group(1)]}
        if g['type'] == 'circle':
            rec.update(c=ll(g['center']), r=g['radius_km'])
        elif g['type'] == 'corridor':
            rec.update(l=[ll(p) for p in g['centerline']], w=g['half_width_km'])
        else:
            rec['p'] = [ll(p) for p in poly]
            if g['type'] == 'ellipse' or re.search(r'\barc of a circle\b', a.get('lateral_en', ''), re.I):
                rec['i'] = 1
            if 'state_border_straightened' in a.get('geometry_flags', []):
                rec['b'] = 1
        areas[a['id']] = rec

    points, routes = {}, {}
    for r in tables.get('routes', []):
        if not any(east(p['lon']) for p in r['points']):
            continue
        seq = []
        for p in r['points']:
            ident = p['ident'].upper()
            key, n = ident, 1
            # The same name at two places (an aid name reused): keep both apart.
            while key in points and (abs(points[key][0] - p['lat']) > 0.01 or abs(points[key][1] - p['lon']) > 0.01):
                n += 1
                key = '%s#%d' % (ident, n)
            points.setdefault(key, ll((p['lat'], p['lon'])))
            seq.append(key)
        if len(seq) >= 2:
            routes[r['designator']] = seq

    navaids = []
    for v in tables.get('navaids', []):
        if not east(v['lon']):
            continue
        freq = re.match(r'\d+(?:[.,]\d+)?', v['freq'] or '')
        if not freq:
            continue
        navaids.append([v['ident'], v['type'], (v['name'] or '').rstrip('/ ').upper(),
                        float(freq.group(0).replace(',', '.')), r5(v['lat']), r5(v['lon'])])
    navaids.sort()

    if 'areas' not in tables:
        areas = previous['areas']
    if 'routes' not in tables:
        routes, points = previous['routes'], previous['points']
    if 'navaids' not in tables:
        navaids = previous['navaids']
    return {
        'schema': SCHEMA,
        'source': 'AIP Russia (Federal Air Transport Agency), www.caica.ru validaip: ENR 3.1.1, 3.1.2, 3.2, 3.3, 4.1, 5.1, 5.5',
        'airac': {'amdt': amdt, 'effective': effective},
        'documents': docs,
        'datum': 'PZ-90.11 as published (not converted to WGS-84; the difference is a few metres)',
        'region': 'east of 95E or west of 160W',
        'notes': 'i: ring interpolated from published arcs or an ellipse. b: an edge along the state border is a straight line between its published ends.',
        **({'retrieved': retrieved} if retrieved else {}),
        'counts': {'areas': len(areas), 'routes': len(routes), 'points': len(points), 'navaids': len(navaids)},
        'areas': dict(sorted(areas.items())),
        'routes': dict(sorted(routes.items())),
        'points': dict(sorted(points.items())),
        'navaids': navaids,
    }


def _coord_ok(p):
    return (isinstance(p, list) and len(p) == 2 and all(isinstance(x, (int, float)) for x in p)
            and -90 <= p[0] <= 90 and -180 <= p[1] <= 180)


def check(doc, previous=None, accept_drop=False):
    """Raise ValueError when `doc` must not replace `previous`.

    accept_drop: a person has confirmed that a table really shrank by more than
    MAX_DROP (the AIP was reorganised). The floors still apply.
    """
    if doc.get('schema') != SCHEMA:
        raise ValueError('wrong schema')
    for name, floor in FLOORS.items():
        n = len(doc[name])
        if n < floor:
            raise ValueError('%s: %d, fewer than %d' % (name, n, floor))
        if previous and not accept_drop and n < len(previous[name]) * (1 - MAX_DROP):
            raise ValueError('%s: %d, down from %d' % (name, n, len(previous[name])))
    for key, a in doc['areas'].items():
        if not re.fullmatch(r'U[A-Z][PRDU]\d{1,4}[A-Z]?', key):
            raise ValueError('bad area id ' + key)
        if 'c' in a:
            ok = _coord_ok(a['c']) and 0 < a['r'] <= 500
        elif 'l' in a:
            ok = len(a['l']) >= 2 and all(map(_coord_ok, a['l'])) and 0 < a['w'] <= 100
        else:
            ok = len(a.get('p', [])) >= 4 and all(map(_coord_ok, a['p'])) and a['p'][0] == a['p'][-1]
        if not ok:
            raise ValueError('bad geometry for ' + key)
    for key, seq in doc['routes'].items():
        if len(seq) < 2 or any(p not in doc['points'] for p in seq):
            raise ValueError('bad route ' + key)
    if not all(map(_coord_ok, doc['points'].values())):
        raise ValueError('bad point')
    for v in doc['navaids']:
        if len(v) != 6 or not _coord_ok(v[4:6]) or not v[0]:
            raise ValueError('bad navaid %r' % (v,))
    if previous:
        if amdt_key(doc['airac']['amdt']) < amdt_key(previous['airac']['amdt']) or doc['airac']['effective'] < previous['airac']['effective']:
            raise ValueError('older than the saved version %s' % previous['airac']['amdt'])


def main(argv):
    args = list(argv)
    previous = retrieved = None
    if '--previous' in args:
        i = args.index('--previous')
        path = args.pop(i + 1)
        args.pop(i)
        if os.path.exists(path):
            previous = json.load(open(path, encoding='utf-8'))
    if '--retrieved' in args:
        i = args.index('--retrieved')
        retrieved = args.pop(i + 1)
        args.pop(i)
    out, tables_dir, text_dir = args
    tables = {n: json.load(open(os.path.join(tables_dir, n + '.json'), encoding='utf-8'))
              for n in ('areas', 'routes', 'navaids')}
    texts = {name: open(os.path.join(text_dir, rel), encoding='utf-8', errors='replace').read()
             for name, rel in DOCUMENTS.items()}
    doc = build(tables, texts, retrieved)
    try:
        check(doc, previous)
    except ValueError as error:
        print('::error::Russian AIP extract rejected: %s' % error)
        return 1
    with open(out + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, separators=(',', ':'))
        f.write('\n')
    os.replace(out + '.tmp', out)
    print('AIRAC AMDT %s (%s): %s' % (doc['airac']['amdt'], doc['airac']['effective'],
                                       ', '.join('%s %d' % kv for kv in doc['counts'].items())))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
