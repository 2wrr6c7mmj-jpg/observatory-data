import test from 'node:test';
import assert from 'node:assert/strict';
import { intervalStats, nextWindow, quantile, addDays, daysBetween, todayJst, shotsBreakdown, topN, checkCounts, argmaxAll } from '../../nksite/js/stats.mjs';

test('日付の足し引き（月・年をまたぐ）', () => {
  assert.equal(addDays('2026-12-10', 32), '2027-01-11');
  assert.equal(daysBetween('2024-02-28', '2024-03-01'), 2);
});

test('日本時間の今日', () => {
  assert.equal(todayJst(Date.UTC(2026, 11, 15, 15, 30)), '2026-12-16');
  assert.equal(todayJst(Date.UTC(2026, 11, 15, 14, 30)), '2026-12-15');
});

test('四分位は線形補間', () => {
  assert.equal(quantile([1, 2, 3, 4], 0.5), 2.5);
  assert.equal(quantile([1, 2, 3, 4, 5], 0.25), 2);
  assert.equal(quantile([], 0.5), null);
});

test('回の間隔：同じ日の回は 0 日の間隔として数える', () => {
  const s = intervalStats(['2026-01-01', '2026-01-11', '2026-01-11', '2026-02-10']);
  assert.equal(s.n, 3);
  assert.deepEqual(s.quartiles, [5, 10, 20]);
});

test('次の発射の窓と今日の位置', () => {
  const w = nextWindow('2026-12-10', [5, 14, 32], '2026-12-16');
  assert.deepEqual([w.from, w.mid, w.to, w.elapsed, w.state], ['2026-12-15', '2026-12-24', '2027-01-11', 6, 'in']);
  assert.equal(nextWindow('2026-12-10', [5, 14, 32], '2026-12-12').state, 'before');
  assert.equal(nextWindow('2026-12-10', [5, 14, 32], '2027-01-20').state, 'after');
});

test('次の発射の窓：経過が中央値と窓の終わりの間なら窓の中', () => {
  // 経過 20 日（q2=14 < 20 < q3=32）。境を q2 に置くと 'after' になって落ちる
  assert.equal(nextWindow('2026-12-10', [5, 14, 32], '2026-12-30').state, 'in');
  // 窓の終わりの当日も窓の中
  assert.equal(nextWindow('2026-12-10', [5, 14, 32], '2027-01-11').state, 'in');
  assert.equal(nextWindow('2026-12-10', [5, 14, 32], '2027-01-12').state, 'after');
});

test('最多の添字は同数をすべて返す', () => {
  assert.deepEqual(argmaxAll([10, 33, 33, 5]), [1, 2]);
  assert.deepEqual(argmaxAll([1, 4, 2]), [1]);
});

test('1 回の発数の内訳', () => {
  const b = shotsBreakdown({ 1: 79, 2: 55, 3: 11, 7: 2, '>=1': 10, '>=6': 1 });
  assert.deepEqual([b.one, b.two, b.more, b.open, b.n], [79, 55, 13, 11, 158]);
  assert.ok(Math.abs(b.shareOneTwo - 134 / 158) < 1e-12);
});

test('上位と照合の数', () => {
  assert.deepEqual(topN({ a: 3, b: 5, c: 3 }, 2), [{ key: 'b', n: 5 }, { key: 'a', n: 3 }]);
  const c = checkCounts([{ status: '一致' }, { status: '一致' }, { status: 'CNS のみ' }]);
  assert.equal(c['一致'], 2); assert.equal(c['CNS のみ'], 1); assert.equal(c['値の差'], 0);
});
