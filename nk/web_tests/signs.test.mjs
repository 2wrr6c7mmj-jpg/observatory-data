import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { readSigns, signLine, ratioLine, signLeads, verdictTotals, totalsText, powerRule, powerText, verdictText, countText, shiftText, launchesIn, eventsOf, eventsBefore, spanText, missingLine, windowText, periodLabel, imageryLine, eventLabel, imageryUntil, exactRatio } from '../../nksite/js/signs.mjs';

const P = (from, o = {}) => ({ from, launch_days: 143, with: 24, events: 20, hit: 11, window_days: 423, ratio: 1.7, shift_ge: 17, shift_le: 352, verdict: 'more', ...o });
const S = (key, name, window, periods, mode = 'full') => ({ key, name, window, mode, periods, classes: {} });
const none = (r) => ({ ratio: r, verdict: 'none', shift_ge: 150, shift_le: 250 });
const EX = S('exercise-command', '米韓の大きな指揮所演習', [3, 3], [P('2016-01-01'), P('2022-01-01', none(1.09))]);
const ANN = S('anniversary-core', '主な記念日', [3, 0], [P('2016-01-01', none(0.62)), P('2022-01-01', none(0.55))]);
const PAR = S('politics-parade', '閲兵式', [3, 0], [P('2016-01-01', none(0.5)), P('2022-01-01', none(0.62))]);
const ev = (series, start, end = start) => ({ series, start, end, name: `${series} ${start}`, source_url: 'https://example.org/' });
const doc = (series, events = [], missing = []) => ({ asof: '2026-12-10', from: ['2016-01-01', '2022-01-01'], rule: { shifts: 364, limit: 18, min_events: 5 }, series, events, missing });

test('形が違えば null（節も欄も出さない）', () => {
  for (const bad of [null, undefined, {}, [], { asof: 'x', series: [], events: [] }, { asof: 'x', series: [{ key: 'a' }], events: [] }, { asof: 'x', series: [EX] }]) assert.equal(readSigns(bad), null);
  assert.equal(readSigns(doc([EX])).series.length, 1);
});

const FLAT = S('exercise-command', '米韓の大きな指揮所演習', [3, 3], [P('2016-01-01', none(1.68)), P('2022-01-01', none(1.1))]);
test('頭の文：どの判定も差が無ければ 1 行にまとめ、演習の倍率を新しい期間から並べる', () => {
  assert.deepEqual(signLeads(doc([FLAT, ANN, PAR])), [
    '米韓の大きな指揮所演習、主な記念日、閲兵式の 3 種類は、2016 年〜も 2022 年〜も、前後の発射がふだんより多いとも少ないとも言えない。',
    '米韓の大きな指揮所演習の前後は、2022 年〜がふだんの 1.1 倍、2016 年〜が 1.7 倍。',
  ]);
  assert.deepEqual(verdictTotals(doc([FLAT, ANN, PAR])), { n: 6, moved: 0, none: 6, weak: 0 });
});

test('頭の文：多い・少ないの出た系列は 1 つずつ書き、ほかはまとめる', () => {
  assert.deepEqual(signLeads(doc([EX, ANN, PAR])), [
    '米韓の大きな指揮所演習の前後：2022 年〜はふだんの 1.1 倍で、差は見えない。2016 年〜はふだんの 1.7 倍で、ふだんより多い。',
    '主な記念日、閲兵式の 2 種類は、2016 年〜も 2022 年〜も、前後の発射がふだんより多いとも少ないとも言えない。',
  ]);
  const less = S('a', '甲', [3, 0], [P('2016-01-01', { ratio: 0.3, verdict: 'less' }), P('2022-01-01', { ratio: null, verdict: 'few', events: 3 })]);
  assert.deepEqual(signLeads(doc([less, FLAT])), [
    '甲の前：2022 年〜は出来事が 3 で足りない。2016 年〜はふだんの 0.3 倍で、ふだんより少ない。',
    '米韓の大きな指揮所演習は、2016 年〜も 2022 年〜も、前後の発射がふだんより多いとも少ないとも言えない。',
    '米韓の大きな指揮所演習の前後は、2022 年〜がふだんの 1.1 倍、2016 年〜が 1.7 倍。',
  ]);
  // 出来事の足りない期間は、判定の数に入れない
  assert.deepEqual(verdictTotals(doc([less, FLAT])), { n: 3, moved: 1, none: 2, weak: 0 });
  // 伴った数だけの系列は、頭の文にも判定の数にも入れない
  const tri = doc([S('exercise-trilateral', '日米韓の訓練', [3, 3], [P('2016-01-01', { ratio: null, verdict: null, hit: null })], 'accompany')]);
  assert.deepEqual([signLeads(tri), verdictTotals(tri)], [[], { n: 0, moved: 0, none: 0, weak: 0 }]);
});

