import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  YEAR_PRESETS, applyYearPreset, yearPresetOf, filterParts, isEmptyFilter, eventsFor, hourStats, weekdayOf, weekdayCounts,
  bearingSpan, siteHabits, salvoGaps, shotsPerEvent, followUps, trendsData, SITE_MIN_EVENTS, yearBars,
} from '../../nksite/js/habits.mjs';
import { EMPTY_FILTER, filterLaunches, shotsByYear } from '../../nksite/js/data.mjs';

const P = (v, basis = 'published') => ({ v, basis });
let n = 0;
function L(o = {}) {
  n++;
  return {
    id: `x-${n}`, event: `e${n}`, seq: 1, date: '2026-12-10', time_jst: P('16:04'), kind: 'ballistic',
    missile: { key: 'kn-25' }, site: { key: 'hodo', lat: 39.4, lon: 127.5, basis: 'cns' },
    bearing_deg: P(72, 'cns'), apogee_km: P(70), range_km: P(590), impact: {}, outcome: null, sources: [], ...o,
  };
}

test('年の札：全期間・直近 1 年・2022 年〜・2017 年〜。ほかの絞り込みは残す', () => {
  assert.deepEqual(YEAR_PRESETS.map((p) => p.label), ['全期間', 'この 1 年', '2022 年から', '2017 年から']);
  const today = '2026-12-16';
  const f0 = { ...EMPTY_FILTER, missile: 'kn-25', y0: 2019, y1: 2020 };
  const a = applyYearPreset(f0, 'last1', today);
  assert.deepEqual([a.d0, a.y0, a.y1, a.missile], ['2025-12-16', null, null, 'kn-25']);
  assert.equal(yearPresetOf(a, today), 'last1');
  const b = applyYearPreset(a, 'since2022', today);
  assert.deepEqual([b.d0, b.y0, b.y1], [null, 2022, null]);
  assert.equal(yearPresetOf(b, today), 'since2022');
  assert.equal(yearPresetOf(applyYearPreset(b, 'all', today), today), 'all');
  // 細かい範囲はどの札にも当たらない
  assert.equal(yearPresetOf(f0, today), null);
  assert.equal(yearPresetOf({ ...EMPTY_FILTER, y0: 2019 }, today), null);
});

test('絞り込みの中身は 1 行の部品に、何も絞っていなければ空', () => {
  const names = { missile: (k) => ({ 'kn-25': 'KN-25' }[k]), site: (k) => ({ hodo: '虎島半島' }[k]) };
  assert.deepEqual(filterParts(EMPTY_FILTER, names), []);
  assert.equal(isEmptyFilter(EMPTY_FILTER), true);
  const f = { ...EMPTY_FILTER, y0: 2022, missile: 'kn-25', site: 'hodo', outcome: 'failure', est: false };
  assert.deepEqual(filterParts(f, names), ['2022 年〜', 'KN-25', '虎島半島', '失敗', '推定の線を隠す']);
  assert.equal(isEmptyFilter(f), false);
  assert.deepEqual(filterParts({ ...EMPTY_FILTER, y0: 2017, y1: 2017 }), ['2017 年']);
  assert.deepEqual(filterParts({ ...EMPTY_FILTER, y1: 2019 }), ['〜2019 年']);
  assert.deepEqual(filterParts({ ...EMPTY_FILTER, d0: '2025-12-16' }), ['2025-12-16 から']);
  assert.deepEqual(filterParts({ ...EMPTY_FILTER, missile: '_none' }), ['種類不明']);
  assert.equal(isEmptyFilter({ ...EMPTY_FILTER, est: false }), false);
});

test('数える回：発の無い回は弾種・発射地・成否で絞っていないときだけ日付で数える', () => {
  const xs = [L({ event: 'a', date: '2020-01-01' }), L({ event: 'b', date: '2023-01-01', site: { key: 'sohae' } })];
  const E = [{ id: 'a', date: '2020-01-01', launches: ['x'] }, { id: 'b', date: '2023-01-01', launches: ['y'] }, { id: 'c', date: '2023-05-01', launches: [], shots: 2 }];
  const ids = (f) => eventsFor(E, xs, { ...EMPTY_FILTER, ...f }).map((e) => e.id).join();
  assert.equal(ids({}), 'a,b,c');
  assert.equal(ids({ y0: 2022 }), 'b,c');
  assert.equal(ids({ site: 'hodo' }), 'a');
});

