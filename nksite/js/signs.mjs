// 発射の前後にあった出来事（signs.json）の読み方と文（画面に依らない純粋な計算）
import { addDays, daysBetween } from './stats.mjs';
import { partText } from './findings.mjs';

// 札に出す出来事の幅（発射の何日前から当日まで）
export const CARD_BEFORE = 14;

// 読めた物が画面で使える形か。違えば null（節も欄も出さない）
export function readSigns(doc) {
  const ok = doc && doc.asof && Array.isArray(doc.series) && doc.series.length && Array.isArray(doc.events)
    && doc.series.every((s) => s.key && s.name && Array.isArray(s.window) && Array.isArray(s.periods) && s.periods.length);
  return ok ? { missing: [], rule: {}, ...doc, series: doc.series.map((s) => ({ ...s, periods: s.periods.map((p) => ({ ...p, ratio: exactRatio(p, doc.asof) })) })) } : null;
}
// 倍率を数から出し直す。signs.json の ratio は小数 2 桁に丸めてあり、画面でもう一度丸めると 1.953 が 1.9 になる
export function exactRatio(p, asof) {
  const rest = daysBetween(p.from, asof) + 1 - p.window_days, away = p.launch_days - p.with;
  return p.ratio != null && p.window_days > 0 && rest > 0 && away > 0 ? (p.with / p.window_days) / (away / rest) : p.ratio;
}

// 年の初めから始まる期間は年だけ、途中からの期間は月まで書く
export const periodLabel = (p) => `${p.from.slice(0, 4)} 年${p.from.slice(5) === '01-01' ? '' : ` ${Number(p.from.slice(5, 7))} 月`}〜`;
export const VERDICT_LABEL = { more: 'ふだんより多い', less: 'ふだんより少ない', none: '差は見えない', weak: '件数が足りず判断できない' };
export const ratioText = (r) => (r == null ? '' : `${r.toFixed(1)} 倍`);

// 期間 1 つの判定。出来事が足りなければその数、伴った数だけの系列は空
export function verdictText(p) {
  if (p.verdict === 'few') return `出来事が ${p.events} で足りない`;
  return VERDICT_LABEL[p.verdict] || '';
}

// 窓の定義と、文の中での呼び方
// （前が負の窓は、報告の翌日から始まる）
const later = (s) => s.window[0] < 0;
const side = (s) => (later(s) ? '後' : s.window[1] ? '前後' : '前');
export const windowText = (s) => (later(s) ? `報告の${s.window[0] === -1 ? '翌日' : ` ${-s.window[0]} 日後`}から、${s.window[1]} 日後まで` : `出来事の始まりの ${s.window[0]} 日前から、${s.window[1] ? `終わりの ${s.window[1]} 日後` : '終わりの日'}まで`);

// 期間 1 つの言い方：「1.7 倍で、ふだんより多い」「1.1 倍で、差は見えない」「1.5 倍だが、件数が足りず判断できない」「出来事が 3 で足りない」
const JOIN = { weak: 'だが、' };
const say = (p) => (p.verdict === 'few' || p.ratio == null ? verdictText(p) : `ふだんの ${ratioText(p.ratio)}${JOIN[p.verdict] || 'で、'}${verdictText(p)}`);
// 新しい期間から並べる
const latest = (s) => [...s.periods].sort((a, b) => (a.from < b.from ? 1 : -1));
const moved = (s) => s.periods.some((p) => p.verdict === 'more' || p.verdict === 'less');

// 系列 1 つの文：「〈系列〉の前後：2022 年〜はふだんの 1.1 倍で、差は見えない。2016 年〜は…。」。newest なら一番新しい期間だけ
export function signLine(s, { newest = false } = {}) {
  if (newest) { const p = latest(s)[0]; return `${s.name}の${side(s)}は、${say(p)}（${periodLabel(p)}）。`; }
  return `${s.name}の${side(s)}：${latest(s).map((p) => `${periodLabel(p)}は${say(p)}。`).join('')}`;
}
// 倍率だけを期間ごとに並べる：「〈系列〉の前後は、2022 年〜がふだんの 1.1 倍、2016 年〜が 1.7 倍。」倍率の無い期間は書かない
export function ratioLine(s) {
  const ps = latest(s).filter((p) => p.ratio != null);
  return ps.length ? `${s.name}の${side(s)}は、${ps.map((p, i) => `${periodLabel(p)}が${i ? ' ' : 'ふだんの '}${ratioText(p.ratio)}`).join('、')}。` : '';
}

