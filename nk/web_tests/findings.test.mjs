import test from 'node:test';
import assert from 'node:assert/strict';
import { MIN_N, pct, fewLine, compareLine, monthLine, tight } from '../../nksite/js/findings.mjs';

test('この 2 年とその前の 5 年を比べる文', () => {
  assert.equal(MIN_N, 5);
  assert.equal(pct(14, 22), '64%');
  assert.equal(pct(0, 0), '—');
  assert.equal(compareLine({ now: { k: 14, n: 22 }, prev: { k: 19, n: 60 }, fact: '昼' }), '昼に撃ったのは、この 2 年で 22 回のうち 14 回（64%）。その前の 5 年は 60 回のうち 19 回（32%）。');
  assert.equal(compareLine({ now: { k: 5, n: 5 }, prev: { k: 1, n: 2 }, fact: '夜' }), '夜に撃ったのは、この 2 年で 5 回のうち 5 回（100%）。');
  assert.equal(compareLine({ now: { k: 1, n: 4 }, prev: { k: 19, n: 60 }, fact: '昼' }), '');
});

test('月の文：最も多い月と少ない月。1 回も無い月が 4 つ以上なら、数だけを書く', () => {
  assert.equal(monthLine([12, 7, 23, 19, 21, 7, 16, 16, 15, 17, 12, 9]), '最も多いのは 3 月（23 回）、最も少ないのは 2 月と6 月（7 回）。');
  assert.equal(monthLine([3, 0, 1, 2, 4, 0, 1, 1, 0, 1, 1, 5]), '最も多いのは 12 月（5 回）、最も少ないのは 2 月と6 月と9 月（0 回）。');
  assert.equal(monthLine([3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2]), '最も多いのは 1 月（3 回）、1 回も撃っていない月が 10 か月ある。');
  assert.equal(monthLine([1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0]), '発射は 2 回だけ。');
  assert.equal(monthLine(new Array(12).fill(0)), '発射はない。');
  assert.equal(fewLine(3), '発射は 3 回だけ。');
});

test('数字の前後の空白を詰める。名前と数を並べる欄の空白は残す', () => {
  assert.equal(tight('前回は 12 月 10 日。この 2 年は 5〜32 日'), '前回は12月10日。この2年は5〜32日');
  assert.equal(tight('<b>25</b> 回・短距離 <b>23</b>・ムスダン 27%・衛星打上げ 6'), '<b>25</b>回・短距離 <b>23</b>・ムスダン 27%・衛星打上げ 6');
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

test('発射が続いた時期の文：間の日数は 5 つ以上ある時だけ書き、続いた時期が無ければ null', () => {
  const ev = (...ds) => ds.map((date) => ({ date }));
  const all = { days: 174, bundles: 37, inBundle: 95, max: { from: '2022-09-25', to: '2022-10-14', days: 8 }, between: { n: 115, q1: 14.5, median: 24, q3: 51.5 } };
  assert.deepEqual(bundleText(all), { head: ['1 週間以内の間隔で続いた時期が ', '37 回', 'あった'],
    lines: ['そのうち最も多かったのは、2022 年 9 月 25 日〜2022 年 10 月 14 日で、8 日撃った', '発射が 1 週間以上途切れた時は、次の発射まで、だいたい 24 日（半分は 15〜52 日）'] });
  assert.equal(bundleText(clusters(ev('2022-01-01', '2022-01-03'))).lines.length, 1);
  assert.equal(bundleText(clusters(ev('2022-01-01', '2022-03-01'))), null);
  assert.equal(bundleText(clusters([])), null);
});