test('時刻：推定の時刻と記載なしは数えず、最多の 3 時間を返す', () => {
  const xs = [L({ time_jst: P('05:10') }), L({ time_jst: P('06:40') }), L({ time_jst: P('07:00') }), L({ time_jst: P('16:00') }),
    L({ time_jst: P('06:00', 'provisional') }), L({ time_jst: P(null, null) })];
  const h = hourStats(xs);
  assert.deepEqual([h.n, h.prov, h.missing], [4, 1, 1]);
  assert.deepEqual([h.peak.start, h.peak.end, h.peak.n], [5, 7, 3]);
  assert.equal(h.counts.length, 24);
});

test('曜日は月曜を 0 に数える', () => {
  assert.equal(weekdayOf('2026-12-14'), 0); // 月
  assert.equal(weekdayOf('2026-12-20'), 6); // 日
  assert.deepEqual(weekdayCounts([{ date: '2026-12-14' }, { date: '2026-12-16' }, { date: '2026-12-16' }]), [1, 0, 2, 0, 0, 0, 0]);
});

test('方位の範囲は北をまたいでよい', () => {
  assert.deepEqual(bearingSpan([350, 10, 20, 0]), { min: 350, max: 20, median: 5, n: 4 });
  assert.deepEqual(bearingSpan([60, 90, 120]), { min: 60, max: 120, median: 90, n: 3 });
  assert.equal(bearingSpan([]), null);
});

test('発射地の癖の表：5 回以上の地点だけ。推定の値は除いて数え、除いた数を添える', () => {
  const xs = [];
  for (let i = 0; i < 5; i++) xs.push(L({ event: `h${i}`, date: `${2019 + i}-05-01`, time_jst: P(`0${5 + (i % 3)}:30`), bearing_deg: P(60 + i * 10), range_km: P(300 + i * 100) }));
  xs.push(L({ event: 'h0', seq: 2, missile: { key: 'hwasong-11a' }, range_km: P(3000, 'provisional'), time_jst: P('05:40') }));
  for (let i = 0; i < 4; i++) xs.push(L({ event: `s${i}`, site: { key: 'sohae' } }));
  const rows = siteHabits(xs);
  assert.equal(rows.length, 1, '4 回の地点は出さない');
  const r = rows[0];
  assert.deepEqual([r.key, r.events, r.launches, r.last], ['hodo', 5, 6, '2026-12-10']);
  assert.deepEqual([r.peak.start, r.peak.end, r.peak.n, r.timeN], [5, 7, 6, 6]);
  assert.deepEqual([r.bearing.min, r.bearing.max, r.bearing.n], [60, 100, 6]);
  assert.deepEqual([r.rangeMedian, r.rangeN, r.rangeProv], [500, 5, 1]);
  assert.deepEqual(r.missiles.map((m) => [m.key, m.n]), [['kn-25', 5], ['hwasong-11a', 1]]);
  assert.ok(Math.abs(r.missiles[0].share - 5 / 6) < 1e-12);
  assert.equal(siteHabits(xs, { minEvents: 4 }).length, 2);
});

test('続けて撃つ傾向：1 発目から 2 発目までの分・発数の割合・3 日以内の次の回', () => {
  const xs = [
    L({ event: 'a', seq: 1, time_jst: P('07:00') }), L({ event: 'a', seq: 2, time_jst: P('07:12') }),
    L({ event: 'b', seq: 1, time_jst: P('23:55') }), L({ event: 'b', seq: 2, time_jst: P('00:05') }),
    L({ event: 'c', seq: 1, time_jst: P('05:00') }), L({ event: 'c', seq: 2, time_jst: P('05:30', 'provisional') }),
    L({ event: 'd', seq: 1, time_jst: P('05:00') }),
  ];
  const g = salvoGaps(xs);
  assert.deepEqual([g.n, g.same, g.q1, g.median, g.q3], [2, 0, 10.5, 11, 11.5]);
  const E = [{ date: '2026-01-01', shots: 1 }, { date: '2026-01-03', shots: 2 }, { date: '2026-01-03', shots: 3 }, { date: '2026-02-01', shots: null }, { date: '2026-02-04', shots: 1 }];
  assert.deepEqual(shotsPerEvent(E), { one: 2, two: 1, more: 1, open: 1, n: 5 });
  const f = followUps(E, 3);
  assert.deepEqual([f.n, f.near, f.same], [4, 2, 1]);
  assert.equal(f.share, 0.5);
});

