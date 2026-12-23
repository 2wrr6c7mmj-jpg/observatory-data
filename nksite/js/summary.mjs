// 「傾向と分析」の頭の行（問い・答え・根拠の数）。押すと、その行の図と表が開く。画面に依らない純粋な計算
import { MIN_N, pct } from './findings.mjs';
import { NOW_MONTHS, PREV_MONTHS } from './shift.mjs';
import { DAYPART_LABEL } from './rhythm.mjs';
import { CLASSES, CLASS_LABEL, NO_CLASS } from './where.mjs';
import { movedSeries, movedPeriod, periodLabel, ratioText, isMore } from './signs.mjs';

const NOW = `この ${NOW_MONTHS / 12} 年`, PREV = `その前の ${PREV_MONTHS / 12} 年`, ICBM = 'ICBM';
const md = (d) => `${+d.slice(5, 7)} 月 ${+d.slice(8, 10)} 日`;
const few = (n, what) => ({ head: 'まだ分からない', sub: n ? `${NOW}の発射のうち、${what}が分かるのは ${n} 回だけ。` : `${NOW}に、${what}の分かる発射はない。` });

// 割合 a.k/a.n と b.k/b.n の差が、数の少なさによる振れ（標準誤差）の 2 倍以上か。母数が足りなければ違うと言わない
export function differs(a, b) {
  if (a.n < MIN_N || b.n < MIN_N) return false;
  const p = (a.k + b.k) / (a.n + b.n), se = Math.sqrt(p * (1 - p) * (1 / a.n + 1 / b.n));
  return se > 0 && Math.abs(a.k / a.n - b.k / b.n) >= 2 * se;
}

// 次はいつ：すべての回の間隔から（絞り込みは当てない）
export function nextRow(w, last) {
  const usual = `これまでの発射の半分は、前回から ${w.q1}〜${w.q3} 日後だった。`;
  if (w.state === 'after') return { head: `前回から ${w.elapsed} 日、いつもより間が空いている`, sub: `前回は ${md(last)}。${usual}` };
  return { head: `${md(w.from)}〜${md(w.to)}ごろか`, sub: `前回は ${md(last)}。${usual}` };
}

// 何時ごろ：朝・昼・夜のうち、この 2 年でいちばん多い時間帯（同数なら並べる）
export function whenRow({ now, prev }) {
  const n = now.parts.n;
  if (n < MIN_N) return few(n, '時刻');
  const ks = Object.keys(DAYPART_LABEL), max = Math.max(...ks.map((k) => now.parts[k])), top = ks.filter((k) => now.parts[k] === max);
  if (top.length > 1) return { head: `${top.map((k) => DAYPART_LABEL[k]).join('と')}が多い`, sub: `${NOW}は、${n} 回のうち ${max} 回ずつ。` };
  const [k] = top, a = { k: max, n }, b = { k: prev.parts[k], n: prev.parts.n };
  const more = differs(a, b) && a.k * b.n > b.k * a.n;
  return { head: more ? `${DAYPART_LABEL[k]}に撃つ割合が増えた` : `${DAYPART_LABEL[k]}が多い`,
    sub: `${NOW}は ${n} 回のうち ${max} 回が${DAYPART_LABEL[k]}。${b.n >= MIN_N ? `${PREV}は ${b.n} 回のうち ${b.k} 回だった。` : ''}` };
}

// どこから：この 2 年でいちばん多い発射地と、以前いちばん多かった発射地。only は発射地で絞っているときのその鍵
export function whereRow({ now, prev }, name, only = '') {
  const at = (c, key) => c.rows.find((r) => r.key === key)?.events ?? 0;
  if (only) return { head: `${name(only)}からは、${NOW}で ${at(now, only)} 回`, sub: `${PREV}は ${at(prev, only)} 回だった。` };
  if (now.n < MIN_N) return few(now.n, '発射地');
  const tops = (c) => c.rows.filter((r) => r.events === c.rows[0].events);
  const a = tops(now), b = prev.n >= MIN_N ? tops(prev) : [];
  if (a.length > 1) return { head: '場所はばらばら', sub: `${NOW}で最も多い所でも ${a[0].events} 回で、${a.length} か所が並んでいる。` };
  const key = a[0].key, x = { k: a[0].events, n: now.n }, y = { k: at(prev, key), n: prev.n };
  const old = b.length === 1 && b[0].key !== key ? b[0] : null;
  return { head: `${old && differs(x, y) ? '最近は' : ''}${name(key)}が多い`,
    sub: `${NOW}は ${x.n} 回のうち ${x.k} 回。${old ? `以前いちばん多かった${name(old.key)}は ${at(now, old.key)} 回。` : prev.n >= MIN_N ? `${PREV}は ${y.n} 回のうち ${y.k} 回だった。` : ''}` };
}

