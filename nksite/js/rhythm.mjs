// いつ撃つか：回の 1 発目・日の出からの差・朝昼夜・月・続けて撃つ束（画面に依らない純粋な計算）
import { v, isProv, median } from './data.mjs';
import { toDay, fromDay, quantile } from './stats.mjs';
import { sunTimesJst } from './sun.mjs';

export const DAYPART_LABEL = { morning: '朝', day: '昼', night: '夜' };

// 線引き（分）。朝は日の出の 30 分前〜180 分後、芯は日の出の 30 分前〜60 分後（どれも端を含む）。
// 夜は日没の 30 分後より後か、日の出の 30 分前より前。昼はそれ以外
const BEFORE_RISE = 30, MORNING_END = 180, CORE_END = 60, AFTER_SET = 30;

// 日の出からの差の棒の行（60 分刻み、札は行の始まり）
export const BIN_LABELS = ['3時間より前', '3時間前', '2時間前', '1時間前', '日の出', ...Array.from({ length: 11 }, (_, i) => `${i + 1}時間後`), '12時間より後'];

const minutes = (t) => +t.slice(0, 2) * 60 + +t.slice(3, 5);

// 回ごとに、渡した発のうち seq が最小の発。日付、回の id の昇順
// 絞り込みで回の 1 発目が落ちていれば、残った発の中の最小が 1 発目になる
export function firstShots(F) {
  const by = new Map();
  for (const l of F) {
    const a = by.get(l.event);
    if (!a || l.seq < a.seq) by.set(l.event, l);
  }
  return [...by.values()].sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : a.event < b.event ? -1 : a.event > b.event ? 1 : 0));
}

// 発の時刻を、その日・その発射地の日の出と日没からの差（分）にする。
// 時刻の無い発・推定の時刻の発・発射地の座標の無い発は null
export function sunOffset(l) {
  const t = v(l.time_jst), s = l.site;
  if (!t || isProv(l.time_jst) || s?.lat == null || s?.lon == null) return null;
  const sun = sunTimesJst(l.date, s.lat, s.lon);
  if (!sun) return null;
  const min = minutes(t), fromRise = min - Math.round(sun.rise), fromSet = min - Math.round(sun.set);
  const part = fromRise >= -BEFORE_RISE && fromRise <= MORNING_END ? 'morning'
    : fromSet > AFTER_SET || fromRise < -BEFORE_RISE ? 'night' : 'day';
  return { date: l.date, min, fromRise, fromSet, part, core: fromRise >= -BEFORE_RISE && fromRise <= CORE_END };
}

// 回の 1 発目の、日の出からの差。数えられない回は入らない
export const offsets = (F) => firstShots(F).map(sunOffset).filter(Boolean);

export function daypartCounts(offs) {
  const c = { morning: 0, day: 0, night: 0, core: 0, n: offs.length };
  for (const o of offs) {
    c[o.part]++;
    if (o.core) c.core++;
  }
  return c;
}

// 最多の区分。同数は 朝・昼・夜 の順
export function dominantPart(c) {
  if (!c.n) return null;
  return ['morning', 'day', 'night'].reduce((b, k) => (c[k] > c[b] ? k : b));
}

// 日の出からの差の棒（17 行）。now は isNow(off) が真の数
export function sunriseBins(offs, isNow = () => false) {
  const rows = BIN_LABELS.map((label) => ({ label, n: 0, now: 0 }));
  for (const o of offs) {
    const k = Math.floor(o.fromRise / 60);
    const r = rows[k < -3 ? 0 : k > 11 ? 16 : k + 4];
    r.n++;
    if (isNow(o)) r.now++;
  }
  return rows;
}

// 月ごとの回数（1 月が 0）
export function monthCounts(events) {
  const c = new Array(12).fill(0);
  for (const e of events) c[+e.date.slice(5, 7) - 1]++;
  return c;
}

// 束：発射日（同じ日は 1 日）を並べ、隣まで gap 日以内ならつなぐ。発射日が 2 日以上の連なりが束。
// between は連なりと連なりの間の日数（前の連なりの最後の発射日から、次の連なりの最初の発射日まで）
export function clusters(events, gap = 7) {
  const ds = [...new Set(events.map((e) => e.date))].sort().map(toDay);
  const runs = [], between = [];
  for (const d of ds) {
    const r = runs[runs.length - 1];
    if (r && d - r.to <= gap) { r.to = d; r.days++; continue; }
    if (r) between.push(d - r.to);
    runs.push({ from: d, to: d, days: 1 });
  }
  const bundles = runs.filter((r) => r.days >= 2);
  const inBundle = bundles.reduce((s, r) => s + r.days, 0);
  // 発射日数が最大の束。同数は古い方
  const top = bundles.reduce((b, r) => (b && b.days >= r.days ? b : r), null);
  between.sort((a, b) => a - b);
  return {
    days: ds.length, runs: runs.length, bundles: bundles.length, inBundle,
    share: ds.length ? inBundle / ds.length : null,
    medianDays: median(bundles.map((r) => r.days)),
    max: top ? { from: fromDay(top.from), to: fromDay(top.to), days: top.days, span: top.to - top.from + 1 } : null,
    between: { n: between.length, q1: quantile(between, 0.25), median: quantile(between, 0.5), q3: quantile(between, 0.75) },
  };
}