test('年ごとの数は地図の年ごとの数と同じ数え方', () => {
  const xs = [L({ date: '2020-01-01' }), L({ date: '2022-01-01' }), L({ date: '2022-03-01', site: { key: 'sohae' } })];
  const f = { ...EMPTY_FILTER, site: 'hodo', y0: 2022 };
  const a = shotsByYear(filterLaunches(xs, f, { ignoreYear: true }), 2020, 2022);
  assert.deepEqual(a.map((y) => y.shots), [1, 0, 1]);
});

test('実データ：表の行はどれも 5 回以上で、母数は絞り込みの発の数を超えない', () => {
  const L0 = JSON.parse(readFileSync(new URL('../../docs/data/nk/launches.json', import.meta.url)));
  const rows = siteHabits(L0);
  assert.ok(rows.length > 0);
  for (const r of rows) {
    assert.ok(r.events >= 5, r.key);
    assert.ok(r.timeN + r.timeProv <= r.launches && r.rangeN + r.rangeProv <= r.launches, r.key);
  }
  const h = hourStats(L0);
  assert.equal(h.n + h.prov + h.missing, L0.length);
});

test('続けて撃つ傾向：2 発に同じ時刻が付いた回は数えずに除いた数を返し、幅は四分位で出す', () => {
  const pair = (ev, t1, t2) => [L({ event: ev, seq: 1, time_jst: P(t1) }), L({ event: ev, seq: 2, time_jst: P(t2) })];
  const xs = [
    ...pair('a', '07:00', '07:00'), ...pair('b', '05:00', '05:00'),
    ...pair('c', '07:00', '07:10'), ...pair('d', '07:00', '07:20'), ...pair('e', '07:00', '07:30'), ...pair('f', '07:00', '07:40'),
    ...pair('g', '06:33', '19:24'),
  ];
  const g = salvoGaps(xs);
  assert.deepEqual([g.n, g.same], [5, 2]);
  assert.ok(!g.gaps.includes(0));
  assert.deepEqual([g.q1, g.median, g.q3], [20, 30, 40], '771 分の外れ値に幅を引かれない');
  assert.equal(salvoGaps([...pair('a', '07:00', '07:00')]).median, null);
});

const REAL_L = JSON.parse(readFileSync(new URL('../../docs/data/nk/launches.json', import.meta.url)));
const REAL_E = JSON.parse(readFileSync(new URL('../../docs/data/nk/events.json', import.meta.url)));

test('実データ：続けて撃つ傾向に 0 分は入らず、同じ時刻の回を別に数える', () => {
  const g = salvoGaps(REAL_L);
  assert.ok(g.same >= 9, String(g.same));
  assert.ok(g.n > 0 && !g.gaps.includes(0));
  assert.ok(g.q1 <= g.median && g.median <= g.q3 && g.q3 < 771);
});

