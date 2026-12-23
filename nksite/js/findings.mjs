// 所見の文（数から組んで言い切る。HTML でない文字列を返す）
import { NOW_MONTHS, PREV_MONTHS } from './shift.mjs';
import { CLASSES, NO_CLASS } from './where.mjs';

// 母数がこれ未満なら割合を書かず、回数だけを書く
export const MIN_N = 5;

export const pct = (k, n) => (n ? `${Math.round(k / n * 100)}%` : '—');
export const fewLine = (n) => (n ? `発射は ${n} 回だけ。` : '発射はない。');

const NOW = `この ${NOW_MONTHS / 12} 年`, PREV = `その前の ${PREV_MONTHS / 12} 年`;
// 「〈事実〉に撃ったのは、この 2 年で 〈母数〉 回のうち 〈数〉 回（〈割合〉）。その前の 5 年は 〈母数〉 回のうち 〈数〉 回（〈割合〉）。」
// この 2 年の母数が足りなければ空、その前の母数が足りなければ前の文だけ
export function compareLine({ now, prev, fact }) {
  const share = (x) => `${x.n} 回のうち ${x.k} 回（${pct(x.k, x.n)}）`;
  if (now.n < MIN_N) return '';
  return `${fact}に撃ったのは、${NOW}で ${share(now)}。${prev.n < MIN_N ? '' : `${PREV}は ${share(prev)}。`}`;
}

// 朝・昼・夜の欄の文。母数が足りれば割合（share）と数、足りなければ数だけ、母数が 0 なら「—」
export function partText(k, n) {
  if (!n) return { share: '', count: '—' };
  return n >= MIN_N ? { share: pct(k, n), count: `（${k}/${n}）` } : { share: '', count: `${k}/${n}` };
}

const whole = (x) => Math.round(x).toLocaleString('ja-JP');
const day = (d) => `${d.slice(0, 4)} 年 ${+d.slice(5, 7)} 月 ${+d.slice(8, 10)} 日`;

// 発射が続いた時期の文。c は 7 日以内でつないだ発射日のまとまり。続いた時期が無ければ null
export function bundleText(c) {
  if (!c.bundles) return null;
  const g = c.between, lines = [`そのうち最も多かったのは、${day(c.max.from)}〜${day(c.max.to)}で、${c.max.days} 日撃った`];
  if (g.n >= MIN_N) lines.push(`発射が 1 週間以上途切れた時は、次の発射まで、だいたい ${whole(g.median)} 日（半分は ${whole(g.q1)}〜${whole(g.q3)} 日）`);
  return { head: ['1 週間以内の間隔で続いた時期が ', `${c.bundles} 回`, 'あった'], lines };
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
  const low = min === 0 && lows.length > ZERO_MONTHS_NAMED ? `1 回も撃っていない月が ${lows.length} か月ある` : `最も少ないのは ${lows.join('と')}（${min} 回）`;
  return `最も多いのは ${at(max).join('と')}（${max} 回）、${low}。`;
}

// ---- 何を撃つか ----
const times = (k, n, u = '回') => `${k} ${u}（${pct(k, n)}）`;

const fewShots = (n) => (n ? `発射は ${n} 発だけ。` : '発射はない。');
// 年ごとの種類の棒の頭の文。rows は typeYears の行
export function typesLine(rows) {
  const n = rows.reduce((s, r) => s + r.n, 0);
  if (!rows.length) return '';
  if (n < MIN_N) return fewShots(n);
  const sum = (k) => rows.reduce((s, r) => s + r.by[k], 0);
  const cs = CLASSES.filter((c) => c.key !== NO_CLASS), max = Math.max(...cs.map((c) => sum(c.key)));
  const none = sum(NO_CLASS);
  if (!max) return `${n} 発とも、種類が分からない。`;
  // 年の途中から入る範囲は、始まりの日で書く
  const a = rows[0], b = rows[rows.length - 1];
  const span = a.from ? `${day(a.from)}から` : `${a.year === b.year ? '' : `${a.year}〜`}${b.year} 年`;
  return `${span}の ${n} 発では、${cs.filter((c) => sum(c.key) === max).map((c) => c.label).join('と')}が最も多く ${times(max, n, '発')}。${none ? `${none} 発は種類が分からない。` : ''}`;
}

// 防衛省の発数の文。最後の発表が「少なくとも」なら、それを落とさない。防衛省の発表が無い回は「発表なし」
export function modShotsText(e) {
  if (e.source !== 'mod') return '発表なし';
  const n = e.mod_shots === undefined ? e.shots ?? e.min_shots : e.mod_shots, stated = e.mod_shots === undefined ? e.shots : n;
  if (n != null && (e.shots_text || '').split('・').pop().startsWith('少なくとも')) return `少なくとも ${n} 発`;
  return stated != null ? `${stated} 発` : e.shots_text || '発数の記載なし';
}
// 札の高度・飛距離の断り：韓国軍の発表は、何発かの値をまとめて 1 つで出す
export const sharedText = (e) => (e?.source === 'jcs' && e.shots > 1 ? `${e.shots} 発まとめての値` : '');
// 札の発数。防衛省の数より多くの発がほかの記録で分かる回は、分かっている数を先に書く
export function shotsText(e) {
  if (e.shots != null) return `${e.shots} 発`;
  if (e.source === 'mod' && e.min_shots > Math.max(2, e.mod_shots ?? 0)) return `${e.min_shots} 発以上${e.shots_text ? `（防衛省の発表は${modShotsText(e)}）` : ''}`;
  return e.shots_text || (e.min_shots != null ? `${e.min_shots} 発以上` : '—');
}

// 数字と日本語の間の空白を詰める（「12 月 15 日」→「12月15日」）。名前と数を並べる欄（「短距離 23」）の空白は残す
export const tight = (html) => html.replace(/(\d(?:<\/(?:b|span)>)?) (?=(?:<b>)?[ぁ-んァ-ヶ一-龠])/g, '$1').replace(/((?!げ)[ぁ-ん、。（年月]) (?=(?:<b>)?\d)/g, '$1').replace(/ICBM (?=級)/g, 'ICBM');
