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
  assert.equal(monthLine([1, 0, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0]), '5 回のうち最多は 1 月・3 月・4 月・5 月・6 月（1 回）、0 回の月が 7。');
  assert.equal(monthLine(new Array(12).fill(0)), '数える範囲に 0 回しかない。');
});

test('0 回の月が 4 つ以上なら、月の名前を並べずに数を書く（3 つまでは並べる）。数に助数詞を付けない', () => {
  assert.equal(monthLine([0, 0, 2, 0, 0, 0, 2, 1, 1, 0, 0, 0]), '6 回のうち最多は 3 月・7 月（2 回）、0 回の月が 8。');
  assert.equal(monthLine([3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2]), '5 回のうち最多は 1 月（3 回）、0 回の月が 10。');
  assert.equal(monthLine([5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]), '5 回のうち最多は 1 月（5 回）、0 回の月が 11。');
  assert.equal(monthLine([3, 0, 1, 2, 4, 0, 1, 1, 0, 1, 1, 5]), '19 回のうち最多は 12 月（5 回）、最少は 2 月・6 月・9 月（0 回）。');
});

// ---- ここから下は審査の後の直しで足した分 ----
import { partText, bundleText } from '../../nksite/js/findings.mjs';
import { clusters } from '../../nksite/js/rhythm.mjs';

test('朝・昼・夜の欄：母数が 5 以上なら割合と数、足りなければ数だけ、0 なら「—」', () => {
  assert.deepEqual(partText(7, 22), { share: '32%', count: '（7/22）' });
  assert.deepEqual(partText(0, 5), { share: '0%', count: '（0/5）' });
  assert.deepEqual(partText(2, 4), { share: '', count: '2/4' });
  assert.deepEqual(partText(0, 0), { share: '', count: '—' });
});

test('束の行：最大は発射日の数を先に書き、期間は括弧に入れる', () => {
  const all = { days: 174, runs: 116, bundles: 37, inBundle: 95, share: 95 / 174, medianDays: 2, max: { from: '2022-09-25', to: '2022-10-14', days: 8, span: 20 }, between: { n: 115, q1: 14.5, median: 24, q3: 51.5 } };
  assert.deepEqual(bundleText(all), {
    head: ['発射日 174 のうち ', '95（55%）', 'が束の中'],
    lines: ['束は 37・発射日数の中央値 2', '最大は発射日 8（2022-09-25〜2022-10-14）', '発射日の間が 8 日以上あいたのは 115 回・中央値 24 日（中ほど半分は 15〜52 日）'],
  });
  assert.ok(!JSON.stringify(bundleText(all)).includes('の 8 日'), '「〜の 8 日」は期間の長さと取り違える');
});

test('束の行：割合・中央値・四分位は、それぞれの数が 5 以上のときだけ書く', () => {
  const ev = (...ds) => ds.map((date) => ({ date }));
  // 発射日 4・束 1・間 2：割合も中央値も書かず、数だけ
  const few = bundleText(clusters(ev('2022-01-01', '2022-02-27', '2022-03-05', '2022-06-01')));
  assert.deepEqual(few, { head: ['発射日 4 のうち ', '2', ' が束の中'], lines: ['束は 1', '最大は発射日 2（2022-02-27〜2022-03-05）', '発射日の間が 8 日以上あいたのは 2 回'] });
  // 束 5・間 4：束の発射日数の中央値は書き（.5 を残す）、間は数だけ
  const five = bundleText(clusters(ev('2022-01-01', '2022-01-02', '2022-02-01', '2022-02-02', '2022-03-01', '2022-03-02', '2022-04-01', '2022-04-02', '2022-04-03', '2022-05-01', '2022-05-02', '2022-05-03')));
  assert.deepEqual(five.lines, ['束は 5・発射日数の中央値 2', '最大は発射日 3（2022-04-01〜2022-04-03）', '発射日の間が 8 日以上あいたのは 4 回']);
  assert.deepEqual(five.head, ['発射日 12 のうち ', '12（100%）', 'が束の中']);
  // 束 6（発射日数 2・2・2・3・3・3 → 中央値 2.5）・間 5：どちらも書く
  const six = bundleText(clusters(ev('2022-01-01', '2022-01-02', '2022-02-01', '2022-02-02', '2022-03-01', '2022-03-02', '2022-04-01', '2022-04-02', '2022-04-03', '2022-05-01', '2022-05-02', '2022-05-03', '2022-06-01', '2022-06-02', '2022-06-03')));
  assert.deepEqual(six.lines, ['束は 6・発射日数の中央値 2.5', '最大は発射日 3（2022-04-01〜2022-04-03）', '発射日の間が 8 日以上あいたのは 5 回・中央値 29 日（中ほど半分は 28〜30 日）']);
  // 連なりが 1 つだけなら間の行は無い。束が無ければ null
  assert.deepEqual(bundleText(clusters(ev('2022-01-01', '2022-01-03'))).lines, ['束は 1', '最大は発射日 2（2022-01-01〜2022-01-03）']);
  assert.equal(bundleText(clusters(ev('2022-01-01', '2022-03-01'))), null);
  assert.equal(bundleText(clusters([])), null);
});
