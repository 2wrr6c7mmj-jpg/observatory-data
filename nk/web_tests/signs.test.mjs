import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { readSigns, signLine, movedSeries, verdictTotals, totalsText, verdictText, countText, detailRows, detailText, launchesIn, eventsOf, eventsBefore, spanText, missingLine, windowText, periodLabel, imageryLine, eventLabel, imageryUntil } from '../../nksite/js/signs.mjs';

const POWER = { x2: 0.55, x3: 0.9, x0: 0.98 };
const P = (from, o = {}) => ({ from, launch_days: 143, with: 24, events: 20, hit: 11, window_days: 423, clusters: 94, moved_mean: 14.1234, ratio: 1.6993, p_more: 0.0312, p_less: 0.9688, power: POWER, verdict: 'more-weak', ...o });
const S = (key, name, window, periods, mode = 'full') => ({ key, name, window, mode, periods, classes: {} });
const even = (r, verdict = 'no-double', power = POWER) => ({ ratio: r, verdict, p_more: 0.4, p_less: 0.6, power });
const FEW = { ratio: null, verdict: 'few', events: 3, hit: 1, moved_mean: null, p_more: null, p_less: null, power: null };
const EX = S('exercise-command', '米韓の大きな指揮所演習', [3, 3], [P('2016-01-01'), P('2022-01-01', even(1.09))]);
const ANN = S('anniversary-core', '主な記念日', [3, 0], [P('2016-01-01', even(0.62)), P('2022-01-01', even(0.55))]);
const PAR = S('politics-parade', '閲兵式', [3, 0], [P('2016-01-01', even(0.5)), P('2022-01-01', even(0.62))]);
const ev = (series, start, end = start) => ({ series, start, end, name: `${series} ${start}`, source_url: 'https://example.org/' });
const doc = (series, events = [], missing = []) => ({ version: 2, asof: '2026-12-10', from: ['2016-01-01', '2022-01-01'], rule: { move: 30, min_events: 5 }, series, events, missing });

test('形が違えば null（節も欄も出さない）', () => {
  for (const bad of [null, undefined, {}, [], { asof: 'x', series: [], events: [] }, { asof: 'x', series: [{ key: 'a' }], events: [] }, { asof: 'x', series: [EX] }, { ...doc([EX]), version: undefined }, { ...doc([EX]), version: 3 }]) assert.equal(readSigns(bad), null);
  assert.equal(readSigns(doc([EX])).series.length, 1);
});

const FLAT = S('exercise-command', '米韓の大きな指揮所演習', [3, 3], [P('2016-01-01', even(1.68)), P('2022-01-01', even(1.1))]);
const chance = (n, k) => `出来事の種類と時期を組み合わせた ${n} 通りを比べ、ふだんとの差が出たのは ${k} 通り。関係がなくても、3 回に 1 回ほどは、どれかに偶然の差が出る。`;
test('比べの数と偶然の当たり。出来事の足りない期間と、伴った数だけの系列は数えない', () => {
  assert.equal(totalsText(doc([FLAT, ANN, PAR])), chance(6, 0));
  assert.equal(totalsText(doc([EX, ANN, PAR])), chance(6, 1));
  const less = S('a', '甲', [3, 0], [P('2016-01-01', { ratio: 0.3, verdict: 'less-strong' }), P('2022-01-01', FEW)]);
  assert.deepEqual(verdictTotals(doc([less, FLAT])), { n: 3, moved: 1 });
  const tri = S('exercise-trilateral', '日米韓の訓練', [3, 3], [P('2016-01-01', { verdict: 'more-weak' })], 'accompany');
  assert.deepEqual(movedSeries(doc([FLAT, less, tri])).map((s) => s.name), ['甲']);
  assert.equal(signLine(less), '甲の前：2022 年〜は3 件だけで比べられない。2016 年〜はふだんの 0.3 倍で、ふだんより少ない。');
  assert.equal(signLine(EX), '米韓の大きな指揮所演習の前後：2022 年〜はふだんの 1.1 倍で、はっきりした差はない。2016 年〜はふだんの 1.7 倍で、ふだんよりやや多い。');
  assert.equal(signLine(S('p', '乙', [3, 0], [P('2022-01-01', even(1.54, 'unknown'))]), { newest: true }), '乙の前は、ふだんの 1.5 倍だが、回数が少なく分からない（2022 年〜）。');
});

test('見るものに添える文は、一番新しい期間だけ', () => {
  assert.equal(signLine(FLAT, { newest: true }), '米韓の大きな指揮所演習の前後は、ふだんの 1.1 倍で、はっきりした差はない（2022 年〜）。');
});

