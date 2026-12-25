// 日本の近くを中心に斜めに倒した世界の地図。攻撃した側の国から標的の国へ、事件 1 件を 1 本の線で描く。
import { CENTER, COAST, DOTS } from './world.mjs';
import { HOME, PLACE } from './places.mjs';

const RAD = Math.PI / 180, FAR = 118, calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const mix = (h, a) => `rgba(${[1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)).join(',')},${a})`;
/** 緯度と経度 → 中心からの距離と方位をそのまま保つ平面（度） */
export function plane([lat, lon]) {
  const a = CENTER[0] * RAD, b = lat * RAD, d = (lon - CENTER[1]) * RAD, c = Math.acos(Math.max(-1, Math.min(1, Math.sin(a) * Math.sin(b) + Math.cos(a) * Math.cos(b) * Math.cos(d)))) / RAD;
  const t = Math.atan2(Math.sin(d) * Math.cos(b), Math.cos(a) * Math.sin(b) - Math.sin(a) * Math.cos(b) * Math.cos(d)); return [c * Math.sin(t), c * Math.cos(t)];
}
/** 平面を回して奥へ倒す。at(x, y, 高さ) → [画面の x, y] */
export function camera({ rot = 0, zoom = 1 }, W, H) {
  const wide = W / H > 1.05, s = (wide ? Math.min(W / 150, H / 88) : W / 143) * zoom, D = 175, T = (wide ? 42 : 31) * RAD, sT = Math.sin(T), cT = Math.cos(T), r = rot * RAD, c = Math.cos(r), n = Math.sin(r), cy = H * (wide ? .75 : .765);
  return (x, y, h = 0) => { const u = x * c - y * n, v = x * n + y * c, z = D + v * sT - h * cT; if (z < 40) return null; const f = s * D / z; return [W / 2 + f * u, cy - f * (v * cT + h * sT)]; };
}
/** 事件 → 線。攻撃した側か標的の位置が決められない事件は、線なし */
export function trails(events) {
  const spot = {}, out = []; const at = (k, p) => (spot[k] ||= plane(p));
  for (const e of events) {
    let seed = 7; for (const ch of e.id) seed = (seed * 31 + ch.charCodeAt(0)) % 9973; const cc = [...new Set(e.who.map((g) => g.cc))].find((k) => HOME[k]); if (!cc) continue;
    e.to.forEach((t, i) => { if (!PLACE[t]) return; const a = at(cc, HOME[cc]), b = at(t, PLACE[t]), d = Math.hypot(b[0] - a[0], b[1] - a[1]); if (Math.hypot(...b) > FAR) return; const q = ((seed + i * 37) % 101) / 101; out.push({ e, cc, to: t, a, b, h: 6 + d * (.26 + q * .3), k: (((seed * 7 + i * 53) % 97) / 97 - .5) * (3 + d * .16) }); });
  }
  return out;
}
const along = (o, u) => { const dx = o.b[0] - o.a[0], dy = o.b[1] - o.a[1], d = Math.hypot(dx, dy) || 1, w = Math.sin(Math.PI * u) * o.k, h = 4 * u * (1 - u) * o.h; return [o.a[0] + dx * u - dy / d * w, o.a[1] + dy * u + dx / d * w, h]; };

