// 星図（canvas）。国ごとの銀河に集団の星、その環に道具と弱点、真ん中に国をまたいで使われるもの。
// 点の位置はデータのとおり。動かない絵は 1 枚に描いて持ち、線の上を走る光だけを上に重ねる。
const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(`--${n}`).trim();
const FONT = '"Hiragino Sans","Noto Sans JP","Noto Sans CJK JP",sans-serif';
const NAME = { CN: '中国', RU: 'ロシア', IR: 'イラン', KP: '北朝鮮', other: 'そのほかの国', none: '国の名指しなし', core: '国をまたぐ道具と弱点' };
const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)).join();
const noise = (seed) => () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };

export class Graph {
  constructor(cv, M, { pick, onefinger, country }) {
    Object.assign(this, { cv, M, pick, onefinger, country, x: cv.getContext('2d'), W: 0, H: 0, V: { x: 0, y: 0, k: .3 }, lit: null, main: new Set(), raf: 0, an: 0, pt: new Map(), moved: 0, multi: false, last: null, runs: [], beat: 0, spots: [], tilt: .84 });
    this.base = document.createElement('canvas'); this.b = this.base.getContext('2d');
    this.color = { INK: css('ink'), HOT: css('hot'), none: '#7f9cc4', other: '#ff9d5c', core: '#dfe6f2', CN: css('CN'), RU: css('RU'), IR: css('IR'), KP: css('KP') };
    this.still = matchMedia('(prefers-reduced-motion:reduce)').matches;
    this.glow = Object.fromEntries(Object.entries(this.color).map(([k, c]) => [k, this.sprite(c)]));
    const N = M.nodes;
    for (const n of M.dots) n.r = n.t === 'g' ? 3.4 + Math.sqrt(M.near[n.id].length) * 1.05 : 2.4 + Math.sqrt(M.near[n.id].length) * .7;
    this.G = Object.entries(M.galaxies).map(([key, [x, y, ring]]) => {
      const stars = M.groups.filter((g) => this.home(g) === key).length, rnd = noise(key.charCodeAt(0) * 97 + key.length), size = key === 'core' ? 165 : ring, dust = [];
      for (let i = 0, m = 60 + size * 1.5; i < m; i++) { const u = rnd() ** .8, a = (i % 2) * Math.PI + u * 4.6 + (rnd() - .5) * 1.1, r = u * (size + 34); dust.push([x + r * Math.cos(a), y + r * Math.sin(a), rnd()]); }
      return { key, x, y, size, stars, dust };
    });
    const sky = noise(7); this.sky = Array.from({ length: 260 }, () => [sky(), sky(), sky()]);
    // 線は真ん中へ引き寄せて曲げる（同じ向きの線が束になり、点の上に重ならない）
    this.E = M.edges.map(([a, b]) => { const p = N[a], q = N[b], f = this.where(p) === this.where(q) ? .86 : .34; return { a, b, k: this.home(p), cx: (p.x + q.x) / 2 * f + (f > .5 ? M.galaxies[this.home(p)][0] * .14 : 0), cy: (p.y + q.y) / 2 * f + (f > .5 ? M.galaxies[this.home(p)][1] * .14 : 0) }; });
    this.listen();
    new ResizeObserver(() => this.size()).observe(cv.parentElement);
    document.addEventListener('visibilitychange', () => this.pulse());
  }
  home(n) { return ['CN', 'RU', 'IR', 'KP'].includes(n.cc) ? n.cc : n.cc ? 'other' : 'none'; }
  where(n) { return Object.entries(this.M.galaxies).reduce((m, [k, g]) => { const d = Math.hypot(n.x - g[0], n.y - g[1]); return d < m[1] ? [k, d] : m; }, ['', 1e9])[0]; }
  sprite(c) {
    const s = document.createElement('canvas'); s.width = s.height = 64; const x = s.getContext('2d'), g = x.createRadialGradient(32, 32, 0, 32, 32, 32), v = rgb(c);
    g.addColorStop(0, `rgba(${v},.85)`); g.addColorStop(.22, `rgba(${v},.38)`); g.addColorStop(.55, `rgba(${v},.1)`); g.addColorStop(1, `rgba(${v},0)`);
    x.fillStyle = g; x.fillRect(0, 0, 64, 64); return s;
  }
  size() {
    const w0 = this.W, p = this.dpr(), b = this.cv.parentElement;
    this.W = b.clientWidth; this.H = b.clientHeight; for (const c of [this.cv, this.base]) { c.width = this.W * p; c.height = this.H * p; }
    this.tilt = Math.max(.8, Math.min(1.12, (this.H - 96) / (this.W - 24) * 1.3));   // 縦長の画面では見下ろす角度を立て、余りを使う
    if (Math.abs(this.W - w0) > 40) this.fit(this.lit, true); else this.draw();
  }
  dpr() { return Math.min(devicePixelRatio || 1, 2); }
  col(n) { return n.t === 'c' ? 'HOT' : n.t === 's' ? 'core' : this.home(n); }
  px(x) { return (x - this.V.x) * this.V.k + this.W / 2; }
  py(y) { return (y - this.V.y) * this.V.k * this.tilt + this.H / 2; }
  X(n) { return this.px(n.x); }
  Y(n) { return this.py(n.y); }
  scale() { return Math.max(.34, Math.min(1.9, this.V.k * .85)); }
  light(main, lit) { this.main = main; this.lit = lit; if (this.W) this.fit(lit); }
  paint() { this.raf ||= requestAnimationFrame(() => this.draw()); }