const weak = (r, w = 0.3) => ({ ratio: r, verdict: 'weak', shift_ge: 150, shift_le: 250, power: w });
const RULE = { shifts: 364, limit: 18, min_events: 5, power_factor: 2, power_sets: 1000, power_min: 0.5 };
test('件数が足りず判断できない（weak）は、「差は見えない」に混ぜず、数えもしない', () => {
  const asm = S('politics-assembly', '最高人民会議', [3, 0], [P('2016-01-01', weak(0.71)), P('2022-01-01', weak(0.44))]);
  const par = S('politics-parade', '閲兵式', [3, 0], [P('2016-01-01', weak(0.46)), P('2022-01-01', weak(0.55))]);
  const party = S('politics-party', '党の大会・総会', [3, 0], [P('2016-01-01', none(1.19)), P('2022-01-01', weak(1.54, 0.43))]);
  const d = { ...doc([FLAT, ANN, party, asm, par]), rule: RULE };
  assert.deepEqual(signLeads(d), [
    '米韓の大きな指揮所演習、主な記念日の 2 種類は、2016 年〜も 2022 年〜も、前後の発射がふだんより多いとも少ないとも言えない。',
    '最高人民会議、閲兵式の 2 種類は、2016 年〜も 2022 年〜も、件数が足りず判断できない。',
    '党の大会・総会の前：2022 年〜はふだんの 1.5 倍だが、件数が足りず判断できない。2016 年〜はふだんの 1.2 倍で、差は見えない。',
    '米韓の大きな指揮所演習の前後は、2022 年〜がふだんの 1.1 倍、2016 年〜が 1.7 倍。',
  ]);
  assert.deepEqual(verdictTotals(d), { n: 10, moved: 0, none: 5, weak: 5 });
  assert.equal(totalsText(d), '10 の判定のうち、「ふだんより多い」と「ふだんより少ない」は合わせて 0、「差は見えない」は 5、「件数が足りず判断できない」は 5。');
  assert.equal(verdictText(weak(1)), '件数が足りず判断できない');
  assert.equal(signLine(party, { newest: true }), '党の大会・総会の前は、ふだんの 1.5 倍だが、件数が足りず判断できない（2022 年〜）。');
  // 演習が weak でも倍率は書く
  const ex = S('exercise-command', '演習', [3, 3], [P('2016-01-01', weak(1.7)), P('2022-01-01', weak(1.1))]);
  assert.deepEqual(signLeads(doc([ex])), ['演習は、2016 年〜も 2022 年〜も、件数が足りず判断できない。', '演習の前後は、2022 年〜がふだんの 1.1 倍、2016 年〜が 1.7 倍。']);
});

test('見つかる割合の文。割合の無い古い signs.json では何も足さない', () => {
  assert.equal(powerRule(RULE), '「差は見えない」のうち、窓の中の発射がふだんの 2 倍だった時に「ふだんより多い」と見つかる割合が 50% に届かない物は、「件数が足りず判断できない」に分ける。この割合は、発射が期間の中に均等に散るとした時の値。');
  assert.equal(powerText(weak(1, 0.29), RULE), 'ふだんの 2 倍だった時に見つかる割合は 29%');
  const old = doc([FLAT, ANN]);
  assert.deepEqual([powerRule(old.rule), powerText(old.series[0].periods[0], old.rule), powerRule({})], ['', '', '']);
  assert.equal(totalsText(old), '4 の判定のうち、「ふだんより多い」と「ふだんより少ない」は合わせて 0、「差は見えない」は 4。');
  assert.ok(!JSON.stringify([signLeads(old), signLine(FLAT)]).includes('undefined'));
});

test('見るものに添える文は、一番新しい期間だけ', () => {
  assert.equal(signLine(FLAT, { newest: true }), '米韓の大きな指揮所演習の前後は、ふだんの 1.1 倍で、差は見えない（2022 年〜）。');
  assert.equal(ratioLine(S('a', '甲', [3, 0], [P('2016-01-01', { ratio: null, verdict: 'few' })])), '');
});

test('期間の数と、ずらした通りの文', () => {
  assert.deepEqual(countText(P('2016-01-01')), { with: '17%（24/143）', hit: '55%（11/20）' });
  assert.deepEqual(countText(P('2016-01-01', { hit: null, launch_days: 4, with: 1 })), { with: '1/4', hit: '' });
  assert.equal(shiftText(P('2016-01-01'), { shifts: 364 }), '伴った発射日は 24 日。日付をずらした 364 通りのうち、24 日以上は 17 通り、24 日以下は 352 通り');
  assert.equal(shiftText(P('2016-01-01', { shift_ge: null }), { shifts: 364 }), '');
  assert.equal(verdictText({ verdict: null }), '');
  assert.equal(windowText(EX), '出来事の始まりの 3 日前から、終わりの 3 日後まで');
  assert.equal(windowText(ANN), '出来事の始まりの 3 日前から、終わりの日まで');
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
  assert.equal(missingLine(doc([EX, ANN], [], [{ series: 'exercise-command' }, { series: 'exercise-command' }])), '日付がそろわず数えていない出来事が 2 件ある（米韓の大きな指揮所演習 2）。');
  assert.equal(missingLine(doc([EX])), '');
});

