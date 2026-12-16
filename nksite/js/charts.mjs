// 図を SVG の文字列で作る（画面に依らない純粋な関数）
export const PINK = '#ff3f8e', CYAN = '#5ff2ff', WHITE = '#ffffff';
const f1 = (x) => (Math.round(x * 10) / 10).toString();
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const MONO = 'font-family="IBM Plex Mono, ui-monospace, monospace"';
const glow = (id, sd = 2.4) => `<filter id="${id}" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="${sd}" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>`;
const svg = (w, h, label, body, defs = '') => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(label)}"><defs>${defs}</defs>${body}</svg>`;
const pad2 = (n) => String(n).padStart(2, '0');

// 24 時間の文字盤。hot = {start, width}：強調する時間帯
export function hourDial(counts, hot, centerText, centerSub) {
  const W = 460, cx = 230, cy = 230, r0 = 70, r1 = 196, max = Math.max(1, ...counts);
  const inHot = (i) => hot && ((i - hot.start + 24) % 24) < hot.width;
  let s = '';
  for (const r of [r0, 105, 140, 175, r1]) s += `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${CYAN}" stroke-opacity="${r === r1 ? 0.55 : 0.18}" stroke-dasharray="${r === r1 ? '2 5' : '1 4'}"/>`;
  const p = (a, rad) => [cx + rad * Math.cos(a), cy + rad * Math.sin(a)];
  for (let i = 0; i < 24; i++) {
    const a = (i / 24) * 2 * Math.PI - Math.PI / 2, a2 = a + (2 * Math.PI / 24) * 0.82;
    const rr = r0 + (r1 - r0 - 8) * counts[i] / max, h = inHot(i);
    const [x1, y1] = p(a, r0), [x2, y2] = p(a, rr), [x3, y3] = p(a2, rr), [x4, y4] = p(a2, r0);
    if (counts[i]) s += `<path d="M${f1(x1)} ${f1(y1)}L${f1(x2)} ${f1(y2)}A${f1(rr)} ${f1(rr)} 0 0 1 ${f1(x3)} ${f1(y3)}L${f1(x4)} ${f1(y4)}A${r0} ${r0} 0 0 0 ${f1(x1)} ${f1(y1)}Z" fill="${h ? PINK : CYAN}" fill-opacity="${h ? 0.85 : 0.35}" stroke="${h ? PINK : CYAN}"${h ? ' filter="url(#hd-g)"' : ''}><title>${pad2(i)} 時台 ${counts[i]} 発</title></path>`;
    const [k1, k2] = p(a, r1 - 4), [k3, k4] = p(a, r1 + 4), [tx, ty] = p(a, r1 + 18);
    s += `<path d="M${f1(k1)} ${f1(k2)}L${f1(k3)} ${f1(k4)}" stroke="${CYAN}" stroke-opacity="0.7"/>`;
    if (i % 3 === 0) s += `<text x="${f1(tx)}" y="${f1(ty + 4)}" fill="#b9e8ee" font-size="13" ${MONO} text-anchor="middle">${pad2(i)}</text>`;
  }
  s += `<path d="M${cx - r1 - 10} ${cy}H${cx + r1 + 10}M${cx} ${cy - r1 - 10}V${cy + r1 + 10}" stroke="${CYAN}" stroke-opacity="0.25"/>`;
  s += `<text x="${cx}" y="${cy - 4}" fill="${WHITE}" font-size="28" ${MONO} text-anchor="middle" filter="url(#hd-g)">${esc(centerText)}</text><text x="${cx}" y="${cy + 18}" fill="#ff8fbd" font-size="12" ${MONO} text-anchor="middle">${esc(centerSub)}</text>`;
  return svg(W, W, '発射の時刻（日本時間）の 24 時間の文字盤', s, glow('hd-g'));
}