// 何を：以前は撃っていた ICBM 級がこの 2 年で 0 発ならそれを、出ていればいちばん多い種類を書く
export function whatRow({ now, prev }) {
  const a = now.classes, b = prev.classes, none = a.by[NO_CLASS] ? `ほかに、種類の分からない発射が ${a.by[NO_CLASS]} 発ある。` : '';
  if (a.known < MIN_N) return { head: 'まだ分からない', sub: `${a.known ? `${NOW}で種類が分かるのは ${a.known} 発だけ。` : `${NOW}に、種類の分かる発射はない。`}${none}` };
  const ks = CLASSES.map((c) => c.key).filter((k) => k !== NO_CLASS), max = Math.max(...ks.map((k) => a.by[k]));
  const top = ks.filter((k) => a.by[k] === max).map((k) => CLASS_LABEL[k]).join('と');
  if (!a.by[ICBM] && b.by[ICBM]) return { head: `${top}ミサイルが多く、ICBM 級は確認されていない`, sub: `${PREV}は、ICBM 級（大陸間弾道ミサイル）を ${b.by[ICBM]} 発撃っていた。${a.by[NO_CLASS] ? `${NOW}の発射には、種類の分からないものが ${a.by[NO_CLASS]} 発ある。` : ''}` };
  return { head: `${top}が多い`, sub: `${NOW}は ${a.known} 発のうち ${max} 発${top.includes('と') ? 'ずつ' : ''}。${none}` };
}

// 続けて：発射の後、1 週間以内に次の発射が来た割合。c は 7 日以内でつないだ発射日のまとまり
// only：弾種・発射地・成否で絞っている時は、同じ条件の発射どうしで数えた事を書く
export function salvoRow(f, c, only = false) {
  if (f.n < MIN_N) return { head: 'まだ分からない', sub: '発射の回数が少ない。' };
  const long = c.max && c.max.days > 1 ? `最も集中したのは ${c.max.from.slice(0, 4)} 年 ${md(c.max.from)}〜${md(c.max.to)}で、${c.max.days} 日撃った。` : '';
  return { head: `1 週間以内に${only ? '同じ条件の発射がまたあった' : 'また撃った'}のは ${pct(f.near, f.n)}`, sub: `${f.n} 回のうち ${f.near} 回。${long}` };
}

// 演習や記念日：増減の出た系列があればその期間の文、無ければ演習の倍率と、数の少なさの断り
export function eventsRow(doc) {
  const hit = movedSeries(doc);
  if (hit.length) {
    return { head: `${hit.map((s) => `${s.name}の前後は${/weak$/.test(movedPeriod(s).verdict) ? 'やや' : ''}${isMore(movedPeriod(s)) ? '多い' : '少ない'}`).join('、')}`,
      sub: `${hit.map((s) => { const p = movedPeriod(s); return `${s.name}は、${periodLabel(p)}の数でふだんの ${ratioText(p.ratio)}。`; }).join('')}ただ、多くの組み合わせを調べているので、関係がなくても 3 回に 1 回ほどは、どれかに偶然の差が出る。` };
  }
  const ex = doc.series.find((s) => s.key === 'exercise-command')?.periods.at(-1);
  return { head: '演習や記念日に合わせた様子は見られない',
    sub: `${ex?.ratio != null ? `米韓演習の前後でも、ふだんの ${ratioText(ex.ratio)}。` : ''}ただ、発射の回数が少ないので、2 倍に増えていても見落としやすい。` };
}
