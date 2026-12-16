import test from 'node:test';
import assert from 'node:assert/strict';
import { dest, km, bearing, arcHeight, arcPoints, makeProjection, merc, unmerc, dirName } from '../../nksite/js/geo.mjs';

const near = (a, b, eps, msg) => assert.ok(Math.abs(a - b) <= eps, `${msg ?? ''} ${a} ≈ ${b}`);

test('dest と km・bearing は互いに戻る', () => {
  const [lat, lon] = dest(39.2, 125.7, 72, 590);
  near(km(39.2, 125.7, lat, lon), 590, 0.01);
  near(bearing(39.2, 125.7, lat, lon), 72, 0.01);
});

test('bearing は 0 以上 360 未満', () => {
  near(bearing(40, 130, 41, 130), 0, 1e-6);
  near(bearing(40, 130, 40, 129), 270, 0.5);
  const b = bearing(40, 130, 41, 129.99);
  assert.ok(b >= 0 && b < 360);
});

test('弧の高さは 4*160*ln(1+apogee/25)*u*(1-u)', () => {
  near(arcHeight(100, 0.5), 160 * Math.log(5), 1e-9);
  assert.equal(arcHeight(100, 0), 0);
  assert.equal(arcHeight(100, 1), 0);
  assert.equal(arcHeight(-5, 0.5), 0);
});

test('arcPoints は発射地点で始まり落下点で終わる', () => {
  const g = { lat0: 39, lon0: 127, lat1: 40, lon1: 133, apogee: 100 };
  const p = arcPoints(g, 20);
  assert.equal(p.length, 21);
  near(p[0].lat, 39, 1e-9); near(p[0].lon, 127, 1e-9);
  near(p[20].lat, 40, 1e-6); near(p[20].lon, 133, 1e-6);
  assert.ok(p[10].h > p[5].h && p[10].h > p[15].h);
});

test('merc と unmerc は戻る', () => { near(unmerc(merc(39.5)), 39.5, 1e-9); });

test('投影：視点の中心は画面の決まった点に、unproject で戻る', () => {
  for (const view of [{ lon: 131, lat: 39, tilt: 58, rot: 0, zoom: 1 }, { lon: 128, lat: 37, tilt: 30, rot: 40, zoom: 2.5 }, { lon: 131, lat: 39, tilt: 0, rot: -90, zoom: 0.6 }]) {
    const P = makeProjection(view, 1000, 700);
    const c = P.pt(view.lon, view.lat);
    near(c[0], 500, 1e-6); near(c[1], 420, 1e-6);
    for (const [lon, lat] of [[125.7, 39.2], [135, 42], [130, 34]]) {
      const s = P.pt(lon, lat), g = P.unproject(s[0], s[1]);
      near(g[0], lon, 1e-6); near(g[1], lat, 1e-6);
    }
  }
});

test('投影：傾き 0 は真上から（高さで点が動かない）・傾けると高さは上へ', () => {
  const flat = makeProjection({ lon: 131, lat: 39, tilt: 0, rot: 0, zoom: 1 }, 800, 600);
  assert.deepEqual(flat.pt(131, 40).map(Math.round), flat.pt(131, 40, 0).map(Math.round));
  const t = makeProjection({ lon: 131, lat: 39, tilt: 60, rot: 0, zoom: 1 }, 800, 600);
  assert.ok(t.pt(131, 39, 300)[1] < t.pt(131, 39, 0)[1]);
  // 北は上（傾き 0・回転 0）
  assert.ok(flat.pt(131, 41)[1] < flat.pt(131, 39)[1]);
  // 回転 90 度（時計回り）で東が下に
  const r = makeProjection({ lon: 131, lat: 39, tilt: 0, rot: 90, zoom: 1 }, 800, 600);
  assert.ok(r.pt(133, 39)[1] > r.pt(131, 39)[1] + 10);
});

test('地平の向こうは null', () => {
  const P = makeProjection({ lon: 131, lat: 39, tilt: 72, rot: 0, zoom: 1 }, 800, 600);
  assert.equal(P.pt(131, 5), null);
  assert.equal(P.unproject(400, -5000), null);
});

test('16 方位', () => {
  assert.equal(dirName(0), '北'); assert.equal(dirName(72), '東北東'); assert.equal(dirName(359), '北'); assert.equal(dirName(180), '南');
});
