import test from 'node:test';
import assert from 'node:assert/strict';
import { monthsBack, periodWindows, periodRow, nowAndBefore, yearRows, NOW_MONTHS, PREV_MONTHS } from '../../nksite/js/shift.mjs';

const P = (v, basis = 'published') => ({ v, basis });
const AIR = { key: 'pyongyang', lat: 39.2002, lon: 125.6733 };
let n = 0;
const L = (date, time, o = {}) => ({ id: `x${++n}`, event: `e${n}`, seq: 1, date, time_jst: time ? P(time) : null, site: AIR, missile: { key: null }, ...o });

test('月を遡る：その日が無い月は末日', () => {
  assert.deepEqual([NOW_MONTHS, PREV_MONTHS], [24, 60]);
  assert.equal(monthsBack('2026-12-22', 24), '2024-12-22');
  assert.equal(monthsBack('2026-12-22', 84), '2019-12-22');
  assert.equal(monthsBack('2024-02-29', 12), '2023-02-28');
  assert.equal(monthsBack('2026-03-31', 1), '2026-02-28');
  assert.equal(monthsBack('2026-01-15', 2), '2025-11-15');
  assert.deepEqual(periodWindows('2026-12-22'), { now: { from: '2024-12-22', to: '2026-12-22' }, prev: { from: '2019-12-22', to: '2024-12-21' } });
});

test('今とその前：両端を含み、発の無い回も回数に数える', () => {
  const Lp = [L('2024-12-22', '16:00'), L('2026-12-22', '08:00'), L('2024-12-21', '08:00'), L('2019-12-22', null), L('2019-12-21', '08:00')];
  const Ep = [...Lp.map((l) => ({ id: l.event, date: l.date, launches: [l.id] })), { id: 'z', date: '2025-06-01', launches: [], shots: 2 }];
  const { now, prev } = nowAndBefore(Lp, Ep, '2026-12-22');
  assert.deepEqual([now.events, now.launches, now.parts.n, now.parts.day, now.parts.morning], [3, 2, 2, 1, 1]);
  assert.deepEqual([prev.events, prev.launches, prev.parts.n, prev.parts.morning], [2, 2, 1, 1]);
  assert.deepEqual([now.from, now.to, prev.from, prev.to], ['2024-12-22', '2026-12-22', '2019-12-22', '2024-12-21']);
  const none = periodRow([], [], '2024-12-22', '2026-12-22');
  assert.deepEqual([none.events, none.launches, none.parts.n], [0, 0, 0]);
});

test('年ごと：0 回の年も 1 行', () => {
  const Lp = [L('2022-03-05', '08:00'), L('2024-01-14', '14:53')];
  const Ep = Lp.map((l) => ({ id: l.event, date: l.date, launches: [l.id] }));
  const ys = yearRows(Lp, Ep, 2022, 2024);
  assert.deepEqual(ys.map((y) => [y.year, y.events, y.launches, y.parts.n]), [[2022, 1, 1, 1], [2023, 0, 0, 0], [2024, 1, 1, 1]]);
});

// ---- ここから下は計画の試験に足した分（月の末日と年またぎ） ----
test('今日が月の末日：その日が無い月は末日にし、今とその前は重ならずに続く', () => {
  assert.equal(monthsBack('2024-03-31', 1), '2024-02-29');
  assert.equal(monthsBack('2026-05-31', 3), '2026-02-28');
  assert.equal(monthsBack('2026-01-31', 1), '2025-12-31');
  assert.equal(monthsBack('2026-12-22', 0), '2026-12-22');
  assert.deepEqual(periodWindows('2028-02-29'), { now: { from: '2026-02-28', to: '2028-02-29' }, prev: { from: '2021-02-28', to: '2026-02-27' } });
  assert.deepEqual(periodWindows('2026-12-31'), { now: { from: '2024-12-31', to: '2026-12-31' }, prev: { from: '2019-12-31', to: '2024-12-30' } });
  assert.deepEqual(periodWindows('2027-01-01').prev, { from: '2020-01-01', to: '2024-12-31' });
});

test('今とその前：1 発目は範囲の中の発から選び、時刻の無い回は朝昼夜に数えない', () => {
  const Lp = [
    L('2026-06-01', '05:20', { event: 'a', seq: 2 }), L('2026-06-01', null, { event: 'a', seq: 1 }),   // 1 発目に時刻が無い回
    L('2026-06-02', '13:00', { event: 'b', seq: 1 }), L('2026-06-02', '13:05', { event: 'b', seq: 2 }),
  ];
  const Ep = [{ id: 'a', date: '2026-06-01', launches: ['x', 'y'] }, { id: 'b', date: '2026-06-02', launches: ['x', 'y'] }];
  const { now } = nowAndBefore(Lp, Ep, '2026-12-22');
  assert.deepEqual([now.events, now.launches, now.parts.n, now.parts.day], [2, 4, 1, 1]);
});
