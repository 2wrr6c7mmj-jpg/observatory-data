// 斜めに倒した作戦図ふうの地図（canvas）。指・マウスで動かす
import { makeProjection, arcPoints, dest, km } from './geo.mjs';
import { launchGeom, drawable, v } from './data.mjs';

const PINK = '#ff3f8e', WHITE = '#ffffff';
const MONO = '"IBM Plex Mono", ui-monospace, monospace';
const SANS = 'system-ui, sans-serif';
const RAMP = ['#3dff8a', '#b6ff3d', '#ffe23d', '#ffa13d', '#ff4d3d'];
export const DEFAULT_VIEW = Object.freeze({ lon: 131.5, lat: 38.9, tilt: 56, rot: 0, zoom: 1.12 });
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));

// 落下の密度：0.5 度の格子ごとに、半径 140 km の落下点の数と飛来の方位の平均
export function impactField(geoms) {
  const out = [];
  for (let lat = 33; lat <= 46; lat += 0.5) for (let lon = 124; lon <= 142; lon += 0.5) {
    let n = 0, sx = 0, sy = 0;
    for (const g of geoms) {
      if (Math.abs(g.lat1 - lat) > 1.4 || km(lat, lon, g.lat1, g.lon1) >= 140) continue;
      n++; sx += Math.sin(g.bearing * Math.PI / 180); sy += Math.cos(g.bearing * Math.PI / 180);
    }
    if (!n) continue;
    const b = Math.atan2(sx, sy) * 180 / Math.PI;
    const [la2, lo2] = dest(lat, lon, b, 9 + 2.5 * Math.min(n, 8));
    out.push({ lat, lon, la2, lo2, c: RAMP[Math.min(RAMP.length - 1, Math.floor(Math.log2(n + 1)))] });
  }
  return out;
}

export class MissileMap {
  constructor(canvas, geo, { onSelect } = {}) {
    this.cv = canvas; this.ctx = canvas.getContext('2d');
    this.land = geo.land.rings; this.sites = geo.sites; this.bases = geo.bases;
    this.view = { ...DEFAULT_VIEW };
    this.onSelect = onSelect || (() => {});
    this.items = []; this.sel = null; this.filter = null; this.field = []; this.siteMarks = [];
    this.hits = []; this.base = document.createElement('canvas'); this.baseKey = '';
    this.pointers = new Map(); this.raf = 0;
    this.bind();
    new ResizeObserver(() => this.draw()).observe(canvas);
  }

  setData(filtered, sel, filter) {
    this.filter = filter;
    this.items = filtered.map((l) => ({ l, g: launchGeom(l) })).filter((x) => x.g && drawable(x.l, filter));
    const changed = sel?.id !== this.sel?.l.id;
    this.sel = sel ? { l: sel, g: launchGeom(sel) } : null;
    if (changed) this.fitSelection();
    this.field = impactField(this.items.map((x) => x.g));
    const cnt = {};
    for (const l of filtered) if (l.site?.key) cnt[l.site.key] = (cnt[l.site.key] || 0) + 1;
    this.siteMarks = this.sites.filter((s) => !s.parent && cnt[s.key] >= 5).map((s) => ({ ...s, n: cnt[s.key] }))
      .sort((a, b) => b.n - a.n).slice(0, 10);
    this.draw();
  }

  draw() { if (!this.raf) this.raf = requestAnimationFrame(() => { this.raf = 0; this.render(); }); }

  proj() {
    const W = this.cv.clientWidth, H = this.cv.clientHeight;
    return makeProjection(this.view, W, H);
  }

