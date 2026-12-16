import test from 'node:test';
import assert from 'node:assert/strict';
import {
  launchGeom, usesEstimate, filterLaunches, drawable, shotsByYear, recentEvents, siteHabit, peakHours, bearingMedian,
  median, lo, hi, fmtRange, outcomeOf, EMPTY_FILTER, pressLink, fallText,
} from '../../nksite/js/data.mjs';

const P = (v, basis = 'published', qual = null) => ({ v, basis, qual });
function L(o = {}) {
  return {
    id: 'x-1', event: 'x', seq: 1, date: '2026-12-10', time_jst: P('16:04'), kind: 'ballistic',
    missile: { key: 'kn-25', id_basis: 'cns' }, site: { key: 'chunghwa', lat: 38.875, lon: 125.926, basis: 'cns', text: null },
    bearing_deg: P(72, 'cns'), apogee_km: P(70), range_km: P(590),
    impact: { lat: 40.33, lon: 132.55, basis: 'computed', area_text: '日本海', eez: null }, irregular: null, outcome: null, sources: [], ...o,
  };
}

test('launchGeom：落下点が無ければ方位と飛距離から置く・最高高度が無ければ飛距離の 1/4 を仮に置く', () => {
  const g = launchGeom(L({ impact: { lat: null, lon: null, basis: null }, apogee_km: P(null, null) }));
  assert.ok(g && Math.abs(g.range - 590) < 1e-9);
  assert.equal(g.apogee, 590 / 4);
  assert.equal(g.apogeeGuessed, true);
  assert.equal(g.estimated, true);
  assert.equal(launchGeom(L({ site: { key: null, lat: null, lon: null } })), null);
  assert.equal(launchGeom(L({ impact: { lat: null, lon: null }, range_km: P(null, null) })), null);
});

test('推定の値を使う発の見分け', () => {
  assert.equal(usesEstimate(L()), false);
  assert.equal(usesEstimate(L({ range_km: P(500, 'provisional') })), true);
  assert.equal(usesEstimate(L({ impact: { lat: 40, lon: 132, basis: 'provisional' } })), true);
  const f = { ...EMPTY_FILTER, est: false };
  assert.equal(drawable(L({ apogee_km: P(51, 'provisional') }), f), false);
  assert.equal(drawable(L(), f), true);
});

test('絞り込み：年・弾種（不明を含む）・発射地・成否', () => {
  const xs = [
    L({ id: 'a', date: '2017-05-21', outcome: 'success' }),
    L({ id: 'b', date: '2022-01-05', missile: { key: null, id_basis: null }, outcome: 'failure' }),
    L({ id: 'c', date: '2026-12-10', site: { key: 'hodo', lat: 39.4, lon: 127.5 } }),
  ];
  const ids = (f) => filterLaunches(xs, { ...EMPTY_FILTER, ...f }).map((x) => x.id).join();
  assert.equal(ids({}), 'a,b,c');
  assert.equal(ids({ y0: 2020 }), 'b,c');
  assert.equal(ids({ y0: 2020, y1: 2022 }), 'b');
  assert.equal(ids({ missile: '_none' }), 'b');
  assert.equal(ids({ missile: 'kn-25' }), 'a,c');
  assert.equal(ids({ site: 'hodo' }), 'c');
  assert.equal(ids({ outcome: 'unknown' }), 'c');
  assert.equal(filterLaunches(xs, { ...EMPTY_FILTER, y0: 2026, y1: 2026 }, { ignoreYear: true }).length, 3);
  assert.equal(outcomeOf(L({ outcome: 'partial' })), 'unknown');
});

test('年ごとの発数は空の年も 0 で並べる', () => {
  const ys = shotsByYear([L({ date: '2020-01-01' }), L({ date: '2022-03-01' }), L({ date: '2022-04-01' })], 2020, 2022);
  assert.deepEqual(ys, [{ year: 2020, shots: 1 }, { year: 2021, shots: 0 }, { year: 2022, shots: 2 }]);
});

test('回ごとにまとめて新しい順', () => {
  const ev = recentEvents([L({ id: 'e1-2', event: 'e1', seq: 2 }), L({ id: 'e2-1', event: 'e2', date: '2026-12-11' }), L({ id: 'e1-1', event: 'e1', seq: 1 })]);
  assert.deepEqual(ev.map((e) => e.event), ['e2', 'e1']);
  assert.deepEqual(ev[1].launches.map((l) => l.id), ['e1-1', 'e1-2']);
});

test('最多の時間帯は日をまたいでよい', () => {
  const c = new Array(24).fill(0); c[23] = 5; c[0] = 5; c[1] = 5; c[12] = 4;
  const p = peakHours(c, 3);
  assert.deepEqual([p.start, p.end, p.n, p.total], [23, 1, 15, 19]);
  assert.equal(peakHours(new Array(24).fill(0)).share, null);
});

