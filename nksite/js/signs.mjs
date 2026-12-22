// 発射の前後にあった出来事（signs.json）の読み方と文（画面に依らない純粋な計算）
import { addDays } from './stats.mjs';
import { partText } from './findings.mjs';

// 札に出す出来事の幅（発射の何日前から当日まで）
export const CARD_BEFORE = 14;

// 読めた物が画面で使える形か。違えば null（節も欄も出さない）
export function readSigns(doc) {
  const ok = doc && doc.asof && Array.isArray(doc.series) && doc.series.length && Array.isArray(doc.events)
    && doc.series.every((s) => s.key && s.name && Array.isArray(s.window) && Array.isArray(s.periods) && s.periods.length);
  return ok ? { missing: [], rule: {}, ...doc } : null;
}

const year = (p) => p.from.slice(0, 4);
export const periodLabel = (p) => `${year(p)} 年〜`;
export const VERDICT_LABEL = { more: 'ふだんより多い', less: 'ふだんより少ない', none: '差が無い' };
export const ratioText = (r) => (r == null ? '' : `${r.toFixed(1)} 倍`);

// 期間 1 つの判定。出来事が足りなければその数、伴った数だけの系列は空
export function verdictText(p) {
  if (p.verdict === 'few') return `出来事が ${p.events} で足りない`;
  return VERDICT_LABEL[p.verdict] || '';
}

// 窓の定義と、文の中での呼び方
const side = (s) => (s.window[1] ? '前後' : '前');
export const windowText = (s) => `出来事の始まりの ${s.window[0]} 日前から、${s.window[1] ? `終わりの ${s.window[1]} 日後` : '終わりの日'}まで`;

// 系列 1 つの文：「〈系列〉の前後は、ふだんの 1.7 倍でふだんより多い（2016 年〜）。2022 年〜は 1.1 倍で差が無い。」
export function signLine(s) {
  const say = (p) => (p.verdict === 'few' ? verdictText(p) : p.ratio == null ? verdictText(p) : `${ratioText(p.ratio)}で${p.verdict === 'none' ? '' : '、'}${verdictText(p)}`);
  const [a, ...rest] = s.periods;
  return `${s.name}の${side(s)}は、${a.ratio == null ? '' : 'ふだんの '}${say(a)}（${periodLabel(a)}）。${rest.map((p) => `${periodLabel(p)}は${p.verdict === 'few' ? '' : ' '}${say(p)}。`).join('')}`;
}

// 節の頭の文。差の出た系列と出来事の足りない系列は 1 つずつ、どの期間も差の無い系列は 1 行にまとめる
export function signLeads(doc) {
  const full = doc.series.filter((s) => s.mode === 'full');
  const flat = full.filter((s) => s.periods.every((p) => p.verdict === 'none'));
  const out = full.filter((s) => !flat.includes(s)).map(signLine);
  for (const w of ['前後', '前']) {
    const xs = flat.filter((s) => side(s) === w);
    if (xs.length) out.push(`${xs.map((s) => s.name).join('、')}の${w}は、どの期間も差が無い。`);
  }
  return out;
}

// 期間 1 つの数：伴った（発射日のうち）と、当たった（出来事のうち）
export function countText(p) {
  const f = (k, n) => { const t = partText(k, n); return t.share + t.count; };
  return { with: f(p.with, p.launch_days), hit: p.hit == null ? '' : f(p.hit, p.events) };
}

// ずらした通りとの比べ
export const shiftText = (p, rule) => (p.shift_ge == null ? ''
  : `伴った発射日は ${p.with} 日。日付をずらした ${rule.shifts} 通りのうち、${p.with} 日以上は ${p.shift_ge} 通り、${p.with} 日以下は ${p.shift_le} 通り`);

// 出来事の窓に入った発射日。dates は発射日の並び、窓は期間（from〜asof）で切る
export function launchesIn(ev, window, dates, from, asof) {
  const a = addDays(ev.start, -window[0]), b = addDays(ev.end, window[1]);
  return [...new Set(dates)].filter((d) => d >= a && d <= b && d >= from && d <= asof).sort();
}
// 系列の出来事（新しい順）。期間に窓が掛かる物だけ（数えた出来事と同じ）
export function eventsOf(doc, s, dates) {
  const from = s.periods[0].from;
  return doc.events.filter((e) => e.series === s.key && addDays(e.end, s.window[1]) >= from && addDays(e.start, -s.window[0]) <= doc.asof)
    .sort((x, y) => (x.start < y.start ? 1 : x.start > y.start ? -1 : x.end < y.end ? 1 : -1))
    .map((e) => ({ ...e, launches: launchesIn(e, s.window, dates, from, doc.asof) }));
}

// 発射の前 14 日〜当日に掛かる出来事（始まりの順）。出来事の表が始まる前の発射には出さない
export function eventsBefore(doc, date) {
  if (!doc || date < doc.series[0].periods[0].from) return [];
  const a = addDays(date, -CARD_BEFORE);
  return doc.events.filter((e) => e.end >= a && e.start <= date).sort((x, y) => (x.start < y.start ? -1 : x.start > y.start ? 1 : x.end < y.end ? -1 : 1));
}
export const spanText = (e) => (e.start === e.end ? e.start : `${e.start}〜${e.end.slice(0, 4) === e.start.slice(0, 4) ? e.end.slice(5) : e.end}`);

// 日付がそろわず数えていない出来事の文。系列ごとの数を添える。無ければ空
export function missingLine(doc) {
  const by = doc.series.map((s) => [s.name, doc.missing.filter((m) => m.series === s.key).length]).filter(([, n]) => n);
  const n = by.reduce((t, [, k]) => t + k, 0);
  return n ? `日付がそろわず数えていない出来事が ${n} 件ある（${by.map(([name, k]) => `${name} ${k}`).join('・')}）。` : '';
}