export class Atlas {
  constructor(cv, onSelect) {
    this.cv = cv; this.g = cv.getContext('2d'); this.back = document.createElement('canvas'); this.over = document.createElement('canvas'); this.view = { rot: 0, zoom: 1 }; this.lines = []; this.sel = null; this.raf = 0; this.seen = false; this.onSelect = onSelect;
    const css = getComputedStyle(document.documentElement); this.tint = (k) => css.getPropertyValue(`--${k}`).trim() || '#8f8f8f';
    this.ro = new ResizeObserver(() => this.size()); this.ro.observe(cv); this.io = new IntersectionObserver(([x]) => { this.seen = x.isIntersecting; this.go(); }); this.io.observe(cv);
    let p = null;
    cv.addEventListener('pointerdown', (e) => { p = { x: e.clientX, y: e.clientY, r: this.view.rot, m: false }; });
    cv.addEventListener('pointermove', (e) => { if (!p) return; const d = e.clientX - p.x; if (!p.m && Math.abs(d) < 6) return; if (!p.m) { p.m = true; cv.setPointerCapture(e.pointerId); } this.view.rot = p.r - d * .3; this.stale = true; this.go(); });
    cv.addEventListener('pointerup', (e) => { if (p && !p.m) this.pick(e); p = null; }); cv.addEventListener('pointercancel', () => { p = null; });
  }
  stop() { this.ro.disconnect(); this.io.disconnect(); this.dead = true; }
  size() { const r = this.cv.getBoundingClientRect(); if (!r.width) return; this.W = r.width; this.H = r.height; this.D = Math.min(2, devicePixelRatio || 1); for (const c of [this.cv, this.back, this.over]) { c.width = this.W * this.D; c.height = this.H * this.D; } this.stale = true; this.go(); }
  set(events, sel, focus) {
    if (events !== this.src) { this.src = events; this.lines = trails(events); const L = this.lines, n = Math.min(46, L.length); this.shots = Array.from({ length: n }, (_, i) => ({ o: L[Math.floor(i * L.length / n)], p: (i * .618) % 1, v: .16 + (i * .37 % 1) * .12 })); }
    this.sel = sel; this.focus = focus; this.stale = true; this.go();
  }
  move(o) { if (o.home) this.view = { rot: 0, zoom: 1 }; if (o.zoom) this.view.zoom = Math.max(.7, Math.min(4, this.view.zoom * o.zoom)); if (o.rot) this.view.rot += o.rot; this.stale = true; this.go(); }
  go() { if (!this.raf && !this.dead) this.raf = requestAnimationFrame((t) => this.frame(t)); }
  path(c, o, a = 0, b = 1, n = 26) { c.beginPath(); let on = false; for (let i = 0; i <= n; i++) { const q = this.at(...along(o, a + (b - a) * i / n)); if (!q) { on = false; continue; } if (on) c.lineTo(...q); else c.moveTo(...q); on = true; } }

