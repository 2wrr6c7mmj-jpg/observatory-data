import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  CLASSES, NO_CLASS, classOf, classCounts, placeIndex, resolvePlace, withPlaces, placeCounts, placeShift, classPlaces, multiPlaceEvents,
  salvoCompare, statedShots, bigSalvos, typeYears, propellantCounts, firstOfMissiles, idBasisCounts,
} from '../../nksite/js/where.mjs';
import { placeLine, classLine, typesLine, modShotsText } from '../../nksite/js/findings.mjs';
import { EMPTY_FILTER, filterLaunches } from '../../nksite/js/data.mjs';
import { siteHabits, trendsData } from '../../nksite/js/habits.mjs';

const DOC = { places: [{ key: 'pyongyang', name: '平壌国際空港', sites: ['pyongyang', 'sunan'] }, { key: 'wonsan', name: '元山', sites: ['wonsan'] }] };
const IDX = placeIndex(DOC);
let n = 0;
const L = (date, site, cls = null, o = {}) => ({ id: `x${++n}`, event: `e${n}`, seq: 1, date, time_jst: null, site: { key: site, lat: 39, lon: 125 }, missile: { key: null, class: cls }, ...o });
const ev = (ls, o = {}) => ls.map((l) => ({ id: l.event, date: l.date, launches: [l.id], shots: 1, cns_shots: 1, source: 'mod', ...o }));
const NOW = { from: '2024-12-22', to: '2026-12-22' }, PREV = { from: '2019-12-22', to: '2024-12-21' };

test('発射地のまとまり：地点の鍵をまとまりの鍵にし、元の地点は変えない。表が読めなければ地点の鍵のまま', () => {
  const xs = withPlaces([L('2022-01-01', 'sunan'), L('2022-01-02', 'zz-new'), L('2022-01-03', null)], IDX);
  assert.deepEqual(xs.map((l) => [l.place, l.site.key]), [['pyongyang', 'sunan'], ['zz-new', 'zz-new'], [null, null]]);
  assert.equal(resolvePlace(IDX, 'sunan'), 'pyongyang');
  assert.equal(resolvePlace(IDX, ''), '');
  for (const bad of [null, undefined, {}, { places: null }, { places: [null, { key: 'a' }] }]) {
    const idx = placeIndex(bad);
    assert.equal(resolvePlace(idx, 'sunan'), 'sunan');
    assert.equal(withPlaces([L('2022-01-01', 'sunan')], idx)[0].place, 'sunan');
  }
});

test('絞り込みと発射地の表は、まとまりで数える', () => {
  const xs = withPlaces([1, 2, 3].map((d) => L(`2022-01-0${d}`, 'pyongyang', 'ICBM')).concat([4, 5].map((d) => L(`2022-01-0${d}`, 'sunan', 'SRBM'))), IDX);
  assert.equal(filterLaunches(xs, { ...EMPTY_FILTER, site: 'pyongyang' }).length, 5);
  const [r] = siteHabits(xs);
  assert.deepEqual([r.key, r.events, r.last, r.classes.ICBM, r.classes.SRBM, r.classes[NO_CLASS]], ['pyongyang', 5, '2022-01-05', 3, 2, 0]);
  assert.equal(r.parts.n, 0);
});

test('区分：null と表に無い語は不明。区分の並びは不明が最後', () => {
  assert.equal(CLASSES.at(-1).key, NO_CLASS);
  assert.equal(classOf(L('2022-01-01', 'a', 'XX')), NO_CLASS);
  assert.equal(classOf({}), NO_CLASS);
  const c = classCounts([L('2022-01-01', 'a', 'SRBM'), L('2022-01-01', 'a')]);
  assert.deepEqual([c.n, c.known, c.by.SRBM, c.by[NO_CLASS]], [2, 1, 1, 1]);
});

