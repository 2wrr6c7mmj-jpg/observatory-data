import test from 'node:test';
import assert from 'node:assert/strict';
import { firstShots, sunOffset, offsets, daypartCounts, dominantPart, sunriseBins, BIN_LABELS, monthCounts, clusters } from '../../nksite/js/rhythm.mjs';

const P = (v, basis = 'published') => ({ v, basis });
const AIR = { key: 'pyongyang', lat: 39.2002, lon: 125.6733 };   // 2026-12-22 の日の出 07:53・日没 17:18
let n = 0;
const L = (o = {}) => ({ id: `x${++n}`, event: `e${n}`, seq: 1, date: '2026-12-22', time_jst: P('08:00'), site: AIR, missile: { key: null }, ...o });

test('朝・昼・夜と芯：端から 7 分以上離した時刻で', () => {
  const part = (t) => { const o = sunOffset(L({ time_jst: P(t) })); return [o.part, o.core]; };
  assert.deepEqual(part('07:15'), ['night', false]);    // 日の出の 38 分前
  assert.deepEqual(part('07:30'), ['morning', true]);   // 23 分前
  assert.deepEqual(part('08:45'), ['morning', true]);   // 52 分後
  assert.deepEqual(part('09:00'), ['morning', false]);  // 67 分後
  assert.deepEqual(part('10:45'), ['morning', false]);  // 172 分後
  assert.deepEqual(part('11:00'), ['day', false]);      // 187 分後
  assert.deepEqual(part('17:40'), ['day', false]);      // 日没の 22 分後
  assert.deepEqual(part('17:55'), ['night', false]);    // 37 分後
  assert.deepEqual(part('00:30'), ['night', false]);
});

test('数えない発：時刻なし・推定の時刻・座標なし', () => {
  assert.equal(sunOffset(L({ time_jst: null })), null);
  assert.equal(sunOffset(L({ time_jst: P('08:00', 'provisional') })), null);
  assert.equal(sunOffset(L({ site: { key: null, lat: null, lon: null } })), null);
});

test('1 発目は、渡した発のうち回ごとに seq が最小の発', () => {
  const xs = [L({ event: 'a', seq: 2, time_jst: P('08:20') }), L({ event: 'a', seq: 1, time_jst: P('08:00') }), L({ event: 'b', seq: 3, date: '2026-12-01', time_jst: P('16:00') })];
  assert.deepEqual(firstShots(xs).map((l) => [l.event, l.seq]), [['b', 3], ['a', 1]]);
  assert.deepEqual(firstShots([xs[0]]).map((l) => l.seq), [2]);   // 絞り込みで 1 発目が落ちたら、残った中の最小
  const c = daypartCounts(offsets(xs));
  assert.deepEqual([c.morning, c.day, c.night, c.core, c.n], [1, 1, 0, 1, 2]);
  assert.equal(dominantPart(c), 'morning');
  assert.equal(dominantPart(daypartCounts([])), null);
});

test('日の出からの差の棒：17 行、今の分を分けて数える', () => {
  assert.equal(BIN_LABELS.length, 17);
  assert.deepEqual([BIN_LABELS[0], BIN_LABELS[4], BIN_LABELS[16]], ['3時間より前', '日の出', '12時間より後']);
  const offs = offsets([L({ time_jst: P('08:10') }), L({ time_jst: P('07:30') }), L({ time_jst: P('16:00'), date: '2020-12-22' }), L({ time_jst: P('02:00') }), L({ time_jst: P('21:30') })]);
  const b = sunriseBins(offs, (o) => o.date >= '2024-12-22');
  assert.deepEqual(b.map((r) => r.n).filter(Boolean).length, 5);
  assert.deepEqual([b[4].n, b[4].now], [1, 1]);     // 08:10 は日の出の 17 分後
  assert.deepEqual([b[3].n, b[3].now], [1, 1]);     // 07:30 は 23 分前
  assert.deepEqual([b[12].n, b[12].now], [1, 0]);   // 2020 年の 16:00 は 8 時間台
  assert.equal(b[0].n, 1);                          // 02:00
  assert.equal(b[16].n, 1);                         // 21:30
  assert.deepEqual(sunriseBins([]).map((r) => r.n), new Array(17).fill(0));
});

