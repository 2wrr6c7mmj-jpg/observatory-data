import test from 'node:test';
import assert from 'node:assert/strict';
import { differs, nextRow, whenRow, whereRow, whatRow, salvoRow, eventsRow } from '../../nksite/js/summary.mjs';
import { nextWindow } from '../../nksite/js/stats.mjs';
import { CLASSES, NO_CLASS } from '../../nksite/js/where.mjs';

const sum = (o) => Object.values(o).reduce((a, b) => a + b, 0);
const parts = (morning, day, night) => ({ parts: { morning, day, night, n: morning + day + night } });
const pc = (o) => ({ n: sum(o), rows: Object.entries(o).map(([key, events]) => ({ key, events })).sort((a, b) => b.events - a.events) });
const cc = (o) => { const by = Object.fromEntries(CLASSES.map((c) => [c.key, o[c.key] || 0])), n = sum(by); return { classes: { by, n, known: n - by[NO_CLASS] } }; };
const name = (k) => ({ p: '平壌', w: '元山', c: '中和' }[k]);

test('違うと言うのは、差が振れの 2 倍以上の時だけ', () => {
  assert.equal(differs({ k: 14, n: 23 }, { k: 24, n: 71 }), true);
  assert.equal(differs({ k: 10, n: 23 }, { k: 24, n: 71 }), false);
  assert.equal(differs({ k: 4, n: 4 }, { k: 0, n: 71 }), false);
  assert.equal(differs({ k: 9, n: 9 }, { k: 9, n: 9 }), false);
});

test('次の発射：目安の前・中・後', () => {
  const q = [5, 14, 32], at = (today) => nextRow(nextWindow('2026-12-10', q, today), '2026-12-10');
  assert.deepEqual(at('2026-12-23'), { head: '12/15〜1/11 ごろが目安', sub: '前回は 12/10、今日で 13 日。もう目安の時期に入っている。' });
  assert.equal(at('2026-12-12').sub, '前回は 12/10、今日で 2 日。目安の時期まで 3 日。');
  assert.deepEqual(at('2027-02-01'), { head: '前回の発射から、ふだんより長くあいている', sub: '前回は 12/10、今日で 53 日。ふだんは 5〜32 日で次がある。' });
});

test('いつ：増えた時だけ「増えた」、差が小さければ「多い」、少なければ言わない', () => {
  assert.deepEqual(whenRow({ now: parts(8, 14, 1), prev: parts(34, 24, 13) }), { head: '昼の発射が増えた', sub: '直近 2 年は 61%、その前の 5 年は 34%。' });
  assert.equal(whenRow({ now: parts(12, 8, 3), prev: parts(34, 24, 13) }).head, '朝の発射が多い');
  // 減ったのに「増えた」と書かない
  assert.equal(whenRow({ now: parts(12, 10, 1), prev: parts(70, 1, 0) }).head, '朝の発射が多い');
  assert.deepEqual(whenRow({ now: parts(1, 1, 0), prev: parts(34, 24, 13) }), { head: '発射が少なく、傾向は出ない', sub: '直近 2 年で時刻の分かる発射は 2 回。' });
  assert.equal(whenRow({ now: parts(0, 0, 0), prev: parts(0, 0, 0) }).head, '発射が少なく、傾向は出ない');
  assert.equal(whenRow({ now: parts(2, 6, 0), prev: parts(1, 0, 0) }).sub, '直近 2 年は 75%。');
});

test('どこから：最多が入れ替わり、差がはっきりした時だけ「移った」', () => {
  assert.deepEqual(whereRow({ now: pc({ w: 7, p: 3, c: 6, x: 5, y: 4 }), prev: pc({ p: 24, w: 1, c: 20, x: 14, y: 14 }) }, name),
    { head: '主な発射地が元山に移った', sub: '直近 2 年は 28%、その前の 5 年は 1%。平壌は 33% から 12% に。' });
  assert.equal(whereRow({ now: pc({ w: 4, p: 3 }), prev: pc({ p: 6, w: 5 }) }, name).head, '元山からが最も多い');
  assert.equal(whereRow({ now: pc({ w: 6, p: 3 }), prev: pc({ w: 6, p: 5 }) }, name).sub, '直近 2 年は 67%、その前の 5 年は 55%。');
  assert.equal(whereRow({ now: pc({ w: 3, p: 3 }), prev: pc({ p: 6 }) }, name).head, '決まった発射地に偏っていない');
  assert.equal(whereRow({ now: pc({ w: 2 }), prev: pc({ p: 6 }) }, name).sub, '直近 2 年で発射地の分かる発射は 2 回。');
  assert.deepEqual(whereRow({ now: pc({}), prev: pc({ p: 24 }) }, name, 'p'), { head: '平壌からは、直近 2 年で 0 回', sub: 'その前の 5 年は 24 回。' });
});

test('何を：ICBM 級が途絶えていればそれを、出ていれば今の中心を書く。分からない発の数を添える', () => {
  assert.deepEqual(whatRow({ now: cc({ SRBM: 17, MRBM: 2, IRBM: 1, _none: 19 }), prev: cc({ SRBM: 85, ICBM: 14 }) }),
    { head: 'ICBM 級は直近 2 年で確認が無い', sub: 'その前の 5 年は 14 発。種類の分からない発射も 19 発ある。' });
  assert.deepEqual(whatRow({ now: cc({ SRBM: 9, ICBM: 1 }), prev: cc({ SRBM: 85, ICBM: 14 }) }), { head: '短距離のミサイルが中心', sub: '直近 2 年で種類の分かる発射の 90%。' });
  assert.equal(whatRow({ now: cc({ SRBM: 2, _none: 3 }), prev: cc({ ICBM: 14 }) }).head, '発射が少なく、傾向は出ない');
});

test('続けて・前後の出来事', () => {
  assert.deepEqual(salvoRow({ days: 173, inBundle: 94 }), { head: '一度撃つと、続くことが多い', sub: '発射日の 54% は、前後 7 日以内に別の発射がある。' });
  assert.equal(salvoRow({ days: 100, inBundle: 20 }).head, '続けて撃つことは少ない');
  assert.equal(salvoRow({ days: 0, inBundle: 0 }).head, '発射が少なく、傾向は出ない');
  const s = (verdict) => ({ key: 'a', name: '閲兵式', window: [3, 0], mode: 'full', periods: [{ from: '2022-01-01', ratio: 2.3, verdict, events: 9 }] });
  assert.equal(eventsRow({ series: [s('no-double')] }).head, '演習や記念日に合わせた、はっきりした増減は無い');
  assert.deepEqual(eventsRow({ series: [s('more-strong')] }), { head: '閲兵式で、ふだんと違う増減が出た', sub: '閲兵式の前は、ふだんの 2.3 倍で、ふだんより多い（強い）（2022 年〜）。' });
});
