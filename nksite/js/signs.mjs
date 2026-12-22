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
export const VERDICT_LABEL = { more: 'ふだんより多い', less: 'ふだんより少ない', none: '差が無い', weak: '件数が足りず判断できない' };
export const ratioText = (r) => (r == null ? '' : `${r.toFixed(1)} 倍`);

// 期間 1 つの判定。出来事が足りなければその数、伴った数だけの系列は空
export function verdictText(p) {
  if (p.verdict === 'few') return `出来事が ${p.events} で足りない`;
  return VERDICT_LABEL[p.verdict] || '';
}

// 窓の定義と、文の中での呼び方
const side = (s) => (s.window[1] ? '前後' : '前');
export const windowText = (s) => `出来事の始まりの ${s.window[0]} 日前から、${s.window[1] ? `終わりの ${s.window[1]} 日後` : '終わりの日'}まで`;

// 期間 1 つの言い方：「1.7 倍で、ふだんより多い」「1.1 倍で差が無い」「1.5 倍だが、件数が足りず判断できない」「出来事が 3 で足りない」
const JOIN = { none: 'で', weak: 'だが、' };
const say = (p) => (p.verdict === 'few' || p.ratio == null ? verdictText(p) : `ふだんの ${ratioText(p.ratio)}${JOIN[p.verdict] || 'で、'}${verdictText(p)}`);
// 新しい期間から並べる
const latest = (s) => [...s.periods].sort((a, b) => (a.from < b.from ? 1 : -1));
const moved = (s) => s.periods.some((p) => p.verdict === 'more' || p.verdict === 'less');

// 系列 1 つの文：「〈系列〉の前後：2022 年〜はふだんの 1.1 倍で差が無い。2016 年〜は…。」。newest なら一番新しい期間だけ
export function signLine(s, { newest = false } = {}) {
  if (newest) { const p = latest(s)[0]; return `${s.name}の${side(s)}は、${say(p)}（${periodLabel(p)}）。`; }
  return `${s.name}の${side(s)}：${latest(s).map((p) => `${periodLabel(p)}は${say(p)}。`).join('')}`;
}
// 倍率だけを期間ごとに並べる：「〈系列〉の前後は、2022 年〜がふだんの 1.1 倍、2016 年〜が 1.7 倍。」倍率の無い期間は書かない
export function ratioLine(s) {
  const ps = latest(s).filter((p) => p.ratio != null);
  return ps.length ? `${s.name}の${side(s)}は、${ps.map((p, i) => `${periodLabel(p)}が${i ? ' ' : 'ふだんの '}${ratioText(p.ratio)}`).join('、')}。` : '';
}

// 判定の内訳：全部の数 n、「多い」「少ない」の数 moved、「差が無い」の数 none、「件数が足りず判断できない」の数 weak
// （出来事の足りない期間は判定に数えない）
export function verdictTotals(doc) {
  const vs = doc.series.flatMap((s) => s.periods.map((p) => p.verdict)).filter((x) => x && x !== 'few');
  const of = (...ks) => vs.filter((x) => ks.includes(x)).length;
  return { n: vs.length, moved: of('more', 'less'), none: of('none'), weak: of('weak') };
}
export function totalsText(doc) {
  const t = verdictTotals(doc);
  return `${t.n} の判定のうち、「ふだんより多い」と「ふだんより少ない」は合わせて ${t.moved}、「差が無い」は ${t.none}${t.weak ? `、「件数が足りず判断できない」は ${t.weak}` : ''}。`;
}
// 「差が無い」と「件数が足りず判断できない」の分け方。割合の無い古い signs.json では空
export const powerRule = (rule) => (rule.power_min == null ? ''
  : `「差が無い」のうち、窓の中の発射がふだんの ${rule.power_factor} 倍だった時に「ふだんより多い」と見つかる割合が ${Math.round(rule.power_min * 100)}% に届かない物は、「件数が足りず判断できない」に分ける。`);
export const powerText = (p, rule) => (p.power == null || rule.power_factor == null ? '' : `ふだんの ${rule.power_factor} 倍だった時に見つかる割合は ${Math.round(p.power * 100)}%`);

// 節の頭の文。「多い」「少ない」の出た系列と出来事の足りない系列は 1 つずつ書き、差の無い系列と、
// 件数が足りず判断できない系列は、それぞれ 1 行にまとめる。演習は、差が無くても倍率を期間ごとに書く
export const RATIO_OF = 'exercise-command';
export function signLeads(doc) {
  const full = doc.series.filter((s) => s.mode === 'full'), hit = full.filter(moved);
  const flat = full.filter((s) => s.periods.every((p) => p.verdict === 'none'));
  const thin = full.filter((s) => s.periods.every((p) => p.verdict === 'weak'));
  const out = hit.map((s) => signLine(s)), names = (xs) => xs.map((s) => s.name).join('、') + (xs.length > 1 ? `の ${xs.length} 種類` : ''), spans = (s) => `${s.periods.map(periodLabel).join('も ')}も`;
  if (flat.length) out.push(`${names(flat)}は、${spans(flat[0])}、前後の発射がふだんより多いとも少ないとも言えない。`);
  if (thin.length) out.push(`${names(thin)}は、${spans(thin[0])}、件数が足りず判断できない。`);
  out.push(...full.filter((s) => ![hit, flat, thin].some((xs) => xs.includes(s))).map((s) => signLine(s)));
  const ex = [...flat, ...thin].find((s) => s.key === RATIO_OF);
  if (ex) out.push(ratioLine(ex));
  return out.filter(Boolean);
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
