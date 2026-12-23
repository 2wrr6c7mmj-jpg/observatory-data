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

test('次はいつ：目安の期間と、過ぎた時', () => {
  const q = [5, 14, 32], at = (today) => nextRow(nextWindow('2026-12-10', q, today), '2026-12-10'), usual = '前回は 12 月 10 日。これまでの発射の半分は、前回から 5〜32 日後だった。';
  assert.deepEqual(at('2026-12-23'), { head: '12 月 15 日〜1 月 11 日ごろか', sub: usual });
  assert.deepEqual(at('2026-12-12'), at('2026-12-23'));
  assert.deepEqual(at('2027-02-01'), { head: '前回から 53 日、いつもより間が空いている', sub: usual });
});

test('何時ごろ：はっきり増えた時だけ「増えた」。同数は並べ、少なければ言わない', () => {
  assert.deepEqual(whenRow({ now: parts(8, 14, 1), prev: parts(34, 24, 13) }), { head: '昼に撃つ割合が増えた', sub: 'この 2 年は 23 回のうち 14 回が昼。その前の 5 年は 71 回のうち 24 回だった。' });
  assert.equal(whenRow({ now: parts(12, 8, 3), prev: parts(34, 24, 13) }).head, '朝が多い');
  assert.equal(whenRow({ now: parts(12, 10, 1), prev: parts(70, 1, 0) }).head, '朝が多い');
  assert.deepEqual(whenRow({ now: parts(5, 5, 0), prev: parts(34, 24, 13) }), { head: '朝と昼が多い', sub: 'この 2 年は、10 回のうち 5 回ずつ。' });
  assert.deepEqual(whenRow({ now: parts(1, 1, 0), prev: parts(34, 24, 13) }), { head: 'まだ分からない', sub: 'この 2 年の発射のうち、時刻が分かるのは 2 回だけ。' });
  assert.equal(whenRow({ now: parts(2, 6, 0), prev: parts(1, 0, 0) }).sub, 'この 2 年は 8 回のうち 6 回が昼。');
});

test('どこから：以前と入れ替わり、差がはっきりした時だけ「最近は」', () => {
  assert.deepEqual(whereRow({ now: pc({ w: 7, p: 3, c: 6, x: 5, y: 4 }), prev: pc({ p: 24, w: 1, c: 20, x: 14, y: 14 }) }, name), { head: '最近は元山が多い', sub: 'この 2 年は 25 回のうち 7 回。以前いちばん多かった平壌は 3 回。' });
  assert.equal(whereRow({ now: pc({ w: 4, p: 3 }), prev: pc({ p: 6, w: 5 }) }, name).head, '元山が多い');
  assert.equal(whereRow({ now: pc({ w: 6, p: 3 }), prev: pc({ w: 6, p: 5 }) }, name).sub, 'この 2 年は 9 回のうち 6 回。その前の 5 年は 11 回のうち 6 回だった。');
  assert.equal(whereRow({ now: pc({ w: 3, p: 3 }), prev: pc({ p: 6 }) }, name).head, '場所はばらばら');
  assert.equal(whereRow({ now: pc({ w: 2 }), prev: pc({ p: 6 }) }, name).head, 'まだ分からない');
  assert.deepEqual(whereRow({ now: pc({}), prev: pc({ p: 24 }) }, name, 'p'), { head: '平壌からは、この 2 年で 0 回', sub: 'その前の 5 年は 24 回だった。' });
});

test('何を：いちばん多い種類。以前あった ICBM 級が 0 発なら、それも書く', () => {
  assert.deepEqual(whatRow({ now: cc({ SRBM: 17, MRBM: 2, IRBM: 1, _none: 19 }), prev: cc({ SRBM: 85, ICBM: 14 }) }), { head: '短距離ミサイルが多く、ICBM 級は確認されていない', sub: 'その前の 5 年は、ICBM 級（大陸間弾道ミサイル）を 14 発撃っていた。この 2 年の発射には、種類の分からないものが 19 発ある。' });
  assert.deepEqual(whatRow({ now: cc({ SRBM: 9, ICBM: 1 }), prev: cc({ ICBM: 14 }) }), { head: '短距離が多い', sub: 'この 2 年は 10 発のうち 9 発。' });
  assert.equal(whatRow({ now: cc({ SRBM: 2, _none: 3 }), prev: cc({ ICBM: 14 }) }).head, 'まだ分からない');
});

test('続けて：撃った後、1 週間以内に次が来た割合', () => {
  assert.deepEqual(salvoRow({ n: 172, near: 57 }, { max: { days: 8, from: '2022-09-25', to: '2022-10-14' } }), { head: '1 週間以内にまた撃ったのは 33%', sub: '172 回のうち 57 回。最も集中したのは 2022 年 9 月 25 日〜10 月 14 日で、8 日撃った。' });
  assert.equal(salvoRow({ n: 30, near: 1 }, { max: null }, true).head, '1 週間以内に同じ条件の発射がまたあったのは 3%');
  assert.equal(whenRow({ now: parts(0, 0, 0), prev: parts(0, 0, 0) }).sub, 'この 2 年に、時刻の分かる発射はない。');
  assert.equal(salvoRow({ n: 0, near: 0 }, { max: null }).head, 'まだ分からない');
});

test('演習や記念日：差の出た期間の数を書き、見出しと食い違わせない', () => {
  const s = (key, name, ...vs) => ({ key, name, window: [3, 0], mode: 'full', periods: vs.map(([from, ratio, verdict]) => ({ from, ratio, verdict, events: 9 })) });
  const ex = s('exercise-command', '米韓の大きな指揮所演習', ['2016-01-01', 1.9, 'more-weak'], ['2022-01-01', 1.1, 'no-double']);
  const r = eventsRow({ series: [ex] });
  assert.equal(r.head, '米韓の大きな指揮所演習の前後はやや多い');
  assert.match(r.sub, /2016 年〜の数でふだんの 1\.9 倍。ただ、.*3 回に 1 回ほどは/);
  ex.periods[0].verdict = 'no-double';
  assert.deepEqual(eventsRow({ series: [ex] }), { head: '演習や記念日に合わせた様子は見られない', sub: '米韓演習の前後でも、ふだんの 1.1 倍。ただ、発射の回数が少ないので、2 倍に増えていても見落としやすい。' });
});