test('期間の数と窓の文', () => {
  assert.deepEqual(countText(P('2016-01-01')), { with: '17%（24/143）', hit: '55%（11/20）' });
  assert.deepEqual(countText(P('2016-01-01', { hit: null, launch_days: 4, with: 1 })), { with: '1/4', hit: '' });
  assert.equal(verdictText({ verdict: null }), '');
  assert.equal(verdictText(FEW), '3 件だけで比べられない');
  assert.equal(windowText(EX), '出来事の始まりの 3 日前から、終わりの 3 日後まで');
  assert.equal(windowText(ANN), '出来事の始まりの 3 日前から、終わりの日まで');
});

test('開いた所の表と文', () => {
  assert.deepEqual(detailRows(S('a', '甲', [3, 0], [P('2016-01-01'), P('2022-01-01', FEW)])), [
    ['数えた期間に撃った日', ['24 日', '24 日']], ['ふだんなら', ['14.1 日', '—']], ['発射と重なったのは', ['20 件のうち 11 件', '3 件のうち 1 件']],
  ]);
  assert.deepEqual(detailRows(S('t', '丁', [3, 3], [P('2016-01-01', { ...FEW, verdict: null, hit: null })], 'accompany')), [['数えた期間に撃った日', ['24 日']]]);
  const at = (verdict) => detailText(P('2016-01-01', { verdict }));
  assert.match(at('no-double'), /^発射がふだんの 2 倍に増えていれば/);
  assert.match(at('no-triple'), /^発射がふだんの 3 倍に増えていれば.*2 倍だと見落としやすい/);
  assert.match(at('unknown'), /^発射がふだんの 3 倍に増えていても/);
  assert.deepEqual([at('less-weak'), at('more-weak'), at('few'), at(null)], ['', '', '', '']);
});

test('窓の中の発射日：両端を含み、期間で切り、同じ日は 1 つ', () => {
  const e = ev('x', '2016-01-02', '2016-01-05');
  assert.deepEqual(launchesIn(e, [3, 3], ['2016-01-08', '2016-01-09', '2015-12-31', '2016-01-08', '2016-01-01'], '2016-01-01', '2026-12-10'), ['2016-01-01', '2016-01-08']);
  const d = doc([ANN], [ev('anniversary-core', '2015-12-31'), ev('anniversary-core', '2016-02-16'), ev('anniversary-core', '2026-10-10'), ev('politics-parade', '2026-10-10')]);
  assert.deepEqual(eventsOf(d, ANN, ['2026-10-07', '2026-10-06']).map((x) => [x.start, x.launches]), [['2026-10-10', ['2026-10-07']], ['2016-02-16', []]]);
});

test('札：前 14 日〜当日に掛かる出来事を始まりの順に。表が始まる前の発射には出さない', () => {
  const d = doc([EX], [ev('a', '2022-03-20'), ev('b', '2022-03-06'), ev('c', '2022-03-05'), ev('d', '2022-02-01', '2022-03-06'), ev('e', '2022-03-21')]);
  assert.deepEqual(eventsBefore(d, '2022-03-20').map((e) => e.series), ['d', 'b', 'a']);
  assert.deepEqual(eventsBefore(doc([EX], [ev('a', '2015-12-30')]), '2015-12-31'), []);
  assert.deepEqual(eventsBefore(null, '2022-03-20'), []);
  assert.deepEqual([spanText(ev('a', '2022-03-20')), spanText(ev('a', '2022-03-20', '2022-04-02')), spanText(ev('a', '2022-12-26', '2023-01-02'))], ['2022-03-20', '2022-03-20〜04-02', '2022-12-26〜2023-01-02']);
});

test('数えていない出来事の数', () => {
  assert.equal(missingLine(doc([EX, ANN], [], [{ series: 'exercise-command' }, { series: 'exercise-command' }])), '日付が分からず、入れていない出来事が 2 件ある（米韓の大きな指揮所演習 2）。');
  assert.equal(missingLine(doc([EX])), '');
});

const CH = S('imagery-change', '試験場の画像の報告（変化あり）', [-1, 14], [P('2018-04-23', even(1.95)), P('2022-01-01', even(1.74))]);
const QU = S('imagery-quiet', '試験場の画像の報告（動きなし）', [-1, 14], [P('2018-04-23', even(0.75, 'unknown')), P('2022-01-01', { ...FEW, events: 2 })]);
test('画像の報告：窓は翌日から、期間は月まで書く', () => {
  assert.equal(windowText(CH), '報告の翌日から、14 日後まで');
  assert.deepEqual(CH.periods.map(periodLabel), ['2018 年 4 月〜', '2022 年〜']);
  assert.equal(signLine(QU), '試験場の画像の報告（動きなし）の後：2022 年〜は2 件だけで比べられない。2018 年 4 月〜はふだんの 0.8 倍だが、回数が少なく分からない。');
});

