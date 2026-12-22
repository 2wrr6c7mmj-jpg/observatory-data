// どこから何を撃つか：発射地のまとまり・弾種の区分・推進方式・同じ回の発射地（画面に依らない純粋な計算）
import { placeKey, matches, yearOf } from './data.mjs';

// ---- 弾種の区分 ----
export const NO_CLASS = '_none';
export const CLASSES = [
  { key: 'SRBM', label: '短距離' }, { key: 'MRBM', label: '準中距離' }, { key: 'IRBM', label: '中距離' }, { key: 'ICBM', label: 'ICBM 級' },
  { key: 'SLBM', label: '潜水艦発射' }, { key: 'HGV', label: '極超音速滑空体' }, { key: 'SLV', label: '衛星打上げ' }, { key: NO_CLASS, label: '不明' },
];
export const CLASS_LABEL = Object.fromEntries(CLASSES.map((c) => [c.key, c.label]));
const KNOWN = CLASSES.filter((c) => c.key !== NO_CLASS).map((c) => c.key);

// 発の区分。区分の無い発と、表に無い語は「不明」
export const classOf = (l) => (KNOWN.includes(l.missile?.class) ? l.missile.class : NO_CLASS);

// 区分ごとの発数。n は発の数、known は区分の分かる発の数
export function classCounts(L) {
  const by = Object.fromEntries(CLASSES.map((c) => [c.key, 0]));
  for (const l of L) by[classOf(l)]++;
  return { by, n: L.length, known: L.length - by[NO_CLASS] };
}

// ---- 発射地のまとまり ----
// places.json の中身を引ける形にする。読めなかった時・形が違う時は空で、地点の鍵のまま数える
export function placeIndex(doc) {
  const places = Array.isArray(doc?.places) ? doc.places.filter((p) => p?.key && Array.isArray(p.sites)) : [];
  return {
    byKey: Object.fromEntries(places.map((p) => [p.key, p])),
    bySite: Object.fromEntries(places.flatMap((p) => p.sites.map((s) => [s, p.key]))),
  };
}
// 地点の鍵を、入っているまとまりの鍵にする。まとまりが無ければそのまま
export const resolvePlace = (idx, key) => (key ? idx.bySite[key] ?? key : key);
// 発に、発射地のまとまりの鍵（place）を付ける。元の地点（site）は変えない
export const withPlaces = (L, idx) => L.map((l) => ({ ...l, place: resolvePlace(idx, l.site?.key ?? null) }));

// 発射地ごとの回数（多い順、同数は鍵の順）。1 回に 2 つの発射地があれば両方に 1 回ずつ。n は発射地の分かる回の数
export function placeCounts(L) {
  const by = new Map(), all = new Set();
  for (const l of L) {
    const k = placeKey(l);
    if (!k) continue;
    if (!by.has(k)) by.set(k, new Set());
    by.get(k).add(l.event);
    all.add(l.event);
  }
  const rows = [...by].map(([key, s]) => ({ key, events: s.size })).sort((a, b) => b.events - a.events || (a.key < b.key ? -1 : 1));
  return { n: all.size, rows };
}

// 発射地ごとの、最初と最後に使った日
export function placeDates(L) {
  const by = {};
  for (const l of L) {
    const k = placeKey(l);
    if (!k) continue;
    const d = by[k] || (by[k] = { first: l.date, last: l.date });
    if (l.date < d.first) d.first = l.date;
    if (l.date > d.last) d.last = l.date;
  }
  return by;
}

// 「その前」にこの回数以上使い、「今」は 0 回の発射地を、使わなくなった発射地として並べる
export const GONE_MIN = 3;

// 今とその前の発射地。Lp は期間以外の絞り込みを当てた発、L は記録の全部、now・prev は {from, to}
// 「初めて」は、記録の全部の中で最初に使った日がその期間に入ること（絞り込みで日は変わらない）
export function placeShift(L, Lp, now, prev) {
  const first = placeDates(L);
  const side = (w) => {
    const c = placeCounts(Lp.filter((l) => l.date >= w.from && l.date <= w.to));
    const fresh = c.rows.map((r) => ({ ...r, first: first[r.key].first })).filter((r) => r.first >= w.from && r.first <= w.to);
    fresh.sort((a, b) => (a.first > b.first ? -1 : a.first < b.first ? 1 : a.key < b.key ? -1 : 1));
    return { ...c, fresh };
  };
  const a = side(now), b = side(prev), used = new Set(a.rows.map((r) => r.key));
  const last = placeDates(Lp.filter((l) => l.date <= now.to));
  const gone = b.rows.filter((r) => r.events >= GONE_MIN && !used.has(r.key)).map((r) => ({ ...r, last: last[r.key].last }));
  return { now: a, prev: b, gone };
}

// 区分ごとの、発の多い発射地 top つ。top 番目と同数の発射地がほかにあれば、その数を more に入れる
export function classPlaces(F, top = 3) {
  return CLASSES.map(({ key }) => {
    const xs = F.filter((l) => classOf(l) === key), c = {};
    let unsited = 0;
    for (const l of xs) { const k = placeKey(l); if (k) c[k] = (c[k] || 0) + 1; else unsited++; }
    const all = Object.entries(c).map(([k, n]) => ({ key: k, n })).sort((a, b) => b.n - a.n || (a.key < b.key ? -1 : 1));
    const rows = all.slice(0, top);
    const more = all.slice(top).filter((r) => r.n === rows[top - 1].n).length;
    return { key, n: xs.length, unsited, rows, more };
  }).filter((r) => r.n);
}