test('方位の中央値は北をまたいでも正しい', () => {
  assert.equal(Math.round(bearingMedian([350, 355, 5, 10, 20])), 5);
  assert.equal(bearingMedian([90, 70, 110]), 90);
  assert.equal(bearingMedian([]), null);
  assert.equal(median([3, 1, 2, null]), 2);
  assert.equal(median([1, 2, 3, 4]), 2.5);
});

test('地点の癖：半径 30 km の発だけを数える', () => {
  const xs = [
    L({ id: 'a-1', event: 'a', time_jst: P('06:10'), bearing_deg: P(80), date: '2019-01-01' }),
    L({ id: 'a-2', event: 'a', time_jst: P('06:40'), bearing_deg: P(90) }),
    L({ id: 'b-1', event: 'b', time_jst: P('16:00'), bearing_deg: P(100), missile: { key: 'hwasong-11a' } }),
    L({ id: 'far', event: 'c', site: { key: 'hodo', lat: 39.4, lon: 127.5 } }),
  ];
  const h = siteHabit(xs, 38.875, 125.926, 30);
  assert.equal(h.launches, 3); assert.equal(h.events, 2); assert.equal(h.firstYear, 2019);
  assert.equal(h.peak.n, 2); assert.equal(h.peak.start <= 6 && h.peak.end >= 6, true);
  assert.equal(h.bearingMedian, 90);
  assert.deepEqual(h.topMissile, { key: 'kn-25', n: 2 });
});

test('地点の癖：推定の飛距離は幅・中央値に入れず、数だけ返す', () => {
  const xs = [
    L({ id: 'a-1', event: 'a', range_km: P(300) }),
    L({ id: 'b-1', event: 'b', range_km: P(500) }),
    L({ id: 'c-1', event: 'c', range_km: P(3200, 'provisional', '弾種の実績の中央値') }),
    L({ id: 'd-1', event: 'd', range_km: P(null, null) }),
  ];
  const h = siteHabit(xs, 38.875, 125.926, 30);
  assert.deepEqual([h.rangeMin, h.rangeMax, h.rangeMedian, h.rangeN, h.rangeProvN], [300, 500, 400, 2, 1]);
  const only = siteHabit([L({ range_km: P(200, 'provisional') })], 38.875, 125.926, 30);
  assert.deepEqual([only.rangeMin, only.rangeMax, only.rangeMedian, only.rangeProvN], [null, null, null, 1]);
});

test('札のリンク：防衛省の版があるときだけ「防衛省の発表」、CNS だけなら CNS のデータベース', () => {
  const mod = { org: '防衛省・内閣官房', url: 'https://www.mod.go.jp/j/press/news/x.html', edition: '第1報' };
  const cns = { org: 'CNS North Korea Missile Test Database', url: 'https://www.nti.org/analysis/articles/cns-north-korea-missile-test-database/', edition: null };
  assert.deepEqual(pressLink([cns, mod]), { url: mod.url, label: '防衛省の発表' });
  const c = pressLink([cns]);
  assert.equal(c.label, 'CNS のデータベース'); assert.equal(c.url, cns.url);
  assert.notEqual(c.label, '防衛省の発表');
  assert.equal(pressLink([]), null); assert.equal(pressLink(undefined), null);
});

test('落下の欄：推定の落下点で海域の記載が無ければ「記載なし［推定］」にしない', () => {
  const f = fallText({ lat: 40.8, lon: 132.0, basis: 'provisional', area_text: null, eez: null });
  assert.equal(f.text, '推定の落下点（海域の記載なし）'); assert.equal(f.none, false); assert.equal(f.prov, false);
  assert.deepEqual(fallText({ basis: 'provisional', area_text: '日本海', eez: '外', lat: 1, lon: 1 }), { text: '日本海 ／ EEZ 外', prov: true, none: false });
  assert.deepEqual(fallText({ basis: null, area_text: null, eez: null }), { text: '記載なし', prov: false, none: true });
  assert.equal(fallText(undefined).none, true);
});

test('諸元の値（数値か {min, max}）', () => {
  assert.equal(lo({ min: 690, max: 800 }), 690); assert.equal(hi({ min: 690, max: 800 }), 800);
  assert.equal(lo(300), 300); assert.equal(hi({ min: 450, max: null }), null);
  assert.equal(fmtRange({ min: 690, max: 800 }, ' km'), '690〜800 km');
  assert.equal(fmtRange({ min: 15000, max: null }, ' km'), '15,000 km 以上');
  assert.equal(fmtRange({ min: null, max: 250 }), '250 まで');
  assert.equal(fmtRange(null), '—');
});