const CH = S('imagery-change', '試験場の画像の報告（変化あり）', [-1, 14], [P('2018-04-23', none(1.95)), P('2022-01-01', none(1.74))]);
const QU = S('imagery-quiet', '試験場の画像の報告（動きなし）', [-1, 14], [P('2018-04-23', none(0.75)), P('2022-01-01', { ratio: null, verdict: 'few', events: 2 })]);
test('画像の報告：窓は翌日から、期間は月まで書き、ほかの系列とまとめない', () => {
  assert.equal(windowText(CH), '報告の翌日から、14 日後まで');
  assert.deepEqual(CH.periods.map(periodLabel), ['2018 年 4 月〜', '2022 年〜']);
  assert.deepEqual(signLeads(doc([ANN, PAR, CH, QU])), [
    '主な記念日、閲兵式の 2 種類は、2016 年〜も 2022 年〜も、前後の発射がふだんより多いとも少ないとも言えない。',
    '試験場の画像の報告（変化あり）は、2018 年 4 月〜も 2022 年〜も、翌日〜14 日後の発射がふだんより多いとも少ないとも言えない。',
    '試験場の画像の報告（動きなし）の後：2022 年〜は出来事が 2 で足りない。2018 年 4 月〜はふだんの 0.8 倍で、差は見えない。',
  ]);
  const w = (s) => S(s.key, s.name, s.window, s.periods.map((p) => ({ ...p, ...weak(1) })));
  assert.deepEqual(signLeads(doc([w(PAR), w(CH)])), ['閲兵式は、2016 年〜も 2022 年〜も、件数が足りず判断できない。', '試験場の画像の報告（変化あり）は、2018 年 4 月〜も 2022 年〜も、件数が足りず判断できない。']);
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

test('ずらした通りの平均は、あれば添える（古い signs.json と、出来事の足りない期間では書かない）', () => {
  assert.equal(shiftText(P('2018-04-23', { with: 21, shift_ge: 83, shift_le: 300, shift_mean: 17 }), { shifts: 364 }),
    '伴った発射日は 21 日。日付をずらした 364 通りのうち、21 日以上は 83 通り、21 日以下は 300 通りで、日付をずらしても平均 17.0 日は重なる');
  assert.equal(shiftText(P('2018-04-23', { shift_ge: null, shift_mean: null }), { shifts: 364 }), '');
});

test('倍率は数から出し直して 1 度だけ丸める：1.953 は 2.0 倍', () => {
  const p = P('2018-04-23', { launch_days: 113, with: 21, window_days: 330, ratio: 1.95 });
  assert.ok(Math.abs(exactRatio(p, '2026-12-10') - 1.953) < 0.001);
  const d = readSigns(doc([S('imagery-change', '甲', [-1, 14], [p])]));
  assert.match(signLine(d.series[0]), /ふだんの 2\.0 倍/);
  assert.equal(exactRatio({ ...p, ratio: null }, '2026-12-10'), null);
});

test('報告がいつまであるか：最後の報告が今の年なら書かない。古い signs.json でも空', () => {
  const d = { imagery: { last: '2025-10-03' } };
  assert.deepEqual([imageryUntil(d, '2026-12-23'), imageryUntil(d, '2025-12-31'), imageryUntil({}, '2026-12-23')], ['報告は 2025 年 10 月まで', '', '']);
});

test('画像の報告の出どころ：最後の報告の日と、その後に報告の無い年を書く。古い signs.json では空', () => {
  const im = (last, checked) => imageryLine({ imagery: { counted: 47, excluded: 15, last, checked } });
  assert.equal(im('2025-10-03', '2026-12-22'), '数えた報告は、変化ありと動きなしを合わせて 47 本で、最後は 2025-10-03。2026 年の報告は無い（2026-12-22 まで）。発射の後を受けた記事と解説・検証の記事の 15 本は数えない。');
  assert.ok(im('2025-10-03', '2027-03-01').includes('2026〜2027 年の報告は無い'));
  assert.ok(!im('2026-10-03', '2026-12-22').includes('無い'));
  assert.equal(imageryLine(doc([EX])), '');
});

test('実データ：画面で数え直した窓の中の発射日が、signs.json の数と合う', () => {
  const rd = (f) => JSON.parse(readFileSync(new URL('../../docs/data/nk/' + f, import.meta.url)));
  const d = readSigns(rd('signs.json')), dates = rd('events.json').map((e) => e.date);
  assert.ok(d);
  // 数から出し直した倍率は、signs.json の値（小数 2 桁）と同じ物
  for (const [i, s] of rd('signs.json').series.entries()) s.periods.forEach((p, j) => p.ratio != null && assert.ok(Math.abs(d.series[i].periods[j].ratio - p.ratio) <= 0.00501, s.key));
  for (const s of d.series) {
    const xs = eventsOf(d, s, dates.filter((x) => x <= d.asof)), p = s.periods[0];
    assert.equal(xs.length, p.events, s.key);
    if (p.hit != null) assert.equal(xs.filter((e) => e.launches.length).length, p.hit, s.key);
    assert.equal(new Set(xs.flatMap((e) => e.launches)).size, p.with, s.key);
  }
});