test('入れ替わり：初めては記録の全部の最初の日で決め、使わなくなったのは、その前に 3 回以上で今は 0 回', () => {
  const all = [
    L('2010-01-01', 'old', 'SRBM'), L('2025-01-01', 'old', 'ICBM'),              // 今も使うが初めてではない
    L('2024-12-22', 'edge', 'ICBM'), L('2024-12-21', 'edge2', 'ICBM'),          // 期間の端
    L('2020-01-01', 'gone', 'ICBM'), L('2021-01-01', 'gone', 'ICBM'), L('2022-01-01', 'gone', 'ICBM'),
    L('2020-01-01', 'two', 'ICBM'), L('2021-01-01', 'two', 'ICBM'),
  ];
  const s = placeShift(all, all.filter((l) => l.missile.class === 'ICBM'), NOW, PREV);
  assert.deepEqual(s.now.rows.map((r) => r.key), ['edge', 'old']);
  assert.deepEqual(s.now.fresh.map((r) => [r.key, r.first]), [['edge', '2024-12-22']]);
  assert.deepEqual(s.prev.fresh.map((r) => r.key), ['edge2', 'gone', 'two']);
  assert.deepEqual(s.gone, [{ key: 'gone', events: 3, last: '2022-01-01' }]);
});

test('1 回に 2 つの発射地：両方に 1 回ずつ数え、母数は 1 回。一覧には絞り込みで落ちた発の発射地も出す', () => {
  const a = L('2022-06-05', 'a', 'SRBM', { event: 'm' }), b = L('2022-06-05', 'b', 'SRBM', { event: 'm', seq: 2 }), c = L('2022-06-06', 'a');
  assert.deepEqual(placeCounts([a, b, c]), { n: 2, rows: [{ key: 'a', events: 2 }, { key: 'b', events: 1 }] });
  const E = [{ id: 'm', date: '2022-06-05', cns_shots: 10, shots: null }, { id: c.event, date: c.date, cns_shots: 9, shots: 1 }];
  assert.deepEqual(multiPlaceEvents(E, [b, a, c]).map((x) => [x.event.id, x.places]), [['m', ['a', 'b']]]);
  assert.deepEqual(bigSalvos(E, [a, b, c]).map((x) => x.event.id), ['m'], '10 発ちょうどは入り、9 発は入らない');
});

test('区分ごとの発射地：多い順に 3 つ、3 つ目と同数の数、発射地の分からない発', () => {
  const xs = ['a', 'a', 'b', 'c', 'd', 'e', null].map((s) => L('2022-01-01', s, 'SRBM'));
  assert.deepEqual(classPlaces(xs), [{ key: 'SRBM', n: 7, unsited: 1, rows: [{ key: 'a', n: 2 }, { key: 'b', n: 1 }, { key: 'c', n: 1 }], more: 2 }]);
  assert.deepEqual(classPlaces([]), []);
});

test('発数の比べ：防衛省の数字と CNS の両方がある回だけ', () => {
  const e = (shots, cns_shots, source = 'mod') => ({ shots, cns_shots, source });
  assert.deepEqual(salvoCompare([e(1, 2), e(2, 2), e(2, 1), e(null, 18), e(1, null), e(3, 3, 'cns')]), { n: 3, more: 1, same: 1, less: 1 });
  assert.equal(modShotsText(e(2, 2)), '2 発');
  assert.equal(modShotsText({ shots: null, shots_text: '複数発', source: 'mod' }), '複数発');
  assert.equal(modShotsText({ shots: null, shots_text: null, source: 'mod' }), '発数の記載なし');
  assert.equal(modShotsText(e(7, 7, 'cns')), '発表なし');
  // 「少なくとも」は落とさない。後の発表が数を言い切った回には付けない
  const t = (shots, shots_text, min_shots = shots) => modShotsText({ shots, min_shots, shots_text, source: 'mod' });
  assert.deepEqual([t(2, '少なくとも2発'), t(3, '少なくとも2発・少なくとも1発'), t(1, '少なくとも1発・1発'), t(null, '少なくとも1発', 2)], ['少なくとも 2 発', '少なくとも 3 発', '1 発', '少なくとも 2 発']);
});