// 記録に新しい発射が入っても落ちないように、回と発の数そのもの（2026-12 は 92 回・131 発）は確かめず、
// 記録からじかに数えた数との一致と、作りから必ず成り立つ関係だけを確かめる
test('実データ：傾向と分析の数は絞り込みに追う（2022 年〜の発と回だけを数える）', () => {
  const f = { ...EMPTY_FILTER, y0: 2022 };
  const T = trendsData(REAL_L, REAL_E, f);
  const year = (x) => +x.date.slice(0, 4);
  // 数える発は 2022 年からの発のすべて。数える回は、その発を持つ回と、発の記録が無い 2022 年からの回
  assert.ok(T.F.length > 0 && T.F.every((l) => year(l) >= 2022));
  assert.equal(T.F.length, REAL_L.filter((l) => year(l) >= 2022).length);
  const withRows = new Set(T.F.map((l) => l.event)).size;
  assert.equal(T.EV.length, withRows + REAL_E.filter((e) => !e.launches.length && year(e) >= 2022).length);
  assert.equal(T.hours.n + T.hours.prov + T.hours.missing, T.F.length, '時刻の表は絞り込みの発から');
  assert.equal(T.weekdays.reduce((a, b) => a + b, 0), T.EV.length, '曜日は絞り込みの回から');
  assert.equal(T.shots.n, T.EV.filter((e) => e.source === 'mod').length, '防衛省の発数は防衛省の発表のある回だけ');
  assert.equal(T.cnsShots.n, T.EV.filter((e) => e.cns_shots != null).length);
  const siteLaunches = T.sites.reduce((a, r) => a + r.launches, 0);
  assert.ok(siteLaunches <= T.F.length, '発射地の表は絞り込みの発から');
  for (const r of T.sites) assert.ok(r.events >= SITE_MIN_EVENTS, r.key);
  // 全期間とは違う数になる（2021 年までの記録は減らない）
  const A = trendsData(REAL_L, REAL_E, EMPTY_FILTER);
  assert.equal(A.F.length, REAL_L.length);
  assert.ok(T.F.length < A.F.length && T.EV.length < A.EV.length);
  assert.notEqual(A.hours.counts.join(), T.hours.counts.join());
});

test('実データ：発射地の表は、閾値を下げた表から 5 回以上の行だけを残した物', () => {
  assert.equal(SITE_MIN_EVENTS, 5);
  const f = { ...EMPTY_FILTER, y0: 2022 };
  const T = trendsData(REAL_L, REAL_E, f);
  const loose = siteHabits(T.F, { minEvents: 3 });
  assert.deepEqual(T.sites.map((r) => r.key), loose.filter((r) => r.events >= 5).map((r) => r.key));
  for (const r of trendsData(REAL_L, REAL_E, EMPTY_FILTER).sites) assert.ok(r.events >= 5, r.key);
});

test('年の棒：直近 1 年の始まりの年は一部だけ期間に入る', () => {
  const xs = [L({ date: '2024-06-01' }), L({ date: '2025-03-01' }), L({ date: '2025-12-20' }), L({ date: '2026-02-01' })];
  const f = applyYearPreset(EMPTY_FILTER, 'last1', '2026-12-16');
  const ys = yearBars(xs, f, 2024, 2026);
  assert.deepEqual(ys.map((y) => [y.year, y.state, y.shots, y.inShots]), [[2024, 'off', 1, 0], [2025, 'part', 2, 1], [2026, 'in', 1, 1]]);
  const g = yearBars(xs, { ...EMPTY_FILTER, y0: 2025 }, 2024, 2026);
  assert.deepEqual(g.map((y) => y.state), ['off', 'in', 'in']);
  assert.deepEqual(yearBars(xs, { ...EMPTY_FILTER, d0: '2025-01-01' }, 2024, 2026).map((y) => y.state), ['off', 'in', 'in']);
});