  draw() {
    this.raf = 0;
    const { b: x, W, H, V, lit, main, M, color } = this, N = M.nodes, p = this.dpr(), z = this.scale();
    x.setTransform(p, 0, 0, p, 0, 0); x.globalCompositeOperation = 'source-over'; x.globalAlpha = 1; x.fillStyle = '#000'; x.fillRect(0, 0, W, H);
    x.globalCompositeOperation = 'lighter';
    x.fillStyle = '#fff'; for (const [a, b, c] of this.sky) { x.globalAlpha = .1 + c * .3; x.fillRect(a * W, b * H, c > .85 ? 1.5 : 1, c > .85 ? 1.5 : 1); }
    for (const g of this.G) this.haze(x, g);
    // 線：全体では国の色の束、選んだ時はその線だけ
    this.runs = [];
    const all = !lit; x.lineCap = 'round';
    for (const k of Object.keys(NAME)) {
      x.strokeStyle = color[k]; x.globalAlpha = all ? .13 : .035; x.lineWidth = Math.max(.6, V.k * 1.1); x.beginPath();
      for (const e of this.E) if (e.k === k && !this.on(e)) this.curve(x, e);
      x.stroke();
      if (all) continue;
      const mine = this.E.filter((e) => e.k === k && this.on(e)); if (!mine.length) continue;
      for (const [w, o] of main.size > 8 ? [[1.1, .34]] : [[4.5, .13], [1.4, .8]]) { x.lineWidth = w; x.globalAlpha = o; x.beginPath(); for (const e of mine) this.curve(x, e); x.stroke(); }
      if (main.size === 1) this.runs.push(...mine);
    }
    for (const n of M.dots) if (lit && !lit.has(n.id)) this.dot(x, n, z, .22);
    for (const n of M.dots) if (!lit || lit.has(n.id)) this.dot(x, n, z, 1);
    if (main.size === 1) this.own(x, N[[...main][0]], z);
    x.globalCompositeOperation = 'source-over'; x.globalAlpha = 1;
    this.labels(x, z);
    this.show();
  }
  on(e) { const { lit, main } = this; return lit && lit.has(e.a) && lit.has(e.b) && (main.has(e.a) || main.has(e.b)); }
  curve(x, e) { const a = this.M.nodes[e.a], b = this.M.nodes[e.b]; x.moveTo(this.X(a), this.Y(a)); x.quadraticCurveTo(this.px(e.cx), this.py(e.cy), this.X(b), this.Y(b)); }
  haze(x, g) {
    const k = this.V.k, a = this.px(g.x), b = this.py(g.y), r = (g.size + 60) * k, dim = this.lit ? .55 : 1; if (a + r < 0 || b + r < 0 || a - r > this.W || b - r > this.H) return;
    x.globalAlpha = (g.key === 'core' ? .12 : g.key === 'none' ? .2 : .32) * dim; x.drawImage(this.glow[g.key], a - r * 1.25, b - r * 1.25 * this.tilt, r * 2.5, r * 2.5 * this.tilt);
    x.fillStyle = this.color[g.key]; const s = Math.max(.8, k * 1.6);
    for (const [u, v, c] of g.dust) { x.globalAlpha = (.12 + c * .3) * dim; x.fillRect(this.px(u), this.py(v), s, s); }
    x.strokeStyle = this.color[g.key]; x.lineWidth = 1; x.globalAlpha = .2 * dim; x.beginPath(); x.ellipse(a, b, g.size * k, g.size * k * this.tilt, 0, 0, 7); x.stroke();
  }
  dot(x, n, z, alpha) {
    const a = this.X(n), b = this.Y(n), r = n.r * z, c = this.col(n); if (a < -40 || b < -40 || a > this.W + 40 || b > this.H + 40) return;
    if (n.t === 'g') {
      const g = r * 3.8; x.globalAlpha = alpha * Math.min(.85, .34 + z * .4); x.drawImage(this.glow[c], a - g, b - g, g * 2, g * 2);
      x.globalAlpha = alpha; x.fillStyle = this.color[c]; x.beginPath(); x.arc(a, b, r, 0, 7); x.fill();
      x.fillStyle = '#fff'; x.globalAlpha = alpha * .85; x.beginPath(); x.arc(a, b, r * .42, 0, 7); x.fill(); return;
    }
    const s = Math.max(1.5, r); x.globalAlpha = alpha * (n.t === 'c' ? .95 : .9); x.fillStyle = x.strokeStyle = n.t === 'c' ? this.color.HOT : this.color.INK; x.beginPath();
    if (n.t === 'c') { x.moveTo(a, b - s * 1.25); x.lineTo(a + s * 1.25, b); x.lineTo(a, b + s * 1.25); x.lineTo(a - s * 1.25, b); x.closePath(); x.fill(); }
    else if (n.virus) x.fillRect(a - s * .85, b - s * .85, s * 1.7, s * 1.7);
    else { x.lineWidth = Math.max(.9, s * .3); x.strokeRect(a - s * .8, b - s * .8, s * 1.6, s * 1.6); }
  }
  /** 選んだ集団だけが使う道具：星のまわりの小さな惑星 */
  own(x, n, z) {
    if (n.x == null) return; const a = this.X(n), b = this.Y(n), r = n.r * z;
    x.strokeStyle = '#fff'; x.lineWidth = 1.5; x.globalAlpha = .9; x.beginPath(); x.arc(a, b, r + 5, 0, 7); x.stroke();
    const L = this.M.near[n.id].filter((i) => this.M.nodes[i].x == null);
    for (let i = 0, lane = 0; i < L.length; lane++) {
      const R = r + 15 + lane * 9, m = Math.min(L.length - i, Math.floor(R * 6.28 / 9)); x.globalAlpha = .28; x.lineWidth = .7; x.beginPath(); x.ellipse(a, b, R, R * this.tilt, 0, 0, 7); x.stroke();
      for (let j = 0; j < m; j++, i++) { const t = j / m * 6.283 - 1.57; x.globalAlpha = .9; x.fillStyle = this.M.nodes[L[i]].virus ? '#fff' : '#a29e99'; x.fillRect(a + R * Math.cos(t) - 1.4, b + R * this.tilt * Math.sin(t) - 1.4, 2.8, 2.8); }
    }
  }
  labels(x, z) {
    const { W, H, lit, main, M, V } = this, box = [], far = V.k < .85;
    const clash = (q) => box.some((o) => q[0] < o[2] && q[2] > o[0] && q[1] < o[3] && q[3] > o[1]);
    x.textBaseline = 'middle'; x.lineJoin = 'round'; x.strokeStyle = '#000'; this.spots = [];
    const small = W < 520, one = main.size === 1, busy = new Set(lit ? [...main].map((i) => M.nodes[i]).filter((n) => n.t === 'g').map((n) => this.home(n)) : []);
    for (const g of this.G) {
      if (lit ? !busy.has(g.key) : g.key === 'core' && small) continue;
      const size = g.key === 'core' ? 13 : Math.round(Math.max(small ? 14 : 16, Math.min(26, 12 + V.k * 13))), a = this.px(g.x), top = this.py(g.y) - (g.size + (g.key === 'CN' ? 26 : 12)) * V.k * this.tilt - size * .6;
      x.font = `700 ${size}px ${FONT}`; const t = NAME[g.key], w = x.measureText(t).width; x.font = `500 ${size * .8}px ${FONT}`; const c = g.key === 'core' ? '' : String(g.stars), wc = c ? x.measureText(c).width + 7 : 0;
      const l = Math.max(8, Math.min(W - 8 - w - wc, a - (w + wc) / 2)), y = Math.max(size, top); if (a < -40 || a > W + 40 || top < -60 || y > H - 20) continue;
      const q = [l - 6, y - size * .7, l + w + wc + 6, y + size * .7]; if (one && clash(q)) continue;
      box.push(q); this.spots.push([q, g.key]); x.globalAlpha = 1; x.lineWidth = 5; x.font = `700 ${size}px ${FONT}`; x.strokeText(t, l, y); x.fillStyle = this.color[g.key]; x.fillText(t, l, y);
      if (c) { x.font = `500 ${size * .8}px ${FONT}`; x.strokeText(c, l + w + 7, y); x.fillStyle = '#fff'; x.fillText(c, l + w + 7, y); }
    }
    x.globalAlpha = 1;
    const list = (lit ? M.dots.filter((d) => lit.has(d.id)) : M.dots.filter((d) => !far || d.t === 'g')).sort((a, b) => main.has(b.id) - main.has(a.id) || (b.t === 'g') - (a.t === 'g') || b.r - a.r);
    let c = 0; const max = one ? 40 : lit ? (small ? 14 : 34) : far ? (small ? 7 : 26) : 90;
    for (const n of list) {
      if (c >= max) break;
      const a = this.X(n), b = this.Y(n), s = main.has(n.id) && one ? 16 : n.t === 'g' ? 13 : 12; if (a < 0 || b < 0 || a > W || b > H) continue;
      x.font = `${main.has(n.id) && one ? 700 : 500} ${s}px ${FONT}`; const w = x.measureText(n.name).width, d = n.r * z + (one && main.has(n.id) ? 12 : 5); let l = a + d; if (l + w > W - 4) l = a - d - w;
      const q = [l - 3, b - s * .7, l + w + 3, b + s * .7]; if (l < 2 || b > H - (small ? 62 : 48) || clash(q)) continue;
      box.push(q); c++; x.lineWidth = 3.5; x.strokeStyle = 'rgba(0,0,0,.85)'; x.strokeText(n.name, l, b); x.fillStyle = n.t === 'g' ? '#fff' : n.t === 'c' ? '#ff9ccb' : '#c9d2de'; x.fillText(n.name, l, b);
    }
  }
  show(now) {
    const { x, W, H } = this, p = this.dpr(); x.setTransform(1, 0, 0, 1, 0, 0); x.globalCompositeOperation = 'source-over'; x.globalAlpha = 1; x.drawImage(this.base, 0, 0);
    if (now && this.runs.length) {
      x.setTransform(p, 0, 0, p, 0, 0); x.globalCompositeOperation = 'lighter'; const N = this.M.nodes, step = Math.max(1, Math.ceil(this.runs.length / 60));
      for (let i = 0; i < this.runs.length; i += step) {
        const e = this.runs[i], out = this.main.has(e.a), A = N[out ? e.a : e.b], B = N[out ? e.b : e.a], t = (now / 2600 + i * .137) % 1, u = 1 - t;
        const a = u * u * this.X(A) + 2 * u * t * this.px(e.cx) + t * t * this.X(B), b = u * u * this.Y(A) + 2 * u * t * this.py(e.cy) + t * t * this.Y(B);
        x.globalAlpha = Math.sin(t * Math.PI); x.drawImage(this.glow[e.k], a - 9, b - 9, 18, 18); x.fillStyle = '#fff'; x.fillRect(a - 1, b - 1, 2, 2);
      }
    }
    if (!now) this.pulse();
  }
  /** 線の上を走る光。1 つを選んだ時だけ、毎秒 30 コマまで */
  pulse() {
    if (this.beat || this.still || !this.runs.length || document.hidden) return;
    let last = 0; const tick = (n) => { if (!this.runs.length || document.hidden) { this.beat = 0; return; } if (n - last > 32 && !this.raf) { last = n; this.show(n); } this.beat = requestAnimationFrame(tick); };
    this.beat = requestAnimationFrame(tick);
  }
  go(t, now) {
    cancelAnimationFrame(this.an); if (this.still || now) { this.V = t; this.paint(); return; }
    const f = { ...this.V }, t0 = performance.now(), step = (n) => {
      const u = Math.max(0, Math.min(1, (n - t0) / 620)), e = 1 - (1 - u) ** 3;
      this.V = { x: f.x + (t.x - f.x) * e, y: f.y + (t.y - f.y) * e, k: f.k * (t.k / f.k) ** e }; this.draw(); if (u < 1) this.an = requestAnimationFrame(step);
    };
    this.an = requestAnimationFrame(step);
  }
  fit(ids, now) {
    // 狭い画面で国の一覧を選んだ時は、その国の銀河に寄る
    const mine = [...(ids ? this.main : [])].map((i) => this.M.nodes[i]), key = mine.length > 1 && this.W < 520 && mine.every((n) => n.t === 'g' && this.home(n) === this.home(mine[0])) && this.home(mine[0]);
    if (key) { const [x, y, ring] = this.M.galaxies[key], k = Math.min((this.W - 30) / (ring * 2 + 50), (this.H - 110) / ((ring * 2 + 40) * this.tilt)); this.go({ x: x * .94, y: y * .94 + 10 / k, k }, now); return; }
    const P = (ids ? [...ids].map((i) => this.M.nodes[i]) : this.M.dots).filter((n) => n.x != null); if (!P.length) { this.paint(); return; }
    const lo = (k) => Math.min(...P.map((n) => n[k])), hi = (k) => Math.max(...P.map((n) => n[k])), a = lo('x'), b = hi('x'), d = lo('y'), e = hi('y'), side = ids ? 90 : 24, small = this.W < 520, top = 34, foot = small ? 62 : 48;
    const k = Math.min(1.9, Math.max(60, this.W - side) / Math.max(b - a, 60), Math.max(60, this.H - top - foot) / (Math.max(e - d, 60) * this.tilt));
    this.go({ x: (a + b) / 2, y: (d + e) / 2 + (foot - top) / 2 / k / this.tilt, k }, now);
  }
  zoom(a, b, f) {
    const V = this.V, k = Math.max(.06, Math.min(4, V.k * f));
    V.x += (a - this.W / 2) * (1 / V.k - 1 / k); V.y += (b - this.H / 2) * (1 / V.k - 1 / k) / this.tilt; V.k = k; this.paint();
  }
  step(f) { this.go({ ...this.V, k: Math.max(.06, Math.min(4, this.V.k * f)) }); }
  hit(a, b) {
    let m = null, d = 26;
    for (const n of this.M.dots) { const e = Math.hypot(this.X(n) - a, this.Y(n) - b) - (this.lit?.has(n.id) ? 6 : 0); if (e < d) { d = e; m = n; } }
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
        if (!this.multi) { this.V.x -= (p[0] - o[0]) / this.V.k; this.V.y -= (p[1] - o[1]) / this.V.k / this.tilt; this.paint(); }
      } else if (pt.size === 2 && this.last) {
        const q = pinch(); this.V.x -= (q.x - this.last.x) / this.V.k; this.V.y -= (q.y - this.last.y) / this.V.k / this.tilt;
        if (this.last.d > 0) this.zoom(q.x, q.y, q.d / this.last.d); this.last = q;
      }
    });
    const up = (e) => {
      const p = pt.get(e.pointerId); if (!p) return; const one = pt.size === 1; pt.delete(e.pointerId); this.last = pt.size === 2 ? pinch() : null;
      if (one && !this.multi && this.moved < 8 && e.type === 'pointerup') { const g = this.spots.find(([q]) => p[0] > q[0] - 6 && p[0] < q[2] + 6 && p[1] > q[1] - 8 && p[1] < q[3] + 8 && this.country); if (g && this.country(g[1])) return; const n = this.hit(...p); if (n) this.pick(n.id); }
    };
    cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
    cv.addEventListener('wheel', (e) => { if (this.paged() && !e.ctrlKey) return; e.preventDefault(); this.zoom(...at(e), Math.exp(-e.deltaY * .0015)); }, { passive: false });
  }
}
