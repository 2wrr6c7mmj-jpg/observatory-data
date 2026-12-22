// 所見の文（数から組んで言い切る。HTML でない文字列を返す）
import { NOW_MONTHS } from './shift.mjs';

// 母数がこれ未満なら割合を書かず、回数だけを書く
export const MIN_N = 5;

export const pct = (k, n) => (n ? `${Math.round(k / n * 100)}%` : '—');
export const fewLine = (n) => `数える範囲に ${n} 回しかない。`;

const share = (n, k) => `${n} 回のうち ${k} 回（${pct(k, n)}）`;

// 「〈範囲〉 〈母数〉 回のうち 〈数〉 回（〈割合〉）が〈事実〉。」
export function shareLine({ scope, n, k, fact }) {
  return n < MIN_N ? fewLine(n) : `${scope} ${share(n, k)}が${fact}。`;
}

// 「直近 24 か月は、〈母数の名〉 〈母数〉 回のうち 〈数〉 回（〈割合〉）が〈事実〉。その前は 〈母数〉 回のうち 〈数〉 回（〈割合〉）。」
// scope は母数の名（例：時刻の分かる）。表の回数と母数が違うときに、どの回を数えたかを文に入れる
// 今の母数が足りなければ回数だけ（「直近 24 か月は、〈母数の名〉回が 〈母数〉 回しかない。」）、その前の母数が足りなければ今の文だけ
export function compareLine({ now, prev, fact, scope = '' }) {
  const head = `直近 ${NOW_MONTHS} か月は${scope ? '、' : ''}`;
  if (now.n < MIN_N) return scope ? `${head}${scope}回が ${now.n} 回しかない。` : `${head} ${now.n} 回しかない。`;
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