test('傾向の数：日の出・月・束は絞り込みに追い、今とその前は期間の絞り込みを外す', () => {
  const xs = [
    L({ event: 'a', date: '2026-12-10', time_jst: P('16:04'), site: { key: 'chunghwa', lat: 38.875, lon: 125.926 } }),
    L({ event: 'b', date: '2026-10-03', time_jst: P('06:36'), site: { key: 'wonsan', lat: 39.1667, lon: 127.4833 } }),
    L({ event: 'c', date: '2026-10-05', time_jst: P('12:00'), site: { key: 'wonsan', lat: 39.1667, lon: 127.4833 } }),
    L({ event: 'd', date: '2022-03-05', time_jst: P('08:48'), site: { key: 'wonsan', lat: 39.1667, lon: 127.4833 }, missile: { key: 'scud-c' } }),
    L({ event: 'e', date: '2022-03-16', time_jst: null, site: { key: null, lat: null, lon: null } }),
  ];
  const E = xs.map((l) => ({ id: l.event, date: l.date, launches: [l.id], shots: 1 }));
  const T = trendsData(xs, E, { ...EMPTY_FILTER, y0: 2026 }, '2026-12-22');
  assert.deepEqual([T.sun.parts.n, T.sun.parts.day, T.sun.parts.morning, T.sun.skipped], [3, 2, 1, 0]);
  assert.equal(T.sun.bins.length, 17);
  assert.equal(T.sun.bins.reduce((s, r) => s + r.now, 0), 3);
  assert.equal(T.sun.today.key, 'wonsan');
  assert.deepEqual([T.months[9], T.months[11], T.months[2]], [2, 1, 0]);
  assert.deepEqual([T.clusters.days, T.clusters.bundles], [3, 1]);
  assert.deepEqual([T.shift.now.events, T.shift.prev.events, T.shift.prev.parts.n], [3, 2, 1]);   // 期間の絞り込みを外す
  assert.deepEqual([T.years[0].year, T.years.at(-1).year], [2012, 2026]);
  const M = trendsData(xs, E, { ...EMPTY_FILTER, missile: 'scud-c' }, '2026-12-22');
  assert.deepEqual([M.shift.now.events, M.shift.prev.events, M.sun.today.key], [0, 1, 'wonsan']);    // 弾種の絞り込みは当てる
  const Z = trendsData(xs, E, { ...EMPTY_FILTER, site: 'sohae' }, '2026-12-22');
  assert.deepEqual([Z.sun.parts.n, Z.sun.today, Z.clusters.days], [0, null, 0]);
  const S = trendsData(xs, E, { ...EMPTY_FILTER, y0: 2022, y1: 2022 }, '2026-12-22');
  assert.equal(S.sun.skipped, 1);                                                                    // 時刻と座標の無い回
});

// ---- ここから下は計画の試験に足した分 ----
test('傾向の数：発の記録が無い回は別に数え、今日の日の出は 1 発目の最も多い地点（同数は鍵の順）か絞り込んだ発射地で出す', async () => {
  const { sunTimesJst } = await import('../../nksite/js/sun.mjs');
  const W = { key: 'wonsan', lat: 39.1667, lon: 127.4833 }, C = { key: 'chunghwa', lat: 38.875, lon: 125.926 };
  const xs = [
    L({ event: 'a', date: '2026-10-03', time_jst: P('06:36'), site: W }),
    L({ event: 'b', date: '2026-10-05', time_jst: P('12:00'), site: C }),
    L({ event: 'c', date: '2026-10-07', time_jst: P('12:00'), site: { key: null, lat: null, lon: null } }),
    L({ event: 'd', date: '2026-10-09', time_jst: P('05:00', 'provisional'), site: { key: 'sinpo', lat: 40.03, lon: 128.18 } }),
  ];
  const E = [...xs.map((l) => ({ id: l.event, date: l.date, launches: [l.id], shots: 1 })), { id: 'z', date: '2026-10-20', launches: [], shots: null }];
  const T = trendsData(xs, E, EMPTY_FILTER, '2026-12-22');
  assert.deepEqual([T.EV.length, T.sun.parts.n, T.sun.skipped, T.sun.noRows], [5, 2, 2, 1]);
  assert.equal(T.EV.length, T.sun.offs.length + T.sun.skipped + T.sun.noRows, '数える回は 3 つに分かれて余らない');
  assert.deepEqual(T.sun.today, { key: 'chunghwa', ...sunTimesJst('2026-12-22', C.lat, C.lon) });
  // 発射地で絞ると発の記録が無い回は数える回に入らない。期間で 0 発になっても、地点の座標は全部の発から取る
  const S = trendsData(xs, E, { ...EMPTY_FILTER, site: 'wonsan', y0: 2030 }, '2026-12-22');
  assert.deepEqual([S.F.length, S.EV.length, S.sun.noRows, S.sun.skipped], [0, 0, 0, 0]);
  assert.deepEqual(S.sun.today, { key: 'wonsan', ...sunTimesJst('2026-12-22', W.lat, W.lon) });
  assert.deepEqual([S.shift.now.events, S.shift.now.parts.morning], [1, 1], '今とその前は期間の絞り込みを外す');
});

