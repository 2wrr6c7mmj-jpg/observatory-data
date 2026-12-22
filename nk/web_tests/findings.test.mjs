import test from 'node:test';
import assert from 'node:assert/strict';
import { MIN_N, pct, fewLine, shareLine, compareLine, monthLine } from '../../nksite/js/findings.mjs';

// 今とその前を比べる文は、審査の後で母数の名（scope）を入れる形に直した（計画の試験の文字列を、指示を受けて替えた）。
// 名の無い「N 回」は、絞り込むと表の回数と食い違って読める
const TIMED = '時刻の分かる';

test('所見の文：型どおりに言い切る', () => {
  assert.equal(MIN_N, 5);
  assert.equal(pct(14, 22), '64%');
  assert.equal(pct(0, 0), '—');
  assert.equal(shareLine({ scope: '時刻の分かる', n: 121, k: 49, fact: '日の出の 30 分前〜60 分後' }), '時刻の分かる 121 回のうち 49 回（40%）が日の出の 30 分前〜60 分後。');
  assert.equal(compareLine({ now: { k: 14, n: 22 }, prev: { k: 19, n: 60 }, fact: '昼', scope: TIMED }), '直近 24 か月は、時刻の分かる 22 回のうち 14 回（64%）が昼。その前は 60 回のうち 19 回（32%）。');
  assert.equal(monthLine([12, 7, 23, 19, 21, 7, 16, 16, 15, 17, 12, 9]), '174 回のうち最多は 3 月（23 回）、最少は 2 月・6 月（7 回）。');
});

test('母数が 5 未満なら回数だけを書く', () => {
  assert.equal(fewLine(3), '数える範囲に 3 回しかない。');
  assert.equal(shareLine({ scope: '時刻の分かる', n: 4, k: 4, fact: '朝' }), '数える範囲に 4 回しかない。');
  assert.equal(compareLine({ now: { k: 1, n: 3 }, prev: { k: 19, n: 60 }, fact: '昼', scope: TIMED }), '直近 24 か月は、時刻の分かる回が 3 回しかない。');
  assert.equal(compareLine({ now: { k: 14, n: 22 }, prev: { k: 1, n: 2 }, fact: '昼', scope: TIMED }), '直近 24 か月は、時刻の分かる 22 回のうち 14 回（64%）が昼。');
  assert.equal(monthLine([1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0]), '数える範囲に 2 回しかない。');
  assert.equal(shareLine({ scope: '時刻の分かる', n: 0, k: 0, fact: '朝' }), '数える範囲に 0 回しかない。');
});

// ---- ここから下は計画の試験に足した分 ----
test('母数がちょうど 5 なら割合を書く', () => {
  assert.equal(shareLine({ scope: '時刻の分かる', n: 5, k: 2, fact: '朝' }), '時刻の分かる 5 回のうち 2 回（40%）が朝。');
  assert.equal(compareLine({ now: { k: 5, n: 5 }, prev: { k: 0, n: 5 }, fact: '夜', scope: TIMED }), '直近 24 か月は、時刻の分かる 5 回のうち 5 回（100%）が夜。その前は 5 回のうち 0 回（0%）。');
  assert.equal(compareLine({ now: { k: 0, n: 0 }, prev: { k: 0, n: 0 }, fact: '', scope: TIMED }), '直近 24 か月は、時刻の分かる回が 0 回しかない。');
  // 母数の名を渡さないときは、名を抜いた文になる（文に undefined を混ぜない）
  assert.equal(compareLine({ now: { k: 14, n: 22 }, prev: { k: 19, n: 60 }, fact: '昼' }), '直近 24 か月は 22 回のうち 14 回（64%）が昼。その前は 60 回のうち 19 回（32%）。');
  assert.equal(compareLine({ now: { k: 1, n: 3 }, prev: { k: 19, n: 60 }, fact: '昼' }), '直近 24 か月は 3 回しかない。');
  assert.equal(monthLine([1, 0, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0]), '5 回のうち最多は 1 月・3 月・4 月・5 月・6 月（1 回）、0 回の月が 7 つ。');
  assert.equal(monthLine(new Array(12).fill(0)), '数える範囲に 0 回しかない。');
});

test('0 回の月が 4 つ以上なら、月の名前を並べずに数を書く（3 つまでは並べる）', () => {
  assert.equal(monthLine([0, 0, 2, 0, 0, 0, 2, 1, 1, 0, 0, 0]), '6 回のうち最多は 3 月・7 月（2 回）、0 回の月が 8 つ。');
  assert.equal(monthLine([3, 0, 1, 2, 4, 0, 1, 1, 0, 1, 1, 5]), '19 回のうち最多は 12 月（5 回）、最少は 2 月・6 月・9 月（0 回）。');
});
