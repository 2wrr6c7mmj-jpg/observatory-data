// 読み込みと、画面の切り替え・検索・戻る。
import { VIEWS, esc, model, route, search } from './model.mjs';
import { views } from './views.mjs';
import { Graph } from './graph.mjs';

const BASE = 'https://2wrr6c7mmj-jpg.github.io/observatory-data/data/cyber/';
const $ = (id) => document.getElementById(id);

async function get(name) {
  if (globalThis.CYBER_DATA) return globalThis.CYBER_DATA[name];   // 1 枚にまとめた見本（cyber/tools/preview.mjs）
  const r = await fetch(`${BASE}${name}.json`, { cache: 'no-cache' });
  if (!r.ok) throw new Error(`${name} ${r.status}`);
  return r.json();
}

function start(D, C, I) {
  const M = model(D), S = views(D, C, I, M), wide = matchMedia('(min-width: 760px)'), panel = $('panel'), body = $('body'), q = $('q'), hits = $('hits');
  let timer = 0, note = 0, depth = history.state?.depth || 0;
  const G = new Graph($('cv'), M, { pick: (id) => open(M.nodes[id].path), country: (k) => { if (!['CN', 'RU', 'IR', 'KP'].includes(k)) return false; open(k); return true; }, onefinger() { $('hint').hidden = false; clearTimeout(timer); timer = setTimeout(() => { $('hint').hidden = true; }, 1600); } });
  const where = () => (wide.matches ? panel.scrollTop : scrollY);
  const scroll = (y) => { if (wide.matches) panel.scrollTop = y; else scrollTo(0, y); };
  const save = () => { clearTimeout(note); history.replaceState({ depth, y: where() }, ''); };

  function render(y) {
    const r = route(location.hash, M), v = S.show(r);
    body.innerHTML = v.html;
    const back = body.querySelector('[data-back]'); if (back) back.hidden = !depth;
    document.title = `${r.view ? VIEWS[r.view] : M.nodes[r.node].name} — Cyber-Watch`;
    for (const b of $('nav').children) { const on = b.dataset.p === r.key; b.setAttribute('aria-pressed', on); if (on) $('nav').scrollLeft = b.offsetLeft - 60; }
    G.light(v.main, v.lit); scroll(y);
  }
  function open(key) {
    if (route(location.hash, M).key === key) { scroll(0); return; }
    save(); depth += 1; history.pushState({ depth, y: 0 }, '', `#${encodeURIComponent(key).replaceAll('%3D', '=')}`); render(0);
    body.querySelector('h2')?.focus({ preventScroll: true });
  }

  $('nav').innerHTML = S.nav.map(([k, t]) => `<button type="button" data-p="${k}" aria-pressed="false">${t}</button>`).join('');
  $('about').innerHTML = S.about();
  $('nav').addEventListener('click', (e) => { const b = e.target.closest('[data-p]'); if (b) open(b.dataset.p); });
  document.querySelector('h1 a').addEventListener('click', (e) => { e.preventDefault(); open('all'); });
  body.addEventListener('click', (e) => {
    const b = e.target.closest('[data-id]');
    if (b) open(M.nodes[b.dataset.id].path); else if (e.target.closest('[data-back]')) history.back();
  });
  history.scrollRestoration = 'manual';
  addEventListener('popstate', (e) => { depth = e.state?.depth || 0; render(e.state?.y || 0); body.querySelector('h2')?.focus({ preventScroll: true }); });
  const keep = () => { clearTimeout(note); note = setTimeout(save, 200); };   // 読んでいる位置を控える（再読み込みと「進む」のため）
  addEventListener('scroll', keep, { passive: true }); panel.addEventListener('scroll', keep, { passive: true });
  $('fit').addEventListener('click', () => G.fit(null)); $('zin').addEventListener('click', () => G.step(1.6)); $('zout').addEventListener('click', () => G.step(1 / 1.6));

  const look = () => {
    const L = search(M, q.value, C.cves); hits.hidden = !q.value.trim();
    hits.innerHTML = L.length ? L.map((o) => `<button type="button" data-key="${esc(o.key)}">${o.node ? S.mark(o.node) : ''}<span>${esc(o.name)}<small>${esc(o.sub)}</small></span></button>`).join('') : '<p>見つかりません</p>';
  };
  const choose = (b) => { if (!b) return; hits.hidden = true; q.value = ''; q.blur(); open(b.dataset.key); };
  q.disabled = false; q.addEventListener('input', look); q.addEventListener('focus', look);
  q.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) choose(hits.querySelector('button')); });
  document.querySelector('.find').addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { hits.hidden = true; q.focus(); hits.hidden = true; }
    const B = [...hits.querySelectorAll('button')], d = { ArrowDown: 1, ArrowUp: -1 }[e.key]; if (!d || hits.hidden || !B.length) return;
    e.preventDefault(); const i = B.indexOf(document.activeElement) + d; if (i < 0) q.focus(); else B[Math.min(i, B.length - 1)].focus();
  });
  document.querySelector('.find').addEventListener('focusout', (e) => { if (e.relatedTarget && !e.relatedTarget.closest('.find')) hits.hidden = true; });
  hits.addEventListener('click', (e) => choose(e.target.closest('[data-key]')));
  document.addEventListener('pointerdown', (e) => { if (!e.target.closest('.find')) hits.hidden = true; });
  render(history.state?.y || 0);
}

async function boot() {
  $('body').innerHTML = '<p class="wait">読み込み中…</p>';
  try { start(...await Promise.all(['graph', 'changes', 'meta'].map(get))); } catch (e) {
    console.warn(e);
    $('body').innerHTML = '<h2>読み込めませんでした</h2><p>通信を確かめて、もう一度お試しください。</p><button type="button" class="retry">もう一度読み込む</button>';
    $('body').querySelector('button').addEventListener('click', boot, { once: true });
  }
}
boot();
