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

// 0 回の月は、この数までは名前を並べ、超えたら数だけを書く
const ZERO_MONTHS_NAMED = 3;

// 月ごとの回数（1 月が 0）から、最多の月と最少の月。同数の月は並べる
export function monthLine(counts) {
  const n = counts.reduce((a, b) => a + b, 0);
  if (n < MIN_N) return fewLine(n);
  const max = Math.max(...counts), min = Math.min(...counts);
  const at = (x) => counts.map((c, i) => (c === x ? `${i + 1} 月` : null)).filter(Boolean);
  const lows = at(min);
  const low = min === 0 && lows.length > ZERO_MONTHS_NAMED ? `0 回の月が ${lows.length} つ` : `最少は ${lows.join('・')}（${min} 回）`;
  return `${n} 回のうち最多は ${at(max).join('・')}（${max} 回）、${low}。`;
}
