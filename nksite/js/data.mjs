// 発射記録の読み方・絞り込み・地点の癖（画面に依らない純粋な計算）
import { dest, km, bearing } from './geo.mjs';

export const v = (x) => (x == null ? null : x.v ?? null);
export const basisOf = (x) => (x == null ? null : x.basis ?? null);
export const isProv = (x) => basisOf(x) === 'provisional';

export const BASIS_LABEL = { published: '公表', figure: '図から', computed: '計算', provisional: '推定', cns: 'CNS' };

// 推定の値を 1 つでも使う発か
export function usesEstimate(l) {
  return isProv(l.range_km) || isProv(l.apogee_km) || basisOf(l.impact) === 'provisional';
}

// 弧を描くのに要る値。描けなければ null
// apogeeGuessed：最高高度が無く、飛距離の 1/4 を仮に置いたとき true
export function launchGeom(l) {
  const s = l.site || {};
  if (s.lat == null || s.lon == null) return null;
  let lat1 = l.impact?.lat ?? null, lon1 = l.impact?.lon ?? null;
  const rng = v(l.range_km), brg = v(l.bearing_deg);
  if ((lat1 == null || lon1 == null) && rng != null && brg != null) [lat1, lon1] = dest(s.lat, s.lon, brg, rng);
  if (lat1 == null || lon1 == null) return null;
  const dist = rng ?? km(s.lat, s.lon, lat1, lon1);
  if (!(dist > 0)) return null;
  let apogee = v(l.apogee_km), apogeeGuessed = false;
  if (apogee == null) { apogee = dist / 4; apogeeGuessed = true; }
  return {
    lat0: s.lat, lon0: s.lon, lat1, lon1, apogee, range: dist,
    bearing: brg ?? bearing(s.lat, s.lon, lat1, lon1),
    estimated: usesEstimate(l) || apogeeGuessed, apogeeGuessed,
  };
}

export const yearOf = (l) => +String(l.date).slice(0, 4);
export const outcomeOf = (l) => (l.outcome === 'success' || l.outcome === 'failure' ? l.outcome : 'unknown');
export const OUTCOME_LABEL = { success: '成功', failure: '失敗', unknown: '記載なし' };

export const EMPTY_FILTER = Object.freeze({ y0: null, y1: null, missile: '', site: '', outcome: '', est: true });

// f = {y0, y1, missile（'' すべて・'_none' 不明・key）, site（'' すべて・key）, outcome（'' すべて・success・failure・unknown）}
export function matches(l, f, { ignoreYear = false } = {}) {
  const y = yearOf(l);
  if (!ignoreYear && f.y0 != null && y < f.y0) return false;
  if (!ignoreYear && f.y1 != null && y > f.y1) return false;
  const mk = l.missile?.key ?? null;
  if (f.missile === '_none' ? mk !== null : f.missile && mk !== f.missile) return false;
  if (f.site && (l.site?.key ?? null) !== f.site) return false;
  if (f.outcome && outcomeOf(l) !== f.outcome) return false;
  return true;
}
export const filterLaunches = (L, f, opt) => L.filter((l) => matches(l, f, opt));

// 推定を出さないときは、推定を使う弧を描かない
export const drawable = (l, f) => f.est || !launchGeom(l)?.estimated;

// 年ごとの発数（first〜last のすべての年、0 も含む）
export function shotsByYear(L, first, last) {
  const out = [];
  for (let y = first; y <= last; y++) out.push({ year: y, shots: 0 });
  for (const l of L) { const i = yearOf(l) - first; if (i >= 0 && i < out.length) out[i].shots++; }
  return out;
}

// 回ごとにまとめ、新しい順に並べる
export function recentEvents(L) {
  const by = new Map();
  for (const l of L) {
    if (!by.has(l.event)) by.set(l.event, { event: l.event, date: l.date, launches: [] });
    by.get(l.event).launches.push(l);
  }
  const out = [...by.values()];
  for (const e of out) e.launches.sort((a, b) => a.seq - b.seq);
  return out.sort((a, b) => (a.event < b.event ? 1 : a.event > b.event ? -1 : 0));
}

