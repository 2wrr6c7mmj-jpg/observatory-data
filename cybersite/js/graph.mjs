// つながりの図（canvas）。円周の目盛りが集団（長さ＝使う道具と弱点の数）、内側の列がその国だけの道具と弱点、中心が国をまたいで使われるもの。
// 国を選ぶと、その国の目盛りが広がる。動かない絵は 1 枚に描いて持ち、線の上を走る光だけを上に重ねる。
import { SIDES } from './model.mjs';

const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(`--${n}`).trim();
const FONT = 'Rajdhani,"Hiragino Sans","Noto Sans JP","Noto Sans CJK JP",sans-serif';
const NAME = { CN: '中国', RU: 'ロシア', IR: 'イラン', US: '米国', none: '国の名指しなし', other: 'そのほかの国', KP: '北朝鮮' };   // 時計回りの順
const R = 300, GAP = 3.2, DEG = Math.PI / 180;
const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)).join();
const len = (c) => 5 + c * 1.15;

/** 国ごとの角度の範囲（度、上から時計回り）。focus の国は円の半分まで広げ、向きは変えない */
export function sectors(count, focus) {
  const keys = Object.keys(NAME).filter((k) => count[k]), sum = keys.reduce((a, k) => a + count[k], 0), room = 360 - GAP * keys.length;
  const cut = (share) => { const o = {}; let a = 0; for (const k of keys) { const w = room * share(k); o[k] = [a, a + w]; a += w + GAP; } return o; };
  const turn = (o, k, mid) => { const d = mid - (o[k][0] + o[k][1]) / 2; for (const q of keys) o[q] = o[q].map((v) => v + d); return o; };
  const base = turn(cut((k) => count[k] / sum), keys[0], -45); if (!focus || !count[focus]) return base;
  const f = Math.max(Math.min(.5, count[focus] * 7.5 / 360), count[focus] / sum), rest = sum - count[focus];
  return turn(cut((k) => (k === focus ? (rest ? f : 1) : count[k] / rest * (1 - f))), focus, (base[focus][0] + base[focus][1]) / 2);
}

