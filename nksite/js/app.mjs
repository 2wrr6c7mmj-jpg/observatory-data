// 画面の組み立て（読み込み・切り替え・絞り込み・札）
import { MissileMap } from './map.mjs';
import { dirName } from './geo.mjs';
import {
  v, basisOf, BASIS_LABEL, launchGeom, filterLaunches, shotsByYear, recentEvents, siteHabit, yearOf,
  outcomeOf, OUTCOME_LABEL, EMPTY_FILTER, fmtRange, lo, hi, pressLink, fallText, drawable, peakHours, PEAK_WIDTH,
} from './data.mjs';
import { intervalStats, nextWindow, todayJst, shotsBreakdown, argmaxAll, topN, checkCounts, CHECK_ORDER } from './stats.mjs';
import { hourDial, weekRings, windowRuler, checkBand, profile, rangePos, esc, CHECK_COLORS } from './charts.mjs';

// データの配信元（1 か所の定数）。手元の確かめでは ?data=<URL> で差し替える
export const DATA_BASE = 'https://2wrr6c7mmj-jpg.github.io/observatory-data/data/nk/';
function dataBase() {
  const q = new URLSearchParams(location.search).get('data');
  if (!q) return DATA_BASE;
  try { const u = new URL(q, location.href); return u.href.endsWith('/') ? u.href : u.href + '/'; } catch { return DATA_BASE; }
}
const BASE = dataBase();
const $ = (id) => document.getElementById(id);
const nf = (n) => (n == null ? '—' : Math.round(n).toLocaleString('ja-JP'));
const pad = (n) => String(n).padStart(2, '0');

const S = { L: [], E: [], C: [], stats: null, status: null, specs: null, sites: {}, geo: null, f: { ...EMPTY_FILTER }, sel: null, view: 'map', specKey: null, chk: new Set() };
let map;

async function getJson(url) {
  const r = await fetch(url, { cache: 'no-cache' });
  if (!r.ok) throw new Error(`${r.status} ${url}`);
  return r.json();
}

async function main() {
  const names = ['launches', 'events', 'crosscheck', 'stats', 'status', 'specs'];
  const [data, land, sites] = await Promise.all([
    Promise.all(names.map((n) => getJson(BASE + n + '.json'))),
    getJson('geo/land.json'), getJson('geo/sites.json'),
  ]);
  [S.L, S.E, S.C, S.stats, S.status, S.specs] = data;
  S.L.sort((a, b) => (a.id < b.id ? -1 : 1));
  S.sites = Object.fromEntries(sites.sites.map((s) => [s.key, s]));
  S.missiles = Object.fromEntries(S.specs.missiles.map((m) => [m.key, m]));
  S.launchers = Object.fromEntries(S.specs.launchers.map((m) => [m.key, m]));
  S.byId = Object.fromEntries(S.L.map((l) => [l.id, l]));
  S.evById = Object.fromEntries(S.E.map((e) => [e.id, e]));
  S.years = [yearOf(S.L[0]), yearOf(S.L[S.L.length - 1])];
  $('counts').innerHTML = `<span>回 ${S.E.length}</span><span>発 ${S.L.length}</span><span>最新 ${esc(S.status.last)}</span>`;
  map = new MissileMap($('map'), { land: land, sites: sites.sites, bases: sites.bases }, { onSelect: (l) => select(l, true) });
  setupFilters();
  setupMapButtons();
  S.sel = S.L[S.L.length - 1];
  $('loading').hidden = true;
  window.addEventListener('hashchange', route);
  route();
}

// ---- 名前 ----
const shortName = (key) => (S.missiles[key]?.name_ja || key).replace(/（.*?）/g, '');
function missileLabel(l) {
  const k = l.missile?.key;
  if (k) return S.missiles[k]?.name_ja || k;
  return l.kind === 'slv' ? '衛星打上げ（弾種不明）' : '弾種不明';
}
function siteName(l) {
  const s = l.site || {};
  return S.sites[s.key]?.name || s.text || '発射地不明';
}
const ID_BASIS = { official: '日本・韓国の当局の同定', dprk: '北朝鮮側の発表による同定', hq: 'こちらの推定による同定', cns: 'CNS の同定' };