// 判定の内訳：全部の数 n、「多い」「少ない」の数 moved、「差は見えない」の数 none、「件数が足りず判断できない」の数 weak
// （出来事の足りない期間は判定に数えない）
export function verdictTotals(doc) {
  const vs = doc.series.flatMap((s) => s.periods.map((p) => p.verdict)).filter((x) => x && x !== 'few');
  const of = (...ks) => vs.filter((x) => ks.includes(x)).length;
  return { n: vs.length, moved: of('more', 'less'), none: of('none'), weak: of('weak') };
}
export function totalsText(doc) {
  const t = verdictTotals(doc);
  return `${t.n} の判定のうち、「ふだんより多い」と「ふだんより少ない」は合わせて ${t.moved}、「差は見えない」は ${t.none}${t.weak ? `、「件数が足りず判断できない」は ${t.weak}` : ''}。`;
}
// 「差は見えない」と「件数が足りず判断できない」の分け方。割合の無い古い signs.json では空
export const powerRule = (rule) => (rule.power_min == null ? ''
  : `「差は見えない」のうち、窓の中の発射がふだんの ${rule.power_factor} 倍だった時に「ふだんより多い」と見つかる割合が ${Math.round(rule.power_min * 100)}% に届かない物は、「件数が足りず判断できない」に分ける。この割合は、発射が期間の中に均等に散るとした時の値。`);
export const powerText = (p, rule) => (p.power == null || rule.power_factor == null ? '' : `ふだんの ${rule.power_factor} 倍だった時に見つかる割合は ${Math.round(p.power * 100)}%`);

// 節の頭の文。「多い」「少ない」の出た系列と出来事の足りない系列は 1 つずつ書き、差の無い系列と、
// 件数が足りず判断できない系列は、それぞれ 1 行にまとめる。演習は、差が無くても倍率を期間ごとに書く
export const RATIO_OF = 'exercise-command';
export function signLeads(doc) {
  const full = doc.series.filter((s) => s.mode === 'full'), hit = full.filter(moved);
  const flat = full.filter((s) => s.periods.every((p) => p.verdict === 'none'));
  const thin = full.filter((s) => s.periods.every((p) => p.verdict === 'weak'));
  const out = hit.map((s) => signLine(s)), names = (xs) => xs.map((s) => s.name).join('、') + (xs.length > 1 ? `の ${xs.length} 種類` : ''), spans = (s) => `${s.periods.map(periodLabel).join('も ')}も`;
  // 期間か窓の向きの違う系列は、文を分ける
  const groups = (xs) => [...new Set(xs.map((s) => `${later(s)} ${spans(s)}`))].map((k) => xs.filter((s) => `${later(s)} ${spans(s)}` === k));
  for (const g of groups(flat)) out.push(`${names(g)}は、${spans(g[0])}、${later(g[0]) ? `翌日〜${g[0].window[1]} 日後` : '前後'}の発射がふだんより多いとも少ないとも言えない。`);
  for (const g of groups(thin)) out.push(`${names(g)}は、${spans(g[0])}、件数が足りず判断できない。`);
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
  : `伴った発射日は ${p.with} 日。日付をずらした ${rule.shifts} 通りのうち、${p.with} 日以上は ${p.shift_ge} 通り、${p.with} 日以下は ${p.shift_le} 通り${p.shift_mean == null ? '' : `で、日付をずらしても平均 ${p.shift_mean.toFixed(1)} 日は重なる`}`);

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

export const isImagery = (s) => s.key.startsWith('imagery-');
// 系列の表の中では、画像の報告は場所だけを出す（区分は系列の名にある）
export const eventLabel = (s, e) => (isImagery(s) ? e.name.replace(/の画像の報告：[^：]*$/, '') : e.name);
// 行の名前の下に出す短い文：最後の報告が今の年より前なら、いつまで報告があるか
export function imageryUntil(doc, today) {
  const last = doc.imagery?.last;
  return last && last.slice(0, 4) < today.slice(0, 4) ? `報告は ${last.slice(0, 4)} 年 ${Number(last.slice(5, 7))} 月まで` : '';
}
export const IMAGERY_KIND = '「変化あり」と「動きなし」は、記事の題と結論からこのサイトが付けた区分。「変化あり」には、工事が続いていることの報告も入る。';
// 画像の報告の出どころの文。最後の報告より後で、記事の一覧を見た日までに報告の無い年も書く。古い signs.json では空
export function imageryLine(doc) {
  const m = doc.imagery;
  if (!m) return '';
  const y0 = Number(m.last.slice(0, 4)) + 1, y1 = Number(m.checked.slice(0, 4));
  const none = y1 < y0 ? '' : `${y1 === y0 ? `${y0} 年` : `${y0}〜${y1} 年`}の報告は無い（${m.checked} まで）。`;
  return `数えた報告は、変化ありと動きなしを合わせて ${m.counted} 本で、最後は ${m.last}。${none}発射の後を受けた記事と解説・検証の記事の ${m.excluded} 本は数えない。`;
}

// 日付がそろわず数えていない出来事の文。系列ごとの数を添える。無ければ空
export function missingLine(doc) {
  const by = doc.series.map((s) => [s.name, doc.missing.filter((m) => m.series === s.key).length]).filter(([, n]) => n);
  const n = by.reduce((t, [, k]) => t + k, 0);
  return n ? `日付がそろわず数えていない出来事が ${n} 件ある（${by.map(([name, k]) => `${name} ${k}`).join('・')}）。` : '';
}
