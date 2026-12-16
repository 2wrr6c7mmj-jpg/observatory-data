// 地図の陸地と発射地点の表を、画面（nksite/geo/）用に切り出す。手元で一度だけ回す。
//   node nk/tools/cut_land.mjs <land-50m.json（world-atlas の topojson）> [出力先=nksite/geo]
// 陸地：東経 105〜165・北緯 18〜60 の枠で切り、0.01 度に丸めた輪の並びにする。
// 発射地点：nk/sites.json の地点と運用基地から、画面に要る欄だけを写す。
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const BOX = { w: 105, e: 165, s: 18, n: 60 };

// topojson の弧を経緯度に戻す（量子化と差分の符号化を解く）
export function decodeArcs(topo) {
  const [kx, ky] = topo.transform.scale, [dx, dy] = topo.transform.translate;
  return topo.arcs.map((arc) => {
    let x = 0, y = 0;
    return arc.map(([ax, ay]) => { x += ax; y += ay; return [x * kx + dx, y * ky + dy]; });
  });
}

function ringFromArcs(arcs, idx) {
  const out = [];
  for (const i of idx) {
    const a = i < 0 ? arcs[~i].slice().reverse() : arcs[i];
    a.forEach((p, k) => { if (k > 0 || out.length === 0) out.push(p); });
  }
  return out;
}

export function polygonsOf(topo, objectName = 'land') {
  const arcs = decodeArcs(topo), polys = [];
  for (const g of topo.objects[objectName].geometries) {
    const list = g.type === 'Polygon' ? [g.arcs] : g.type === 'MultiPolygon' ? g.arcs : [];
    for (const poly of list) polys.push(poly.map((r) => ringFromArcs(arcs, r)));
  }
  return polys;
}

// Sutherland–Hodgman で長方形の枠に切る
export function clipRing(ring, box = BOX) {
  const edges = [
    [(p) => p[0] >= box.w, (a, b) => cut(a, b, 0, box.w)],
    [(p) => p[0] <= box.e, (a, b) => cut(a, b, 0, box.e)],
    [(p) => p[1] >= box.s, (a, b) => cut(a, b, 1, box.s)],
    [(p) => p[1] <= box.n, (a, b) => cut(a, b, 1, box.n)],
  ];
  function cut(a, b, k, v) {
    const t = (v - a[k]) / (b[k] - a[k]);
    const p = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
    p[k] = v;
    return p;
  }
  let pts = ring;
  for (const [inside, inter] of edges) {
    if (!pts.length) break;
    const out = [];
    for (let i = 0; i < pts.length; i++) {
      const cur = pts[i], prev = pts[(i + pts.length - 1) % pts.length];
      const ci = inside(cur), pi = inside(prev);
      if (ci) { if (!pi) out.push(inter(prev, cur)); out.push(cur); } else if (pi) out.push(inter(prev, cur));
    }
    pts = out;
  }
  return pts;
}

// 0.01 度に丸め、続く同じ点を落とす。平らな輪（3 点未満）は捨てる
export function roundRing(ring, step = 0.01) {
  const out = [];
  for (const [x, y] of ring) {
    const p = [Math.round(x / step) * step, Math.round(y / step) * step].map((v) => +v.toFixed(2));
    const q = out[out.length - 1];
    if (!q || q[0] !== p[0] || q[1] !== p[1]) out.push(p);
  }
  if (out.length > 1 && out[0][0] === out[out.length - 1][0] && out[0][1] === out[out.length - 1][1]) out.pop();
  return out.length >= 3 ? out : null;
}

export function cutLand(topo, box = BOX) {
  const rings = [];
  for (const poly of polygonsOf(topo)) {
    for (const ring of poly) {
      const r = roundRing(clipRing(ring, box));
      if (r) rings.push(r.flat());
    }
  }
  return rings;
}

export function siteTable(sites) {
  return {
    sites: sites.sites.map((s) => ({ key: s.key, name: s.name_ja, lat: s.lat, lon: s.lon, frequent: !!s.frequent, parent: s.parent ?? null })),
    bases: (sites.bases || []).map((b) => ({ key: b.key, name: b.name_ja, lat: b.lat, lon: b.lon })),
  };
}

const here = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(here, '..', '..');
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [, , topoPath, outDir = path.join(ROOT, 'nksite', 'geo')] = process.argv;
  if (!topoPath) { console.error('使い方：node nk/tools/cut_land.mjs <land-50m.json> [出力先]'); process.exit(2); }
  const topo = JSON.parse(fs.readFileSync(topoPath, 'utf8'));
  const land = {
    source: 'Natural Earth 1:50m の陸地（world-atlas 2.0.2 の land-50m.json、ISC ライセンス、Copyright 2013-2019 Michael Bostock）を切り出したもの',
    bbox: [BOX.w, BOX.s, BOX.e, BOX.n],
    rings: cutLand(topo),
  };
  fs.mkdirSync(outDir, { recursive: true });
  fs.writeFileSync(path.join(outDir, 'land.json'), JSON.stringify(land));
  const sites = JSON.parse(fs.readFileSync(path.join(ROOT, 'nk', 'sites.json'), 'utf8'));
  fs.writeFileSync(path.join(outDir, 'sites.json'), JSON.stringify(siteTable(sites), null, 0) + '\n');
  console.log('輪', land.rings.length, '点', land.rings.reduce((s, r) => s + r.length / 2, 0));
}