// ---- 切り替え ----
function route() {
  const h = decodeURIComponent(location.hash.slice(1));
  let view = 'map';
  if (h.startsWith('launch=')) { const l = S.byId[h.slice(7)]; if (l) { S.sel = l; ensureVisible(l); } }
  else if (h.startsWith('specs')) { view = 'specs'; const k = h.split('=')[1]; if (k && S.missiles[k]) S.specKey = k; }
  else if (['trends', 'check', 'map'].includes(h)) view = h;
  S.view = view;
  for (const n of ['map', 'trends', 'specs', 'check']) $('v-' + n).hidden = n !== view;
  document.querySelectorAll('.tabs a').forEach((a) => a.setAttribute('aria-current', a.dataset.view === view ? 'page' : 'false'));
  if (view === 'map') renderMap();
  if (view === 'trends') renderTrends();
  if (view === 'specs') renderSpecs();
  if (view === 'check') renderCheck();
}

// 直接開いた発が絞り込みで隠れていれば、絞り込みを戻す
function ensureVisible(l) {
  if (!filterLaunches([l], S.f).length) { S.f = { ...EMPTY_FILTER, est: S.f.est }; syncFilterInputs(); }
}

function select(l, fromMap) {
  S.sel = l;
  const h = '#launch=' + l.id;
  if (location.hash !== h) history.replaceState(null, '', h);
  renderMap();
  if (fromMap === 'list' && matchMedia('(max-width: 760px)').matches) $('v-map').querySelector('.stage').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

// ---- 絞り込み ----
function setupFilters() {
  const yrs = []; for (let y = S.years[1]; y >= S.years[0]; y--) yrs.push(y);
  $('f-y0').innerHTML = '<option value="">はじめ</option>' + yrs.slice().reverse().map((y) => `<option>${y}</option>`).join('');
  $('f-y1').innerHTML = '<option value="">いま</option>' + yrs.map((y) => `<option>${y}</option>`).join('');
  const mc = {}; let none = 0;
  for (const l of S.L) { const k = l.missile?.key; if (k) mc[k] = (mc[k] || 0) + 1; else none++; }
  const ms = Object.keys(mc).sort((a, b) => mc[b] - mc[a]);
  $('f-missile').innerHTML = `<option value="">すべて（${ms.length} 種）</option>` + ms.map((k) => `<option value="${esc(k)}">${esc(shortName(k))}（${mc[k]}）</option>`).join('') + `<option value="_none">弾種不明（${none}）</option>`;
  const sc = {};
  for (const l of S.L) if (l.site?.key) sc[l.site.key] = (sc[l.site.key] || 0) + 1;
  const ss = Object.keys(sc).sort((a, b) => sc[b] - sc[a]);
  $('f-site').innerHTML = `<option value="">すべて（${ss.length} 地点）</option>` + ss.map((k) => `<option value="${esc(k)}">${esc(S.sites[k]?.name || k)}（${sc[k]}）</option>`).join('');
  const upd = () => {
    const y0 = $('f-y0').value ? +$('f-y0').value : null, y1 = $('f-y1').value ? +$('f-y1').value : null;
    S.f = { ...S.f, y0, y1: y0 != null && y1 != null && y1 < y0 ? y0 : y1, missile: $('f-missile').value, site: $('f-site').value };
    syncFilterInputs(); renderMap();
  };
  for (const id of ['f-y0', 'f-y1', 'f-missile', 'f-site']) $(id).addEventListener('change', upd);
  $('f-outcome').addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; S.f = { ...S.f, outcome: b.dataset.v }; syncFilterInputs(); renderMap(); });
  $('f-est').addEventListener('click', () => { S.f = { ...S.f, est: !S.f.est }; syncFilterInputs(); renderMap(); });
  $('f-reset').addEventListener('click', () => { S.f = { ...EMPTY_FILTER }; syncFilterInputs(); renderMap(); });
  $('filters').addEventListener('submit', (e) => e.preventDefault());
  const tg = $('filter-toggle');
  $('filters').dataset.open = 'false';
  tg.addEventListener('click', () => { const o = $('filters').dataset.open !== 'true'; $('filters').dataset.open = String(o); tg.setAttribute('aria-expanded', String(o)); });
  syncFilterInputs();
}
function syncFilterInputs() {
  $('f-y0').value = S.f.y0 ?? ''; $('f-y1').value = S.f.y1 ?? '';
  $('f-missile').value = S.f.missile; $('f-site').value = S.f.site;
  $('f-outcome').querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.v === S.f.outcome)));
  $('f-est').setAttribute('aria-pressed', String(S.f.est));
}

function setupMapButtons() {
  $('m-in').onclick = () => map.zoomBy(1.3);
  $('m-out').onclick = () => map.zoomBy(1 / 1.3);
  $('m-rl').onclick = () => map.rotateBy(-15);
  $('m-rr').onclick = () => map.rotateBy(15);
  $('m-tilt').onclick = () => map.cycleTilt();
  $('m-home').onclick = () => map.resetView();
}