test('傾向の数：今の分は、直近 24 か月の始まりの日を含む', () => {
  const A = { key: 'pyongyang', lat: 39.2002, lon: 125.6733 };
  const xs = [L({ event: 'a', date: '2024-12-22', time_jst: P('08:00'), site: A }), L({ event: 'b', date: '2024-12-21', time_jst: P('08:00'), site: A })];
  const E = xs.map((l) => ({ id: l.event, date: l.date, launches: [l.id], shots: 1 }));
  const T = trendsData(xs, E, EMPTY_FILTER, '2026-12-22');
  assert.deepEqual(T.sun.bins.map((r) => [r.n, r.now]).filter(([n]) => n), [[2, 1]]);
  assert.deepEqual([T.shift.now.parts.n, T.shift.prev.parts.n], [1, 1]);
  assert.equal(T.years.length, 15);
  assert.deepEqual(T.years.filter((y) => y.events).map((y) => [y.year, y.events, y.parts.morning]), [[2024, 2, 2]]);
});

test('実データ：日の出の差に数える回・数えない回・発の記録が無い回で、数える回を余さず分ける', () => {
  for (const f of [EMPTY_FILTER, { ...EMPTY_FILTER, y0: 2022 }, { ...EMPTY_FILTER, missile: '_none' }, { ...EMPTY_FILTER, site: 'pyongyang' }]) {
    const T = trendsData(REAL_L, REAL_E, f, '2026-12-22');
    assert.equal(T.sun.offs.length + T.sun.skipped + T.sun.noRows, T.EV.length, JSON.stringify(f));
    assert.equal(T.sun.bins.reduce((s, r) => s + r.n, 0), T.sun.parts.n);
    assert.equal(T.sun.parts.morning + T.sun.parts.day + T.sun.parts.night, T.sun.parts.n);
    assert.equal(T.months.reduce((a, b) => a + b, 0), T.EV.length, '月は数える回から');
    assert.ok(T.clusters.inBundle <= T.clusters.days && T.clusters.days <= T.EV.length);
    assert.ok(T.shift.now.parts.n <= T.shift.now.launches && T.shift.prev.parts.n <= T.shift.prev.launches, '朝昼夜に数える回は、その期間の発の数を超えない');
  }
});

// ---- ここから下は審査の後の直しで足した分 ----
test('傾向の数：期間を「直近 1 年」（d0）で絞っても、今とその前・年ごとの表は期間を外して数える', () => {
  const A = { key: 'pyongyang', lat: 39.2002, lon: 125.6733 };
  const today = '2026-12-22';
  const xs = [
    L({ event: 'a', date: '2026-06-01', time_jst: P('16:00'), site: A }),   // 直近 1 年の中
    L({ event: 'b', date: '2025-06-01', time_jst: P('06:00'), site: A }),   // 直近 24 か月の中で、直近 1 年の外
    L({ event: 'c', date: '2022-06-01', time_jst: P('06:00'), site: A }),   // その前の 60 か月
  ];
  const E = xs.map((l) => ({ id: l.event, date: l.date, launches: [l.id], shots: 1 }));
  const f = applyYearPreset(EMPTY_FILTER, 'last1', today);
  assert.deepEqual([f.d0, f.y0, f.y1], ['2025-12-22', null, null]);
  const T = trendsData(xs, E, f, today), N = trendsData(xs, E, EMPTY_FILTER, today);
  assert.deepEqual([T.EV.length, T.F.length, T.sun.parts.n, T.months.reduce((a, b) => a + b, 0), T.clusters.days], [1, 1, 1, 1, 1], '棒・月・束は期間に追う');
  assert.deepEqual([T.shift.now.events, T.shift.now.launches, T.shift.now.parts.n, T.shift.now.parts.morning, T.shift.prev.events, T.shift.prev.parts.morning], [2, 2, 2, 1, 1, 1]);
  assert.deepEqual(T.shift, N.shift, '今とその前は期間を外す');
  assert.deepEqual(T.years, N.years, '年ごとの表も期間を外す');
  // 弾種の絞り込みは、期間を外した数にも当てる
  const M = trendsData(xs, E, { ...f, missile: 'scud-c' }, today);
  assert.deepEqual([M.shift.now.events, M.shift.prev.events], [0, 0]);
});
