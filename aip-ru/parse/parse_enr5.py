"""ENR 5.x areas (P/R/D etc.) -> areas.json with approximate geometry.
Usage: parse_enr5.py out.json enr5.1.txt [more...]"""
import json, math, re, sys
from common import COORD, dms, is_header, norm

ID = re.compile(r'^\s{0,3}(U[A-Z]{2,3}[PRD]?\d+[A-Z]?(?:\s?[A-ZА-Я]?\d?)?)\s*$')
ALT = re.compile(r'(\d{2,6}\s*(?:M|FT|м)?\s*/\s*\d{2,6}\s*(?:AGL|AMSL|AGL\s*|)|\bFL\s?\d{2,3}\b|\bGND\b|\bUNL\b|\bSFC\b|\bASL\b|\bMSL\b|\bAMSL\b|\d{2,6}\s*(?:AGL|AMSL))')
EN_COORD = re.compile(r'(\d{6}(?:\.\d+)?[NS])\s?(\d{7}(?:\.\d+)?[EW])')


def ll(s):
    m = COORD.search(s.replace('N', 'N ').replace('  ', ' '))
    return dms(m) if m else None


def dest(lat, lon, brg, km):
    R = 6371.0
    la, lo, b = map(math.radians, (lat, lon, brg))
    d = km / R
    la2 = math.asin(math.sin(la) * math.cos(d) + math.cos(la) * math.sin(d) * math.cos(b))
    lo2 = lo + math.atan2(math.sin(b) * math.sin(d) * math.cos(la), math.cos(d) - math.sin(la) * math.sin(la2))
    return round(math.degrees(la2), 6), round(math.degrees(lo2), 6)