// ---- 地図の画面 ----
function renderMap() {
  if (S.view !== 'map') return;
  const F = filterLaunches(S.L, S.f);
  // 選んだ発が絞り込みから外れたら、選択を解いて絞り込みの中の最新の発へ移す
  if (S.sel && !F.includes(S.sel)) {
    S.sel = F[F.length - 1] || null;
    const h = S.sel ? '#launch=' + S.sel.id : '#map';
    if (location.hash !== h) history.replaceState(null, '', h);
  }
  const sel = S.sel;
  map.setData(F, sel, S.f);
  const hidden = F.filter((l) => !drawable(l, S.f)).length;
  $('f-count').textContent = `${F.length} / ${S.L.length} 発${hidden ? `（推定の弧 ${hidden} 発を隠す）` : ''}`;
  // 一覧
  const ev = recentEvents(F);
  $('recent').innerHTML = ev.length ? ev.map((e) => {
    const l0 = e.launches[0], cur = sel && sel.event === e.event;
    const evn = S.evById[e.event], n = evn?.shots ?? (evn?.min_shots != null ? `${evn.min_shots}+` : e.launches.length);
    return `<li><button type="button" data-id="${esc(l0.id)}" aria-current="${cur}"><span class="d">${esc(e.date)}</span><span class="s">${esc(siteName(l0))}</span><span class="n">${esc(n)}発</span></button></li>`;
  }).join('') : '<li class="empty">当てはまる発射はありません</li>';
  $('recent').onclick = (e) => { const b = e.target.closest('button[data-id]'); if (b) select(S.byId[b.dataset.id], 'list'); };
  const cur = $('recent').querySelector('[aria-current="true"]');
  if (cur && !matchMedia('(max-width: 760px)').matches) cur.scrollIntoView({ block: 'nearest' });
  renderCard(sel);
  renderTimeline();
}

function valTag(x) {
  const b = basisOf(x);
  if (!b) return '';
  if (b === 'provisional') return `<span class="tag prov" title="${esc(x.qual || '')}">推定</span>`;
  return `<span class="tag">${BASIS_LABEL[b] || b}</span>`;
}
function kmVal(x) {
  const n = v(x);
  if (n == null) return '<span class="muted">記載なし</span>';
  const approx = x.qual && x.qual.includes('約') ? '約 ' : '';
  const over = x.qual && x.qual.includes('超え') ? ' 超' : '';
  return `<span class="num">${approx}${nf(n)} km${over}</span>${valTag(x)}`;
}