export class Graph {
  constructor(cv, M, { pick, onefinger, country }) {
    Object.assign(this, { cv, M, pick, onefinger, country, x: cv.getContext('2d'), W: 0, H: 0, V: { x: 0, y: 0, k: .3 }, lit: null, main: new Set(), raf: 0, an: 0, pt: new Map(), moved: 0, multi: false, last: null, runs: [], beat: 0, spots: [], seen: true });
    this.base = document.createElement('canvas'); this.b = this.base.getContext('2d');
    this.color = { INK: css('ink'), HOT: css('hot'), DIM: css('dim'), none: '#5f86a3', other: '#9db4c0', CN: css('CN'), RU: css('RU'), IR: css('IR'), KP: css('KP'), US: css('US') };
    this.still = matchMedia('(prefers-reduced-motion:reduce)').matches;
    this.glow = Object.fromEntries(Object.entries(this.color).map(([k, c]) => [k, this.sprite(c)]));
    const N = M.nodes, deg = (n) => M.near[n.id].length;
    this.S = Object.fromEntries(Object.keys(NAME).map((k) => [k, M.groups.filter((g) => this.home(g) === k).sort((a, b) => deg(b) - deg(a))]));
    this.count = Object.fromEntries(Object.entries(this.S).map(([k, l]) => [k, l.length]));
    for (const l of Object.values(this.S)) l.forEach((g, i) => { g.u = (i + .5) / l.length; g.l = len(deg(g)); });
    // その国だけの道具と弱点は、使う集団の近くに 2 列以上で並べる。ほかは中心（位置はデータのとおり）
    const side = {}; for (const n of M.dots) if (n.t !== 'g') {
      n.r = 2.6 + Math.sqrt(deg(n)) * .8; n.at = this.where(n); if (!this.count[n.at]) { n.at = ''; continue; }
      const own = M.near[n.id].map((i) => N[i]).filter((g) => this.home(g) === n.at); n.u = own.length ? own.reduce((a, g) => a + g.u, 0) / own.length : .5; (side[n.at] ||= []).push(n);
    }
    for (const l of Object.values(side)) { const k = l[0].at, T0 = sectors(this.count), rows = Math.max(2, Math.ceil(l.length * 10 / ((T0[k][1] - T0[k][0]) * DEG * 235))); l.sort((a, b) => a.u - b.u).forEach((n, i) => { n.u = (i + .5) / l.length; n.d = 246 - i % rows * 13; }); }
    this.E = M.edges.map(([a, b]) => ({ a, b, k: this.home(N[a]) }));
    this.T = sectors(this.count); this.place();
    this.listen();
    new ResizeObserver(() => this.size()).observe(cv.parentElement);
    new IntersectionObserver(([e]) => { this.seen = e.isIntersecting; this.pulse(); }).observe(cv);
    document.addEventListener('visibilitychange', () => this.pulse());
    document.fonts?.load(`600 16px Rajdhani`).then(() => this.paint(), () => {});
  }
  home(n) { return SIDES.includes(n.cc) ? n.cc : n.cc ? 'other' : 'none'; }
  where(n) { return Object.entries(this.M.galaxies).reduce((m, [k, g]) => { const d = Math.hypot(n.x - g[0], n.y - g[1]); return d < m[1] ? [k, d] : m; }, ['', 1e9])[0]; }
  sprite(c) {
    const s = document.createElement('canvas'); s.width = s.height = 64; const x = s.getContext('2d'), g = x.createRadialGradient(32, 32, 0, 32, 32, 32), v = rgb(c);
    g.addColorStop(0, `rgba(${v},.85)`); g.addColorStop(.22, `rgba(${v},.38)`); g.addColorStop(.55, `rgba(${v},.1)`); g.addColorStop(1, `rgba(${v},0)`);
    x.fillStyle = g; x.fillRect(0, 0, 64, 64); return s;
  }
  /** 角度の範囲 T から、点と線の位置を決める */
  place() {
    const { T, M } = this, at = (n, k, r) => { const a = (T[k][0] + (T[k][1] - T[k][0]) * n.u) * DEG; n.a = a; n.x = r * Math.sin(a); n.y = -r * Math.cos(a); };
    for (const [k, l] of Object.entries(this.S)) for (const g of l) at(g, k, R);
    for (const n of M.dots) if (n.at) at(n, n.at, n.d);
    // 線は国ごとに束ねてから中心へ入れる
    for (const e of this.E) {
      const g = M.nodes[e.a], o = M.nodes[e.b], mid = (T[e.k][0] + T[e.k][1]) / 2 * DEG, a = g.a + (mid - g.a) * .55, r = o.at === e.k ? 205 : 178;
      e.cx = r * Math.sin(a); e.cy = -r * Math.cos(a);
    }
  }
  size() {
    const p = this.dpr(), b = this.cv.parentElement; this.W = b.clientWidth; this.H = b.clientHeight;
    for (const c of [this.cv, this.base]) { c.width = this.W * p; c.height = this.H * p; }
    this.fit(true);
  }
  dpr() { return Math.min(devicePixelRatio || 1, 2); }
  px(x) { return (x - this.V.x) * this.V.k + this.W / 2; }
  py(y) { return (y - this.V.y) * this.V.k + this.H / 2; }
  X(n) { return this.px(n.x); }
  Y(n) { return this.py(n.y); }
  small() { return this.W < 520; }
  light(main, lit) { this.main = main; this.lit = lit; if (this.W) this.fit(); }
  paint() { this.raf ||= requestAnimationFrame(() => this.draw()); }
  /** 選んだものが 1 つの国に収まる時だけ、その国を広げる */
  focus() { const s = new Set([...this.main].map((i) => this.M.nodes[i]).filter((n) => n.t === 'g').map((g) => this.home(g))); return this.lit && s.size === 1 ? [...s][0] : ''; }

