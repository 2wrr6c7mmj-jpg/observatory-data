// 図を SVG の文字列で作る（画面に依らない純粋な関数）
import { NOW_MONTHS } from './shift.mjs';

export const PINK = '#ff3f8e', CYAN = '#5ff2ff', WHITE = '#ffffff';
const f1 = (x) => (Math.round(x * 10) / 10).toString();
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const MONO = 'font-family="IBM Plex Mono, ui-monospace, monospace"';
const glow = (id, sd = 2.4) => `<filter id="${id}" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="${sd}" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>`;
const svg = (w, h, label, body, defs = '') => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(label)}"><defs>${defs}</defs>${body}</svg>`;
const pad2 = (n) => String(n).padStart(2, '0');

// 普通の横の棒グラフ（HTML）。rows = [{label, n, now?}]、hot(i) が真の行は差し色
// 棒は右へ伸び、値は棒の端に置く
// now（その行のうち直近 24 か月の数）が 1 以上の行は、棒の左端から now / n の幅を重ね、値の後ろに今の数を小さく添える。
// 色の見分けに頼らずに読めるように数字でも出し、行の title にも数を入れる
export function hBars(rows, { hot = () => false, label = '', unit = '' } = {}) {
  const max = Math.max(1, ...rows.map((r) => r.n));
  const li = rows.map((r, i) => {
    const now = r.now >= 1 ? r.now : 0;
    const title = now ? ` title="うちこの${NOW_MONTHS / 12}年 ${now}"` : '';
    const inner = now ? `<i style="--p:${(now / r.n).toFixed(4)}"></i>` : '';
    const nowNum = now ? `<span class="nw">${now}</span>` : '';
    return `<li class="${hot(i) ? 'hot' : ''}"${title}><span class="k">${esc(r.label)}</span><span class="t"><span class="b${now ? ' now' : ''}" style="--w:${(r.n / max).toFixed(4)}">${inner}</span><span class="n">${r.n}${esc(unit)}</span>${nowNum}</span></li>`;
  }).join('');
  return `<ol class="hbars" aria-label="${esc(label)}">${li}</ol>`;
}

// 横の積み棒（HTML）。rows = [{label, sub?, by: {鍵: 数}, n}]。sub は札の下に添える小さい字。、cats = [{key, label}]（並びと色は鍵で決まり、絞り込みで変わらない）
// 色の見分けに頼らずに読めるように、幅の足りる区切りには数を書き、区切りの title に名前と数を入れる
const SEG_NUM = 0.07;
export function stackBars(rows, cats, { label = '', unit = '' } = {}) {
  const max = Math.max(1, ...rows.map((r) => r.n));
  const li = rows.map((r) => {
    const segs = cats.filter((c) => r.by[c.key]).map((c) => {
      const n = r.by[c.key], w = n / max;
      return `<span class="sg c-${esc(c.key)}" style="--w:${w.toFixed(4)}" title="${esc(`${r.label}${r.sub ? ` ${r.sub}` : ''} ${c.label} ${n}${unit}`)}">${w >= SEG_NUM ? n : ''}</span>`;
    }).join('');
    return `<li><span class="k">${esc(r.label)}${r.sub ? `<small>${esc(r.sub)}</small>` : ''}</span><span class="t">${segs}<span class="n">${r.n}</span></span></li>`;
  }).join('');
  return `<ol class="stack" aria-label="${esc(label)}">${li}</ol>`;
}
export const stackLegend = (cats) => `<ul class="stack-key">${cats.map((c) => `<li><i class="c-${esc(c.key)}"></i>${esc(c.label)}</li>`).join('')}</ul>`;

// 並んだ字が重ならないように、中心をずらす。labels = [{x: 中心, w: 幅}]、0〜W に収める。元の順の中心を返す
export function spreadLabels(labels, W) {
  const s = labels.map((l, i) => ({ ...l, i })).sort((a, b) => a.x - b.x || a.i - b.i);
  // 近い 2 つは、重なる分を半分ずつ離す
  for (let pass = 0; pass < 20; pass++) {
    for (let k = 1; k < s.length; k++) {
      const gap = (s[k - 1].w + s[k].w) / 2 - (s[k].x - s[k - 1].x);
      if (gap > 0) { s[k - 1].x -= gap / 2; s[k].x += gap / 2; }
    }
    for (const l of s) l.x = Math.min(W - l.w / 2, Math.max(l.w / 2, l.x));
  }
  const out = [];
  for (const l of s) out[l.i] = l.x;
  return out;
}