function renderCard(l) {
  const el = $('card');
  if (!l) { el.innerHTML = '<p class="muted">発射を選んでください</p>'; return; }
  const ev = S.evById[l.event], sibs = ev ? ev.launches : [l.id], idx = sibs.indexOf(l.id);
  const t = v(l.time_jst), g = launchGeom(l);
  const shots = ev ? (ev.shots != null ? `${ev.shots} 発` : (ev.shots_text || (ev.min_shots != null ? `${ev.min_shots} 発以上` : '—'))) : '—';
  const brg = v(l.bearing_deg);
  const orbit = l.irregular === true ? '変則軌道' : l.irregular === false ? '通常の軌道' : '<span class="muted">記載なし</span>';
  const ft = fallText(l.impact);
  const fall = ft.none ? `<span class="muted">${esc(ft.text)}</span>` : `${esc(ft.text)}${ft.prov ? '<span class="tag prov">推定</span>' : ''}`;
  const src = (l.sources || []).map((s) => {
    const rate = s.org.startsWith('防衛省') ? 'A2 ' : '';
    return `<div>${rate}<a href="${esc(s.url)}" rel="noopener">${esc(s.org)}</a>${s.edition ? ' ' + esc(s.edition) : ''}</div>`;
  }).join('');
  const mk = l.missile?.key;
  const idb = l.missile?.id_basis ? ID_BASIS[l.missile.id_basis] || '' : '';
  const kindLine = [l.kind_text ? `発表の表記：${l.kind_text}${l.kind_certain === false ? '（可能性）' : ''}` : null, idb ? `弾種は${idb}` : null].filter(Boolean).join(' ／ ');
  // 断面
  const others = mk ? S.L.filter((x) => x.missile?.key === mk && x.id !== l.id).map(launchGeom).filter(Boolean) : [];
  const prof = g ? profile({ range: g.range, apogee: g.apogee, estimated: g.estimated }, others.slice(0, 60).map((o) => ({ range: o.range, apogee: o.apogee, estimated: o.estimated }))) : '';
  // 地点の癖
  let habit = '';
  if (l.site?.lat != null) {
    const h = siteHabit(S.L, l.site.lat, l.site.lon, 30);
    const pk = h.peak ? `${Math.round(h.peak.share * 100)}%` : '—';
    const pkl = h.peak ? `${pad(h.peak.start)}〜${pad(h.peak.end)} 時台` : '時刻の記載なし';
    const bm = h.bearingMedian != null ? `${pad(Math.round(h.bearingMedian)).padStart(3, '0')}°` : '—';
    const parts = [];
    const provNote = h.rangeProvN ? `（推定の ${h.rangeProvN} 発を除く）` : '';
    if (h.rangeMin != null) parts.push(`距離は ${nf(h.rangeMin)}〜${nf(h.rangeMax)} km、中央値 ${nf(h.rangeMedian)} km${provNote}。`);
    else if (h.rangeProvN) parts.push(`距離は推定の ${h.rangeProvN} 発だけで、幅は出さない。`);
    if (h.topMissile) parts.push(`弾種は${esc(shortName(h.topMissile.key))}が最多（${h.topMissile.n} 発）。`);
    habit = `<div class="box"><div class="bh">この地点（半径 30 km）の癖</div><div class="habit">
      <div><b>${h.events}</b><span>回（${h.firstYear}〜）</span></div>
      <div><b>${pk}</b><span>${pkl}</span></div>
      <div><b>${bm}</b><span>方位の中央値</span></div></div>${parts.length ? `<p>${parts.join('')}</p>` : ''}</div>`;
  }
  const link = pressLink(l.sources);
  el.innerHTML = `
    <div class="top-row"><span class="tid">TARGET ${esc(l.id.toUpperCase())}</span>
      <span class="nav"><button type="button" id="c-prev" aria-label="同じ回の前の発" ${idx <= 0 ? 'disabled' : ''}>‹</button>${idx + 1} / ${sibs.length} 発<button type="button" id="c-next" aria-label="同じ回の次の発" ${idx >= sibs.length - 1 ? 'disabled' : ''}>›</button></span></div>
    <div>
      <div class="when">${esc(l.date.slice(5))} ${t ? esc(t) : '--:--'}<small>JST ${esc(l.date.slice(0, 4))}</small>${t ? valTag(l.time_jst) : ''}</div>
      <div class="what">${esc(missileLabel(l))}</div>
      ${kindLine ? `<div class="what-sub">${esc(kindLine)}</div>` : ''}
    </div>
    <dl>
      <dt>発数</dt><dd>${esc(shots)}</dd>
      <dt>発射地</dt><dd>${esc(siteName(l))}${l.site?.text && l.site.text !== siteName(l) ? `<span class="muted">（${esc(l.site.text)}）</span>` : ''}${l.site?.basis ? valTag(l.site) : ''}</dd>
      <dt>方位</dt><dd>${brg != null ? `<span class="num">${String(Math.round(brg)).padStart(3, '0')}°</span> ${dirName(brg)}${valTag(l.bearing_deg)}` : `<span class="muted">${esc(l.direction_text || '記載なし')}</span>`}</dd>
      <dt>最高高度</dt><dd>${kmVal(l.apogee_km)}</dd>
      <dt>飛翔距離</dt><dd>${kmVal(l.range_km)}</dd>
      <dt>軌道</dt><dd>${orbit}</dd>
      <dt>落下</dt><dd>${fall}</dd>
      <dt>成否</dt><dd>${OUTCOME_LABEL[outcomeOf(l)]}</dd>
      <dt>出典と確度</dt><dd class="src">${src || '—'}</dd>
    </dl>
    ${prof ? `<div class="box profile"><div class="bh">高度×距離の断面${others.length ? `（薄い線は同じ弾種の ${others.length} 発）` : ''}</div>${prof}</div>` : ''}
    ${habit}
    <div class="links">${mk ? `<a class="pri" href="#specs=${esc(mk)}">弾種の諸元</a>` : ''}${link ? `<a href="${esc(link.url)}" rel="noopener">${esc(link.label)}</a>` : ''}</div>`;
  const go = (d) => select(S.byId[sibs[idx + d]]);
  if ($('c-prev')) $('c-prev').onclick = () => go(-1);
  if ($('c-next')) $('c-next').onclick = () => go(1);
}

