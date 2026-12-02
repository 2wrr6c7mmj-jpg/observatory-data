"""ENR 4.1 radio navigation aids -> navaids.json"""
import json, re, sys
from common import COORD, dms, is_header, norm

lines = list(map(norm, open(sys.argv[1], encoding='utf-8').read().splitlines()))
TYPES = r'(DVORDME|VORDME|DVOR|VOR|DME|NDB|TACAN|VORTAC|ILS|LOC|GP|MKR|OM|MM)'
ROW = re.compile(r'^([A-Z].*?)\s+' + TYPES + r'\s+([A-ZА-Я]{1,3})\s+([\d.,]+(?:\s+CH)?)\s+(\S+)\s+(' + COORD.pattern + r')(.*)$')
out, cur = [], None
for ln in lines:
    m = ROW.match(ln)
    if m:
        c = COORD.search(m.group(6))
        lat, lon = dms(c)
        tail = m.group(15)
        elev = re.match(r'\s*(?:\(\*\))?\s+(-?\d+)\b', tail)
        rem = re.split(r'\s{3,}', tail.strip())
        cur = {'name': m.group(1).strip(), 'type': m.group(2), 'ident': m.group(3),
               'freq': m.group(4), 'hours': m.group(5), 'lat': lat, 'lon': lon,
               'dme_elev_m': int(elev.group(1)) if elev else None,
               'name_ru': None, 'channel': None,
               'remarks': ' '.join(r for r in rem if r and r != '(*)' and not re.fullmatch(r'-?\d+', r) and not r.startswith('(*)'))}
        out.append(cur)
        continue
    if cur and not is_header(ln) and ln.strip():
        s = ln.strip()
        ch = re.search(r'CH \d+[XY]', ln)
        if ch:
            cur['channel'] = ch.group(0)
        # second line of a co-located pair (e.g. DVOR / DME): second coordinate = DME position
        c2 = COORD.search(ln)
        if c2 and cur.get('name_ru') is None:
            cur['dme_lat'], cur['dme_lon'] = dms(c2)
        first = re.split(r'\s{2,}', s)[0]
        if cur['name_ru'] is None and re.search(r'[А-Яа-я]', first):
            cur['name_ru'] = first
        rest = re.split(r'\s{3,}', s)
        extra = [r for r in rest[1:] if r.startswith('FRA') or (len(ln) - len(ln.lstrip()) > 100)]
        if extra:
            cur['remarks'] = (cur['remarks'] + ' ' + ' '.join(extra)).strip()
json.dump(out, open(sys.argv[2], 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
print(len(out), 'navaids')