// 次の発射の窓の物差し（前回からの日数）
export function windowRuler(w, { W = 820, fs = 13 } = {}) {
  const span = Math.max(w.q3 + 10, w.elapsed + 6, 21), days = Math.ceil(span / 7) * 7;
  const H = 170, x0 = 30, x1 = W - 30, y = 96, X = (d) => x0 + (x1 - x0) * Math.min(d, days) / days;
  const md = (s) => s.slice(5);
  let s = `<rect x="${f1(X(w.q1))}" y="${y - 34}" width="${f1(Math.max(2, X(w.q3) - X(w.q1)))}" height="68" fill="${PINK}" fill-opacity="0.16" stroke="${PINK}" stroke-opacity="0.8" stroke-dasharray="3 4"/>`;
  for (let k = X(w.q1); k + 30 <= X(w.q3); k += 7) s += `<path d="M${f1(k)} ${y + 34}L${f1(k + 30)} ${y - 34}" stroke="${PINK}" stroke-opacity="0.22"/>`;
  s += `<path d="M${x0} ${y}H${x1}" stroke="${CYAN}" stroke-opacity="0.8"/>`;
  for (let d = 0; d <= days; d++) s += `<path d="M${f1(X(d))} ${y}V${y + (d % 7 === 0 ? 12 : 5)}" stroke="${CYAN}" stroke-opacity="0.7"/>`;
  const marks = [[0, md(w.last), '前回', CYAN], [w.q2, md(w.mid), '真ん中', PINK], [w.elapsed, md(w.today), '今日', WHITE]];
  const at = spreadLabels(marks.map(([d, t, n]) => ({ x: X(d), w: Math.max((n.length + (d > days ? 1.2 : 0)) * (fs + 1), t.length * fs * 0.62) + 6 })), W);
  for (const [i, [d, t, n, col]] of marks.entries()) {
    const over = d > days, tx = f1(at[i]);
    s += `<path d="M${f1(X(d))} ${y - 56}V${y + 4}" stroke="${col}" stroke-width="${n === '今日' ? 2 : 1.2}"/><text x="${tx}" y="${y - 62}" fill="${col}" font-size="${fs + 1}" text-anchor="middle">${n}${over ? ' →' : ''}</text>`;
    s += `<text x="${tx}" y="${y + 30}" fill="${n === '今日' ? WHITE : '#b9e8ee'}" font-size="${fs}" ${MONO} text-anchor="middle">${t}</text>`;
  }
  s += `<circle cx="${f1(X(w.elapsed))}" cy="${y}" r="5" fill="${WHITE}" filter="url(#wr-g)"/>`;
  s += `<text x="${f1((X(w.q1) + X(w.q3)) / 2)}" y="${y + 56}" fill="#ff8fbd" font-size="${fs - 1}" text-anchor="middle">前回から ${w.q1}〜${w.q3} 日後</text>`;
  return svg(W, H, `前回から ${days} 日の目盛り。${w.q1}〜${w.q3} 日後の期間と今日`, s, glow('wr-g', 5));
}

// 射程の対数の目盛り：km → 0〜1
export const RANGE_MIN = 80, RANGE_MAX = 17000;
export const rangePos = (km) => Math.log10(Math.max(RANGE_MIN, Math.min(RANGE_MAX, km)) / RANGE_MIN) / Math.log10(RANGE_MAX / RANGE_MIN);

// 高度×距離の断面。sel = {range, apogee, estimated}、others = 同じ弾種の発
export function profile(sel, others = []) {
  const W = 300, H = 120, x0 = 34, x1 = 292, y0 = 100, y1 = 12;
  const all = [sel, ...others].filter(Boolean);
  const maxR = Math.max(100, ...all.map((a) => a.range)), maxA = Math.max(50, ...all.map((a) => a.apogee));
  const nice = (m) => { const p = 10 ** Math.floor(Math.log10(m)); return Math.ceil(m / p) * p; };
  const R = nice(maxR), A = nice(maxA);
  const X = (d) => x0 + (x1 - x0) * d / R, Y = (h) => y0 - (y0 - y1) * h / A;
  const curve = (a) => { let d = ''; for (let i = 0; i <= 30; i++) { const u = i / 30; d += (i ? 'L' : 'M') + f1(X(a.range * u)) + ' ' + f1(Y(4 * a.apogee * u * (1 - u))); } return d; };
  let s = `<path d="M${x0} ${y1}V${y0}H${x1}" fill="none" stroke="${CYAN}" stroke-opacity="0.5"/>`;
  s += `<text x="${x0 - 4}" y="${y1 + 4}" fill="#8fb3b9" font-size="10" ${MONO} text-anchor="end">${A}</text><text x="${x0 - 4}" y="${y0}" fill="#8fb3b9" font-size="10" ${MONO} text-anchor="end">0</text>`;
  s += `<text x="${x1}" y="${y0 + 14}" fill="#8fb3b9" font-size="10" ${MONO} text-anchor="end">${R.toLocaleString('ja-JP')} km</text><text x="${x0 + 4}" y="${y1 + 4}" fill="#8fb3b9" font-size="10">高度 km</text>`;
  for (const o of others) s += `<path d="${curve(o)}" fill="none" stroke="${PINK}" stroke-opacity="0.3"${o.estimated ? ' stroke-dasharray="3 3"' : ''}/>`;
  if (sel) s += `<path d="${curve(sel)}" fill="none" stroke="${WHITE}" stroke-width="1.8"${sel.estimated ? ' stroke-dasharray="5 4"' : ''} filter="url(#pf-g)"/>`;
  return svg(W, H + 8, '飛んだ高さと距離の図', s, glow('pf-g', 1.6));
}