  // 選んだ発の発射地点・頂点・落下点が画面から外れていれば、間に寄せて引く
  fitSelection() {
    const g = this.sel?.g, W = this.cv.clientWidth, H = this.cv.clientHeight;
    if (!g || !W || !H) return;
    const inside = () => {
      const p = this.proj(), mid = arcPoints(g, 2)[1];
      return [p.pt(g.lon0, g.lat0), p.pt(g.lon1, g.lat1), p.pt(mid.lon, mid.lat, mid.h)].every((q) => q && q[0] > 20 && q[0] < W - 20 && q[1] > 30 && q[1] < H - 20);
    };
    if (inside()) return;
    const keep = this.view; this.view = { ...DEFAULT_VIEW, rot: keep.rot };
    if (inside()) return;
    this.view.lon = clamp((g.lon0 + g.lon1) / 2, 108, 176);
    this.view.lat = clamp((g.lat0 + g.lat1) / 2 - 1, 20, 58);
    for (let i = 0; i < 20 && !inside() && this.view.zoom > 0.3; i++) this.view.zoom = Math.max(0.3, this.view.zoom * 0.85);
  }

  resetView() { this.view = { ...DEFAULT_VIEW }; this.draw(); }
  zoomBy(k, X, Y) {
    const p = this.proj(), at = X == null ? null : p.unproject(X, Y);
    this.view.zoom = clamp(this.view.zoom * k, 0.3, 6);
    if (at) { const q = this.proj().unproject(X, Y); if (q) { this.view.lon += at[0] - q[0]; this.view.lat = clamp(this.view.lat + at[1] - q[1], 20, 58); } }
    this.draw();
  }
  rotateBy(d) { this.view.rot = ((this.view.rot + d + 540) % 360) - 180; this.draw(); }
  tiltBy(d) { this.view.tilt = clamp(this.view.tilt + d, 0, 72); this.draw(); }
  cycleTilt() { const t = this.view.tilt; this.view.tilt = t > 45 ? 30 : t > 15 ? 0 : DEFAULT_VIEW.tilt; this.draw(); }
  panBy(dx, dy) {
    const p = this.proj(), W = p.W, H = p.H, a = p.unproject(W / 2, H * 0.6), b = p.unproject(W / 2 - dx, H * 0.6 - dy);
    if (a && b) { this.view.lon = clamp(this.view.lon + b[0] - a[0], 108, 176); this.view.lat = clamp(this.view.lat + b[1] - a[1], 20, 58); }
    this.draw();
  }

  bind() {
    const cv = this.cv;
    cv.addEventListener('contextmenu', (e) => e.preventDefault());
    cv.addEventListener('wheel', (e) => {
      e.preventDefault();
      const r = cv.getBoundingClientRect();
      this.zoomBy(Math.exp(-e.deltaY * 0.0015), e.clientX - r.left, e.clientY - r.top);
    }, { passive: false });
    cv.addEventListener('pointerdown', (e) => {
      try { cv.setPointerCapture(e.pointerId); } catch { /* 合成の事象では捕まえられない */ }
      const r = cv.getBoundingClientRect();
      const p = { x: e.clientX - r.left, y: e.clientY - r.top, x0: e.clientX - r.left, y0: e.clientY - r.top, mode: (e.button === 2 || e.ctrlKey || e.shiftKey) ? 'orbit' : 'pan' };
      this.pointers.set(e.pointerId, p);
      this.moved = 0;
      if (this.pointers.size === 2) this.pinch = this.pinchState();
    });
    cv.addEventListener('pointermove', (e) => {
      const p = this.pointers.get(e.pointerId); if (!p) return;
      const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
      const dx = x - p.x, dy = y - p.y; p.x = x; p.y = y;
      this.moved += Math.abs(dx) + Math.abs(dy);
      if (this.pointers.size === 1) {
        if (p.mode === 'orbit') { this.view.rot = ((this.view.rot + dx * 0.3 + 540) % 360) - 180; this.view.tilt = clamp(this.view.tilt - dy * 0.25, 0, 72); this.draw(); }
        else this.panBy(dx, dy);
      } else if (this.pointers.size === 2 && this.pinch) {
        const s = this.pinchState(), o = this.pinch;
        this.view.zoom = clamp(this.view.zoom * s.d / o.d, 0.3, 6);
        let da = (s.a - o.a) * 180 / Math.PI; if (da > 180) da -= 360; if (da < -180) da += 360;
        this.view.rot = ((this.view.rot + da + 540) % 360) - 180;
        this.view.tilt = clamp(this.view.tilt - (s.my - o.my) * 0.25, 0, 72);
        this.pinch = s; this.draw();
      }
    });
    const up = (e) => {
      const p = this.pointers.get(e.pointerId); if (!p) return;
      const single = this.pointers.size === 1;
      this.pointers.delete(e.pointerId);
      if (this.pointers.size < 2) this.pinch = null;
      if (single && this.moved < 6 && e.type === 'pointerup') this.pick(p.x, p.y, e.pointerType === 'touch' ? 22 : 12);
    };
    cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
    cv.addEventListener('keydown', (e) => {
      const k = e.key, step = 40;
      const acts = { ArrowLeft: () => this.panBy(step, 0), ArrowRight: () => this.panBy(-step, 0), ArrowUp: () => this.panBy(0, step), ArrowDown: () => this.panBy(0, -step),
        '+': () => this.zoomBy(1.25), '=': () => this.zoomBy(1.25), '-': () => this.zoomBy(0.8), '[': () => this.rotateBy(-10), ']': () => this.rotateBy(10) };
      if (acts[k]) { e.preventDefault(); acts[k](); }
    });
  }
  pinchState() {
    const [a, b] = [...this.pointers.values()];
    return { d: Math.hypot(b.x - a.x, b.y - a.y) || 1, a: Math.atan2(b.y - a.y, b.x - a.x), my: (a.y + b.y) / 2 };
  }