function renderTimeline() {
  const F = filterLaunches(S.L, S.f, { ignoreYear: true });
  const ys = shotsByYear(F, S.years[0], S.years[1]);
  const max = Math.max(1, ...ys.map((y) => y.shots));
  const one = S.f.y0 != null && S.f.y0 === S.f.y1 ? S.f.y0 : null;
  $('tl-note').textContent = one ? `${one} 年に絞り込み中（もう一度押すと戻す）` : '年を押すとその年に絞る';
  $('bars').innerHTML = ys.map((y) => {
    const inR = (S.f.y0 == null || y.year >= S.f.y0) && (S.f.y1 == null || y.year <= S.f.y1);
    return `<button type="button" data-y="${y.year}" aria-pressed="${one === y.year}" class="${inR ? '' : 'off'}" aria-label="${y.year} 年 ${y.shots} 発"><span class="c">${y.shots || ''}</span><span class="b" style="height:${y.shots ? Math.max(2, Math.round(y.shots / max * 56)) : 0}px"></span><span class="y">${String(y.year).slice(2)}</span></button>`;
  }).join('');
  $('bars').onclick = (e) => {
    const b = e.target.closest('button[data-y]'); if (!b) return;
    const y = +b.dataset.y;
    S.f = one === y ? { ...S.f, y0: null, y1: null } : { ...S.f, y0: y, y1: y };
    syncFilterInputs(); renderMap();
  };
  if (!renderTimeline.done) { renderTimeline.done = true; $('bars').scrollLeft = $('bars').scrollWidth; }
}

// ---- 傾向と見積もり ----
const WATCH = [
  '北朝鮮が出す航行警報・衛星打上げの予告の期間',
  '米韓・日米韓の演習の日程と、それに向けた北朝鮮の声明',
  '米軍の弾道ミサイル観測機の日本海への展開の報道',
  '西海・新浦などの試験場の衛星画像の変化',
];
function renderTrends() {
  const st = S.stats, el = $('v-trends');
  const evs = S.E.slice().sort((a, b) => (a.id < b.id ? -1 : 1)), last = evs[evs.length - 1];
  const lastL = S.byId[last.launches[0]];
  const iv = intervalStats(S.E.map((e) => e.date));
  const q = st.days_between_events?.quartiles || iv.quartiles;
  const w = nextWindow(last.date, q, todayJst());
  const stateText = { before: `窓の前（窓の始まりまで ${w.q1 - w.elapsed} 日）`, in: '窓の中', after: `窓を過ぎた（窓の終わりから ${w.elapsed - w.q3} 日）` }[w.state];
  const hc = st.hour_jst.counts, hn = st.hour_jst.n;
  // 時間帯の幅は札の地点の癖（peakHours の既定）とそろえる
  const pk = peakHours(hc, PEAK_WIDTH), best = { s: pk.start, n: pk.n }, hotEnd = pk.end, HOT_W = PEAK_WIDTH;
  const wk = st.weekday, wtop = argmaxAll(wk.counts);
  const sb = shotsBreakdown(st.shots_per_event.counts);
  const cc = checkCounts(S.C);
  const sites = topN(st.sites.counts, 6);
  const smax = sites[0]?.n || 1;
  el.innerHTML = `
  <div class="t-main">
    <section class="sec pk">
      <div class="sh-row"><span class="sh">NEXT LAUNCH // 次の発射の見積もり</span>
        <span class="muted">前回 ${esc(last.date)} ${esc(v(lastL?.time_jst) || '')} ${esc(lastL ? siteName(lastL) : '')} ／ 経過 ${w.elapsed} 日</span></div>
      <div class="big"><span class="glow-n">${w.from.slice(5)} → ${w.to.slice(5)}</span><span>発射の間隔の中ほど半分（${w.q1}〜${w.q3} 日、${st.days_between_events?.n ?? iv.n} 回の間隔）。中央値なら ${w.mid.slice(5)}</span></div>
      ${windowRuler(w, matchMedia('(max-width: 760px)').matches ? { W: 400, fs: 16 } : {})}
      <div class="state">今日は<b>${stateText}</b>。間隔は ${S.years[0]}〜${S.years[1]} 年のすべての回から数える。</div>
      <div class="sh" style="margin-top:14px">WATCH // 見るもの</div>
      <ul class="watch">${WATCH.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>
    </section>
    <div class="t-row">
      <section class="sec"><div class="sh">WEEKDAY // 曜日（日本時間、${wk.n} 回）</div>${weekRings(wk.labels, wk.counts)}
        <p class="note">${esc(wtop.map((i) => wk.labels[i] + '曜').join('・'))}が最多（${wtop.length > 1 ? 'ともに ' : ''}${wk.counts[wtop[0]]} 回）。</p></section>
      <section class="sec"><div class="sh">SHOTS // 1 回の発数</div>
        <div class="big"><span class="glow-c" style="font-size:40px">${Math.round(sb.shareOneTwo * 100)}%</span><span>が 1〜2 発</span></div>
        <p class="note">1 発 ${sb.one} 回 ／ 2 発 ${sb.two} 回 ／ 3 発以上 ${sb.more} 回 ／ 発数が数字で無い発表 ${sb.open} 回（${sb.n} 回中）</p></section>
    </div>
    <section class="sec">
      <div class="check-row"><div><div class="sh">CROSSCHECK // 防衛省と CNS</div>${checkBand(cc)}</div>
        <div class="kv3">${CHECK_ORDER.map((k) => `<div><span class="num" style="color:${CHECK_COLORS[k]}">${cc[k]}</span>${esc(k)}</div>`).join('')}</div></div>
      <p class="note">防衛省の発表がある 2020 年以降の回を、CNS の記録と突き合わせた ${S.C.length} 件。<a href="#check">一覧を見る</a></p>
    </section>
  </div>
  <div class="t-side">
    <section class="sec"><div class="sh">HOUR // 発射の時刻（日本時間）</div>
      ${hourDial(hc, { start: best.s, width: HOT_W }, `${Math.round(best.n / hn * 100)}%`, `${pad(best.s)}–${pad(hotEnd)} 時台`)}
      <p class="note">時刻の分かる ${hn} 発のうち ${best.n} 発が ${pad(best.s)}〜${pad(hotEnd)} 時台。</p></section>
    <section class="sec pk"><div class="sh">LAUNCH SITES // 発射地の上位（${st.sites.n} 発）</div>
      <div class="sites">${sites.map((s) => `<div><div class="r"><span>${esc(S.sites[s.key]?.name || s.key)}</span><span>${s.n} 発</span></div><div class="bar" style="width:${Math.round(s.n / smax * 100)}%"></div></div>`).join('')}</div></section>
  </div>`;
}

