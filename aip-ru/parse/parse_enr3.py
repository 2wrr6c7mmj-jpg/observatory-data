"""ENR 3.x ATS routes -> routes.json
Each route: designator, total length, ordered points, and the segment between consecutive points
(track/reverse track, distance km, upper/lower limit, raw attribute text: width, FL direction, ATC unit, freq, notes)."""
import json, re, sys
from common import COORD, dms, is_header, norm

HDR = re.compile(r'^\s{0,12}([A-ZА-Я]{1,3}) ?(\d{1,4}[A-ZА-Я]?)\s+([\d.,]+)\s*(km|км|NM)\s*$')
PT = re.compile(r'^\s{0,6}(\S.*?)\s{2,}(' + COORD.pattern + r')(.*)$')
SEG1 = re.compile(r'^\s+(?:((?:RNAV|RNP)\s*[\d.]+)\s+)?(\d{3})°\s+([\d.]+)\s+(\S+)')
SEG2 = re.compile(r'^\s+(\d{3})°\s+(\S+)')

routes = []
for path in sys.argv[2:]:
    src = path.split('/')[-1].replace('.txt', '')
    cur = None
    seg = None
    for ln in map(norm, open(path, encoding='utf-8').read().splitlines()):
        if is_header(ln):
            continue
        rep = None
        syms = re.findall(r'[\ue000-\uf8ff]', ln)
        if '\uf070' in syms:
            rep = 'compulsory'
        elif '\uf072' in syms:
            rep = 'on_request'
        if re.match(r'^\s*▲', ln):
            rep = 'compulsory'
        elif re.match(r'^\s*[△∆]', ln):
            rep = 'on_request'
        ln = re.sub(r'[\ue000-\uf8ff▲△∆]', ' ', ln)
        m = HDR.match(ln)
        if m:
            cur = {'designator': m.group(1) + m.group(2), 'designator_raw': ln.strip().split('  ')[0],
                   'length': m.group(3).replace(',', '.') + ' ' + m.group(4), 'source': src,
                   'points': [], 'segments': [], 'notes': []}
            routes.append(cur)
            seg = None
            continue
        if cur is None:
            continue
        m = PT.match(ln)
        if m and not ln.strip().startswith(('FREQ', 'Note')):
            c = COORD.search(m.group(2))
            lat, lon = dms(c)
            name = m.group(1).strip()
            if cur['segments'] and 'to' not in cur['segments'][-1]:
                cur['segments'][-1]['to'] = re.sub(r'^\*', '', name.split()[0])
            cur['points'].append({'name': name, 'ident': re.sub(r'^\*', '', name.split()[0]), 'lat': lat, 'lon': lon,
                                  'reporting': rep, 'extra': m.group(11).strip()})
            seg = None
            continue
        s = ln.strip()
        if s.startswith(('Note', 'Примечани')) or (cur['notes'] and seg is None and s):
            cur['notes'].append(s)
            continue
        if s and cur['points']:
            if seg is None:
                seg = {'from': cur['points'][-1]['ident'], 'raw': []}
                cur['segments'].append(seg)
            seg['raw'].append(s)

ALT = r'(?:FL\s?\d{2,3}|\d{3,5}\s?\(\d{3,5}\)|\d{3,5}/\d{3,5}|GND|UNL)'
def finish(sg):
    raw = sg['raw']
    first2 = ' '.join(raw[:3])
    ns = re.search(r'\b((?:RNAV|RNP)\s*[\d.]+)', first2)
    tr = re.findall(r'(?<![\d.])(\d{3})°?(?=\s|$)', ' '.join(raw[:3]))
    tr = [t for t in tr if int(t) <= 360]
    alts = re.findall(ALT, ' '.join(raw[:3]))
    dist = re.search(r'(?<![\d/(])(\d{1,4}\.\d)(?![\d)])', first2)
    sg.update({'nav_spec': ns.group(1).replace(' ', ' ') if ns else None,
               'track': tr[0] if tr else None, 'reverse_track': tr[1] if len(tr) > 1 else None,
               'dist_km': float(dist.group(1)) if dist else None,
               'upper': alts[0] if alts else None, 'lower': alts[1] if len(alts) > 1 else None})

# link segments to "to" point
for r in routes:
    tail = [sg for sg in r['segments'] if 'to' not in sg]
    for sg in tail:
        r['notes'] += sg['raw']
    r['segments'] = [sg for sg in r['segments'] if 'to' in sg]
    for sg in r['segments']:
        finish(sg)
        sg['raw'] = ' | '.join(sg['raw'])
json.dump(routes, open(sys.argv[1], 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
print(len(routes), 'routes', sum(len(r['points']) for r in routes), 'route-points')