def bearing(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def circle(c, km, n=48):
    pts = [dest(c[0], c[1], 360 * i / n, km) for i in range(n)]
    return pts + [pts[0]]


def geometry(en):
    """Build polygon from English lateral-limit text. Returns (kind, coords, approx_flags)."""
    t = ' '.join(en.split())
    m = re.search(r'Ellipse centre coordinates ' + EN_COORD.pattern + r'.{0,40}?axes ([\d.]+)\s*x\s*([\d.]+)\s*KM.{0,30}?axis (\d{3})', t)
    if m:
        c = ll(m.group(1) + ' ' + m.group(2))
        A, B, az = float(m.group(3)) / 2, float(m.group(4)) / 2, float(m.group(5))
        pts = []
        for i in range(48):
            th = 2 * math.pi * i / 48
            x, y = A * math.cos(th), B * math.sin(th)
            r = math.hypot(x, y)
            pts.append(dest(c[0], c[1], az + math.degrees(math.atan2(y, x)), r))
        return {'type': 'ellipse', 'center': c, 'axes_km': [A * 2, B * 2], 'azimuth': az}, pts + [pts[0]], []
    m = re.search(r'A circle radius of ([\d.]+)\s*(KM|M|М)\b centred at ' + EN_COORD.pattern, t)
    if m:
        c = ll(m.group(3) + ' ' + m.group(4))
        km = float(m.group(1)) / (1 if m.group(2) == 'KM' else 1000)
        return {'type': 'circle', 'center': c, 'radius_km': km}, circle(c, km), []
    m = re.search(r'centre line:\s*(.*?)±\s*([\d.]+)\s*KM', t)
    if m:
        line = [ll(a + ' ' + b) for a, b in EN_COORD.findall(m.group(1))]
        w = float(m.group(2))
        left, right = [], []
        for i, pt in enumerate(line):
            nb = line[i + 1] if i + 1 < len(line) else line[i - 1]
            b = bearing(pt, nb) if i + 1 < len(line) else (bearing(nb, pt))
            left.append(dest(pt[0], pt[1], b - 90, w))
            right.append(dest(pt[0], pt[1], b + 90, w))
        poly = left + right[::-1]
        return {'type': 'corridor', 'centerline': line, 'half_width_km': w}, poly + [poly[0]], []
    flags = []
    out = []
    # tokenise: coords and arc instructions
    tok = re.compile(r'(?P<arc>(?P<dir>clockwise|anticlockwise|counterclockwise|counter-clockwise) by arc of a circle radius of (?P<r>[\d.]+)\s*KM centred at (?P<c>' + EN_COORD.pattern + r') to (?P<to>' + EN_COORD.pattern + r'))|(?P<border>along the state border)|(?P<pt>' + EN_COORD.pattern + r')')
    pending_border = False
    for m in tok.finditer(t):
        if m.group('arc'):
            c = ll(m.group('c'))
            to = ll(m.group('to'))
            r = float(m.group('r'))
            if out:
                a0, a1 = bearing(c, out[-1]), bearing(c, to)
                cw = m.group('dir') == 'clockwise'
                span = (a1 - a0) % 360 if cw else -((a0 - a1) % 360)
                n = max(4, int(abs(span) / 7.5))
                out += [dest(c[0], c[1], a0 + span * i / n, r) for i in range(1, n)]
            out.append(to)
        elif m.group('border'):
            pending_border = True
            flags.append('state_border_straightened')
        else:
            out.append(ll(m.group('pt')))
    if len(out) >= 3:
        if out[0] != out[-1]:
            out.append(out[0])
        return {'type': 'polygon'}, out, flags
    return None, out, ['geometry_unparsed']


areas = []
for path in sys.argv[2:]:
    src = path.split('/')[-1].replace('.txt', '')
    cur = None
    for ln in map(norm, open(path, encoding='utf-8').read().splitlines()):
        m = ID.match(ln)
        if m:
            cur = {'id': m.group(1).replace(' ', ''), 'source': src, 'lines': []}
            areas.append(cur)
            continue
        if cur is None or is_header(ln):
            continue
        cur['lines'].append(ln.rstrip())

out = []
for a in areas:
    allfirst = []
    en, ru, limits, rem, notes = [], [], [], [], []
    in_note = False
    for ln in a['lines']:
        parts = [p for p in re.split(r'\s{3,}', ln.strip()) if p]
        if not parts:
            continue
        if re.match(r'^(Примечание|Note)\s*:', parts[0]):
            in_note = True
            continue
        if in_note:
            notes.append(ln.strip())
            continue
        first = parts[0]
        rest = parts[1:]
        if ALT.fullmatch(first.strip()) and not re.search(r'[NS]\s?\d{7}', first):
            rest = parts
            first = ''
        if first:
            allfirst.append(first)
            (ru if re.search(r'[А-Яа-яё]', first) else en).append(first)
        for p in rest:
            if ALT.search(p) and len(p) < 40:
                limits.append(p)
            else:
                rem.append(p)
    lateral_en = ' '.join(en)
    g, coords, flags = geometry(' '.join(allfirst))
    kind = re.match(r'U[A-Z]([PRDU])', a['id'])
    out.append({'id': a['id'], 'kind': {'P': 'prohibited', 'R': 'restricted', 'D': 'danger', 'U': 'uav_area'}.get(kind.group(1)) if kind else None,
                'fir_prefix': a['id'][:2], 'source': a['source'],
                'upper': limits[0] if limits else None, 'lower': limits[1] if len(limits) > 1 else None,
                'limits_raw': limits, 'hours_remarks': ' '.join(rem),
                'lateral_en': lateral_en or ' '.join(re.findall(r'(?:A circle|Ellipse|then|\d{6}[NS]).*', ' '.join(ru))), 'lateral_ru': ' '.join(ru), 'notes': ' '.join(notes),
                'geometry': g, 'polygon': coords if g else None, 'geometry_flags': flags})
json.dump(out, open(sys.argv[1], 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
print(len(out), 'areas', sum(1 for o in out if o['geometry']), 'with geometry')