  ground() {
    const c = this.back.getContext('2d'), { W, H, D } = this, at = this.at = camera(this.view, W, H), hot = this.tint('hot'), poly = (f, n) => { c.beginPath(); let on = false; for (let i = 0; i <= n; i++) { const q = at(...f(i)); if (!q) { on = false; continue; } if (on) c.lineTo(...q); else c.moveTo(...q); on = true; } c.stroke(); };
    c.setTransform(D, 0, 0, D, 0, 0); c.clearRect(0, 0, W, H);
    // 地面：中心からの距離の輪と、方位の線
    c.lineWidth = .7; c.strokeStyle = mix(hot, .15); for (let r = 20; r <= FAR; r += 20) poly((i) => [r * Math.sin(i * 5 * RAD), r * Math.cos(i * 5 * RAD)], 72);
    c.strokeStyle = mix(hot, .09); for (let a = 0; a < 360; a += 15) poly((i) => { const r = 6 + i * 14; return [r * Math.sin(a * RAD), r * Math.cos(a * RAD)]; }, 8);
    // 陸の点。名指しされた国の陸は、その国の色
    const land = ['', 'CN', 'RU', 'KP', 'IR', 'US', 'JP'], live = new Set(this.lines.map((o) => o.cc)); live.add('JP');
    for (let i = 0; i < DOTS.length; i += 3) { const q = at(DOTS[i] / 100, DOTS[i + 1] / 100); if (!q || q[0] < 0 || q[0] > W || q[1] < 0 || q[1] > H) continue; const k = land[DOTS[i + 2]], on = live.has(k); c.fillStyle = on ? mix(this.tint(k), .62) : 'rgba(255,255,255,.17)'; c.fillRect(q[0] - .7, q[1] - .7, 1.5, 1.5); }
    // 海岸線：薄く太い線を重ねた光と、細い線
    c.lineJoin = 'round'; c.beginPath(); for (const l of COAST) { let on = false; for (let i = 0; i < l.length; i += 2) { const q = at(l[i], l[i + 1]); if (!q) { on = false; continue; } if (on) c.lineTo(...q); else c.moveTo(...q); on = true; } }
    for (const [w, a] of [[5, .07], [2.4, .12]]) { c.lineWidth = w; c.strokeStyle = mix(hot, a); c.stroke(); } c.lineWidth = .8; c.strokeStyle = 'rgba(205,244,250,.72)'; c.stroke();
    // 事件の線
    c.globalCompositeOperation = 'lighter'; const n = this.lines.length, a = Math.max(.15, Math.min(.62, 30 / Math.max(1, n))); c.lineWidth = n > 200 ? .8 : 1.1;
    for (const o of this.lines) { c.strokeStyle = mix(this.tint(COLORED[o.cc] ? o.cc : 'o'), a); this.path(c, o); c.stroke(); }
    c.globalCompositeOperation = 'source-over'; const o = this.over.getContext('2d'); o.setTransform(D, 0, 0, D, 0, 0); o.clearRect(0, 0, W, H); this.names(o);
  }
  names(c) {
    const { at, W, H } = this, from = {}, to = {}; for (const e of this.src) { for (const k of new Set(e.who.map((g) => g.cc))) if (HOME[k]) (from[k] ||= new Set()).add(e.id); for (const t of e.to) if (PLACE[t]) (to[t] ||= new Set()).add(e.id); }
    const F = Object.entries(from).map(([k, s]) => ({ k, name: NAMES[k], p: plane(HOME[k]), n: s.size, src: true })).filter((o) => COLORED[o.k]).sort((a, b) => b.n - a.n), has = new Set(F.map((o) => o.name));
    const T = Object.entries(to).filter(([k]) => !has.has(k)).map(([k, s]) => ({ k: k === '日本' ? 'JP' : 'w', name: k, p: plane(PLACE[k]), n: s.size })).sort((a, b) => (b.name === '日本') - (a.name === '日本') || b.n - a.n).slice(0, W > 600 ? 14 : 8);
    const used = [[0, 0, 200, 50], [W - 160, H - 66, W, H]], font = '"Hiragino Sans","Noto Sans JP","Noto Sans CJK JP",sans-serif'; c.textBaseline = 'middle';
    const all = [...F, ...T].map((o) => ({ ...o, q: at(...o.p) })).filter(({ q }) => q && q[0] > 4 && q[0] < W - 4 && q[1] > 4 && q[1] < H - 4), marks = [];
    for (const o of all) if (o.src || !marks.some((m) => Math.hypot(m.q[0] - o.q[0], m.q[1] - o.q[1]) < 9)) { marks.push(o); used.push([o.q[0] - 6, o.q[1] - 6, o.q[0] + 6, o.q[1] + 6]); }
    for (const o of marks) {
      const q = o.q; const col = this.tint(o.k), z = o.src ? 14 : 13;
      c.fillStyle = col; c.strokeStyle = '#000'; c.lineWidth = 3; c.beginPath(); if (o.src) { c.moveTo(q[0], q[1] - 6); c.lineTo(q[0] + 6, q[1]); c.lineTo(q[0], q[1] + 6); c.lineTo(q[0] - 6, q[1]); c.closePath(); c.stroke(); c.fill(); } else { c.arc(q[0], q[1], 3.2, 0, 7); c.stroke(); c.lineWidth = 1.6; c.strokeStyle = col; c.fillStyle = '#000'; c.fill(); c.stroke(); }
      c.font = `${o.src ? 700 : 500} ${z}px ${font}`; const w1 = c.measureText(o.name).width; c.font = `600 ${z + 3}px Rajdhani,${font}`; const w = w1 + 5 + c.measureText(String(o.n)).width, h = z + 5;
      const spots = [[11, 0], [-11 - w, 0], [-w / 2, 19], [-w / 2, -19], [16, 22], [-16 - w, 22], [16, -22], [-16 - w, -22], [26, 42], [-26 - w, 42], [-w / 2, 46], [24, -44], [-24 - w, -44], [-w / 2, -46]], hit = (b) => b[0] < 2 || b[2] > W - 2 || b[1] < 2 || b[3] > H - 2 || used.some((u) => b[0] < u[2] && b[2] > u[0] && b[1] < u[3] && b[3] > u[1]);
      for (const [i, [dx, dy]] of spots.entries()) {
        const x = q[0] + dx, y = q[1] + dy, b = [x - 2, y - h / 2, x + w + 2, y + h / 2]; if (hit(b)) continue; used.push(b);
        if (i > 3) { c.strokeStyle = mix(col, .7); c.lineWidth = .8; c.beginPath(); c.moveTo(q[0] + Math.sign(dx) * 4 * (i !== 10 && i !== 13), q[1] + Math.sign(dy) * 4); c.lineTo(i === 10 || i === 13 ? q[0] : dx > 0 ? x - 1 : x + w + 1, i === 10 ? y - h / 2 : i === 13 ? y + h / 2 : y); c.stroke(); }
        c.lineJoin = 'round'; c.lineWidth = 4; c.strokeStyle = 'rgba(0,0,0,.85)'; c.font = `${o.src ? 700 : 500} ${z}px ${font}`; c.strokeText(o.name, x, y); c.fillStyle = o.src || o.k === 'JP' ? col : '#f2f2f2'; c.fillText(o.name, x, y);
        c.font = `600 ${z + 3}px Rajdhani,${font}`; c.strokeText(o.n, x + w1 + 5, y); c.fillStyle = '#fff'; c.fillText(o.n, x + w1 + 5, y); break;
      }
    }
  }
  frame(t) {
    this.raf = 0; if (this.dead || !this.W) return; if (!this.cv.isConnected) return this.stop(); if (this.stale) { this.ground(); this.stale = false; }
    const c = this.g, { W, H, D, at } = this, still = calm(); c.setTransform(1, 0, 0, 1, 0, 0); c.clearRect(0, 0, this.cv.width, this.cv.height); c.drawImage(this.back, 0, 0); c.setTransform(D, 0, 0, D, 0, 0); c.globalCompositeOperation = 'lighter'; c.lineCap = 'round';
    if (!still) for (const s of this.shots || []) {
      const p = (s.p + t / 1000 * s.v) % 1.25, u = Math.min(1, p), col = this.tint(COLORED[s.o.cc] ? s.o.cc : 'o');
      if (p < 1) { c.strokeStyle = mix(col, .95); c.lineWidth = 1.7; this.path(c, s.o, Math.max(0, u - .13), u, 7); c.stroke(); const q = at(...along(s.o, u)); if (q) { c.fillStyle = '#fff'; c.beginPath(); c.arc(...q, 1.5, 0, 7); c.fill(); } }
      else { const q = at(...s.o.b), k = (p - 1) / .25; if (q) { c.strokeStyle = mix(col, .8 * (1 - k)); c.lineWidth = 1.2; c.beginPath(); c.ellipse(...q, 3 + k * 13, (3 + k * 13) * .62, 0, 0, 7); c.stroke(); } }
    }
    for (const o of this.lines) if (o.e === this.sel) {
      const col = this.tint(COLORED[o.cc] ? o.cc : 'o'), u = still ? 1 : (t / 1900) % 1.3; for (const [w, a] of [[6, .2], [2.8, .8]]) { c.strokeStyle = mix(col, a); c.lineWidth = w; this.path(c, o); c.stroke(); } c.strokeStyle = 'rgba(255,255,255,.95)'; c.lineWidth = 1.2; this.path(c, o); c.stroke();
      const q = at(...along(o, Math.min(1, u))), z = at(...o.b); if (q && u < 1) { c.fillStyle = '#fff'; c.beginPath(); c.arc(...q, 3.4, 0, 7); c.fill(); } if (z) { c.strokeStyle = '#fff'; c.lineWidth = 1.4; c.beginPath(); c.ellipse(...z, 11, 7, 0, 0, 7); c.stroke(); }
    }
    c.globalCompositeOperation = 'source-over'; c.drawImage(this.over, 0, 0, W, H); if (this.seen && !still) this.go();
  }
  pick(e) {
    const r = this.cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top; let best = 18, hit = null;
    for (const o of this.lines) for (let i = 1; i < 20; i++) { const q = this.at(...along(o, i / 20)); if (!q) continue; const d = Math.hypot(q[0] - x, q[1] - y); if (d < best) { best = d; hit = o.e; } }
    if (hit) this.onSelect(hit);
  }
}
const COLORED = { CN: 1, RU: 1, KP: 1, IR: 1, US: 1 }, NAMES = { CN: '中国', RU: 'ロシア', KP: '北朝鮮', IR: 'イラン', US: '米国' };