export function median(xs) {
  const s = xs.filter((x) => x != null && !Number.isNaN(x)).sort((a, b) => a - b);
  if (!s.length) return null;
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

// 方位の中央値（円の上で、平均の向きを基準に開いてから取る）
export function bearingMedian(degs) {
  const xs = degs.filter((d) => d != null);
  if (!xs.length) return null;
  let sx = 0, sy = 0;
  for (const d of xs) { sx += Math.sin(d * Math.PI / 180); sy += Math.cos(d * Math.PI / 180); }
  const mean = Math.atan2(sx, sy) * 180 / Math.PI;
  const off = xs.map((d) => ((d - mean + 540) % 360) - 180);
  return ((mean + median(off)) % 360 + 360) % 360;
}

// 時間帯の幅（傾向の時刻と札の地点の癖で共通）
export const PEAK_WIDTH = 3;

// 24 時間の数から、連続 width 時間で最も多い時間帯（日をまたいでよい）
export function peakHours(counts, width = PEAK_WIDTH) {
  const total = counts.reduce((s, x) => s + x, 0);
  let best = { start: 0, n: -1 };
  for (let h = 0; h < 24; h++) {
    let n = 0;
    for (let k = 0; k < width; k++) n += counts[(h + k) % 24];
    if (n > best.n) best = { start: h, n };
  }
  return { start: best.start, end: (best.start + width - 1) % 24, n: best.n, total, share: total ? best.n / total : null };
}

export function hourCounts(L) {
  const c = new Array(24).fill(0);
  for (const l of L) { const t = v(l.time_jst); if (t) c[+t.slice(0, 2)]++; }
  return c;
}

// 発射地点の半径 r km の癖：回数・最多の時間帯の割合・方位の中央値・距離・最多の弾種
export function siteHabit(L, lat, lon, r = 30) {
  const near = L.filter((l) => l.site?.lat != null && km(lat, lon, l.site.lat, l.site.lon) <= r);
  const events = new Set(near.map((l) => l.event));
  const hc = hourCounts(near);
  const peak = peakHours(hc, PEAK_WIDTH);
  // 推定の飛距離は幅・中央値に入れず、数だけ返す
  const ranges = near.filter((l) => v(l.range_km) != null && !isProv(l.range_km)).map((l) => v(l.range_km));
  const rangeProvN = near.filter((l) => v(l.range_km) != null && isProv(l.range_km)).length;
  const mc = {};
  for (const l of near) if (l.missile?.key) mc[l.missile.key] = (mc[l.missile.key] || 0) + 1;
  const topMissile = Object.entries(mc).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))[0] || null;
  return {
    launches: near.length,
    events: events.size,
    firstYear: near.length ? Math.min(...near.map(yearOf)) : null,
    peak: peak.total ? peak : null,
    bearingMedian: bearingMedian(near.map((l) => v(l.bearing_deg))),
    bearingN: near.filter((l) => v(l.bearing_deg) != null).length,
    rangeMin: ranges.length ? Math.min(...ranges) : null,
    rangeMax: ranges.length ? Math.max(...ranges) : null,
    rangeMedian: median(ranges),
    rangeN: ranges.length,
    rangeProvN,
    topMissile: topMissile ? { key: topMissile[0], n: topMissile[1] } : null,
  };
}

// 札の外へのリンク：防衛省の版があればそれ、CNS だけなら CNS のデータベース。どちらも無ければ null
export function pressLink(sources) {
  const ss = sources || [];
  const mod = ss.find((s) => s.org?.startsWith('防衛省') && s.url);
  if (mod) return { url: mod.url, label: '防衛省の発表' };
  const cns = ss.find((s) => s.org?.startsWith('CNS') && s.url);
  if (cns) return { url: cns.url, label: 'CNS のデータベース' };
  return null;
}

// 落下の欄の文（HTML ではない部品の並び）。推定の落下点で海域の記載が無ければ、そう書く
export function fallText(impact) {
  const imp = impact || {};
  const eez = imp.eez === '外' ? 'EEZ 外' : imp.eez === '内' ? 'EEZ 内' : null;
  const parts = [imp.area_text, eez].filter(Boolean);
  if (parts.length) return { text: parts.join(' ／ '), prov: imp.basis === 'provisional', none: false };
  if (imp.basis === 'provisional' && imp.lat != null) return { text: '推定の落下点（海域の記載なし）', prov: false, none: false };
  return { text: '記載なし', prov: false, none: true };
}

// 数値か {min, max} の諸元の値を、下と上に分ける
export const lo = (x) => (x == null ? null : typeof x === 'number' ? x : x.min ?? null);
export const hi = (x) => (x == null ? null : typeof x === 'number' ? x : x.max ?? null);

export function fmtRange(x, unit = '') {
  if (x == null) return '—';
  const f = (n) => n.toLocaleString('ja-JP');
  if (typeof x === 'number') return f(x) + unit;
  if (x.min != null && x.max != null) return x.min === x.max ? f(x.min) + unit : `${f(x.min)}〜${f(x.max)}${unit}`;
  if (x.min != null) return `${f(x.min)}${unit} 以上`;
  if (x.max != null) return `${f(x.max)}${unit} まで`;
  return '—';
}
