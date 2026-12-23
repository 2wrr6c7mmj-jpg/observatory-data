// つながりの図（canvas）。点の位置はデータのとおりで、画面では計算し直さない。
const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(`--${n}`).trim();

export class Graph {
  constructor(cv, M, { pick, onefinger }) {
    Object.assign(this, { cv, M, pick, onefinger, x: cv.getContext('2d'), W: 0, H: 0, V: { x: 0, y: 0, k: .2 }, lit: null, main: new Set(), raf: 0, an: 0, pt: new Map(), moved: 0, multi: false, last: null });
    this.color = { INK: css('ink'), HOT: css('hot'), o: css('o'), CN: css('CN'), RU: css('RU'), IR: css('IR'), KP: css('KP') };
    this.still = matchMedia('(prefers-reduced-motion:reduce)').matches;
    for (const n of M.dots) n.r = n.t === 'g' ? 4 + Math.sqrt(M.near[n.id].length) * .75 : 3 + Math.sqrt(M.near[n.id].length) * 1.05;
    this.listen();
    new ResizeObserver(() => this.size()).observe(cv.parentElement);
  }
  size() {
    const w0 = this.W, p = Math.min(devicePixelRatio || 1, 2), b = this.cv.parentElement;
    this.W = b.clientWidth; this.H = b.clientHeight; this.cv.width = this.W * p; this.cv.height = this.H * p;
    if (Math.abs(this.W - w0) > 40) this.fit(this.lit, true); else this.draw();
  }
  col(n) { return n.t === 'c' ? this.color.HOT : n.t === 's' ? this.color.INK : this.color[n.cc] || this.color.o; }
  X(n) { return (n.x - this.V.x) * this.V.k + this.W / 2; }
  Y(n) { return (n.y - this.V.y) * this.V.k + this.H / 2; }
  light(main, lit) { this.main = main; this.lit = lit; if (this.W) this.fit(lit); }
  paint() { this.raf ||= requestAnimationFrame(() => this.draw()); }

