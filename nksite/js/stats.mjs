// 傾向と次の発射の窓（画面に依らない純粋な計算）
const DAY = 86400000;
export const toDay = (s) => Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10)) / DAY;
export const fromDay = (d) => new Date(d * DAY).toISOString().slice(0, 10);
export const addDays = (s, n) => fromDay(toDay(s) + n);
export const daysBetween = (a, b) => toDay(b) - toDay(a);

// 日本時間の今日（YYYY-MM-DD）
export const todayJst = (now = Date.now()) => new Date(now + 9 * 3600000).toISOString().slice(0, 10);

// 四分位（線形補間、numpy の既定と同じ）
export function quantile(sorted, q) {
  if (!sorted.length) return null;
  const pos = (sorted.length - 1) * q, i = Math.floor(pos), f = pos - i;
  return i + 1 < sorted.length ? sorted[i] + (sorted[i + 1] - sorted[i]) * f : sorted[i];
}

// 回の日付の並びから、間隔（日）の四分位と中央値
export function intervalStats(dates) {
  const ds = [...dates].sort();
  const gaps = [];
  for (let i = 1; i < ds.length; i++) gaps.push(daysBetween(ds[i - 1], ds[i]));
  gaps.sort((a, b) => a - b);
  return { n: gaps.length, quartiles: [quantile(gaps, 0.25), quantile(gaps, 0.5), quantile(gaps, 0.75)], median: quantile(gaps, 0.5) };
}

// 次の発射の窓：前回の日付 + 間隔の四分位。state は 今日が窓の前・中・後
export function nextWindow(last, quartiles, today) {
  const [q1, q2, q3] = quartiles.map((x) => Math.round(x));
  const elapsed = daysBetween(last, today);
  const state = elapsed < q1 ? 'before' : elapsed <= q3 ? 'in' : 'after';
  return { last, today, elapsed, q1, q2, q3, from: addDays(last, q1), mid: addDays(last, q2), to: addDays(last, q3), state };
}

// 1 回の発数の内訳。'>=n' の行（発数が数字でない発表）は「n 発以上」として別に数える
export function shotsBreakdown(counts) {
  let one = 0, two = 0, more = 0, open = 0, n = 0;
  for (const [k, c] of Object.entries(counts)) {
    n += c;
    if (k.startsWith('>=')) open += c;
    else if (+k === 1) one += c;
    else if (+k === 2) two += c;
    else more += c;
  }
  return { one, two, more, open, n, shareOneTwo: n ? (one + two) / n : null };
}

export const argmax = (xs) => xs.reduce((b, x, i) => (x > xs[b] ? i : b), 0);

// 曜日などの数で、最多の添字をすべて（同数を含む）
export function argmaxAll(xs) {
  const m = Math.max(...xs);
  return xs.map((x, i) => (x === m ? i : -1)).filter((i) => i >= 0);
}

export function topN(counts, n) {
  return Object.entries(counts).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).slice(0, n).map(([key, c]) => ({ key, n: c }));
}

export const CHECK_ORDER = ['一致', '値の差', '発数の差', '日付の差', '防衛省のみ', 'CNS のみ'];
export function checkCounts(rows) {
  const c = Object.fromEntries(CHECK_ORDER.map((k) => [k, 0]));
  for (const r of rows) c[r.status] = (c[r.status] || 0) + 1;
  return c;
}