test('画像の報告：当日の発射は窓に入れず、翌日と 14 日後は入れる。札には当日の報告も出す', () => {
  const e = ev('imagery-change', '2022-03-01');
  assert.deepEqual(launchesIn(e, [-1, 14], ['2022-03-01', '2022-03-02', '2022-03-15', '2022-03-16'], '2018-04-23', '2026-12-10'), ['2022-03-02', '2022-03-15']);
  const d = doc([EX, CH], [e]);
  assert.deepEqual(eventsOf(d, CH, ['2022-03-02']).map((x) => x.launches), [['2022-03-02']]);
  assert.deepEqual(eventsBefore(d, '2022-03-01').length + eventsBefore(d, '2022-03-15').length, 2);
  assert.equal(eventsBefore(d, '2022-03-16').length, 0);
});

test('系列の表の中では、画像の報告は場所だけを出す', () => {
  assert.equal(eventLabel(CH, { name: '西海衛星発射場の画像の報告：変化あり' }), '西海衛星発射場');
  assert.equal(eventLabel(EX, { name: 'キー・リゾルブ 2016' }), 'キー・リゾルブ 2016');
});

test('報告がいつまであるか：最後の報告が今の年なら書かない。無ければ空', () => {
  const d = { imagery: { last: '2025-10-03' } };
  assert.deepEqual([imageryUntil(d, '2026-12-23'), imageryUntil(d, '2025-12-31'), imageryUntil({}, '2026-12-23')], ['報告は 2025 年 10 月まで', '', '']);
});

test('画像の報告の出どころ：最後の報告の日と、その後に報告の無い年を書く。無ければ空', () => {
  const im = (last, checked) => imageryLine({ imagery: { counted: 47, excluded: 15, last, checked } });
  assert.equal(im('2025-10-03', '2026-12-22'), '数えた報告は、変化ありと動きなしを合わせて 47 本で、最後は 2025-10-03。2026 年の報告はない（2026-12-22 まで）。発射の後を受けた記事と解説・検証の記事の 15 本は数えない。');
  assert.ok(im('2025-10-03', '2027-03-01').includes('2026〜2027 年の報告はない'));
  assert.ok(!im('2026-10-03', '2026-12-22').includes('無い'));
  assert.equal(imageryLine(doc([EX])), '');
});

const rd = (f) => JSON.parse(readFileSync(new URL('../../docs/data/nk/' + f, import.meta.url)));
// 画面で数え直した出来事と窓の中の発射日が、doc の数と合う
function sameCounts(d, dates) {
  for (const s of d.series) {
    const xs = eventsOf(d, s, dates.filter((x) => x <= d.asof)), p = s.periods[0];
    assert.equal(xs.length, p.events, s.key);
    if (p.hit != null) assert.equal(xs.filter((e) => e.launches.length).length, p.hit, s.key);
    assert.equal(new Set(xs.flatMap((e) => e.launches)).size, p.with, s.key);
  }
}
test('実データ：画面で数え直した窓の中の発射日が、signs2.json の数と合う', () => {
  const d = readSigns(rd('signs2.json')), dates = rd('events.json').map((e) => e.date);
  assert.ok(d);
  sameCounts(d, dates);
  assert.ok(!JSON.stringify([totalsText(d), d.series.map((s) => [signLine(s), detailRows(s), s.periods.map(detailText)])]).match(/undefined|NaN|null/));
});

test('実データに発射を足した写し：記念日の直前の発射でも数が合い、まだ来ていない出来事を札に出さない', () => {
  const have = rd('events.json').map((e) => e.date);
  const py = 'import json,sys\nfrom pathlib import Path\nfrom nk import signs as S\nS.POWER_SETS=1\nprint(json.dumps(S.count(S.load(Path("nk/source/signs")),json.load(sys.stdin),{})))';
  for (const day of ['2026-12-24', '2027-01-05', '2027-02-14']) {
    const dates = [...have, day], cwd = fileURLToPath(new URL('../../', import.meta.url));
    const d = readSigns(JSON.parse(execFileSync('python3', ['-c', py], { cwd, input: JSON.stringify(dates), maxBuffer: 1 << 26 })));
    sameCounts(d, dates);
    for (const x of dates) assert.ok(eventsBefore(d, x).every((e) => e.start <= x), x);
    // 3 日以内に来る記念日が、一覧にはあり、札には無い（1 月 5 日の後の 3 日には記念日が無い）
    const next = d.events.filter((e) => e.start > day);
    if (day !== '2027-01-05' && day === d.asof) assert.ok(next.some((e) => e.series.startsWith('anniversary-')), day);
    assert.ok(!eventsBefore(d, day).some((e) => next.includes(e)), day);
  }
});
