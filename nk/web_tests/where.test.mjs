import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  CLASSES, NO_CLASS, classOf, classCounts, placeIndex, resolvePlace, withPlaces, placeCounts, placeShift, classPlaces, multiPlaceEvents,
  salvoCompare, isMod, statedShots, bigSalvos, typeYears, propellantCounts, firstOfMissiles, idBasisCounts,
} from '../../nksite/js/where.mjs';
import { typesLine, modShotsText, shotsText, sharedText } from '../../nksite/js/findings.mjs';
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

test('防衛省の発数：防衛省が書いた数だけを数え、CNS で足した発と韓国軍の回は混ぜない', () => {
  const e = (shots, mod_shots, source = 'mod', o = {}) => ({ shots, mod_shots, min_shots: shots ?? 3, shots_text: null, source, ...o });
  // 記載が無く CNS で埋めた回・「少なくとも 1 発」に斉射を足した回・CNS の回・韓国軍の回
  const xs = [e(2, null), e(2, 2), e(null, 1, 'mod', { shots_text: '少なくとも1発' }), e(2, null, 'cns'), e(4, null, 'jcs', { shots_text: '4発' })];
  assert.deepEqual(statedShots(xs).map((x) => x.shots), [null, 2, 1, 2, 4]);
  assert.deepEqual(xs.map(isMod), [true, true, true, false, false]);
  assert.deepEqual(xs.map(modShotsText), ['発数の記載なし', '2 発', '少なくとも 1 発', '発表なし', '発表なし']);
  assert.deepEqual(xs.map(shotsText), ['2 発', '2 発', '3 発以上（防衛省の発表は少なくとも 1 発）', '2 発', '4 発']);
  assert.equal(shotsText({ shots: null, min_shots: 3, mod_shots: null, shots_text: '複数発', source: 'mod' }), '3 発以上（防衛省の発表は複数発）');
  assert.equal(shotsText({ shots: null, min_shots: 2, mod_shots: null, shots_text: '複数発', source: 'mod' }), '複数発');
  assert.deepEqual([...xs, null, e(1, null, 'jcs')].map(sharedText), ['', '', '', '', '4 発まとめての値', '', '']);
  assert.equal(shotsText({ shots: null, min_shots: 1, mod_shots: null, shots_text: '数発', source: 'jcs' }), '数発');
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

const cc = (o) => { const by = Object.fromEntries(CLASSES.map((c) => [c.key, o[c.key] || 0])); const t = Object.values(by).reduce((a, b) => a + b, 0); return { by, n: t, known: t - by[NO_CLASS] }; };
test('年ごとの種類の文', () => {
  const y = (year, o, from) => ({ year, ...cc(o), ...(from ? { from } : {}) });
  assert.equal(typesLine([y(2025, { SRBM: 6, _none: 2 }), y(2026, { ICBM: 2 })]), '2025〜2026 年の 10 発では、短距離が最も多く 6 発（60%）。2 発は種類が分からない。');
  assert.equal(typesLine([y(2025, { SRBM: 16 }, '2025-12-22')]), '2025 年 12 月 22 日からの 16 発では、短距離が最も多く 16 発（100%）。');
  assert.equal(typesLine([y(2026, { SRBM: 4 })]), '発射は 4 発だけ。');
  assert.equal(typesLine([y(2026, {})]), '発射はない。');
  assert.equal(typesLine([y(2026, { _none: 6 })]), '6 発とも、種類が分からない。');
  assert.equal(typesLine([]), '');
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
