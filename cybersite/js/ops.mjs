// 最初の画面：地図、絞り込み、年の棒、選んだ事件の札、一覧をつなぐ。
import { Atlas } from './atlas.mjs';
const kept = { from: '', to: '', year: '', id: '' };   // ほかの頁から戻った時に、選んでいた所から見せる

export function operate(el, parts) {
  const $$ = (s) => [...el.querySelectorAll(s)], map = new Atlas(el.querySelector('canvas'), (e) => { kept.id = e.id; show(); });
  let list = [], was = null;
  function show() {
    const k = [kept.from, kept.to, kept.year].join('|'); if (k !== was) { was = k; list = parts.list(kept); const T = parts.years(kept), top = Math.max(1, ...Object.values(T)); for (const b of $$('.years button')) { const y = b.dataset.set.slice(5), n = T[y] || 0; b.querySelector('em').textContent = n || ''; b.querySelector('s').style.setProperty('--v', n / top); b.setAttribute('aria-label', `${y}年 ${n}件`); } }
    let i = list.findIndex((e) => e.id === kept.id); if (i < 0) i = 0; const e = list[i]; kept.id = e?.id || '';
    for (const b of $$('[data-set]')) { const [n, v] = b.dataset.set.split(':'); b.setAttribute('aria-pressed', String(kept[n] === v)); }
    el.querySelector('.now').innerHTML = parts.now(kept, list); el.querySelector('.brief').innerHTML = parts.brief(e, i, list); el.querySelector('.log').innerHTML = parts.log(list, i); el.querySelector('.years').dataset.on = kept.year;
    map.set(list, e);
  }
  el.addEventListener('click', (ev) => {
    const b = ev.target.closest('button'); if (!b) return;
    const inLog = !!b.closest('.log'), step = b.closest('.step') ? [...b.parentNode.children].indexOf(b) : -1;   // show() が作り直す前に見ておく
    if (b.dataset.set) { const [n, v] = b.dataset.set.split(':'); kept[n] = n === 'year' && kept.year === v ? '' : v; kept.id = ''; show(); }
    if (b.dataset.id) { kept.id = b.dataset.id; show();
      // 押したボタンは作り直されて消えるので、同じ役のボタンに焦点を戻す
      const next = inLog ? el.querySelector('.log [aria-current]') : step >= 0 ? el.querySelectorAll('.brief .step button')[step] : null, to = next?.disabled ? el.querySelector('.brief .step button:not(:disabled)') : next;
      to?.focus({ preventScroll: true });
      if (innerWidth < 1100 && inLog) el.querySelector('.brief').scrollIntoView({ block: 'start' });
    }
    if (b.dataset.view) map.move(JSON.parse(b.dataset.view));
  });
  show();
}
