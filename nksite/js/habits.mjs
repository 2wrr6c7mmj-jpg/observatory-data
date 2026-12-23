// 発射の癖と絞り込みの札（画面に依らない純粋な計算）
import { v, isProv, yearOf, median, bearingMedian, peakHours, PEAK_WIDTH, matches, placeKey, EMPTY_FILTER } from './data.mjs';
import { addDays, daysBetween, quantile, todayJst } from './stats.mjs';
import { sunTimesJst } from './sun.mjs';
import { firstShots, offsets, daypartCounts, sunriseBins, monthCounts, clusters } from './rhythm.mjs';
import { periodWindows, nowAndBefore, yearRows } from './shift.mjs';
import {
  classCounts, placeShift, classPlaces, multiPlaceEvents, isMod, statedShots, salvoCompare, bigSalvos, typeYears, propellantCounts, firstOfMissiles, idBasisCounts,
} from './where.mjs';

// ---- 絞り込みの年の札 ----
export const YEAR_PRESETS = [
  { key: 'all', label: '全期間' },
  { key: 'last1', label: '直近 1 年' },
  { key: 'since2022', label: '2022 年〜', y0: 2022 },
  { key: 'since2017', label: '2017 年〜', y0: 2017 },
];

// 札を押したときの絞り込み。年の範囲と日付の始まりを置き換え、ほかは残す
export function applyYearPreset(f, key, today) {
  const base = { ...f, y0: null, y1: null, d0: null };
  if (key === 'last1') return { ...base, d0: addDays(today, -365) };
  const p = YEAR_PRESETS.find((x) => x.key === key);
  return p?.y0 ? { ...base, y0: p.y0 } : base;
}

// 今の絞り込みに合う年の札。細かい範囲なら null
export function yearPresetOf(f, today) {
  if (f.d0) return f.y0 == null && f.y1 == null && f.d0 === addDays(today, -365) ? 'last1' : null;
  if (f.y1 != null) return null;
  if (f.y0 == null) return 'all';
  return YEAR_PRESETS.find((x) => x.y0 === f.y0)?.key ?? null;
}

// 絞り込みの中身を 1 行に。names = {missile(key), site(key)}。何も絞っていなければ空の配列
export function filterParts(f, names = {}) {
  const parts = [];
  if (f.d0) parts.push(`${f.d0} から`);
  if (f.y0 != null || f.y1 != null) {
    if (f.y0 != null && f.y0 === f.y1) parts.push(`${f.y0} 年`);
    else parts.push(`${f.y0 ?? ''} 年〜${f.y1 != null ? `${f.y1} 年` : ''}`.replace(/^ 年/, ''));
  }
  if (f.missile) parts.push(f.missile === '_none' ? '弾種不明' : (names.missile?.(f.missile) ?? f.missile));
  if (f.site) parts.push(names.site?.(f.site) ?? f.site);
  if (f.outcome) parts.push({ success: '成功', failure: '失敗', unknown: '成否の記載なし' }[f.outcome] || f.outcome);
  if (!f.est) parts.push('推定の弧を隠す');
  return parts;
}

export const isEmptyFilter = (f) => ['y0', 'y1', 'd0', 'missile', 'site', 'outcome'].every((k) => !f[k] && f[k] !== 0) && f.est !== false;
export const clearFilter = () => ({ ...EMPTY_FILTER });

// ---- 数える回 ----
// 絞り込みに当たる回。発の無い回（発数だけの発表）は、弾種・発射地・成否で絞っていないときだけ日付で数える
export function eventsFor(E, L, f) {
  const hit = new Set(L.filter((l) => matches(l, f)).map((l) => l.event));
  const plain = !f.missile && !f.site && !f.outcome;
  return E.filter((e) => (e.launches?.length ? hit.has(e.id) : plain && matches({ date: e.date }, { ...f, missile: '', site: '', outcome: '' })));
}

// ---- 時刻と曜日 ----
// 時刻のある発（推定の時刻は除く）の 24 時間の数
export function hourStats(L) {
  const counts = new Array(24).fill(0);
  let prov = 0;
  for (const l of L) {
    const t = v(l.time_jst);
    if (!t) continue;
    if (isProv(l.time_jst)) { prov++; continue; }
    counts[+t.slice(0, 2)]++;
  }
  const n = counts.reduce((a, b) => a + b, 0);
  return { counts, n, prov, missing: L.length - n - prov, peak: peakHours(counts, PEAK_WIDTH) };
}

export const WEEKDAYS = ['月', '火', '水', '木', '金', '土', '日'];
// 回の日付（日本時間）の曜日。月曜が 0
export function weekdayOf(date) {
  const d = new Date(Date.UTC(+date.slice(0, 4), +date.slice(5, 7) - 1, +date.slice(8, 10))).getUTCDay();
  return (d + 6) % 7;
}
export function weekdayCounts(events) {
  const c = new Array(7).fill(0);
  for (const e of events) c[weekdayOf(e.date)]++;
  return c;
}