test('防衛省の発数：発表に記載が無く CNS の発で埋めた回だけ、無しに戻す', () => {
  const src = (...o) => o.map((org) => ({ org }));
  const xs = [L('2022-01-27', 'a', null, { event: 'f', sources: src('防衛省・内閣官房', 'CNS North Korea') }), L('2022-01-05', 'a', null, { event: 'm', sources: src('防衛省・内閣官房') }),
    L('2022-10-28', 'a', null, { event: 't', sources: src('防衛省・内閣官房', 'CNS North Korea') }), L('2017-01-01', 'a', null, { event: 'c', sources: src('CNS North Korea') })];
  const e = (id, shots_text, source = 'mod') => ({ id, shots: 2, shots_text, source });
  assert.deepEqual(statedShots([e('f', null), e('m', null), e('t', '2発'), e('c', null, 'cns')], xs).map((x) => x.shots), [null, 2, 2, 2]);
});

test('年ごとの区分：2012 年から。期間の外の年は行にしない', () => {
  const xs = [L('2011-01-01', 'a', 'SRBM'), L('2022-01-01', 'a', 'SRBM')], ys = (f) => typeYears(xs, { ...EMPTY_FILTER, ...f }, 2026).map((y) => y.year);
  assert.deepEqual([ys({})[0], ys({}).length], [2012, 15]);
  assert.deepEqual(ys({ y0: 2022, y1: 2023 }), [2022, 2023]);
  assert.deepEqual(ys({ d0: '2025-12-22' }), [2025, 2026]);
  assert.deepEqual(ys({ y1: 2009 }), []);
  // 一部だけ入る年に、始まりの日を付ける。1 月 1 日からなら丸ごとの年
  const from = (f) => typeYears(xs, { ...EMPTY_FILTER, ...f }, 2026).map((y) => y.from);
  assert.deepEqual(from({ d0: '2025-12-22' }), ['2025-12-22', undefined]);
  assert.deepEqual(from({ d0: '2025-01-01' }), [undefined, undefined]);
  assert.ok(from({}).every((x) => x === undefined));
});

test('推進方式・新しい弾種・同定の出どころ', () => {
  const m = (key, id_basis = 'cns', cls = 'SRBM') => ({ missile: { key, id_basis, class: cls } });
  const xs = [L('2016-05-01', 'a', null, m('old')), L('2019-05-01', 'a', null, m('old')), L('2019-05-04', 'a', null, m('new', 'official')), L('2023-01-01', 'a', null, m('new')), L('2023-01-02', 'a', 'SRBM'), L('2023-01-03', 'a')];
  const spec = { old: { propellant: '液体' }, new: { propellant: null } };
  assert.deepEqual(propellantCounts(xs, spec), { by: { 固体: 0, 液体: 2, 不明: 4 }, n: 6, known: 2 });
  assert.deepEqual(firstOfMissiles(xs, EMPTY_FILTER).map((l) => [l.missile.key, l.date]), [['new', '2019-05-04']]);
  // 期間で絞っても、途中の発を「初めて」にしない
  assert.deepEqual(firstOfMissiles(xs, { ...EMPTY_FILTER, y0: 2022 }), []);
  assert.deepEqual(idBasisCounts(xs), { official: 1, cns: 3, other: 0, none: 2, classOnly: 1 });
});

const name = (k) => ({ p: '平壌', w: '元山', c: '中和', d: '定州' }[k]);
const pc = (o, total = Object.values(o).reduce((a, b) => a + b, 0)) => ({ n: total, rows: Object.entries(o).map(([key, events]) => ({ key, events })).sort((a, b) => b.events - a.events) });

