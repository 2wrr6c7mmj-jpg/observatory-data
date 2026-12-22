// 発射の前後にあった出来事（signs2.json）の読み方と文（画面に依らない純粋な計算）
import { addDays } from './stats.mjs';
import { partText } from './findings.mjs';

// 札に出す出来事の幅（発射の何日前から当日まで）
export const CARD_BEFORE = 14;

// 読めた物が画面で使える形か。違えば null（節も欄も出さない）
export function readSigns(doc) {
  const ok = doc && doc.version === 2 && doc.asof && doc.rule && Array.isArray(doc.series) && doc.series.length && Array.isArray(doc.events)
    && doc.series.every((s) => s.key && s.name && Array.isArray(s.window) && Array.isArray(s.periods) && s.periods.length);
  return ok ? { missing: [], ...doc } : null;
}

// 年の初めから始まる期間は年だけ、途中からの期間は月まで書く
export const periodLabel = (p) => `${p.from.slice(0, 4)} 年${p.from.slice(5) === '01-01' ? '' : ` ${Number(p.from.slice(5, 7))} 月`}〜`;
export const VERDICT_LABEL = {
  'more-strong': 'ふだんより多い（強い）', 'more-weak': 'ふだんより多い（弱い）', 'less-strong': 'ふだんより少ない（強い）', 'less-weak': 'ふだんより少ない（弱い）',
  'no-double': '2 倍の増えは見えない', 'no-triple': '3 倍の増えは見えない', unknown: '件数が足りず判断できない',
};
const isMore = (p) => /^more-/.test(p.verdict), isLess = (p) => /^less-/.test(p.verdict);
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

// 期間 1 つの言い方：「1.7 倍で、ふだんより多い（弱い）」「1.1 倍で、2 倍の増えは見えない」「1.5 倍だが、件数が足りず判断できない」「出来事が 3 で足りない」
const JOIN = { unknown: 'だが、' };
const say = (p) => (p.verdict === 'few' || p.ratio == null ? verdictText(p) : `ふだんの ${ratioText(p.ratio)}${JOIN[p.verdict] || 'で、'}${verdictText(p)}`);
// 新しい期間から並べる
const latest = (s) => [...s.periods].sort((a, b) => (a.from < b.from ? 1 : -1));
const moved = (s) => s.periods.some((p) => isMore(p) || isLess(p));

// 系列 1 つの文：「〈系列〉の前後：2022 年〜はふだんの 1.1 倍で、2 倍の増えは見えない。2016 年〜は…。」。newest なら一番新しい期間だけ
export function signLine(s, { newest = false } = {}) {
  if (newest) { const p = latest(s)[0]; return `${s.name}の${side(s)}は、${say(p)}（${periodLabel(p)}）。`; }
  return `${s.name}の${side(s)}：${latest(s).map((p) => `${periodLabel(p)}は${say(p)}。`).join('')}`;
}
// 倍率だけを期間ごとに並べる：「〈系列〉の前後は、2022 年〜がふだんの 1.1 倍、2016 年〜が 1.7 倍。」倍率の無い期間は書かない
export function ratioLine(s) {
  const ps = latest(s).filter((p) => p.ratio != null);
  return ps.length ? `${s.name}の${side(s)}は、${ps.map((p, i) => `${periodLabel(p)}が${i ? ' ' : 'ふだんの '}${ratioText(p.ratio)}`).join('、')}。` : '';
}

// 比べの数 n と、「多い」「少ない」の数 moved（出来事の足りない期間と、伴った数だけの系列は数えない）
export function verdictTotals(doc) {
  const ps = doc.series.flatMap((s) => s.periods).filter((p) => p.verdict && p.verdict !== 'few');
  return { n: ps.length, moved: ps.filter((p) => isMore(p) || isLess(p)).length };
}
// 発射と無関係な出来事でも出る「多い」「少ない」の数の平均（作り物の発射で確かめた値）
export const CHANCE = '0.5〜0.6';
export function totalsText(doc) {
  const t = verdictTotals(doc);
  return `${t.n} の比べのうち、「ふだんより多い」と「ふだんより少ない」は合わせて ${t.moved} 個。出来事が発射と無関係でも、平均 ${CHANCE} 個は出る。`;
}

