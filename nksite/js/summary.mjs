// 「傾向と分析」の頭の行（結論 1 行と、根拠の数 1 行）。押すと、その行の図と表が開く。画面に依らない純粋な計算
import { MIN_N, pct } from './findings.mjs';
import { NOW_MONTHS, PREV_MONTHS } from './shift.mjs';
import { DAYPART_LABEL, dominantPart } from './rhythm.mjs';
import { CLASSES, CLASS_LABEL, NO_CLASS } from './where.mjs';
import { signLine, movedSeries } from './signs.mjs';

const NOW = `直近 ${NOW_MONTHS / 12} 年`, PREV = `その前の ${PREV_MONTHS / 12} 年`;
const md = (d) => `${+d.slice(5, 7)}/${+d.slice(8, 10)}`;
const ICBM = 'ICBM';
const FEW = '発射が少なく、傾向は出ない';

// 割合 a.k/a.n と b.k/b.n の差が、数の少なさによる振れ（標準誤差）の 2 倍以上か。母数が足りなければ違うと言わない
export function differs(a, b) {
  if (a.n < MIN_N || b.n < MIN_N) return false;
  const p = (a.k + b.k) / (a.n + b.n), se = Math.sqrt(p * (1 - p) * (1 / a.n + 1 / b.n));
  return se > 0 && Math.abs(a.k / a.n - b.k / b.n) >= 2 * se;
}
const ab = (a, b) => `${NOW}は ${pct(a.k, a.n)}${b.n >= MIN_N ? `、${PREV}は ${pct(b.k, b.n)}` : ''}`;

// 次の発射：すべての回の間隔から（絞り込みは当てない）
export function nextRow(w, last) {
  const span = `${md(w.from)}〜${md(w.to)}`, passed = `前回は ${md(last)}、今日で ${w.elapsed} 日`;
  if (w.state === 'after') return { head: '前回の発射から、ふだんより長くあいている', sub: `${passed}。ふだんは ${w.q1}〜${w.q3} 日で次がある。` };
  return { head: `${span} ごろが目安`, sub: `${passed}。${w.state === 'in' ? 'もう目安の時期に入っている。' : `目安の時期まで ${w.q1 - w.elapsed} 日。`}` };
}

// いつ：朝・昼・夜のうち今いちばん多い時間帯
export function whenRow({ now, prev }) {
  const k = dominantPart(now.parts), a = { k: now.parts[k], n: now.parts.n }, b = { k: prev.parts[k], n: prev.parts.n };
  if (!k || a.n < MIN_N) return { head: FEW, sub: `${NOW}で時刻の分かる発射は ${now.parts.n} 回。` };
  const moved = differs(a, b) && a.k * b.n > b.k * a.n;
  return { head: `${DAYPART_LABEL[k]}の発射が${moved ? '増えた' : '多い'}`, sub: `${ab(a, b)}。` };
}

// どこから：今いちばん多い発射地と、その前の最多
// only は発射地で絞っているときのその鍵（回数だけを並べる）
export function whereRow({ now, prev }, name, only = '') {
  if (only) { const n = (c) => c.rows.find((r) => r.key === only)?.events ?? 0; return { head: `${name(only)}からは、${NOW}で ${n(now)} 回`, sub: `${PREV}は ${n(prev)} 回。` }; }
  if (now.n < MIN_N) return { head: FEW, sub: `${NOW}で発射地の分かる発射は ${now.n} 回。` };
  const tops = (c) => c.rows.filter((r) => r.events === c.rows[0].events), at = (c, key) => c.rows.find((r) => r.key === key)?.events ?? 0;
  const a = tops(now), b = prev.n >= MIN_N ? tops(prev) : [];
  if (a.length > 1) return { head: '決まった発射地に偏っていない', sub: `${NOW}の最多は ${a[0].events} 回で、${a.length} か所が並ぶ。` };
  const key = a[0].key, x = { k: a[0].events, n: now.n }, y = { k: at(prev, key), n: prev.n };
  const swapped = b.length === 1 && b[0].key !== key;
  const old = swapped ? `${name(b[0].key)}は ${pct(b[0].events, prev.n)} から ${pct(at(now, b[0].key), now.n)} に。` : '';
  return { head: swapped && differs(x, y) ? `主な発射地が${name(key)}に移った` : `${name(key)}からが最も多い`, sub: `${ab(x, y)}。${old}` };
}

// 何を：ICBM 級が今 0 発ならそれを、出ていれば今いちばん多い区分を書く
export function whatRow({ now, prev }) {
  const a = now.classes, b = prev.classes, none = a.by[NO_CLASS] ? `種類の分からない発射も ${a.by[NO_CLASS]} 発ある。` : '';
  if (a.known < MIN_N) return { head: FEW, sub: `${NOW}で種類の分かるのは ${a.known} 発。${none}` };
  if (!a.by[ICBM] && b.by[ICBM]) return { head: `ICBM 級は${NOW}で確認が無い`, sub: `${PREV}は ${b.by[ICBM]} 発。${none}` };
  const ks = CLASSES.map((c) => c.key).filter((k) => k !== NO_CLASS), max = Math.max(...ks.map((k) => a.by[k]));
  return { head: `${ks.filter((k) => a.by[k] === max).map((k) => CLASS_LABEL[k]).join('・')}のミサイルが中心`, sub: `${NOW}で種類の分かる発射の ${pct(max, a.known)}。${none}` };
}

// 続けて：前後 7 日以内に別の発射日がある発射日の割合
export function salvoRow(c) {
  if (c.days < MIN_N) return { head: FEW, sub: `数える発射日は ${c.days} 日。` };
  const many = c.inBundle * 2 >= c.days;
  return { head: many ? '一度撃つと、続くことが多い' : '続けて撃つことは少ない', sub: `発射日の ${pct(c.inBundle, c.days)} は、前後 7 日以内に別の発射がある。` };
}

// 前後の出来事：「多い」「少ない」の出た系列があればその文、無ければ無いと書く
export function eventsRow(doc) {
  const hit = movedSeries(doc);
  if (hit.length) return { head: `${hit.map((s) => s.name).join('・')}で、ふだんと違う増減が出た`, sub: hit.map((s) => signLine(s, { newest: true })).join('') };
  return { head: '演習や記念日に合わせた、はっきりした増減は無い', sub: '件数が少なく、小さな増減は見分けられない。' };
}