// ---- 諸元 ----
function launchCount(key) { return S.L.filter((l) => l.missile?.key === key).length; }
function figHtml(imgs) {
  return imgs.map((im) => {
    const lic = im.license_url ? `<a href="${esc(im.license_url)}" rel="noopener">${esc(im.license)}</a>` : esc(im.license);
    return `<figure><a href="${esc(im.page_url || im.image_url)}" rel="noopener"><img src="${esc(BASE + im.file)}" alt="${esc(im.caption)}" loading="lazy"></a>
      <figcaption>${esc(im.caption)}<br><span class="cr">${esc(im.author || im.media || '')}${im.author || im.media ? '、' : ''}${lic}</span></figcaption></figure>`;
  }).join('');
}
function renderSpecs() {
  const el = $('v-specs');
  const all = S.specs.missiles;
  if (!S.specKey) S.specKey = S.sel?.missile?.key || 'hwasong-11a';
  const m = S.missiles[S.specKey] || all[0];
  const rows = all.filter((x) => x.class !== 'SLV' && (lo(x.range_km) != null || hi(x.range_km) != null))
    .map((x) => ({ x, a: lo(x.range_km), b: hi(x.range_km), n: launchCount(x.key) }))
    .sort((p, q) => (p.b ?? p.a) - (q.b ?? q.a) || (p.a ?? p.b) - (q.a ?? q.b));
  const pct = (km) => (rangePos(km) * 100).toFixed(2) + '%';
  const ticks = [100, 300, 1000, 3000, 10000];
  const rangeRows = rows.map((r) => {
    const a = r.a ?? r.b, b = r.b ?? r.a;
    const open = r.b == null ? `<span class="open" style="left:${pct(a)};width:8%"></span>` : '';
    return `<li><a href="#specs=${esc(r.x.key)}" aria-current="${r.x.key === m.key}"><span class="nm">${esc(r.x.name_ja.replace(/（.*?）/g, ''))}</span>
      <span class="tr"><span class="base" style="width:${pct(a)}"></span><span class="band" style="left:${pct(a)};width:calc(${pct(b)} - ${pct(a)})"></span>${open}
      <span class="cnt" style="${rangePos(b) > 0.62 ? `right:calc(100% - ${pct(a)} + 6px)` : `left:calc(${pct(b)} + ${r.b == null ? '9%' : '6px'})`}">${fmtRange(r.x.range_km)}${r.n ? ` · ${r.n} 発` : ''}</span></span></a></li>`;
  }).join('');
  const chips = [m.propellant ? m.propellant + '燃料' : null, m.stages ? `${m.stages} 段` : null, m.trajectory ? `軌道：${m.trajectory}` : null].filter(Boolean);
  const imgs = m.images || [];
  const lnch = (m.launchers || []).map((k) => S.launchers[k]).filter(Boolean);
  const n = launchCount(m.key);
  const flown = m.range_flown_km != null ? `<span class="num">${nf(m.range_flown_km)} km</span>` : '<span class="muted">—</span>';
  const srcs = (m.sources || []).map((s) => `<li><a href="${esc(s.url)}" rel="noopener">${esc(s.org)}</a> <span>${esc((s.field || []).map(fieldName).join('・'))}</span></li>`).join('');
  el.innerHTML = `
  <section class="sec pk">
    <div class="sh-row"><span class="sh">RANGE // 射程の比べ</span><span class="muted" style="font-size:11px">対数の目盛り。帯は出典どうしの幅、片側だけ分かる値は薄い線</span></div>
    <div class="rwrap"><div class="grid-lines">${ticks.map((t) => `<i style="left:${pct(t)}"></i>`).join('')}</div>
    <ol class="ranges">${rangeRows}</ol></div>
    <div class="axis">${ticks.map((t) => `<span style="left:${pct(t)}">${t.toLocaleString('ja-JP')}</span>`).join('')}</div>
    <p class="note" style="text-align:right">射程 km</p>
  </section>
  <div class="s-main">
    <div class="s-pick"><label>弾種を選ぶ<select id="s-pick">${all.map((x) => `<option value="${esc(x.key)}"${x.key === m.key ? ' selected' : ''}>${esc(x.name_ja)}</option>`).join('')}</select></label></div>
    <div class="s-title">
      <div class="sh" style="color:var(--pink2)">TARGET CLASS // ${esc(m.class || '—')}</div>
      <h2>${esc(m.name_ja)}</h2>
      <div class="alt">${esc([...(m.names_other || []), m.name_dprk].filter(Boolean).join(' ／ '))}</div>
      <div class="chips">${chips.map((c) => `<span>${esc(c)}</span>`).join('')}${m.status ? `<span class="c">${esc(m.status)}</span>` : ''}</div>
    </div>
    ${imgs.length ? `<div class="figs">${figHtml(imgs)}</div>` : ''}
    <section class="sec spec"><div class="sh">SPEC // 諸元</div>
      <dl>
        <dt>射程</dt><dd class="num">${fmtRange(m.range_km, ' km')}</dd>
        <dt>実績の飛距離</dt><dd>${flown}</dd>
        <dt>全長</dt><dd class="num">${fmtRange(m.length_m, ' m')}</dd>
        <dt>直径</dt><dd class="num">${fmtRange(m.diameter_m, ' m')}</dd>
        <dt>発射重量</dt><dd class="num">${fmtRange(m.launch_mass_t, ' t')}</dd>
        <dt>初飛行</dt><dd class="num">${esc(m.first_flight || '—')}</dd>
        <dt>燃料・段数</dt><dd>${esc(m.propellant || '—')} ／ ${m.stages ? m.stages + ' 段' : '—'}</dd>
        <dt>弾頭</dt><dd>${esc(m.warhead || '—')}</dd>
        <dt>記録</dt><dd class="wide"><span class="num" style="color:#fff">${n}</span> 発 ${n ? `<a href="#map" id="s-onmap">地図で見る</a>` : ''}</dd>
      </dl></section>
    ${lnch.length ? `<section class="sec"><div class="sh">LAUNCHERS // 発射台</div><div class="launchers">${lnch.map((x) => `<div class="lc"><span class="k">${esc(x.kind || '')}${x.axles ? ` ／ ${x.axles} 軸` : ''}</span>${esc(x.name_ja)}${x.notes ? `<span class="muted" style="font-size:12px">${esc(x.notes)}</span>` : ''}${(x.images || []).length ? `<div class="figs">${figHtml(x.images)}</div>` : ''}</div>`).join('')}</div></section>` : ''}
    <section class="sec two">
      <div><div class="sh">SPLIT // 出典どうしの割れ</div><p>${esc(m.notes || '出典どうしの割れの記載はない。')}</p></div>
      <div><div class="sh">SOURCES // 出典</div><ul class="srcs">${srcs}</ul></div>
    </section>
  </div>`;
  $('s-pick').onchange = (e) => { location.hash = '#specs=' + e.target.value; };
  if ($('s-onmap')) $('s-onmap').onclick = (e) => { e.preventDefault(); S.f = { ...EMPTY_FILTER, est: S.f.est, missile: m.key }; syncFilterInputs(); const last = S.L.filter((l) => l.missile?.key === m.key).pop(); if (last) S.sel = last; location.hash = last ? '#launch=' + last.id : '#map'; };
}
const FIELD_JA = { range_km: '射程', range_flown_km: '実績の飛距離', propellant: '燃料', stages: '段数', launchers: '発射台', length_m: '全長', diameter_m: '直径', launch_mass_t: '発射重量', warhead: '弾頭', status: '配備', name_dprk: '北朝鮮の呼び名', first_flight: '初飛行', trajectory: '軌道', class: '区分', name_ja: '名前', names_other: '別名' };
const fieldName = (f) => FIELD_JA[f] || f;

// ---- 照合 ----
const DIFF_JA = { time_jst: '時刻', apogee_km: '最高高度', range_km: '飛距離', bearing_deg: '方位', shots: '発数', date: '日付', missile: '弾種', site: '発射地' };
function renderCheck() {
  const el = $('v-check'), cc = checkCounts(S.C);
  const on = S.chk;
  const rows = S.C.filter((r) => !on.size || on.has(r.status)).sort((a, b) => (a.date < b.date ? 1 : -1));
  const evByDate = {}; for (const e of S.E) (evByDate[e.date] ||= []).push(e);
  el.innerHTML = `
  <section class="sec"><div class="sh-row"><span class="sh">CROSSCHECK // 防衛省の発表と CNS の記録</span><span class="muted">${rows.length} / ${S.C.length} 件</span></div>
  <p class="note">防衛省の発表がある 2020 年以降の回ごとに、CNS の記録と日付・発数・値を突き合わせた。どちらが正しいかは決めず、両方の値を並べる。</p></section>
  <div class="chk-filter" role="group" aria-label="区分で絞る">${CHECK_ORDER.map((k) => `<button type="button" data-k="${esc(k)}" aria-pressed="${on.has(k)}"><i style="background:${CHECK_COLORS[k]}"></i>${esc(k)} <span class="num">${cc[k]}</span></button>`).join('')}</div>
  <table class="chk"><thead><tr><th>日付</th><th>区分</th><th>防衛省</th><th>CNS</th><th>差</th><th></th></tr></thead><tbody>
  ${rows.map((r) => {
    const ev = r.mod ? S.evById[r.mod.event] : (evByDate[r.cns?.date] || [])[0];
    const first = ev?.launches?.[0];
    const mod = r.mod ? `${r.mod.shots != null ? r.mod.shots + ' 発' : (r.mod.min_shots != null ? r.mod.min_shots + ' 発以上' : '発数不明')}${r.mod.editions?.length ? ` <a href="${esc(r.mod.editions[r.mod.editions.length - 1])}" rel="noopener">発表</a>` : ''}` : '<span class="muted">発表なし</span>';
    const cns = r.cns ? `${esc(r.cns.date)} ${r.cns.shots != null ? r.cns.shots + ' 発' : ''}` : '<span class="muted">記録なし</span>';
    const diffs = r.diffs?.length ? `<ul>${r.diffs.map((d) => `<li>${esc(DIFF_JA[d.field] || d.field)}${d.seq ? `（${d.seq} 発目）` : ''}：防衛省 ${esc(fmtDiff(d.mod))} ／ CNS ${esc(fmtDiff(d.cns))}</li>`).join('')}</ul>` : '';
    return `<tr><td class="d" data-k="日付">${esc(r.date)}</td><td data-k="区分"><span class="st"><i style="background:${CHECK_COLORS[r.status]}"></i>${esc(r.status)}</span></td><td data-k="防衛省">${mod}</td><td data-k="CNS">${cns}</td><td data-k="差">${diffs || '<span class="muted">—</span>'}</td><td>${first ? `<a class="go" href="#launch=${esc(first)}">地図</a>` : ''}</td></tr>`;
  }).join('')}</tbody></table>`;
  el.querySelector('.chk-filter').onclick = (e) => {
    const b = e.target.closest('button[data-k]'); if (!b) return;
    const k = b.dataset.k; if (on.has(k)) on.delete(k); else on.add(k);
    renderCheck();
  };
}
const fmtDiff = (x) => (x == null ? '—' : typeof x === 'object' ? JSON.stringify(x) : String(x).replace(/^>=(\d+)$/, '$1 以上'));

main().catch((e) => {
  console.error(e);
  $('loading').textContent = 'データを読み込めませんでした。時間をおいて開き直してください。';
});
