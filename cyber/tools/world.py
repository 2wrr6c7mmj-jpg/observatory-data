"""最初の画面の地図の材料 cybersite/js/world.mjs を作る。
   python cyber/tools/world.py <world-atlas の countries-50m.json>
日本の近く（北緯36度・東経132度）を中心にした正距方位の平面に直し、海岸線と、陸に撒いた点（国つき）を書く。"""
import json, math, sys
from shapely import contains_xy, prepare
from shapely.geometry import LineString, shape
from shapely.ops import unary_union

LAT, LON, FAR = 36, 132, 118
ISC = '''/* world-atlas：Permission to use, copy, modify, and/or distribute this software for any purpose with or without fee is hereby granted, provided that the above copyright notice and this permission notice appear in all copies. THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE. */'''
R = math.pi / 180


def plane(lon, lat):
    a, b, d = LAT * R, lat * R, (lon - LON) * R
    c = math.acos(max(-1, min(1, math.sin(a) * math.sin(b) + math.cos(a) * math.cos(b) * math.cos(d))))
    t = math.atan2(math.sin(d) * math.cos(b), math.cos(a) * math.sin(b) - math.sin(a) * math.cos(b) * math.cos(d))
    return c / R * math.sin(t), c / R * math.cos(t)


def back(x, y):
    c, t, a = math.hypot(x, y) * R, math.atan2(x, y), LAT * R
    b = math.asin(math.sin(a) * math.cos(c) + math.cos(a) * math.sin(c) * math.cos(t))
    d = math.atan2(math.sin(t) * math.sin(c) * math.cos(a), math.cos(c) - math.sin(a) * math.sin(b))
    return (LON + d / R + 540) % 360 - 180, b / R


def main(path):
    w = json.load(open(path)); s, t = w['transform']['scale'], w['transform']['translate']; arcs = []
    for a in w['arcs']:
        x = y = 0; o = []
        for p in a:
            x += p[0]; y += p[1]; o.append((x * s[0] + t[0], y * s[1] + t[1]))
        arcs.append(o)
    use, lands = {}, {}
    for g in w['objects']['countries']['geometries']:
        polys = [g['arcs']] if g['type'] == 'Polygon' else g.get('arcs', [])
        for p in polys:
            for ring in p:
                for i in ring: use[i if i >= 0 else ~i] = use.get(i if i >= 0 else ~i, 0) + 1
        def line(ring):
            o = []
            for i in ring: o += (arcs[i] if i >= 0 else arcs[~i][::-1])[1 if o else 0:]
            return o
        lands[g.get('id')] = lands.get(g.get('id'), []) + [shape({'type': 'Polygon', 'coordinates': [line(r) for r in p]}).buffer(0) for p in polys]
    coast = []
    for i, a in enumerate(arcs):
        if use.get(i) != 1: continue
        run = []
        for lon, lat in a:
            q = plane(lon, lat); edge = abs(abs(lon) - 180) < .01 or lat < -60
            if edge or math.hypot(*q) > FAR:
                if len(run) > 1: coast.append(run)
                run = []
            else: run.append(q)
        if len(run) > 1: coast.append(run)
    out = []
    for c in coast:
        far = min(math.hypot(*p) for p in c); l = LineString(c)
        if l.length < .9 + far * .03: continue
        l = l.simplify(.07 + far * .0035); out.append([round(v, 1 if far > 30 else 2) for p in l.coords for v in p])
    mark = {'156': 1, '643': 2, '408': 3, '364': 4, '840': 5, '392': 6}
    every = {k: unary_union(v) for k, v in lands.items() if k != '010'}
    for g in every.values(): prepare(g)
    dots, step, n = [], 1.5, 0
    for j in range(int(-FAR / step), int(FAR / step) + 1):
        for i in range(int(-FAR / step), int(FAR / step) + 1):
            x, y = (i + (j % 2) / 2) * step, j * step * .87
            if math.hypot(x, y) > FAR: continue
            lon, lat = back(x, y)
            for k, g in every.items():
                if contains_xy(g, lon, lat): dots += [round(x * 100), round(y * 100), mark.get(k, 0)]; break
    text = ('// 地図の材料（cyber/tools/world.py が作る）。Natural Earth 1:50m の陸地（world-atlas 2.0.2、ISC ライセンス、Copyright 2013-2019 Michael Bostock）\n'
            f'{ISC}\n'
            f'export const CENTER = [{LAT}, {LON}];\nexport const COAST = {json.dumps(out, separators=(",", ":"))};\nexport const DOTS = {json.dumps(dots, separators=(",", ":"))};\n')
    open('cybersite/js/world.mjs', 'w').write(text); print(len(text), len(out), len(dots) // 3)


main(sys.argv[1])