// ---- 方位の範囲 ----
// 平均の向きを基準に開いて、端から端まで。北をまたいでよい
export function bearingSpan(degs) {
  const xs = degs.filter((d) => d != null);
  if (!xs.length) return null;
  let sx = 0, sy = 0;
  for (const d of xs) { sx += Math.sin(d * Math.PI / 180); sy += Math.cos(d * Math.PI / 180); }
  const mean = Math.atan2(sx, sy) * 180 / Math.PI;
  const off = xs.map((d) => ((d - mean + 540) % 360) - 180);
  const norm = (d) => Math.round(((d % 360) + 360) % 360);
  return { min: norm(mean + Math.min(...off)), max: norm(mean + Math.max(...off)), median: norm(bearingMedian(xs)), n: xs.length };
}

// ---- 発射地ごとの癖 ----
// L は絞り込み済みの発。近い地点のまとまりで数え、回が minEvents 以上の発射地だけを、回の多い順に返す
// 推定（provisional）の時刻・方位・飛距離は数えず、除いた数を添える
export function siteHabits(L, { minEvents = 5 } = {}) {
  const by = new Map();
  for (const l of L) {
    const k = placeKey(l);
    if (!k) continue;
    if (!by.has(k)) by.set(k, []);
    by.get(k).push(l);
  }
  const rows = [];
  for (const [key, xs] of by) {
    const events = new Set(xs.map((l) => l.event)).size;
    if (events < minEvents) continue;
    const hs = hourStats(xs);
    const brg = xs.filter((l) => v(l.bearing_deg) != null && !isProv(l.bearing_deg)).map((l) => v(l.bearing_deg));
    const brgProv = xs.filter((l) => v(l.bearing_deg) != null && isProv(l.bearing_deg)).length;
    const rng = xs.filter((l) => v(l.range_km) != null && !isProv(l.range_km)).map((l) => v(l.range_km));
    const rngProv = xs.filter((l) => v(l.range_km) != null && isProv(l.range_km)).length;
    const mc = {};
    for (const l of xs) if (l.missile?.key) mc[l.missile.key] = (mc[l.missile.key] || 0) + 1;
    const top = Object.entries(mc).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).slice(0, 2)
      .map(([k, n]) => ({ key: k, n, share: n / xs.length }));
    rows.push({
      key, events, launches: xs.length,
      last: xs.reduce((d, l) => (l.date > d ? l.date : d), ''),
      classes: classCounts(xs).by,
      parts: daypartCounts(offsets(xs)),
      peak: hs.n ? { start: hs.peak.start, end: hs.peak.end, n: hs.peak.n, share: hs.peak.share } : null,
      timeN: hs.n, timeProv: hs.prov,
      bearing: bearingSpan(brg), bearingProv: brgProv,
      missiles: top,
      rangeMedian: median(rng), rangeN: rng.length, rangeProv: rngProv,
    });
  }
  return rows.sort((a, b) => b.events - a.events || b.launches - a.launches || (a.key < b.key ? -1 : 1));
}

// ---- 続けて撃つ傾向 ----
const minutes = (t) => +t.slice(0, 2) * 60 + +t.slice(3, 5);

// 同じ回の 1 発目から 2 発目までの分。両方に時刻（推定でない）がある回だけ。日をまたげば 24 時間を足す
// 2 発に同じ時刻が付いた回（出典が 1 回の全発に同じ時刻を付けたもの）は間隔が分からないので数えず、same に数を返す
// 外れ値に引かれないよう、幅は四分位（中ほど半分）で返す
export function salvoGaps(L) {
  const by = new Map();
  for (const l of L) { if (!by.has(l.event)) by.set(l.event, {}); by.get(l.event)[l.seq] = l; }
  const gaps = [];
  let same = 0;
  for (const s of by.values()) {
    const a = s[1], b = s[2];
    if (!a || !b) continue;
    const ta = v(a.time_jst), tb = v(b.time_jst);
    if (!ta || !tb || isProv(a.time_jst) || isProv(b.time_jst)) continue;
    if (ta === tb) { same++; continue; }
    let d = minutes(tb) - minutes(ta);
    if (d < 0) d += 1440;
    gaps.push(d);
  }
  gaps.sort((x, y) => x - y);
  const q = gaps.length ? [quantile(gaps, 0.25), quantile(gaps, 0.5), quantile(gaps, 0.75)] : null;
  return { n: gaps.length, same, median: q ? q[1] : null, q1: q ? q[0] : null, q3: q ? q[2] : null, gaps };
}

// 1 回の発数の内訳（発数が数字で無い発表は別に数える）
export function shotsPerEvent(events) {
  let one = 0, two = 0, more = 0, open = 0;
  for (const e of events) {
    if (e.shots == null) open++;
    else if (e.shots === 1) one++;
    else if (e.shots === 2) two++;
    else more++;
  }
  const n = events.length;
  return { one, two, more, open, n };
}

// 前の回から within 日以内（1 日以上）に次の回が来た割合。同じ日の別の回は 0 日として別に数える
export function followUps(events, within = 3) {
  const ds = events.map((e) => e.date).sort();
  let near = 0, same = 0;
  for (let i = 1; i < ds.length; i++) {
    const g = daysBetween(ds[i - 1], ds[i]);
    if (g === 0) same++;
    else if (g <= within) near++;
  }
  const n = Math.max(0, ds.length - 1);
  return { n, near, same, share: n ? near / n : null };
}

