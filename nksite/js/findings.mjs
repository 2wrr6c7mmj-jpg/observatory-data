// 所見の文（数から組んで言い切る。HTML でない文字列を返す）
import { NOW_MONTHS } from './shift.mjs';
import { CLASSES, CLASS_LABEL, NO_CLASS } from './where.mjs';

// 母数がこれ未満なら割合を書かず、回数だけを書く
export const MIN_N = 5;

export const pct = (k, n) => (n ? `${Math.round(k / n * 100)}%` : '—');
export const fewLine = (n) => (n ? `数える範囲に ${n} 回しかない。` : '数える範囲に発射が無い。');
// 母数が足りないときの「〈名〉が 〈母数〉 〈助数詞〉しかない。」。0 なら「〈名〉が無い。」
const few = (what, n, u = '回') => (n ? `${what}が ${n} ${u}しかない。` : `${what}が無い。`);

const share = (n, k) => `${n} 回のうち ${k} 回（${pct(k, n)}）`;

// 「〈範囲〉 〈母数〉 回のうち 〈数〉 回（〈割合〉）が〈事実〉。」
export function shareLine({ scope, n, k, fact }) {
  if (!n) return `数える範囲に、${scope}回が無い。`;
  return n < MIN_N ? fewLine(n) : `${scope} ${share(n, k)}が${fact}。`;
}

// 「直近 24 か月は、〈母数の名〉 〈母数〉 回のうち 〈数〉 回（〈割合〉）が〈事実〉。その前は 〈母数〉 回のうち 〈数〉 回（〈割合〉）。」
// scope は母数の名（例：時刻の分かる）。表の回数と母数が違うときに、どの回を数えたかを文に入れる
// 今の母数が足りなければ回数だけ（「直近 24 か月は、〈母数の名〉回が 〈母数〉 回しかない。」）、その前の母数が足りなければ今の文だけ
export function compareLine({ now, prev, fact, scope = '' }) {
  const head = `直近 ${NOW_MONTHS} か月は${scope ? '、' : ''}`;
  if (now.n < MIN_N) return scope ? head + few(`${scope}回`, now.n) : now.n ? `${head} ${now.n} 回しかない。` : `${head}発射が無い。`;
  const first = `${head}${scope} ${share(now.n, now.k)}が${fact}。`;
  return prev.n < MIN_N ? first : `${first}その前は ${share(prev.n, prev.k)}。`;
}

// 朝・昼・夜の欄の文。母数が足りれば割合（share）と数、足りなければ数だけ、母数が 0 なら「—」
export function partText(k, n) {
  if (!n) return { share: '', count: '—' };
  return n >= MIN_N ? { share: pct(k, n), count: `（${k}/${n}）` } : { share: '', count: `${k}/${n}` };
}

const whole = (x) => Math.round(x).toLocaleString('ja-JP');
// 2 と 3 の間（2.5）がありうる中央値は、丸めずに書く
const half = (x) => (Number.isInteger(x) ? String(x) : x.toFixed(1));

// 続けて撃つ束の行の文。c は束の数え（gap 日以内でつないだもの）。束が無ければ null。
// head は [前、強める所、後]、lines は下に添える行。割合・中央値・四分位は、それぞれの数が足りるときだけ書く
export function bundleText(c, gap = 7) {
  if (!c.bundles) return null;
  const share = c.days >= MIN_N ? `（${pct(c.inBundle, c.days)}）` : '';
  const g = c.between;
  const lines = [
    `束は ${c.bundles}${c.bundles >= MIN_N ? `・発射日数の中央値 ${half(c.medianDays)}` : ''}`,
    `最大は発射日 ${c.max.days}（${c.max.from}〜${c.max.to}）`,
  ];
  if (g.n) lines.push(`発射日の間が ${gap + 1} 日以上あいたのは ${g.n} 回${g.n >= MIN_N ? `・中央値 ${whole(g.median)} 日（中ほど半分は ${whole(g.q1)}〜${whole(g.q3)} 日）` : ''}`);
  return { head: [`発射日 ${c.days} のうち `, `${c.inBundle}${share}`, `${share ? '' : ' '}が束の中`], lines };
}

// 0 回の月は、この数までは名前を並べ、超えたら数だけを書く
const ZERO_MONTHS_NAMED = 3;

// 月ごとの回数（1 月が 0）から、最多の月と最少の月。同数の月は並べる
export function monthLine(counts) {
  const n = counts.reduce((a, b) => a + b, 0);
  if (n < MIN_N) return fewLine(n);
  const max = Math.max(...counts), min = Math.min(...counts);
  const at = (x) => counts.map((c, i) => (c === x ? `${i + 1} 月` : null)).filter(Boolean);
  const lows = at(min);
  const low = min === 0 && lows.length > ZERO_MONTHS_NAMED ? `0 回の月が ${lows.length}` : `最少は ${lows.join('・')}（${min} 回）`;
  return `${n} 回のうち最多は ${at(max).join('・')}（${max} 回）、${low}。`;
}

// ---- どこから何を撃つか ----
// 同数で並ぶ名前は、この数までは全部書き、超えたら数だけを書く
const TIES_NAMED = 3;
const NOW = `直近 ${NOW_MONTHS} か月`;
const times = (k, n, u = '回') => `${k} ${u}（${pct(k, n)}）`;