// 節の頭の文。1 行目は比べの数と偶然の当たり。「多い」「少ない」の出た系列は 1 つずつ書き、どの期間も同じ判定の系列は
// 1 行にまとめ、残りは 1 つずつ書く。演習は、まとめた時も倍率を期間ごとに書く
export const RATIO_OF = 'exercise-command';
const SAME = { 'no-double': '発射がふだんの 2 倍に増えたとは見えない', 'no-triple': '発射がふだんの 3 倍に増えたとは見えない', unknown: '件数が足りず判断できない' };
export function signLeads(doc) {
  const full = doc.series.filter((s) => s.mode === 'full'), hit = full.filter(moved);
  if (!full.length) return [];
  const names = (xs) => xs.map((s) => s.name).join('、') + (xs.length > 1 ? `の ${xs.length} 種類` : ''), spans = (s) => `${s.periods.map(periodLabel).join('も ')}も`;
  // 期間か窓の向きの違う系列は、文を分ける
  const kind = (s) => `${side(s)} ${spans(s)}`;
  const out = [totalsText(doc), ...hit.map((s) => signLine(s))], done = [...hit];
  for (const [v, text] of Object.entries(SAME)) {
    const xs = full.filter((s) => s.periods.every((p) => p.verdict === v));
    done.push(...xs);
    for (const k of new Set(xs.map(kind))) { const g = xs.filter((s) => kind(s) === k); out.push(`${names(g)}は、${spans(g[0])}、${v === 'unknown' ? '' : `${later(g[0]) ? `翌日〜${g[0].window[1]} 日後` : side(g[0])}の`}${text}。`); }
  }
  out.push(...full.filter((s) => !done.includes(s)).map((s) => signLine(s)));
  const ex = done.find((s) => s.key === RATIO_OF && !hit.includes(s));
  if (ex) out.push(ratioLine(ex));
  return out.filter(Boolean);
}

// 期間 1 つの数：伴った（発射日のうち）と、当たった（出来事のうち）
export function countText(p) {
  const f = (k, n) => { const t = partText(k, n); return t.share + t.count; };
  return { with: f(p.with, p.launch_days), hit: p.hit == null ? '' : f(p.hit, p.events) };
}

// 偶然の割合（%）。10% 未満は小数 1 桁、判定の線と同じ値に丸まる時は 2 桁まで出す
export function chanceText(p) {
  const x = p * 100;
  if (x >= 10) return `${Math.round(x)}%`;
  if (x < 0.1) return '0.1% 未満';
  const t = x.toFixed(1);
  return `${['0.5', '2.5', '5.0'].includes(t) ? x.toFixed(2) : t}%`;
}
// 見つける割合（%）。50% の線をまたいで丸めないよう、切り捨てる
const canText = (x) => `${Math.floor(x * 100 + 1e-6)}%`;

// 行を開いた所の表：[見出し, 期間ごとの値]。比べを出した期間が無ければ伴った数だけ
export function detailRows(s) {
  const ps = s.periods, row = (label, f) => [label, ps.map((p) => f(p) || '—')], has = (f) => ps.some((p) => f(p) != null);
  const out = [row('伴った発射日', (p) => `${p.with} 日・${countText(p).with}`)];
  if (has((p) => p.hit)) out.push(row('当たった出来事', (p) => countText(p).hit));
  if (!has((p) => p.moved_mean)) return out;
  out.push(row('動かした時の平均', (p) => (p.moved_mean == null ? '' : `${p.moved_mean.toFixed(1)} 日`)));
  out.push(row('無関係でもこのくらい集まる割合', (p) => (p.p_more == null ? '' : chanceText(p.p_more))));
  if (ps.some((p) => isLess(p) || (p.ratio != null && p.ratio < 1))) out.push(row('無関係でもこのくらい少なくなる割合', (p) => (p.p_less == null ? '' : chanceText(p.p_less))));
  for (const [k, label] of [['x2', '発射が 2 倍なら「多い」と見つかる割合'], ['x3', '発射が 3 倍なら「多い」と見つかる割合'], ['x0', '発射が止まれば「少ない」と見つかる割合']]) out.push(row(label, (p) => (p.power ? canText(p.power[k]) : '')));
  return out;
}
// 行を開いた所の文：3 倍までしか言えない時の断り（3 倍の判定は行にある）と、減った側（「多い」「少ない」が出た時は書かない）。比べの無い期間は空
export function detailText(p) {
  if (!p.power) return '';
  const less = isLess(p) || isMore(p) ? '' : p.power.x0 >= 0.5 ? '発射が止まるほどの減りは見えない。半分の減りは見分けられない。' : '減ったかどうかは判断できない。';
  return (p.verdict === 'no-triple' ? '2 倍の増えは見分けられない。' : '') + less;
}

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
// 画像の報告の出どころの文。最後の報告より後で、記事の一覧を見た日までに報告の無い年も書く。無ければ空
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
