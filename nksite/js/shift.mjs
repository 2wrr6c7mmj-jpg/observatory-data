// 今とその前・年ごとの数（画面に依らない純粋な計算）
import { addDays } from './stats.mjs';
import { offsets, daypartCounts } from './rhythm.mjs';
import { classCounts } from './where.mjs';

// 「今」は今日から遡る 24 か月（両端を含む）、「その前」はその前の 60 か月
export const NOW_MONTHS = 24, PREV_MONTHS = 60;

const pad2 = (n) => String(n).padStart(2, '0');

// n か月前の同じ日。その日が無い月は、その月の末日
export function monthsBack(date, n) {
  const t = +date.slice(0, 4) * 12 + (+date.slice(5, 7) - 1) - n;
  const y = Math.floor(t / 12), m = t - y * 12;
  const last = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  return `${String(y).padStart(4, '0')}-${pad2(m + 1)}-${pad2(Math.min(+date.slice(8, 10), last))}`;
}

export function periodWindows(today) {
  const from = monthsBack(today, NOW_MONTHS);
  return { now: { from, to: today }, prev: { from: monthsBack(today, NOW_MONTHS + PREV_MONTHS), to: addDays(from, -1) } };
}

// from〜to（両端を含む）の回・発の数と、回の 1 発目の朝・昼・夜、区分ごとの発数。
// Lp・Ep は、期間以外の絞り込み（弾種・発射地・成否）を当てた発と回
export function periodRow(Lp, Ep, from, to) {
  const hit = (x) => x.date >= from && x.date <= to;
  const Ls = Lp.filter(hit);
  return { from, to, events: Ep.filter(hit).length, launches: Ls.length, parts: daypartCounts(offsets(Ls)), classes: classCounts(Ls) };
}

export function nowAndBefore(Lp, Ep, today) {
  const w = periodWindows(today);
  return { now: periodRow(Lp, Ep, w.now.from, w.now.to), prev: periodRow(Lp, Ep, w.prev.from, w.prev.to) };
}

// 年ごとの同じ数。0 回の年も 1 行
export function yearRows(Lp, Ep, firstYear, lastYear) {
  const out = [];
  for (let year = firstYear; year <= lastYear; year++) {
    const { events, launches, parts } = periodRow(Lp, Ep, `${year}-01-01`, `${year}-12-31`);
    out.push({ year, events, launches, parts });
  }
  return out;
}