// 今いちばん多い発射地と、その前の同じ発射地の回数。その前の最多が違えば、その発射地の今の回数も書く
// now・prev は placeCounts の形、name は鍵 → 名前、only は発射地で絞っているときのその鍵（回数だけを並べる）
export function placeLine({ now, prev, name, only = '' }) {
  const at = (c, key) => c.rows.find((r) => r.key === key)?.events ?? 0;
  if (only) {
    const a = at(now, only), b = at(prev, only);
    return `${NOW}、${name(only)}から${a ? `は ${a} 回` : 'の発射は無い'}。${b ? `その前は ${b} 回` : `その前${a ? 'は' : 'も'}無い`}。`;
  }
  if (now.n < MIN_N) return `${NOW}は、${few('発射地の分かる回', now.n)}`;
  const tops = (c) => c.rows.filter((r) => r.events === c.rows[0].events);
  const names = (rs) => rs.map((r) => name(r.key)).join('・');
  const others = (rs, c) => (rs.length === 1 ? times(at(c, rs[0].key), c.n) : rs.map((r) => `${name(r.key)} ${at(c, r.key)} 回`).join('・'));
  const each = (rs) => (rs.length > 1 ? 'ずつ' : '');
  const a = tops(now), many = a.length > TIES_NAMED;
  let s = many
    ? `${NOW}は、発射地の分かる ${now.n} 回のうち最多が ${now.rows[0].events} 回で、${a.length} か所が並ぶ。`
    : `${NOW}は、発射地の分かる ${now.n} 回のうち ${now.rows[0].events} 回${each(a)}（${pct(now.rows[0].events, now.n)}）が${names(a)}で最多。`;
  if (prev.n < MIN_N) return s;
  const b = tops(prev), same = !many && a.length === b.length && a.every((r) => b.some((q) => q.key === r.key));
  if (same) return `${s}その前も最多で、${prev.n} 回のうち ${b[0].events} 回${each(b)}（${pct(b[0].events, prev.n)}）。`;
  if (!many) s += `その前は ${prev.n} 回のうち ${others(a, prev)}。`;
  if (b.length > TIES_NAMED) return s;
  return `${s}その前の最多は${names(b)}の ${b[0].events} 回${each(b)}（${pct(b[0].events, prev.n)}）で、${NOW}は ${others(b, now)}。`;
}

// 区分の構成で一番動いたもの。区分の分かる発の中の割合の差が最大の区分（同じ差は並べる）
// 今の不明の発数を添える。now・prev は classCounts の形
export function classLine({ now, prev }) {
  const none = now.by[NO_CLASS] ? `区分が不明の発は ${now.by[NO_CLASS]} 発。` : '';
  if (now.known < MIN_N) return `${NOW}は、${few('区分の分かる発', now.known, '発')}${none}`;
  const keys = CLASSES.map((c) => c.key).filter((k) => k !== NO_CLASS);
  const list = (ks, c) => ks.map((k) => `${CLASS_LABEL[k]}が ${times(c.by[k], c.known, '発')}`).join('、');
  const head = `${NOW}は、区分の分かる ${now.known} 発のうち`;
  const max = Math.max(...keys.map((k) => now.by[k])), top = keys.filter((k) => now.by[k] === max);
  if (prev.known < MIN_N) return `${head} ${list(top, now)}。${none}`;
  // 割合の差を、割り算をせずに整数で比べる
  const gap = (k) => Math.abs(now.by[k] * prev.known - prev.by[k] * now.known);
  const most = Math.max(...keys.map(gap));
  const moved = most ? keys.filter((k) => gap(k) === most) : top;
  return `${head} ${list(moved, now)}。${none}その前は、区分の分かる ${prev.known} 発のうち ${moved.length === 1 ? times(prev.by[moved[0]], prev.known, '発') : list(moved, prev)}。`;
}

// 年ごとの区分の棒の頭の文。rows は typeYears の行
export function typesLine(rows) {
  const n = rows.reduce((s, r) => s + r.n, 0);
  if (!rows.length) return '';
  // 年の途中から入る範囲は、始まりの日で書く
  const span = rows[0].from ? `${rows[0].from} から` : rows.length > 1 ? `${rows[0].year}〜${rows[rows.length - 1].year} 年` : `${rows[0].year} 年`;
  if (!n) return `${span}は発射が無い。`;
  if (n < MIN_N) return `${span}は ${n} 発しかない。`;
  const sum = (k) => rows.reduce((s, r) => s + r.by[k], 0);
  const cs = CLASSES.filter((c) => c.key !== NO_CLASS), max = Math.max(...cs.map((c) => sum(c.key)));
  const none = sum(NO_CLASS);
  if (!max) return `${span}の ${n} 発は、どれも区分が不明。`;
  return `${span}の ${n} 発のうち最多は${cs.filter((c) => sum(c.key) === max).map((c) => c.label).join('・')}の ${times(max, n, '発')}。区分が不明の発は ${none} 発。`;
}

// 防衛省の発数の文。最後の発表が「少なくとも」なら、それを落とさない。防衛省の発表が無い回は「発表なし」
export function modShotsText(e) {
  if (e.source === 'cns') return '発表なし';
  if ((e.shots_text || '').split('・').pop().startsWith('少なくとも')) return `少なくとも ${e.shots ?? e.min_shots} 発`;
  return e.shots != null ? `${e.shots} 発` : e.shots_text || '発数の記載なし';
}