// 曜日の 7 つの輪
export function weekRings(labels, counts) {
  const W = 640, H = 130, max = Math.max(1, ...counts);
  let s = '';
  counts.forEach((n, i) => {
    const cx = 46 + i * 91, cy = 54, r = 34, frac = n / max, hot = n === max;
    const a = -Math.PI / 2 + frac * 2 * Math.PI * 0.999, ex = cx + r * Math.cos(a), ey = cy + r * Math.sin(a);
    s += `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${CYAN}" stroke-opacity="0.2" stroke-dasharray="1 4"/>`;
    if (n) s += `<path d="M${cx} ${cy - r}A${r} ${r} 0 ${frac > 0.5 ? 1 : 0} 1 ${f1(ex)} ${f1(ey)}" fill="none" stroke="${hot ? PINK : CYAN}" stroke-width="3"${hot ? ' filter="url(#wk-g)"' : ''}/>`;
    s += `<text x="${cx}" y="${cy + 6}" fill="${hot ? WHITE : '#b9e8ee'}" font-size="18" ${MONO} text-anchor="middle">${n}</text>`;
    s += `<text x="${cx}" y="${cy + r + 24}" fill="${hot ? '#ff8fbd' : '#8fb3b9'}" font-size="14" text-anchor="middle">${esc(labels[i])}</text>`;
  });
  return svg(W, H, '曜日ごとの発射の回数', s, glow('wk-g'));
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
  const marks = [[0, md(w.last), '前回', CYAN], [w.q2, md(w.mid), '中央値', PINK], [w.elapsed, md(w.today), '今日', WHITE]];
  for (const [d, t, n, col] of marks) {
    const over = d > days;
    s += `<path d="M${f1(X(d))} ${y - 56}V${y + 4}" stroke="${col}" stroke-width="${n === '今日' ? 2 : 1.2}"/><text x="${f1(X(d))}" y="${y - 62}" fill="${col}" font-size="${fs + 1}" text-anchor="middle">${n}${over ? ' →' : ''}</text>`;
    s += `<text x="${f1(X(d))}" y="${y + 30}" fill="${n === '今日' ? WHITE : '#b9e8ee'}" font-size="${fs}" ${MONO} text-anchor="middle">${t}</text>`;
  }
  s += `<circle cx="${f1(X(w.elapsed))}" cy="${y}" r="5" fill="${WHITE}" filter="url(#wr-g)"/>`;
  s += `<text x="${f1((X(w.q1) + X(w.q3)) / 2)}" y="${y + 56}" fill="#ff8fbd" font-size="${fs - 1}" text-anchor="middle">間隔の中ほど半分 ${w.q1}〜${w.q3} 日</text>`;
  return svg(W, H, `前回から ${days} 日の物差し。${w.q1}〜${w.q3} 日目の窓と今日`, s, glow('wr-g', 5));
}

export const CHECK_COLORS = { '一致': '#3dff8a', '値の差': '#ffe23d', '発数の差': '#ffa13d', '日付の差': '#ff6a3d', '防衛省のみ': '#d8e6e8', 'CNS のみ': '#7aa3aa' };

// 照合の区分の帯
export function checkBand(counts) {
  const W = 420, H = 52, tot = Object.values(counts).reduce((a, b) => a + b, 0) || 1;
  let s = '', x = 10;
  for (const [k, n] of Object.entries(counts)) {
    if (!n) continue;
    const w = (W - 20) * n / tot;
    s += `<rect x="${f1(x)}" y="10" width="${f1(Math.max(1, w - 2))}" height="16" fill="${CHECK_COLORS[k] || '#888'}" fill-opacity="0.85"><title>${esc(k)} ${n}</title></rect>`;
    x += w;
  }
  s += `<path d="M10 36H${W - 10}" stroke="${CYAN}" stroke-opacity="0.4"/>`;
  for (let k = 0; k <= 10; k++) s += `<path d="M${f1(10 + (W - 20) * k / 10)} 36V${k % 5 ? 40 : 44}" stroke="${CYAN}" stroke-opacity="0.6"/>`;
  return svg(W, H, `防衛省と CNS の照合 ${tot} 件の内訳`, s);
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
  return svg(W, H + 8, '高度と距離の断面', s, glow('pf-g', 1.6));
}
