// 地図の描画を軽くした計算が、前の描き方と同じ絵になることの確かめ
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { makeProjection, merc, heightDeg } from '../../nksite/js/geo.mjs';
import { landMask, maskAt, eachLandDot, stampDot, SEA, LAND, EDGE } from '../../nksite/js/landdots.mjs';

const read = (p) => readFileSync(new URL('../../nksite/' + p, import.meta.url), 'utf8');
const rings = JSON.parse(read('geo/land.json')).rings;
const mask = landMask(rings);

// 巻き数が 0 でなければ陸（canvas の塗りと同じ決まり）
function inLand(lon, lat) {
  let w = 0;
  for (const r of rings) {
    const n = r.length / 2;
    for (let i = 0; i < n; i++) {
      const j = (i + 1) % n, x1 = r[2 * i], y1 = r[2 * i + 1], x2 = r[2 * j], y2 = r[2 * j + 1];
      if ((y1 <= lat) !== (y2 <= lat) && lon < x1 + (x2 - x1) * (lat - y1) / (y2 - y1)) w += y2 > y1 ? 1 : -1;
    }
  }
  return w !== 0;
}

test('ptm は pt と同じ点を返す', () => {
  const P = makeProjection({ lon: 128, lat: 37, tilt: 56, rot: 40, zoom: 2.5 }, 1000, 700);
  for (const [lon, lat, h] of [[125.7, 39.2, 0], [135, 42, 300], [130, 34, 6000]]) {
    assert.deepEqual(P.ptm(lon, merc(lat), heightDeg(h, lat)), P.pt(lon, lat, h));
  }
});

test('陸の升目：海とした升目に陸は無く、陸とした升目に海は無い', () => {
  let land = 0, sea = 0;
  for (let lat = 18.03; lat < 60; lat += 0.37) for (let lon = 105.03; lon < 165; lon += 0.41) {
    const k = maskAt(mask, lon, lat);
    if (k === SEA) { sea++; assert.ok(!inLand(lon, lat), `海の升目に陸 ${lon},${lat}`); }
    if (k === LAND) { land++; assert.ok(inLand(lon, lat), `陸の升目に海 ${lon},${lat}`); }
  }
  assert.ok(land > 1000 && sea > 1000);
  assert.equal(maskAt(mask, 127.0, 38.0), LAND);   // 朝鮮半島の内陸
  assert.equal(maskAt(mask, 133.0, 39.0), SEA);    // 日本海
  assert.equal(maskAt(mask, 90, 40), SEA);         // 範囲の外
  assert.ok([...mask].includes(EDGE));
});

test('陸の点：前の描き方（全部の格子の点を陸の形で切り抜く）と同じ点が出る', () => {
  const stp = 0.13, box = { la0: Math.floor(33 / stp) * stp, la1: 43, lo0: Math.floor(124 / stp) * stp, lo1: 132 };
  const got = [];
  eachLandDot(mask, stp, box, (lon, m) => got.push([lon, m]));
  const want = [];
  for (let lat = box.la0; lat <= box.la1; lat += stp) for (let lon = box.lo0; lon <= box.lo1; lon += stp) {
    const j = ((lat * 977 + lon * 131) % 1 + 1) % 1;
    const x = lon + j * stp * 0.7, y = lat + ((j * 7) % 1) * stp * 0.7;
    if (inLand(x, y)) want.push([x, merc(y)]);
  }
  // 出した点は陸の点をすべて含む（海岸の近くの余りは、描くときに陸の形で切り抜く）
  assert.ok(want.length > 500 && got.length >= want.length);
  const near = (q) => got.some((g) => Math.abs(g[0] - q[0]) < 1e-5 && Math.abs(g[1] - q[1]) < 1e-5);
  const miss = want.filter((q) => !near(q));
  // 行と列を足し算でなく掛け算で進めるので、ずらしの端数が 1 をまたぐ点がごくまれに食い違う
  assert.ok(miss.length <= want.length * 0.005, `欠けた点 ${miss.length} / ${want.length}`);
  assert.ok(got.length < want.length * 1.6, '海の点を出しすぎない');
});

test('点を画素に重ねる：面積の分だけ濃く、重なりは上塗りと同じ', () => {
  const px = new Uint32Array(16);
  stampDot(px, 4, 4, 1, 1, 1, 0xeae3cf, 0.36);
  assert.equal(px[5] >>> 24, Math.round(0.36 * 255));
  assert.equal(px[5] & 0xffffff, 0xeae3cf);
  assert.equal(px.filter(Boolean).length, 1);
  stampDot(px, 4, 4, 1, 1, 1, 0xeae3cf, 0.36);
  assert.equal(px[5] >>> 24, Math.round((1 - 0.64 * 0.64) * 255));
  const q = new Uint32Array(16);
  stampDot(q, 4, 4, 0.5, 0, 1, 0xeae3cf, 0.4); // 2 画素に半分ずつ
  assert.equal(q[0] >>> 24, 51); assert.equal(q[1] >>> 24, 51);
  stampDot(q, 4, 4, 3.5, 3.5, 2.2, 0xeae3cf, 0.4); // 端からはみ出しても書かない
  assert.equal(q.length, 16);
});

test('地図は、動かない線の三角関数と海の点の計算を毎回やり直さない', () => {
  const map = read('js/map.mjs');
  const render = map.slice(map.indexOf('  render() {'));
  assert.ok(!render.includes('arcPoints('), '弧の点は setData で作って持つ');
  assert.ok(!/dest\(/.test(render.replace(/flatRing\([^)]*\)/g, '')), '輪の点は作って持つ');
  assert.ok(map.includes('eachLandDot(this.mask'));
  assert.ok(map.includes('this.renderBack(W, H, dpr)'));
});