  pick(x, y, tol) {
    let best = null, bd = tol;
    for (const h of this.hits) {
      const pts = h.pts;
      for (let i = 1; i < pts.length; i++) {
        const d = segDist(x, y, pts[i - 1], pts[i]);
        if (d < bd) { bd = d; best = h.l; }
      }
    }
    if (best) this.onSelect(best);
  }

  // 地図の下地（陸・海・格子・落下の密度）。視点か大きさが変わったときだけ描き直す
  renderBase(p, W, H, dpr) {
    const key = JSON.stringify([this.view, W, H, dpr, this.field.length, this.fieldKey]);
    if (key === this.baseKey) return;
    this.baseKey = key;
    const b = this.base; b.width = W * dpr; b.height = H * dpr;
    const c = b.getContext('2d'); c.setTransform(dpr, 0, 0, dpr, 0, 0);
    const bg = c.createRadialGradient(W * 0.55, H * 0.45, 0, W * 0.55, H * 0.45, Math.max(W, H) * 0.8);
    bg.addColorStop(0, '#061724'); bg.addColorStop(0.6, '#03080e'); bg.addColorStop(1, '#000');
    c.fillStyle = bg; c.fillRect(0, 0, W, H);
    for (const [x, y, r, a] of [[0, H * 0.75, Math.max(W, H) * 0.6, 0.28], [W, 0, Math.max(W, H) * 0.5, 0.16]]) {
      const g = c.createRadialGradient(x, y, 0, x, y, r);
      g.addColorStop(0, `rgba(255,31,90,${a})`); g.addColorStop(1, 'rgba(255,31,90,0)');
      c.fillStyle = g; c.fillRect(0, 0, W, H);
    }
    const line = (pts) => { let pen = false; for (const q of pts) { if (!q || q[0] < -2000 || q[0] > W + 2000 || q[1] < -2000 || q[1] > H + 2000) { pen = false; continue; } if (pen) c.lineTo(q[0], q[1]); else c.moveTo(q[0], q[1]); pen = true; } };
    // 海の斜めの縞
    c.beginPath();
    for (let k = -30; k <= 40; k += 0.22) { const ps = []; for (let lat = 22; lat <= 56; lat += 0.5) ps.push(p.pt(118 + k + (lat - 28) * 0.55, lat)); line(ps); }
    c.strokeStyle = 'rgba(26,168,255,0.30)'; c.lineWidth = 1; c.stroke();
    // 陸の面（縞を隠す）
    const landPath = new Path2D();
    for (const r of this.land) {
      let first = true, ok = true; const sub = new Path2D();
      for (let i = 0; i < r.length; i += 2) { const q = p.pt(r[i], r[i + 1]); if (!q) { ok = false; break; } if (first) { sub.moveTo(q[0], q[1]); first = false; } else sub.lineTo(q[0], q[1]); }
      if (ok) { sub.closePath(); landPath.addPath(sub); }
    }
    c.fillStyle = '#02070c'; c.fill(landPath);
    // 陸の点の群れ
    c.save(); c.clip(landPath);
    c.fillStyle = 'rgba(207,227,234,0.36)';
    const stp = 0.13 / Math.min(2, Math.max(0.5, Math.sqrt(this.view.zoom)));
    let la0 = 22, la1 = 58, lo0 = 108, lo1 = 165;
    const corners = [[0, 0], [W, 0], [0, H], [W, H], [W / 2, 0], [0, H / 2], [W, H / 2], [W / 2, H]].map(([x, y]) => p.unproject(x, y));
    if (corners.every(Boolean)) {
      lo0 = Math.max(lo0, Math.min(...corners.map((q) => q[0])) - 0.5); lo1 = Math.min(lo1, Math.max(...corners.map((q) => q[0])) + 0.5);
      la0 = Math.max(la0, Math.min(...corners.map((q) => q[1])) - 0.5); la1 = Math.min(la1, Math.max(...corners.map((q) => q[1])) + 0.5);
    } else { const bot = corners.filter(Boolean); if (bot.length) la0 = Math.max(la0, Math.min(...bot.map((q) => q[1])) - 0.5); }
    la0 = Math.floor(la0 / stp) * stp; lo0 = Math.floor(lo0 / stp) * stp;
    for (let lat = la0; lat <= la1; lat += stp) for (let lon = lo0; lon <= lo1; lon += stp) {
      const j = ((lat * 977 + lon * 131) % 1 + 1) % 1;
      const q = p.pt(lon + j * stp * 0.7, lat + ((j * 7) % 1) * stp * 0.7);
      if (q && q[0] >= 0 && q[0] <= W && q[1] >= 0 && q[1] <= H) c.fillRect(q[0], q[1], 1.1, 1.1);
    }
    c.restore();
    // 海岸線（枠で切った辺は描かない）
    c.beginPath();
    for (const r of this.land) {
      const n = r.length / 2;
      for (let i = 0; i < n; i++) {
        const j = (i + 1) % n, x1 = r[2 * i], y1 = r[2 * i + 1], x2 = r[2 * j], y2 = r[2 * j + 1];
        if ((x1 === x2 && (x1 === 105 || x1 === 165)) || (y1 === y2 && (y1 === 18 || y1 === 60))) continue;
        const a = p.pt(x1, y1), bq = p.pt(x2, y2); if (!a || !bq) continue;
        c.moveTo(a[0], a[1]); c.lineTo(bq[0], bq[1]);
      }
    }
    c.strokeStyle = 'rgba(232,244,247,0.85)'; c.lineWidth = 1; c.shadowColor = 'rgba(200,240,255,0.8)'; c.shadowBlur = 4; c.stroke(); c.shadowBlur = 0;
    // 格子と目盛り
    c.beginPath();
    for (let lon = 110; lon <= 180; lon += 2) { const ps = []; for (let lat = 22; lat <= 56; lat += 0.5) ps.push(p.pt(lon, lat)); line(ps); }
    for (let lat = 22; lat <= 56; lat += 2) { const ps = []; for (let lon = 108; lon <= 180; lon += 0.5) ps.push(p.pt(lon, lat)); line(ps); }
    c.strokeStyle = 'rgba(191,233,255,0.14)'; c.lineWidth = 0.8; c.stroke();
    c.beginPath(); const e1 = []; for (let lon = 110; lon <= 180; lon += 0.5) e1.push(p.pt(lon, 30)); line(e1);
    c.font = `11px ${MONO}`; c.fillStyle = 'rgba(223,246,255,0.8)'; c.textAlign = 'center';
    for (let lon = 110; lon <= 180; lon += 0.5) {
      const a = p.pt(lon, 30), bq = p.pt(lon, lon % 2 === 0 ? 30.35 : 30.15);
      if (a && bq) { c.moveTo(a[0], a[1]); c.lineTo(bq[0], bq[1]); }
      if (lon % 4 === 0) { const t = p.pt(lon, 29.5); if (t && t[0] > 0 && t[0] < W) c.fillText(`${lon}°E`, t[0], t[1]); }
    }
    c.strokeStyle = 'rgba(223,246,255,0.6)'; c.stroke();
    // 落下の密度
    c.save(); c.lineWidth = 1.2; c.globalAlpha = 0.8;
    for (const f of this.field) {
      const a = p.pt(f.lon, f.lat), bq = p.pt(f.lo2, f.la2); if (!a || !bq) continue;
      c.beginPath(); c.moveTo(a[0], a[1]); c.lineTo(bq[0], bq[1]); c.strokeStyle = f.c; c.stroke();
    }
    c.restore();
  }