  draw() {
    this.raf = 0;
    const { x, W, H, V, lit, main, M } = this, N = M.nodes, p = Math.min(devicePixelRatio || 1, 2), z = Math.max(.5, Math.min(1.7, V.k * 2.4));
    const line = (a, b) => { x.moveTo(this.X(N[a]), this.Y(N[a])); x.lineTo(this.X(N[b]), this.Y(N[b])); };
    x.setTransform(p, 0, 0, p, 0, 0); x.clearRect(0, 0, W, H);
    x.lineWidth = .6; x.strokeStyle = '#8d8883'; x.globalAlpha = lit ? .07 : .22; x.beginPath();
    for (const [a, b] of M.edges) if (!(lit && lit.has(a) && lit.has(b))) line(a, b);
    x.stroke();
    if (lit) {
      x.lineWidth = 1.1; x.globalAlpha = main.size > 8 ? .4 : .75;
      for (const [a, b] of M.edges) if (lit.has(a) && lit.has(b) && (main.has(a) || main.has(b))) { x.strokeStyle = this.col(N[a]); x.beginPath(); line(a, b); x.stroke(); }
    }
    for (const n of M.dots) if (!lit || !lit.has(n.id)) { x.globalAlpha = lit ? .2 : .95; this.dot(n, z); }
    x.globalAlpha = 1;
    if (lit) for (const n of M.dots) if (lit.has(n.id)) this.dot(n, z);
    if (main.size === 1) { const n = N[[...main][0]]; if (n.x != null) { x.strokeStyle = this.color.INK; x.lineWidth = 1.5; x.beginPath(); x.arc(this.X(n), this.Y(n), n.r * z + 5, 0, 7); x.stroke(); } }
    this.labels(z);
  }
  dot(n, z) {
    const { x } = this, a = this.X(n), b = this.Y(n), r = n.r * z; if (a < -30 || b < -30 || a > this.W + 30 || b > this.H + 30) return;
    x.fillStyle = x.strokeStyle = this.col(n); x.beginPath();
    if (n.t === 'g') x.arc(a, b, r, 0, 7);
    else if (n.t === 's') x.rect(a - r * .85, b - r * .85, r * 1.7, r * 1.7);
    else { x.moveTo(a, b - r * 1.2); x.lineTo(a + r * 1.2, b); x.lineTo(a, b + r * 1.2); x.lineTo(a - r * 1.2, b); x.closePath(); }
    if (n.t === 's' && !n.virus) { const g = x.globalAlpha; x.fillStyle = '#000'; x.globalAlpha = 1; x.fill(); x.globalAlpha = g; x.lineWidth = 1.4; x.stroke(); } else x.fill();
  }
  labels(z) {
    const { x, W, H, lit, main, M } = this, box = [], max = lit ? 60 : this.V.k > .7 ? 80 : 12; let c = 0;
    x.font = '500 13px "Hiragino Sans","Noto Sans JP","Noto Sans CJK JP",sans-serif'; x.textBaseline = 'middle'; x.lineJoin = 'round';
    for (const n of (lit ? M.dots.filter((d) => lit.has(d.id)) : [...M.dots]).sort((a, b) => main.has(b.id) - main.has(a.id) || b.r - a.r)) {
      if (c >= max) break;
      const a = this.X(n), b = this.Y(n); if (a < 0 || b < 0 || a > W || b > H) continue;
      const w = x.measureText(n.name).width; let l = a + n.r * z + 5; if (l + w > W - 4) l = a - n.r * z - 5 - w;
      const q = [l - 3, b - 9, l + w + 3, b + 9];
      if (l < 2 || b > H - 46 || box.some((o) => q[0] < o[2] && q[2] > o[0] && q[1] < o[3] && q[3] > o[1])) continue;
      box.push(q); c++; x.lineWidth = 4; x.strokeStyle = '#000'; x.strokeText(n.name, l, b); x.fillStyle = lit && !main.has(n.id) ? '#cfcac4' : this.color.INK; x.fillText(n.name, l, b);
    }
  }
  go(t, now) {
    cancelAnimationFrame(this.an); if (this.still || now) { this.V = t; this.paint(); return; }
    const f = { ...this.V }, t0 = performance.now(), step = (n) => {
      const u = Math.max(0, Math.min(1, (n - t0) / 420)), e = 1 - (1 - u) ** 3;
      this.V = { x: f.x + (t.x - f.x) * e, y: f.y + (t.y - f.y) * e, k: f.k * (t.k / f.k) ** e }; this.draw(); if (u < 1) this.an = requestAnimationFrame(step);
    };
    this.an = requestAnimationFrame(step);
  }
  fit(ids, now) {
    const P = (ids ? [...ids].map((i) => this.M.nodes[i]) : this.M.dots).filter((n) => n.x != null); if (!P.length) { this.paint(); return; }
    const q = (k, f) => { const s = P.map((n) => n[k]).sort((a, b) => a - b); return s[Math.round(f * (s.length - 1))]; }, c = P.length > 60 ? .02 : 0;
    const a = q('x', c), b = q('x', 1 - c), d = q('y', c), e = q('y', 1 - c), k = Math.min(1.5, Math.max(60, this.W - 110) / Math.max(b - a, 60), Math.max(60, this.H - 90) / Math.max(e - d, 60));
    this.go({ x: (a + b) / 2, y: (d + e) / 2 + 8 / k, k }, now);
  }
  zoom(a, b, f) {
    const V = this.V, k = Math.max(.06, Math.min(4, V.k * f));
    V.x += (a - this.W / 2) * (1 / V.k - 1 / k); V.y += (b - this.H / 2) * (1 / V.k - 1 / k); V.k = k; this.paint();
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
        if (!this.multi) { this.V.x -= (p[0] - o[0]) / this.V.k; this.V.y -= (p[1] - o[1]) / this.V.k; this.paint(); }
      } else if (pt.size === 2 && this.last) {
        const q = pinch(); this.V.x -= (q.x - this.last.x) / this.V.k; this.V.y -= (q.y - this.last.y) / this.V.k;
        if (this.last.d > 0) this.zoom(q.x, q.y, q.d / this.last.d); this.last = q;
      }
    });
    const up = (e) => {
      const p = pt.get(e.pointerId); if (!p) return; const one = pt.size === 1; pt.delete(e.pointerId); this.last = pt.size === 2 ? pinch() : null;
      if (one && !this.multi && this.moved < 8 && e.type === 'pointerup') { const n = this.hit(...p); if (n) this.pick(n.id); }
    };
    cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
    cv.addEventListener('wheel', (e) => { if (this.paged() && !e.ctrlKey) return; e.preventDefault(); this.zoom(...at(e), Math.exp(-e.deltaY * .0015)); }, { passive: false });
  }
}
