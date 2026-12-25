// 読み込みと、画面の切り替え・検索・絞り込み。画面の移動は普通のリンク（#住所）。
import { esc, listUrl, model, route, search } from './model.mjs';
import { views } from './views.mjs';
import { operate } from './ops.mjs';

const BASE = 'https://2wrr6c7mmj-jpg.github.io/observatory-data/data/cyber/';
const $ = (id) => document.getElementById(id);

async function get(name) {
  if (globalThis.CYBER_DATA) return globalThis.CYBER_DATA[name];   // 1 枚にまとめた見本（cyber/tools/preview.mjs）
  const r = await fetch(`${BASE}${name}.json`, { cache: 'no-cache' });
  if (!r.ok) throw new Error(`${name} ${r.status}`);
  return r.json();
}

function start(D, T, C, I) {
  const M = model(D, T), S = views(D, C, I, M), body = $('body'), q = $('q'), hits = $('hits');
  let note = 0, now = null, key = '', opened = 40;
  const url = (k) => `#${encodeURIComponent(k).replaceAll('%3D', '=')}`;
  const save = () => { clearTimeout(note); history.replaceState({ y: scrollY, opened, folds: [...body.querySelectorAll('details')].flatMap((d, i) => (d.open ? [i] : [])) }, ''); };

  function render(state, focus) {
    const r = route(location.hash, M); now = S.show(r); key = r.key; opened = 40;
    body.innerHTML = now.html;
    const box = body.querySelector('.ops'); if (box) operate(box, S.ops);
    while (state?.opened > opened && more()) { /* 開いていた所まで戻す */ }
    body.querySelectorAll('details').forEach((d, i) => { d.open = Boolean(state?.folds?.includes(i)); });
    $('nav').dataset.on = r.tab; document.title = `${now.title ? `${now.title} — ` : ''}Cyber-Watch`;
    for (const a of $('nav').children) { const on = a.dataset.p === r.tab; if (on) { a.setAttribute('aria-current', 'page'); $('nav').scrollLeft = a.offsetLeft - 60; } else a.removeAttribute('aria-current'); }
    if (focus) body.querySelector('h1')?.focus({ preventScroll: true });
    scrollTo(0, state?.y || 0);
  }
  function more() {
    const b = body.querySelector('[data-more]'); if (!b || !now.rows) return false;
    const { html, left } = now.rows(+b.dataset.more); $('rows').insertAdjacentHTML('beforeend', html); opened = +b.dataset.more + 40;
    if (left > 0) { b.dataset.more = opened; b.textContent = `次の${Math.min(40, left)}件`; } else b.remove();
    return left > 0;
  }

  // スマホの下の帯は 5 つだけ。ほかの画面では「一覧」に印を付ける（cyber.css）
  $('nav').innerHTML = S.nav.map(([k, t]) => `<a href="${url(k)}" data-p="${k}">${t}</a>`).join('');
  $('about').innerHTML = S.about();
  history.scrollRestoration = 'manual';
  document.addEventListener('click', (e) => {
    const a = e.target.closest('a[href^="#"]');
    if (a && !e.metaKey && !e.ctrlKey && !e.shiftKey) { if (a.getAttribute('href') === url(key)) { e.preventDefault(); scrollTo(0, 0); } else save(); }
    if (e.target.closest('[data-more]')) { more(); save(); }
  });
  body.addEventListener('change', (e) => { const f = e.target.closest('#filter'); if (f) { save(); location.hash = url(listUrl(Object.fromEntries(new FormData(f)))); } });
  addEventListener('popstate', (e) => render(e.state, true));
  addEventListener('scroll', () => { clearTimeout(note); note = setTimeout(save, 200); }, { passive: true });   // 読んでいる位置を控える

  const look = () => {
    const L = search(M, q.value, C.cves); hits.hidden = !q.value.trim();
    hits.innerHTML = L.length ? L.map((o) => `<a href="${esc(url(o.key))}"><span>${esc(o.name)}<small>${esc(o.sub)}</small></span></a>`).join('') : '<p>見つかりません</p>';
  };
  const shut = () => { hits.hidden = true; q.value = ''; q.blur(); };
  q.disabled = false; q.addEventListener('input', look); q.addEventListener('focus', look);
  q.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) hits.querySelector('a')?.click(); });
  const find = document.querySelector('.find');
  find.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { q.focus(); hits.hidden = true; }
    const B = [...hits.querySelectorAll('a')], d = { ArrowDown: 1, ArrowUp: -1 }[e.key]; if (!d || hits.hidden || !B.length) return;
    e.preventDefault(); const i = B.indexOf(document.activeElement) + d; if (i < 0) q.focus(); else B[Math.min(i, B.length - 1)].focus();
  });
  find.addEventListener('focusout', (e) => { if (e.relatedTarget && !e.relatedTarget.closest('.find')) hits.hidden = true; });
  hits.addEventListener('click', (e) => { if (e.target.closest('a')) shut(); });
  document.addEventListener('pointerdown', (e) => { if (!e.target.closest('.find')) hits.hidden = true; });
  render(history.state, false);
}

async function boot() {
  $('body').innerHTML = '<p class="wait">読み込み中…</p>';
  try { start(...await Promise.all(['graph', 'events', 'changes', 'meta'].map(get))); } catch (e) {
    console.warn(e);
    $('body').innerHTML = '<h1>読み込めませんでした</h1><p>通信を確かめて、もう一度お試しください。</p><button type="button" class="btn">もう一度読み込む</button>';
    $('body').querySelector('button').addEventListener('click', boot, { once: true });
  }
}
boot();