test('月ごとの回数', () => {
  assert.deepEqual(monthCounts([{ date: '2022-03-05' }, { date: '2023-03-16' }, { date: '2022-12-18' }]), [0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 1]);
});

test('束：7 日以内でつなぎ、同じ日は 1 日に数える', () => {
  const ev = (...ds) => ds.map((date) => ({ date }));
  const c = clusters(ev('2022-01-01', '2022-01-05', '2022-01-12', '2022-03-01', '2022-03-20', '2022-03-22', '2022-03-22'));
  assert.deepEqual([c.days, c.runs, c.bundles, c.inBundle], [6, 3, 2, 5]);
  assert.equal(c.share, 5 / 6);
  assert.equal(c.medianDays, 2.5);
  assert.deepEqual(c.max, { from: '2022-01-01', to: '2022-01-12', days: 3, span: 12 });
  assert.deepEqual([c.between.n, c.between.median], [2, 33.5]);   // 48 日と 19 日
  const d = clusters(ev('2022-01-01', '2022-01-09'));             // 8 日あくとつながらない
  assert.deepEqual([d.runs, d.bundles, d.inBundle, d.max, d.medianDays], [2, 0, 0, null, null]);
  const z = clusters([]);
  assert.deepEqual([z.days, z.share, z.between.median], [0, null, null]);
});

// ---- ここから下は計画の試験に足した分（線引きの端） ----
import { sunTimesJst, hhmm } from '../../nksite/js/sun.mjs';

test('線引きの端：朝と芯は端を含み、夜は日の出の 30 分前より前と日没の 30 分後より後', () => {
  const s = sunTimesJst('2026-12-22', AIR.lat, AIR.lon), rise = Math.round(s.rise), set = Math.round(s.set);
  const at = (m) => { const o = sunOffset(L({ time_jst: P(hhmm(m)) })); return [o.part, o.core]; };
  assert.deepEqual(at(rise - 31), ['night', false]);
  assert.deepEqual(at(rise - 30), ['morning', true]);
  assert.deepEqual(at(rise + 60), ['morning', true]);
  assert.deepEqual(at(rise + 61), ['morning', false]);
  assert.deepEqual(at(rise + 180), ['morning', false]);
  assert.deepEqual(at(rise + 181), ['day', false]);
  assert.deepEqual(at(set + 30), ['day', false]);
  assert.deepEqual(at(set + 31), ['night', false]);
  const o = sunOffset(L({ time_jst: P(hhmm(rise - 30)) }));
  assert.deepEqual([o.date, o.min, o.fromRise, o.fromSet], ['2026-12-22', rise - 30, -30, rise - 30 - set]);
});

test('棒の行の端：60 分刻みで、行は差の始まりを含む', () => {
  const b = sunriseBins([-181, -180, -121, -1, 0, 59, 60, 719, 720].map((fromRise) => ({ fromRise })));
  assert.deepEqual(b.map((r) => r.n), [1, 2, 0, 1, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1]);
  assert.deepEqual(b.map((r) => r.label).slice(0, 7), ['3時間より前', '3時間前', '2時間前', '1時間前', '日の出', '1時間後', '2時間後']);
  assert.equal(b[15].label, '11時間後');
});

test('1 発目の並び：同じ日は回の id の順', () => {
  const xs = [L({ event: '2026-12-22-b' }), L({ event: '2026-12-22-a' }), L({ event: '2026-12-21-a', date: '2026-12-21' })];
  assert.deepEqual(firstShots(xs).map((l) => l.event), ['2026-12-21-a', '2026-12-22-a', '2026-12-22-b']);
});
