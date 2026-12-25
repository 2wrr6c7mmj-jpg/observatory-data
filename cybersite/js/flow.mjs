// 「誰が、誰を狙ったか」の流れの図。帯の太さは事件の数。名前は HTML、帯と光は canvas に描く。
const ease = (t) => 1 - (1 - t) ** 3, still = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const rgba = (h, a) => `rgba(${[1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)).join(',')},${a})`;

/** 帯の両端。件数を、名前の枠の高さに収まる太さに直す。links は [左, 右, 件数] */
export function lanes(F, H) {
  const y = (list) => list.map((n) => [(n.y + n.h / 2) * H, n.h * H]), L = y(F.left), R = y(F.right), sum = (i, k) => F.links.reduce((a, l) => a + (l[i] === k ? l[2] : 0), 0);
  const l = L.map((_, k) => sum(0, k)), r = R.map((_, k) => sum(1, k)), all = Math.max(1, l.reduce((a, b) => a + b, 0));
  const k = Math.min(H * .62 / all, ...L.map((o, i) => o[1] / Math.max(1, l[i])), ...R.map((o, i) => o[1] / Math.max(1, r[i])));
  const a = L.map((o, i) => o[0] - l[i] * k / 2), b = R.map((o, i) => o[0] - r[i] * k / 2);
  return F.links.map(([i, j, n]) => { const w = n * k, o = { i, j, w, a: a[i] + w / 2, b: b[j] + w / 2 }; a[i] += w; b[j] += w; return o; });
}