test('発射地の文：今の最多とその前の回数、その前の最多と今の回数。同数は並べる', () => {
  assert.equal(placeLine({ now: pc({ w: 7, p: 3 }), prev: pc({ p: 24, w: 1 }), name }),
    '直近 24 か月は、発射地の分かる 10 回のうち 7 回（70%）が元山で最多。その前は 25 回のうち 1 回（4%）。その前の最多は平壌の 24 回（96%）で、直近 24 か月は 3 回（30%）。');
  assert.equal(placeLine({ now: pc({ w: 3, p: 3 }), prev: pc({ p: 6, c: 4 }), name }),
    '直近 24 か月は、発射地の分かる 6 回のうち 3 回ずつ（50%）が元山・平壌で最多。その前は 10 回のうち 元山 0 回・平壌 6 回。その前の最多は平壌の 6 回（60%）で、直近 24 か月は 3 回（50%）。');
  assert.equal(placeLine({ now: pc({ w: 5 }), prev: pc({ w: 6, p: 4 }), name }), '直近 24 か月は、発射地の分かる 5 回のうち 5 回（100%）が元山で最多。その前も最多で、10 回のうち 6 回（60%）。');
  assert.equal(placeLine({ now: pc({ w: 2, p: 2, c: 2, d: 2 }), prev: pc({}), name }), '直近 24 か月は、発射地の分かる 8 回のうち最多が 2 回で、4 か所が並ぶ。');
  assert.equal(placeLine({ now: pc({ w: 4 }), prev: pc({ w: 9 }), name }), '直近 24 か月は、発射地の分かる回が 4 回しかない。');
  assert.equal(placeLine({ now: pc({ w: 5 }), prev: pc({ w: 4 }), name }), '直近 24 か月は、発射地の分かる 5 回のうち 5 回（100%）が元山で最多。');
  assert.equal(placeLine({ now: pc({}), prev: pc({ p: 24 }), name, only: 'p' }), '直近 24 か月、平壌からの発射は無い。その前は 24 回。');
  assert.equal(placeLine({ now: pc({ p: 3 }), prev: pc({}), name, only: 'p' }), '直近 24 か月、平壌からは 3 回。その前は無い。');
  assert.equal(placeLine({ now: pc({}), prev: pc({}), name, only: 'p' }), '直近 24 か月、平壌からの発射は無い。その前も無い。');
  assert.equal(placeLine({ now: pc({}), prev: pc({ p: 9 }), name }), '直近 24 か月は、発射地の分かる回が無い。');
});

const cc = (o) => { const by = Object.fromEntries(CLASSES.map((c) => [c.key, o[c.key] || 0])); const t = Object.values(by).reduce((a, b) => a + b, 0); return { by, n: t, known: t - by[NO_CLASS] }; };
test('区分の文：割合の差が一番大きい区分。母数は区分の分かる発で、不明は比べない', () => {
  assert.equal(classLine({ now: cc({ SRBM: 17, MRBM: 2, IRBM: 1, _none: 19 }), prev: cc({ SRBM: 76, MRBM: 2, IRBM: 5, ICBM: 14, SLBM: 4, HGV: 1, SLV: 3, _none: 11 }) }),
    '直近 24 か月は、区分の分かる 20 発のうち ICBM 級が 0 発（0%）。区分が不明の発は 19 発。その前は、区分の分かる 105 発のうち 14 発（13%）。');
  // 2 つの区分だけなら差は同じ大きさになるので、両方を書く
  assert.equal(classLine({ now: cc({ SRBM: 10 }), prev: cc({ SRBM: 5, ICBM: 5 }) }),
    '直近 24 か月は、区分の分かる 10 発のうち 短距離が 10 発（100%）、ICBM 級が 0 発（0%）。その前は、区分の分かる 10 発のうち 短距離が 5 発（50%）、ICBM 級が 5 発（50%）。');
  assert.equal(classLine({ now: cc({ SRBM: 10 }), prev: cc({ SRBM: 30 }) }), '直近 24 か月は、区分の分かる 10 発のうち 短距離が 10 発（100%）。その前は、区分の分かる 30 発のうち 30 発（100%）。');
  assert.equal(classLine({ now: cc({ SRBM: 4, _none: 9 }), prev: cc({ SRBM: 30 }) }), '直近 24 か月は、区分の分かる発が 4 発しかない。区分が不明の発は 9 発。');
  assert.equal(classLine({ now: cc({ _none: 3 }), prev: cc({ SRBM: 30 }) }), '直近 24 か月は、区分の分かる発が無い。区分が不明の発は 3 発。');
  assert.equal(classLine({ now: cc({ SRBM: 5 }), prev: cc({ ICBM: 4 }) }), '直近 24 か月は、区分の分かる 5 発のうち 短距離が 5 発（100%）。');
});