// ---- 今日の日の出と日没を出す地点 ----
// 発射地で絞っていればその発射地（座標は、まとまりの名の地点の発から。無ければまとまりの中の発から）。絞っていなければ、回の 1 発目（first）のうち
// 座標つきの発で回数が最も多い地点、同数は鍵の昇順。座標が取れなければ null
function sunToday(L, first, f, today) {
  const sited = (l) => placeKey(l) && l.site.lat != null && l.site.lon != null;
  let key = f.site || null;
  if (!key) {
    const c = {};
    for (const l of first) if (sited(l)) c[placeKey(l)] = (c[placeKey(l)] || 0) + 1;
    key = Object.keys(c).sort((a, b) => c[b] - c[a] || (a < b ? -1 : 1))[0] ?? null;
  }
  const at = key ? L.filter((l) => sited(l) && placeKey(l) === key) : [];
  const s = (at.find((l) => l.site.key === key) ?? at[0])?.site;
  const t = s ? sunTimesJst(today, s.lat, s.lon) : null;
  return t ? { key, rise: t.rise, set: t.set } : null;
}

// ---- 傾向と分析の画面に出す数（絞り込みを当てた発と回から） ----
export const SITE_MIN_EVENTS = 5;
// 年ごとの表の始まりの年
export const YEARS_FROM = 2012;
// missiles は弾種の諸元（鍵 → 行）。推進方式を引くのに使う
export function trendsData(L, E, f, today = todayJst(), missiles = {}) {
  const F = L.filter((l) => matches(l, f));
  const EV = eventsFor(E, L, f);
  const ES = statedShots(EV, L);
  // 日の出からの差は回の 1 発目で数える。今の分は「今」の窓の始まりの日から
  const first = firstShots(F), offs = offsets(F);
  const win = periodWindows(today), nowFrom = win.now.from, thisYear = +today.slice(0, 4);
  // 今とその前・年ごとの表は、期間の絞り込みを外し、弾種・発射地・成否の絞り込みだけを当てる
  const fp = { ...f, y0: null, y1: null, d0: null };
  const Lp = L.filter((l) => matches(l, fp)), Ep = eventsFor(E, L, fp);
  return {
    F, EV,
    hours: hourStats(F),
    weekdays: weekdayCounts(EV),
    sites: siteHabits(F, { minEvents: SITE_MIN_EVENTS }),
    salvo: salvoGaps(F),
    // 1 回の発数は、防衛省の発表のある回と、CNS の記録のある回を別に数える
    shots: shotsPerEvent(ES.filter(isMod)),
    cnsShots: shotsPerEvent(EV.filter((e) => e.cns_shots != null).map((e) => ({ shots: e.cns_shots }))),
    shotsBoth: salvoCompare(ES),
    big: bigSalvos(ES, L),
    follow: followUps(EV, 7),
    sun: {
      offs, parts: daypartCounts(offs), bins: sunriseBins(offs, (o) => o.date >= nowFrom),
      // skipped：1 発目に時刻が無い・時刻が推定・発射地の座標が無い回。noRows：発の記録が 1 つも無い回
      skipped: first.length - offs.length,
      noRows: EV.filter((e) => !e.launches?.length).length,
      today: sunToday(L, first, f, today),
    },
    months: monthCounts(EV),
    clusters: clusters(EV),
    shift: nowAndBefore(Lp, Ep, today),
    years: yearRows(Lp, Ep, YEARS_FROM, thisYear),
    places: placeShift(L, Lp, win.now, win.prev),
    classPlaces: classPlaces(F),
    multi: multiPlaceEvents(EV, L),
    types: typeYears(F, f, thisYear),
    propellants: Object.fromEntries(['now', 'prev'].map((k) => [k, propellantCounts(Lp.filter((l) => l.date >= win[k].from && l.date <= win[k].to), missiles)])),
    firsts: firstOfMissiles(L, f),
    idBasis: idBasisCounts(F),
  };
}

// ---- 年ごとの棒 ----
// 年ごとの発数（弾種・発射地・成否の絞り込みを当てる）と、そのうち期間に入る発数。
// state：in（年の全体が期間内）・part（年の一部だけが期間内、例：直近 1 年の始まりの年）・off（期間外）
export function yearBars(L, f, first, last) {
  const out = [];
  for (let y = first; y <= last; y++) {
    const full = (f.y0 == null || y >= f.y0) && (f.y1 == null || y <= f.y1);
    const d0y = f.d0 ? +f.d0.slice(0, 4) : null;
    const state = !full || (d0y != null && y < d0y) ? 'off' : d0y === y && f.d0.slice(5) !== '01-01' ? 'part' : 'in';
    out.push({ year: y, shots: 0, inShots: 0, state });
  }
  for (const l of L) {
    const i = yearOf(l) - first;
    if (i < 0 || i >= out.length || !matches(l, f, { ignoreYear: true })) continue;
    out[i].shots++;
    if (matches(l, f)) out[i].inShots++;
  }
  return out;
}
