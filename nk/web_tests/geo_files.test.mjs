// 画面の地図の切り出し（nk/tools/cut_land.mjs）と、その出力（nksite/geo/）の形
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { clipRing, roundRing, siteTable, decodeArcs, BOX } from '../tools/cut_land.mjs';

test('輪を枠で切る', () => {
  const r = clipRing([[100, 30], [110, 30], [110, 40], [100, 40]]);
  assert.ok(r.every(([x, y]) => x >= BOX.w && x <= BOX.e && y >= BOX.s && y <= BOX.n));
  assert.ok(r.some(([x]) => x === 105));
  assert.deepEqual(clipRing([[0, 0], [1, 0], [1, 1]]), []);
});

test('丸めて続く同じ点と閉じの点を落とす', () => {
  assert.deepEqual(roundRing([[1.001, 2.002], [1.002, 2.001], [3, 4], [5, 6], [1.0, 2.0]]), [[1, 2], [3, 4], [5, 6]]);
  assert.equal(roundRing([[1, 1], [1.001, 1.001]]), null);
});

test('topojson の弧の差分を解く', () => {
  const a = decodeArcs({ transform: { scale: [0.5, 0.5], translate: [100, 10] }, arcs: [[[2, 2], [2, 0], [0, 4]]] });
  assert.deepEqual(a[0], [[101, 11], [102, 11], [102, 13]]);
});

test('発射地点の表は画面に要る欄だけ', () => {
  const t = siteTable({ sites: [{ key: 'k', name_ja: '地', lat: 1, lon: 2, frequent: true, parent: null, aliases_ko: ['x'] }], bases: [{ key: 'b', name_ja: '基', lat: 3, lon: 4, url: 'u' }] });
  assert.deepEqual(t, { sites: [{ key: 'k', name: '地', lat: 1, lon: 2, frequent: true, parent: null }], bases: [{ key: 'b', name: '基', lat: 3, lon: 4 }] });
});

test('nksite/geo の陸地と地点の形', () => {
  const land = JSON.parse(fs.readFileSync(new URL('../../nksite/geo/land.json', import.meta.url)));
  assert.deepEqual(land.bbox, [105, 18, 165, 60]);
  assert.ok(land.rings.length > 10);
  for (const r of land.rings) {
    assert.equal(r.length % 2, 0);
    for (let i = 0; i < r.length; i += 2) assert.ok(r[i] >= 105 && r[i] <= 165 && r[i + 1] >= 18 && r[i + 1] <= 60);
  }
  const s = JSON.parse(fs.readFileSync(new URL('../../nksite/geo/sites.json', import.meta.url)));
  assert.ok(s.sites.length > 0 && s.sites.every((x) => x.key && x.name && typeof x.lat === 'number'));
});