test('年ごとの区分の文', () => {
  assert.equal(typesLine([{ year: 2025, ...cc({ SRBM: 6, _none: 2 }) }, { year: 2026, ...cc({ ICBM: 2 }) }]), '2025〜2026 年の 10 発のうち最多は短距離の 6 発（60%）。区分が不明の発は 2 発。');
  assert.equal(typesLine([{ year: 2026, ...cc({ SRBM: 4 }) }]), '2026 年は 4 発しかない。');
  assert.equal(typesLine([{ year: 2026, ...cc({ _none: 6 }) }]), '2026 年の 6 発は、どれも区分が不明。');
  assert.equal(typesLine([]), '');
  // 年の途中から入る範囲は、始まりの日で書く
  const part = (o) => [{ year: 2025, from: '2025-12-22', ...cc({}) }, { year: 2026, ...cc(o) }];
  assert.equal(typesLine(part({ SRBM: 16, MRBM: 2, _none: 12 })), '2025-12-22 からの 30 発のうち最多は短距離の 16 発（53%）。区分が不明の発は 12 発。');
  assert.equal(typesLine(part({ SRBM: 2 })), '2025-12-22 からは 2 発しかない。');
  assert.equal(typesLine(part({})), '2025-12-22 からは発射が無い。');
  assert.equal(typesLine(part({ _none: 6 })), '2025-12-22 からの 6 発は、どれも区分が不明。');
});

test('傾向の数：期間の絞り込みは今とその前に当てず、ほかの表には当てる。発の数の欄（cns_shots）が無くても止まらない', () => {
  const xs = withPlaces([L('2020-05-01', 'sunan', 'ICBM'), L('2025-05-01', 'wonsan', 'SRBM'), L('2026-05-01', 'wonsan', 'SRBM')], IDX);
  const E = ev(xs), f = { ...EMPTY_FILTER, y0: 2026 };
  const T = trendsData(xs, E, f, '2026-12-22'), A = trendsData(xs, E, EMPTY_FILTER, '2026-12-22');
  assert.deepEqual(T.places, A.places);
  assert.deepEqual(T.propellants, A.propellants);
  assert.deepEqual([T.types.length, T.classPlaces[0].n, T.cnsShots.n], [1, 1, 1]);
  const old = trendsData(xs, E.map(({ cns_shots, ...e }) => e), EMPTY_FILTER, '2026-12-22');
  assert.deepEqual([old.cnsShots.n, old.big.length, old.shotsBoth.n], [0, 0, 0]);
});

// 公開データは日々増えるので、数そのものでなく、作りから必ず成り立つ関係だけを確かめる
test('実データ：区分・推進方式・発射地の数は、余さず分かれる', () => {
  const read = (f) => JSON.parse(readFileSync(new URL('../../docs/data/nk/' + f, import.meta.url)));
  const idx = placeIndex(read('places.json')), xs = withPlaces(read('launches.json'), idx), E = read('events.json');
  const missiles = Object.fromEntries(read('specs.json').missiles.map((m) => [m.key, m]));
  assert.ok(Object.keys(idx.byKey).length > 0);
  for (const f of [EMPTY_FILTER, { ...EMPTY_FILTER, y0: 2022 }, { ...EMPTY_FILTER, site: 'pyongyang' }, { ...EMPTY_FILTER, missile: 'kn-25' }]) {
    const T = trendsData(xs, E, f, '2026-12-22', missiles);
    assert.equal(T.classPlaces.reduce((s, c) => s + c.n, 0), T.F.length);
    for (const k of ['now', 'prev']) {
      assert.equal(T.propellants[k].n, T.shift[k].launches);
      assert.equal(Object.values(T.shift[k].classes.by).reduce((a, b) => a + b, 0), T.shift[k].launches);
      assert.ok(T.places[k].fresh.length <= T.places[k].rows.length && T.places[k].n <= T.shift[k].events);
    }
    const ib = T.idBasis;
    assert.equal(ib.official + ib.cns + ib.other + ib.none, T.F.length);
    for (const r of T.sites) assert.equal(Object.values(r.classes).reduce((a, b) => a + b, 0), r.launches, r.key);
    for (const x of T.big) assert.ok(x.event.cns_shots >= 10);
  }
});