  draw() {
    this.raf = 0;
    const { b: x, W, H, V, lit, main, M, color, T } = this, k = V.k, p = this.dpr(), all = !lit, ox = this.px(0), oy = this.py(0);
    x.setTransform(p, 0, 0, p, 0, 0); x.globalCompositeOperation = 'source-over'; x.globalAlpha = 1; x.fillStyle = '#000'; x.fillRect(0, 0, W, H);
    x.globalCompositeOperation = 'lighter'; x.lineCap = 'butt';
    x.globalAlpha = .16; x.drawImage(this.glow.HOT, ox - 260 * k, oy - 260 * k, 520 * k, 520 * k);
    const arc = (key, r, w, o) => { const [a, b] = T[key]; x.strokeStyle = color[key]; x.lineWidth = w; x.globalAlpha = o; x.beginPath(); x.arc(ox, oy, r * k, (a - 90) * DEG, (b - 90) * DEG); x.stroke(); };
    // 線：全体では薄い束、選んだ時はその線だけを光らせる
    this.runs = [];
    for (const key of Object.keys(T)) {
      const mine = lit ? this.E.filter((e) => e.k === key && this.on(e)) : [], w = Math.max(.5, k * .8);
      x.strokeStyle = color[key]; x.globalAlpha = all ? .17 : .03; x.lineWidth = w; x.beginPath(); for (const e of this.E) if (e.k === key && !(lit && this.on(e))) this.curve(x, e); x.stroke();
      if (mine.length) for (const [t, o] of mine.length > 60 ? [[1, .3]] : [[7, .07], [3.2, .16], [1.1, .95]]) { x.lineWidth = t; x.globalAlpha = o; x.beginPath(); for (const e of mine) this.curve(x, e); x.stroke(); }
      this.runs.push(...mine);
    }
    if (all) this.runs = this.E.filter((_, i) => i % 23 === 0);
    // 円周：国の弧と、集団の目盛り
    const busy = new Set([...(lit || [])].map((i) => M.nodes[i]).filter((n) => n.t === 'g').map((g) => this.home(g)));
    for (const [key, l] of Object.entries(this.S)) {
      if (!T[key]) continue; const on = all || busy.has(key), gap = (T[key][1] - T[key][0]) * DEG / l.length * R * k;
      if (on) { arc(key, R + 16, 46 * k, .05); arc(key, R + 6, 20 * k, .08); }
      arc(key, R - 5, 1.5, on ? .95 : .3);
      for (const g of l) {
        const hot = all || lit.has(g.id), one = main.has(g.id) && main.size === 1, s = Math.sin(g.a), c = -Math.cos(g.a), q = (r) => [ox + s * r * k, oy + c * r * k], w = Math.max(1, Math.min(one ? 5 : 4, gap * .42)), end = R + g.l;
        x.lineWidth = w; x.strokeStyle = color[key]; x.globalAlpha = hot ? .9 : .22; x.beginPath(); x.moveTo(...q(R)); x.lineTo(...q(end)); x.stroke();
        if (hot) { x.strokeStyle = '#fff'; x.globalAlpha = .95; x.beginPath(); x.moveTo(...q(one ? R : end - 2.5 / k)); x.lineTo(...q(end)); x.stroke(); }
        if (one) { x.globalAlpha = .8; const [a, b] = q(R + g.l / 2), z = 34 + g.l * k; x.drawImage(this.glow[key], a - z / 2, b - z / 2, z, z); }
      }
    }
    for (const n of M.dots) if (n.t !== 'g') this.dot(x, n, all ? .85 : lit.has(n.id) ? 1 : .16);
    if (main.size === 1) this.own(x, M.nodes[[...main][0]]);
    x.globalCompositeOperation = 'source-over'; x.globalAlpha = 1;
    this.labels(x);
    this.show();
  }
  on(e) { const { lit, main } = this; return lit.has(e.a) && lit.has(e.b) && (main.has(e.a) || main.has(e.b)); }
  curve(x, e) { const a = this.M.nodes[e.a], b = this.M.nodes[e.b]; x.moveTo(this.X(a), this.Y(a)); x.quadraticCurveTo(this.px(e.cx), this.py(e.cy), this.X(b), this.Y(b)); }
  dot(x, n, alpha) {
    const a = this.X(n), b = this.Y(n), s = Math.max(1.1, n.r * Math.min(1.5, this.V.k * .82)), me = this.main.has(n.id) && this.main.size === 1; if (a < -20 || b < -20 || a > this.W + 20 || b > this.H + 20) return;
    if (me || (this.lit?.has(n.id) && this.lit.size < 60)) { const g = me ? 44 : 20; x.globalAlpha = .7; x.drawImage(this.glow.HOT, a - g / 2, b - g / 2, g, g); }
    x.globalAlpha = alpha; x.fillStyle = x.strokeStyle = n.t === 'c' ? '#fff' : this.color.HOT; x.beginPath();
    if (n.t === 'c') { const d = s * 1.15; x.moveTo(a, b - d); x.lineTo(a + d, b); x.lineTo(a, b + d); x.lineTo(a - d, b); x.closePath(); x.fill(); }
    else if (n.virus) x.fillRect(a - s * .8, b - s * .8, s * 1.6, s * 1.6);
    else { x.lineWidth = Math.max(.8, s * .28); x.strokeRect(a - s * .8, b - s * .8, s * 1.6, s * 1.6); }
  }
  /** 選んだ集団だけが使う道具：目盛りの根元に並ぶ小さな点 */
  own(x, n) {
    if (n.t !== 'g') return; const L = this.M.near[n.id].filter((i) => !this.M.dots.includes(this.M.nodes[i])), k = this.V.k, st = Math.max(8, 5 / k), per = Math.max(7, Math.ceil(L.length / 4)); x.fillStyle = this.color.HOT;
    L.forEach((id, i) => { const row = Math.floor(i / per), m = Math.min(per, L.length - row * per), r = R - 16 - row * st, a = n.a + (i % per - (m - 1) / 2) * st / r; x.globalAlpha = this.M.nodes[id].virus ? 1 : .55; x.fillRect(this.px(r * Math.sin(a)) - 1.4, this.py(-r * Math.cos(a)) - 1.4, 2.8, 2.8); });
  }
  labels(x) {
    const { W, H, lit, main, M, V, T, color } = this, k = V.k, small = this.small(), one = main.size === 1, box = [], ox = this.px(0), oy = this.py(0), focus = this.focus();
    const clash = (q) => box.some((o) => q[0] < o[2] && q[2] > o[0] && q[1] < o[3] && q[3] > o[1]);
    x.textBaseline = 'middle'; x.lineJoin = 'round'; this.spots = [];
    const put = (t, l, y, c, font, halo = 4) => { x.font = font; x.lineWidth = halo; x.strokeStyle = 'rgba(0,0,0,.9)'; x.strokeText(t, l, y); x.fillStyle = c; x.fillText(t, l, y); };
    // 選んだ 1 つの名前
    const me = one && M.nodes[[...main][0]];
    if (me) {
      const g = me.t === 'g', f = `600 ${small ? 17 : 20}px ${FONT}`, r = (R + me.l) * k + 10, s = g ? Math.sin(me.a) : 0; x.font = f; const w = x.measureText(me.name).width, a = g ? ox + s * r : this.X(me), b = g ? oy - Math.cos(me.a) * (r + 8) : this.Y(me) - 20;
      const l = Math.max(8, Math.min(W - 8 - w, a - w * (g ? .5 - s * .5 : .5))), y = Math.max(16, Math.min(H - 60, b)); box.push([l - 5, y - 13, l + w + 5, y + 13]); put(me.name, l, y, '#fff', f, 5);
    }
    // 国の名前と集団の数。狭い画面で選んだ時は、名前の帯に場所を譲る
    if (!small || !lit) for (const key of Object.keys(T)) {
      const a = (T[key][0] + T[key][1]) / 2 * DEG, s = Math.sin(a), c = -Math.cos(a), r = (R + (small ? 66 : 58)) * k + (small ? 8 : one ? 30 : 78), big = small ? 21 : 30, z = small ? 13 : 15, on = !lit || focus === key || (!focus && [...lit].some((i) => M.nodes[i].t === 'g' && this.home(M.nodes[i]) === key));
      const f = `600 ${z}px ${FONT}`; x.font = f; const w = x.measureText(NAME[key]).width, l = Math.max(10, Math.min(W - 10 - w, ox + s * r - w * (.5 - s * .5))), y = Math.max(big * .5 + 6, Math.min(H - 70, oy + c * r + c * (big + z) * .5 - z * .5)), q = [l - 6, y - big * .55, l + w + 6, y + big * .5 + z + 4];
      if (q[2] < 0 || clash(q)) continue; box.push(q); this.spots.push([q, key]); x.globalAlpha = on ? 1 : .5;
      put(String(this.count[key]), l, y, '#fff', `600 ${big}px ${FONT}`); put(NAME[key], l, y + big * .5 + z * .55, key === 'none' ? '#8fb2cc' : color[key], f); x.globalAlpha = 1;
    }
    // 集団の名前：目盛りの先へ放射状に
    const step = 12.5, used = [], G = M.groups.filter((g) => (lit ? lit.has(g.id) : !small || k > .8) && g !== me).sort((a, b) => b.l - a.l);
    for (const g of G) {
      const r = (R + g.l) * k + 6, s = Math.sin(g.a), c = -Math.cos(g.a); if (used.some((a) => Math.abs(Math.atan2(Math.sin(a - g.a), Math.cos(a - g.a))) * (R * k + 14) < step)) continue;
      x.font = `500 13px ${FONT}`; const w = x.measureText(g.name).width, P = [0, .5, 1].map((t) => [ox + s * (r + w * t), oy + c * (r + w * t)]), e = P[2];
      if (e[0] < 3 || e[1] < 3 || e[0] > W - 3 || e[1] > H - 3 || (e[1] > H - (small ? 56 : 40) && (e[0] < 330 || e[0] > W - 150)) || P.some(([a, b]) => clash([a - 5, b - 5, a + 5, b + 5]))) continue;
      used.push(g.a); x.save(); x.translate(ox + s * r, oy + c * r); if (s >= 0) { x.rotate(g.a - Math.PI / 2); x.textAlign = 'left'; } else { x.rotate(g.a + Math.PI / 2); x.textAlign = 'right'; }
      x.fillStyle = lit || g.l > 28 ? color.INK : color.DIM; x.fillText(g.name, 0, 0); x.restore();
    }
    // 中心の道具と弱点の名前
    const L = M.dots.filter((n) => n.t !== 'g' && n !== me && (lit ? lit.has(n.id) : !n.at)).sort((a, b) => b.r - a.r), max = lit ? (one ? 30 : small ? 8 : 16) : Math.round((small ? 0 : 9) * Math.max(1, k * k)); let c = 0;
    for (const n of L) {
      if (c >= max) break; const a = this.X(n), b = this.Y(n), f = `500 13px ${FONT}`; x.font = f; const w = x.measureText(n.name).width; let l = a + 7; if (a > ox && l + w > ox + 285 * k) l = a - 7 - w;
      const q = [l - 3, b - 8, l + w + 3, b + 8]; if (l < 3 || l + w > W - 3 || b < 8 || b > H - 50 || clash(q)) continue; box.push(q); c++; put(n.name, l, b, n.t === 'c' ? '#fff' : '#a9ecf5', f, 3.5);
    }
  }
  show(now) {
    const { x } = this, p = this.dpr(); x.setTransform(1, 0, 0, 1, 0, 0); x.globalCompositeOperation = 'source-over'; x.globalAlpha = 1; x.drawImage(this.base, 0, 0);
    if (now && this.runs.length) {
      x.setTransform(p, 0, 0, p, 0, 0); x.globalCompositeOperation = 'lighter'; const N = this.M.nodes, step = Math.max(1, Math.ceil(this.runs.length / 60)), all = !this.lit;
      for (let i = 0; i < this.runs.length; i += step) {
        const e = this.runs[i], out = all || !this.main.has(e.b), A = N[out ? e.a : e.b], B = N[out ? e.b : e.a], z = all || this.runs.length > 30 ? 9 : 16;
        for (let j = 0; j < 4; j++) {   // 光の尾
          const t = (now / (all ? 5200 : 2400) + i * .137) % 1 - j * .014, u = 1 - t; if (t < 0) continue;
          const a = u * u * this.X(A) + 2 * u * t * this.px(e.cx) + t * t * this.X(B), b = u * u * this.Y(A) + 2 * u * t * this.py(e.cy) + t * t * this.Y(B);
          x.globalAlpha = Math.sin(t * Math.PI) * (1 - j * .24); if (!j) x.drawImage(this.glow[e.k], a - z / 2, b - z / 2, z, z); x.fillStyle = '#fff'; const s = (all ? 1.5 : 2.2) - j * .3; x.fillRect(a - s / 2, b - s / 2, s, s);
        }
      }
    }
    if (!now) this.pulse();
  }
  /** 線の上を走る光。図が見えている間だけ、毎秒 30 コマまで */
  pulse() {
    const go = () => this.runs.length && this.seen && !document.hidden; if (this.beat || this.still || !go()) return;
    let last = 0; const tick = (n) => { if (!go()) { this.beat = 0; return; } if (n - last > 32 && !this.raf) { last = n; this.show(n); } this.beat = requestAnimationFrame(tick); };
    this.beat = requestAnimationFrame(tick);
  }
  go(t, now, T = this.T) {
    cancelAnimationFrame(this.an); const f = { ...this.V }, F = this.T, t0 = performance.now();
    const set = (e) => { this.V = { x: f.x + (t.x - f.x) * e, y: f.y + (t.y - f.y) * e, k: f.k * (t.k / f.k) ** e }; if (T !== F) { this.T = Object.fromEntries(Object.keys(T).map((k) => [k, [0, 1].map((i) => F[k][i] + (T[k][i] - F[k][i]) * e)])); this.place(); } };
    if (this.still || now) { set(1); this.paint(); return; }
    const step = (n) => { const u = Math.max(0, Math.min(1, (n - t0) / 620)); set(1 - (1 - u) ** 3); this.draw(); if (u < 1) this.an = requestAnimationFrame(step); };
    this.an = requestAnimationFrame(step);
  }
  /** 円の全体を画面に収める。広い画面と、選んだ時の狭い画面では、名前の帯を外に取る */
  fit(now) {
    const small = this.small(), wide = this.lit && this.main.size !== 1, foot = small ? 44 : 14, band = small ? (wide ? 62 : 40) : 88, high = small ? (wide ? 62 : 34) : this.main.size === 1 ? 60 : 84;
    const k = Math.max(.12, Math.min((this.W / 2 - band) / (R + 62), ((this.H - foot) / 2 - high) / (R + 62)));
    this.go({ x: 0, y: foot / 2 / k, k }, now, sectors(this.count, this.focus()));
  }
  zoom(a, b, f) {
    const V = this.V, k = Math.max(.12, Math.min(5, V.k * f));
    V.x += (a - this.W / 2) * (1 / V.k - 1 / k); V.y += (b - this.H / 2) * (1 / V.k - 1 / k); V.k = k; this.paint();
  }
  step(f) { this.go({ ...this.V, k: Math.max(.12, Math.min(5, this.V.k * f)) }); }
  /** 押した所の点。円周より外は角度でいちばん近い集団 */
  hit(a, b) {
    const x = (a - this.W / 2) / this.V.k + this.V.x, y = (b - this.H / 2) / this.V.k + this.V.y, r = Math.hypot(x, y); let m = null, d = 26;
    if (r > R - 12) { if ((r - R - 60) * this.V.k > 95) return null; const t = Math.atan2(x, -y); d = 26 / (R * this.V.k); for (const g of this.M.groups) { const e = Math.abs(Math.atan2(Math.sin(g.a - t), Math.cos(g.a - t))); if (e < d) { d = e; m = g; } } return m; }
    for (const n of this.M.dots) if (n.t !== 'g') { const e = Math.hypot(this.X(n) - a, this.Y(n) - b) - (this.lit?.has(n.id) ? 6 : 0); if (e < d) { d = e; m = n; } }
    return m;
  }
  // スマホの幅では、1 本指はページ送り（cyber.css の touch-action）。図は 2 本指で動かす
  paged() { return getComputedStyle(this.cv).touchAction !== 'none'; }
  listen() {
    const { cv, pt } = this, at = (e) => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
    const pinch = () => { const [a, b] = [...pt.values()]; return { x: (a[0] + b[0]) / 2, y: (a[1] + b[1]) / 2, d: Math.hypot(a[0] - b[0], a[1] - b[1]) }; };
    const hold = (e) => { if (e.touches.length > 1 && e.cancelable) e.preventDefault(); };
    cv.addEventListener('touchstart', hold, { passive: false }); cv.addEventListener('touchmove', hold, { passive: false });
    cv.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse' && e.button) return;
      cancelAnimationFrame(this.an); try { cv.setPointerCapture(e.pointerId); } catch { /* 合成の事象 */ }
      if (!pt.size) this.moved = 0; pt.set(e.pointerId, at(e)); this.multi = pt.size > 1; this.last = pt.size === 2 ? pinch() : null;
    });
    cv.addEventListener('pointermove', (e) => {
      const o = pt.get(e.pointerId); if (!o) return; const p = at(e); pt.set(e.pointerId, p);
      if (pt.size === 1) {
        this.moved += Math.hypot(p[0] - o[0], p[1] - o[1]);
        if (e.pointerType === 'touch' && this.paged()) { if (this.moved > 24) this.onefinger(); return; }
        if (!this.multi) { this.V.x -= (p[0] - o[0]) / this.V.k; this.V.y -= (p[1] - o[1]) / this.V.k; this.paint(); }
      } else if (pt.size === 2 && this.last) {
        const q = pinch(); this.V.x -= (q.x - this.last.x) / this.V.k; this.V.y -= (q.y - this.last.y) / this.V.k;
        if (this.last.d > 0) this.zoom(q.x, q.y, q.d / this.last.d); this.last = q;
      }
    });
    const up = (e) => {
      const p = pt.get(e.pointerId); if (!p) return; const one = pt.size === 1; pt.delete(e.pointerId); this.last = pt.size === 2 ? pinch() : null;
      if (one && !this.multi && this.moved < 8 && e.type === 'pointerup') { const g = this.spots.find(([q]) => p[0] > q[0] - 6 && p[0] < q[2] + 6 && p[1] > q[1] - 8 && p[1] < q[3] + 8 && this.country); if (g && this.country(g[1])) return; const n = this.hit(...p); if (n && !(n.t === 'g' && this.small() && !this.lit && this.country(this.home(n)))) this.pick(n.id); }
    };
    cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
    cv.addEventListener('wheel', (e) => { if (this.paged() && !e.ctrlKey) return; e.preventDefault(); this.zoom(...at(e), Math.exp(-e.deltaY * .0015)); }, { passive: false });
  }
}