  render() {
    const cv = this.cv, W = cv.clientWidth, H = cv.clientHeight; if (!W || !H) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
    const c = this.ctx, p = this.proj();
    this.fieldKey = this.field.map((f) => f.c).join('').length + ':' + this.items.length;
    this.renderBase(p, W, H, dpr);
    c.setTransform(1, 0, 0, 1, 0, 0); c.drawImage(this.base, 0, 0);
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    const toScreen = (pts) => pts.map((q) => p.pt(q.lon, q.lat, q.h));
    const stroke = (pts) => { c.beginPath(); let pen = false; for (const q of pts) { if (!q) { pen = false; continue; } if (pen) c.lineTo(q[0], q[1]); else c.moveTo(q[0], q[1]); pen = true; } c.stroke(); };
    // 弧（重なりで光るように加算で描く）
    this.hits = [];
    c.save(); c.globalCompositeOperation = 'lighter'; c.lineWidth = 0.9;
    for (const it of this.items) {
      if (this.sel && it.l.id === this.sel.l.id) continue;
      const s = toScreen(arcPoints(it.g, 32));
      this.hits.push({ l: it.l, pts: s.filter(Boolean) });
      c.setLineDash(it.g.estimated ? [3, 3] : []);
      c.strokeStyle = 'rgba(255,63,142,0.30)'; stroke(s);
    }
    c.restore(); c.setLineDash([]);
    // 発射地点：点線の輪と十字、四角
    c.save(); c.strokeStyle = PINK; c.lineWidth = 1; c.shadowColor = PINK; c.shadowBlur = 6;
    const marks = [];
    for (const s of this.siteMarks) {
      const ring = []; for (let a = 0; a <= 360; a += 8) { const [la, lo] = dest(s.lat, s.lon, a, 60); ring.push(p.pt(lo, la)); }
      c.setLineDash([2, 4]); stroke(ring); c.setLineDash([]);
      const q = p.pt(s.lon, s.lat); if (!q) continue;
      c.fillStyle = PINK; c.fillRect(q[0] - 3, q[1] - 3, 6, 6);
      marks.push({ q, s });
    }
    // 運用基地
    c.strokeStyle = '#ffb020'; c.shadowColor = '#ffb020';
    for (const b of this.bases) { const q = p.pt(b.lon, b.lat); if (!q) continue; c.beginPath(); c.moveTo(q[0], q[1] - 6); c.lineTo(q[0] + 5, q[1] + 3); c.lineTo(q[0] - 5, q[1] + 3); c.closePath(); c.stroke(); }
    c.restore();
    // 発射地の札（左に並べ、引き出し線で結ぶ）
    if (W >= 600) {
      marks.sort((a, b) => a.q[1] - b.q[1]);
      const lx = 28, top = Math.max(60, H * 0.16), wTag = 190;
      c.save(); c.font = `600 12px ${SANS}`;
      marks.forEach((m, i) => {
        const ly = top + i * 24;
        c.strokeStyle = 'rgba(255,63,142,0.5)'; c.lineWidth = 0.8;
        c.beginPath(); c.moveTo(lx + wTag, ly + 4); c.lineTo(m.q[0], m.q[1]); c.stroke();
        c.fillStyle = PINK; c.fillRect(lx, ly + 3, wTag, 2);
        c.fillStyle = '#ff8fbd'; c.textAlign = 'left'; c.fillText(m.s.name, lx, ly);
        c.font = `12px ${MONO}`; c.textAlign = 'right'; c.fillText(`${m.s.n} 発`, lx + wTag, ly); c.font = `600 12px ${SANS}`;
      });
      c.restore();
    }
    // 選んだ発
    if (this.sel && this.sel.g) {
      const g = this.sel.g, est = g.estimated, arc = toScreen(arcPoints(g, 48));
      this.hits.push({ l: this.sel.l, pts: arc.filter(Boolean) });
      const ring = []; for (let a = 0; a <= 360; a += 3) { const [la, lo] = dest(g.lat0, g.lon0, a, g.range); ring.push(p.pt(lo, la)); }
      c.save(); c.strokeStyle = 'rgba(255,255,255,0.5)'; c.setLineDash([5, 5]); c.lineWidth = 1; stroke(ring);
      c.setLineDash(est ? [7, 5] : []);
      c.shadowColor = PINK; c.shadowBlur = 16; c.strokeStyle = 'rgba(255,63,142,0.6)'; c.lineWidth = 5; stroke(arc);
      c.shadowColor = WHITE; c.shadowBlur = 8; c.strokeStyle = WHITE; c.lineWidth = 1.8; stroke(arc);
      c.restore();
      const s0 = p.pt(g.lon0, g.lat0), e0 = p.pt(g.lon1, g.lat1), ap = arc[24];
      c.save(); c.fillStyle = WHITE; c.strokeStyle = WHITE; c.shadowColor = WHITE; c.shadowBlur = 8;
      if (s0) { c.beginPath(); c.arc(s0[0], s0[1], 8, 0, 7); c.lineWidth = 1.5; c.stroke(); }
      const label = (x, y, t, tag) => {
        c.font = `12px ${MONO}`; c.textAlign = 'left'; c.fillText(t, x, y);
        if (tag) { const w = c.measureText(t).width; c.font = `11px ${SANS}`; c.fillStyle = '#ffe23d'; c.fillText(tag, x + w + 6, y); c.fillStyle = WHITE; }
      };
      const lab = (key) => (key ? '推定' : '');
      if (e0) {
        c.beginPath(); c.arc(e0[0], e0[1], 4.5, 0, 7); c.fill();
        const top = Math.max(20, e0[1] - Math.min(180, H * 0.3)); c.lineWidth = 1.2;
        c.beginPath(); c.moveTo(e0[0], e0[1]); c.lineTo(e0[0], top); c.stroke();
        const r = v(this.sel.l.range_km);
        const tx = Math.min(e0[0] + 8, W - 170);
        label(tx, top + 4, `落下 ${r != null ? Math.round(r).toLocaleString('ja-JP') + ' km' : '—'}`, lab(this.sel.l.range_km?.basis === 'provisional'));
      }
      if (ap) {
        const lx = ap[0] + 220 > W ? ap[0] - 200 : ap[0] + 36, ly = Math.max(24, ap[1] - 36);
        c.lineWidth = 1; c.beginPath(); c.moveTo(ap[0], ap[1]); c.lineTo(lx, ly); c.lineTo(lx + 160, ly); c.stroke();
        const a = v(this.sel.l.apogee_km);
        label(lx + 4, ly - 6, `最高高度 ${a != null ? Math.round(a).toLocaleString('ja-JP') + ' km' : '—'}`, lab(this.sel.l.apogee_km?.basis === 'provisional'));
      }
      c.restore();
    }
  }
}

function segDist(x, y, a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1], L = dx * dx + dy * dy;
  const t = L ? Math.max(0, Math.min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / L)) : 0;
  return Math.hypot(x - a[0] - t * dx, y - a[1] - t * dy);
}