// 回の発射地（発の順、重なりは 1 つ）。L は記録の全部
export function placesOfEvents(L) {
  const by = {};
  for (const l of [...L].sort((a, b) => a.seq - b.seq)) {
    const k = placeKey(l), xs = by[l.event] || (by[l.event] = []);
    if (k && !xs.includes(k)) xs.push(k);
  }
  return by;
}
const newest = (a, b) => (a.date > b.date ? -1 : a.date < b.date ? 1 : a.id > b.id ? -1 : 1);
// 同じ回に 2 つ以上の発射地から撃った回（新しい順）。発射地は、絞り込みで落ちた発の分も出す
export function multiPlaceEvents(EV, L) {
  const by = placesOfEvents(L);
  return EV.filter((e) => (by[e.id] || []).length >= 2).sort(newest).map((e) => ({ event: e, places: by[e.id] }));
}

// ---- 1 回の発数：防衛省の発表と CNS の記録 ----
export const BIG_SALVO = 10;
export const isMod = (e) => e.source !== 'cns';
// 防衛省の発表に発数の記載が無く、CNS の発の数で埋めた回（発数の言い方が無く、発がどれも CNS の記録から）は、
// 防衛省の発数を無しに戻す。ほかの回はそのまま
export function statedShots(EV, L) {
  const byCns = {};
  for (const l of L) byCns[l.event] = (byCns[l.event] ?? true) && (l.sources || []).some((s) => String(s.org).startsWith('CNS'));
  return EV.map((e) => (isMod(e) && e.shots != null && !e.shots_text && byCns[e.id] ? { ...e, shots: null } : e));
}
// 両方に発数のある回で、CNS の記録の方が多い・同じ・少ない回の数
export function salvoCompare(EV) {
  const c = { n: 0, more: 0, same: 0, less: 0 };
  for (const e of EV) {
    if (!isMod(e) || e.shots == null || e.cns_shots == null) continue;
    c.n++;
    c[e.cns_shots > e.shots ? 'more' : e.cns_shots < e.shots ? 'less' : 'same']++;
  }
  return c;
}
// CNS の記録で BIG_SALVO 発以上の回（新しい順）
export function bigSalvos(EV, L) {
  const by = placesOfEvents(L);
  return EV.filter((e) => (e.cns_shots ?? 0) >= BIG_SALVO).sort(newest).map((e) => ({ event: e, places: by[e.id] || [] }));
}

// ---- 何を撃つか ----
export const TYPES_FROM = 2012;
// 年ごとの区分の発数。期間の絞り込みの外の年は行にしない。
// 年の途中から期間に入る年（「直近 1 年」の始まりの年）は、from にその始まりの日を入れる
export function typeYears(F, f, lastYear) {
  const from = Math.max(TYPES_FROM, f.y0 ?? 0, f.d0 ? +f.d0.slice(0, 4) : 0), to = Math.min(lastYear, f.y1 ?? lastYear);
  const out = [];
  for (let year = from; year <= to; year++) out.push({ year, ...(f.d0 && +f.d0.slice(0, 4) === year && f.d0.slice(5) !== '01-01' ? { from: f.d0 } : {}), ...classCounts(F.filter((l) => yearOf(l) === year)) });
  return out;
}

export const PROPELLANTS = ['固体', '液体', '不明'];
// 推進方式ごとの発数。弾種が不明の発と、諸元に推進方式の無い弾種の発は「不明」
export function propellantCounts(L, missiles = {}) {
  const c = { 固体: 0, 液体: 0, 不明: 0 };
  for (const l of L) { const p = missiles[l.missile?.key]?.propellant; c[p === '固体' || p === '液体' ? p : '不明']++; }
  return { by: c, n: L.length, known: L.length - c['不明'] };
}

// 弾種ごとの、記録の中で最初の発（NEW_FROM から後、新しい順）。最初の発が絞り込みに当たる弾種だけ
export const NEW_FROM = 2017;
export function firstOfMissiles(L, f) {
  const by = new Map();
  for (const l of L) {
    const k = l.missile?.key;
    if (!k) continue;
    const a = by.get(k);
    if (!a || l.date < a.date || (l.date === a.date && l.id < a.id)) by.set(k, l);
  }
  return [...by.values()].filter((l) => yearOf(l) >= NEW_FROM && matches(l, f)).sort(newest);
}

// 弾種の同定の出どころごとの発数。none は弾種の分からない発、classOnly はそのうち区分は分かる発
export function idBasisCounts(F) {
  const c = { official: 0, cns: 0, other: 0, none: 0, classOnly: 0 };
  for (const l of F) {
    const m = l.missile || {};
    if (!m.key) { c.none++; if (classOf(l) !== NO_CLASS) c.classOnly++; } else if (m.id_basis === 'official' || m.id_basis === 'cns') c[m.id_basis]++;
    else c.other++;
  }
  return c;
}