export function mount(el, draw) {
  const cv = el.querySelector('canvas'), g = cv.getContext('2d'), names = el.querySelector('.names'), css = getComputedStyle(document.documentElement);
  const tint = (n) => css.getPropertyValue(`--${n}`).trim() || '#9a9a9a', base = document.createElement('canvas');
  let F = JSON.parse(el.dataset.flow), W = 0, H = 0, D = 1, now = [], was = [], t0 = 0, dots = [], raf = 0, seen = false, hot = null, timer = 0;
  const bez = (o, t) => { const s = 1 - t, m = W * .5; return [3 * s * s * t * m + 3 * s * t * t * m + t ** 3 * W, (s ** 3 + 3 * s * s * t) * o.a + (3 * s * t * t + t ** 3) * o.b]; };
  const key = (o) => o.i * 100 + o.j;
  const at = (t) => { const p = ease(Math.min(1, (t - t0) / 500)), old = new Map(was.map((o) => [key(o), o])), out = now.map((o) => { const q = old.get(key(o)); old.delete(key(o)); return q ? { ...o, a: q.a + (o.a - q.a) * p, b: q.b + (o.b - q.b) * p, w: q.w + (o.w - q.w) * p } : { ...o, w: o.w * p }; }); return p < 1 ? out.concat([...old.values()].map((o) => ({ ...o, w: o.w * (1 - p) }))) : out; };
  function ribbons(list) {
    base.width = cv.width; base.height = cv.height; const c = base.getContext('2d'); c.scale(D, D); c.globalCompositeOperation = 'lighter';
    for (const o of list) {
      const on = !hot || (hot.side === 'l' ? hot.k === o.i : hot.k === o.j), h = o.w / 2, m = W * .5, G = c.createLinearGradient(0, 0, W, 0), L = tint(F.left[o.i].c), R = tint(F.right[o.j].c), f = on ? 1 : .16;
      G.addColorStop(0, rgba(L, .62 * f)); G.addColorStop(.45, rgba(L, .2 * f)); G.addColorStop(1, rgba(R, .42 * f));
      c.fillStyle = G; c.beginPath(); c.moveTo(0, o.a - h); c.bezierCurveTo(m, o.a - h, m, o.b - h, W, o.b - h); c.lineTo(W, o.b + h); c.bezierCurveTo(m, o.b + h, m, o.a + h, 0, o.a + h); c.fill();
    }
  }
  function sow() {   // 光の粒は、帯の太さに合わせて配る
    const all = now.reduce((a, o) => a + o.w, 0) || 1, n = Math.min(150, W * .36); let s = 7; const rnd = () => (s = s * 16807 % 2147483647) / 2147483647;
    dots = now.flatMap((o) => Array.from({ length: Math.max(o.w > .5 ? 1 : 0, Math.round(o.w / all * n)) }, () => ({ o, p: rnd(), v: .09 + rnd() * .1, d: rnd() - .5 })));
  }
  function frame(t) {
    raf = 0; if (!el.isConnected) return stop();
    const moving = t - t0 < 520; if (moving) ribbons(at(t));
    g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, cv.width, cv.height); g.drawImage(base, 0, 0); g.setTransform(D, 0, 0, D, 0, 0);
    if (!moving) {
      g.globalCompositeOperation = 'lighter'; g.lineCap = 'round';
      for (const q of dots) {
        if (hot && (hot.side === 'l' ? hot.k !== q.o.i : hot.k !== q.o.j)) continue;
        const p = (q.p + (still() ? 0 : t / 1000 * q.v)) % 1, [x, y] = bez(q.o, p), [x0, y0] = bez(q.o, Math.max(0, p - .035)), d = q.d * q.o.w * .8, a = Math.min(1, p * 8, (1 - p) * 8);
        g.strokeStyle = rgba(tint2[q.o.i], .75 * a); g.lineWidth = 1.6; g.beginPath(); g.moveTo(x0, y0 + d); g.lineTo(x, y + d); g.stroke();
        g.fillStyle = `rgba(255,255,255,${.95 * a})`; g.beginPath(); g.arc(x, y + d, 1.25, 0, 7); g.fill();
      }
      g.globalCompositeOperation = 'source-over';
    }
    if (seen && (moving || !still())) go();
  }
  let tint2 = []; const go = () => { if (!raf) raf = requestAnimationFrame(frame); };
  function set(f) { F = f; tint2 = F.left.map((n) => tint(n.c)); was = now; now = lanes(F, H); t0 = still() ? -1e9 : performance.now(); sow(); if (still()) ribbons(now); go(); }
  function size() { const r = cv.getBoundingClientRect(); if (!r.width || (r.width === W && r.height === H)) return; W = r.width; H = r.height; D = Math.min(2, devicePixelRatio || 1); cv.width = W * D; cv.height = H * D; now = []; set(F); }
  const ro = new ResizeObserver(size), io = new IntersectionObserver(([e]) => { seen = e.isIntersecting; if (seen) go(); });
  const stop = () => { ro.disconnect(); io.disconnect(); clearInterval(timer); };
  ro.observe(cv); io.observe(cv);

  const state = () => ({ by: el.dataset.by, to: el.dataset.to, year: el.dataset.year || '' });
  function show(o) {
    Object.assign(el.dataset, o); const v = draw(state()); hot = null; names.innerHTML = v.names; el.querySelector('.count').innerHTML = v.count;
    for (const b of el.querySelectorAll('[data-y]')) b.setAttribute('aria-pressed', b.dataset.y === el.dataset.year);
    for (const b of el.querySelectorAll('[data-by]')) b.setAttribute('aria-pressed', b.dataset.by === el.dataset.by);
    set(v.flow);
  }
  const play = el.querySelector('.play'), halt = () => { clearInterval(timer); timer = 0; play.textContent = '年ごとに再生'; };
  el.addEventListener('click', (e) => {
    const b = e.target.closest('button'); if (!b) return;
    if (b === play) {
      if (timer) return halt();
      const Y = [...el.querySelectorAll('[data-y]')].map((x) => x.dataset.y); let i = 0; play.textContent = '止める'; show({ year: Y[0] });
      timer = setInterval(() => { if (!el.isConnected) return stop(); if (++i < Y.length) show({ year: Y[i] }); else { halt(); show({ year: '' }); } }, 1100);
    } else { if (b.dataset.y) { halt(); show({ year: el.dataset.year === b.dataset.y ? '' : b.dataset.y }); } else show({ by: b.dataset.by }); }
  });
  const point = (n) => { const h = n ? { side: n.dataset.s, k: +n.dataset.k } : null; if (h?.side === hot?.side && h?.k === hot?.k) return; hot = h; ribbons(at(performance.now())); go(); };
  names.addEventListener('pointerover', (e) => { if (e.pointerType === 'mouse') point(e.target.closest('[data-s]')); });
  names.addEventListener('pointerleave', () => point(null));
  names.addEventListener('focusin', (e) => point(e.target.closest('[data-s]'))); names.addEventListener('focusout', () => point(null));
}
