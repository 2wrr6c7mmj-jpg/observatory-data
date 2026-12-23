// 画面の組み立て（読み込み・切り替え・絞り込み・札）
import { MissileMap } from './map.mjs';
import { dirName } from './geo.mjs';
import {
  v, basisOf, BASIS_LABEL, launchGeom, filterLaunches, recentEvents, siteHabit, yearOf,
  outcomeOf, OUTCOME_LABEL, EMPTY_FILTER, fmtRange, lo, hi, fallText, drawable, PEAK_WIDTH,
} from './data.mjs';
import { intervalStats, nextWindow, todayJst } from './stats.mjs';
import { hBars, stackBars, stackLegend, windowRuler, profile, rangePos, esc } from './charts.mjs';
import { parseHash } from './route.mjs';
import {
  YEAR_PRESETS, applyYearPreset, yearPresetOf, filterParts, isEmptyFilter, WEEKDAYS,
  SITE_MIN_EVENTS, trendsData, yearBars,
} from './habits.mjs';
import { hhmm } from './sun.mjs';
import { DAYPART_LABEL, dominantPart } from './rhythm.mjs';
import { NOW_MONTHS, PREV_MONTHS } from './shift.mjs';
import { nextRow, whenRow, whereRow, whatRow, salvoRow, eventsRow } from './summary.mjs';
import { fewLine, compareLine, monthLine, partText, bundleText, typesLine, modShotsText } from './findings.mjs';
import { CLASSES, CLASS_LABEL, NO_CLASS, classOf, placeIndex, resolvePlace, withPlaces, GONE_MIN, BIG_SALVO, TYPES_FROM, PROPELLANTS, NEW_FROM } from './where.mjs';
import {
  readSigns, periodLabel, ratioText, verdictText, windowText, signLine, movedSeries, totalsText, countText, detailRows, detailText, eventsOf, eventsBefore, spanText, missingLine, isImagery, imageryLine, eventLabel, imageryUntil, IMAGERY_KIND, CARD_BEFORE,
} from './signs.mjs';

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

const S = { L: [], E: [], stats: null, status: null, specs: null, sites: {}, places: placeIndex(null), signs: null, geo: null, f: { ...EMPTY_FILTER }, sel: null, view: 'map', specKey: null };
const TODAY = todayJst();
let map;

async function getJson(url) {
  const r = await fetch(url, { cache: 'no-cache' });
  if (!r.ok) throw new Error(`${r.status} ${url}`);
  return r.json();
}

async function main() {
  const names = ['launches', 'events', 'stats', 'status', 'specs'];
  const [data, land, sites, places, signs] = await Promise.all([
    Promise.all(names.map((n) => getJson(BASE + n + '.json'))),
    getJson('geo/land.json'), getJson('geo/sites.json'),
    // 発射地のまとまりが読めなければ、地点の鍵のまま数える
    getJson(BASE + 'places.json').catch(() => null),
    // 出来事との突き合わせが読めなければ、BEFORE の節と札の欄を出さない
    getJson(BASE + 'signs2.json').catch(() => null),
  ]);
  [S.L, S.E, S.stats, S.status, S.specs] = data;
  S.places = placeIndex(places);
  S.signs = readSigns(signs);
  S.L = withPlaces(S.L, S.places).sort((a, b) => (a.id < b.id ? -1 : 1));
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
  if (l.kind === 'slv') return '衛星打上げ（弾種不明）';
  const c = classOf(l);
  if (c !== NO_CLASS) return `${CLASS_LABEL[c]}（弾種不明）`;
  return l.missile?.text || '弾種不明';
}
function siteName(l) {
  const s = l.site || {};
  return S.sites[s.key]?.name || s.text || '発射地不明';
}
// 発射地のまとまりの名前（数える所と絞り込みで使う。地図の印と札は元の地点の名前のまま）
const placeName = (k) => S.places.byKey[k]?.name || S.sites[k]?.name || k;
// まとまりに入るほかの地点の名前。無ければ空
const placeOthers = (k) => [...new Set((S.places.byKey[k]?.sites || []).filter((s) => s !== k).map((s) => S.sites[s]?.name || s))].filter((n) => n !== placeName(k));
const placeFull = (k) => { const o = placeOthers(k); return placeName(k) + (o.length ? `（${o.join('・')}を含む）` : ''); };
const ID_BASIS = { official: '防衛省の表の同定', dprk: '北朝鮮側の発表による同定', hq: 'こちらの推定による同定', cns: 'CNS の同定' };

// ---- 切り替え ----
function route() {
  const r = parseHash(location.hash);
  if (r.redirect) history.replaceState(null, '', r.redirect);
  if (r.launch) { const l = S.byId[r.launch]; if (l) { S.sel = l; ensureVisible(l); } }
  if (r.spec && S.missiles[r.spec]) S.specKey = r.spec;
  const view = r.view;
  S.view = view;
  for (const n of ['map', 'trends', 'specs']) $('v-' + n).hidden = n !== view;
  document.querySelectorAll('.tabs a').forEach((a) => a.setAttribute('aria-current', a.dataset.view === view ? 'page' : 'false'));
  if (view === 'map') renderMap();
  if (view === 'trends') renderTrends();
  if (view === 'specs') renderSpecs();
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
const filterNames = { missile: (k) => shortName(k), site: placeName };
function setFilter(f) { S.f = { ...f, site: resolvePlace(S.places, f.site) }; syncFilterInputs(); renderMap(); }
function setupFilters() {
  const yrs = []; for (let y = S.years[1]; y >= S.years[0]; y--) yrs.push(y);
  $('f-y0').innerHTML = '<option value="">はじめ</option>' + yrs.slice().reverse().map((y) => `<option>${y}</option>`).join('');
  $('f-y1').innerHTML = '<option value="">いま</option>' + yrs.map((y) => `<option>${y}</option>`).join('');
  $('f-years').innerHTML = YEAR_PRESETS.map((p) => `<button type="button" data-k="${p.key}">${esc(p.label)}</button>`).join('');
  const mc = {}; let none = 0;
  for (const l of S.L) { const k = l.missile?.key; if (k) mc[k] = (mc[k] || 0) + 1; else none++; }
  const ms = Object.keys(mc).sort((a, b) => mc[b] - mc[a]);
  $('f-missile').innerHTML = `<option value="">すべて（${ms.length} 種）</option>` + ms.map((k) => `<option value="${esc(k)}">${esc(shortName(k))}（${mc[k]}）</option>`).join('') + `<option value="_none">弾種不明（${none}）</option>`;
  const sc = {};
  for (const l of S.L) if (l.place) sc[l.place] = (sc[l.place] || 0) + 1;
  const ss = Object.keys(sc).sort((a, b) => sc[b] - sc[a]);
  $('f-site').innerHTML = `<option value="">すべて（${ss.length} か所）</option>` + ss.map((k) => `<option value="${esc(k)}">${esc(placeFull(k))}（${sc[k]}）</option>`).join('');
  const updYears = () => {
    const y0 = $('f-y0').value ? +$('f-y0').value : null, y1 = $('f-y1').value ? +$('f-y1').value : null;
    setFilter({ ...S.f, d0: null, y0, y1: y0 != null && y1 != null && y1 < y0 ? y0 : y1 });
  };
  for (const id of ['f-y0', 'f-y1']) $(id).addEventListener('change', updYears);
  $('f-missile').addEventListener('change', () => setFilter({ ...S.f, missile: $('f-missile').value }));
  $('f-site').addEventListener('change', () => setFilter({ ...S.f, site: $('f-site').value }));
  $('f-years').addEventListener('click', (e) => { const b = e.target.closest('button[data-k]'); if (b) setFilter(applyYearPreset(S.f, b.dataset.k, TODAY)); });
  $('f-outcome').addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) setFilter({ ...S.f, outcome: b.dataset.v }); });
  $('f-est').addEventListener('click', () => setFilter({ ...S.f, est: !S.f.est }));
  $('f-clear').addEventListener('click', () => setFilter({ ...EMPTY_FILTER }));
  $('filters').addEventListener('submit', (e) => e.preventDefault());
  const tg = $('filter-toggle');
  $('filters').dataset.open = 'false';
  const openFilters = (o) => { $('filters').dataset.open = String(o); tg.setAttribute('aria-expanded', String(o)); };
  tg.addEventListener('click', () => openFilters($('filters').dataset.open !== 'true'));
  // スマホ：条件の欄を閉じて地図へ移る
  $('f-go').addEventListener('click', () => { openFilters(false); $('v-map').querySelector('.stage').scrollIntoView({ behavior: 'smooth', block: 'start' }); });
  syncFilterInputs();
}
function syncFilterInputs() {
  $('f-y0').value = S.f.y0 ?? ''; $('f-y1').value = S.f.y1 ?? '';
  $('f-missile').value = S.f.missile; $('f-site').value = S.f.site;
  const yp = yearPresetOf(S.f, TODAY);
  $('f-years').querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.k === yp)));
  if (!yp) $('f-fine').open = true;
  $('f-outcome').querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.v === S.f.outcome)));
  $('f-est').setAttribute('aria-pressed', String(S.f.est));
  const parts = filterParts(S.f, filterNames);
  $('f-sum').textContent = parts.length ? parts.join('・') : 'すべて';
  $('f-clear').hidden = isEmptyFilter(S.f);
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
  $('f-count').textContent = `${F.length} / ${S.L.length} 発${hidden ? `（推定の弧 ${hidden} 発は隠す）` : ''}`;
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
  const mc = l.missile || {};
  const classLine1 = !mk && mc.class ? `区分は${mc.class_basis === 'official' ? '防衛省の表' : 'CNS'}による` : null;
  const kindLine = [l.kind_text ? `発表の表記：${l.kind_text}${l.kind_certain === false ? '（可能性）' : ''}` : null, mc.text ? `防衛省の弾種の表：${mc.text}` : null, idb ? `弾種は${idb}` : classLine1].filter(Boolean).join(' ／ ');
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
  // 発射の前 14 日〜当日に掛かる出来事
  const near = S.signs ? eventsBefore(S.signs, l.date) : [];
  const nearHtml = near.length ? `<div class="box"><div class="bh">発射の前 ${CARD_BEFORE} 日〜当日にあった出来事</div><ul class="near">${near.map((e) => `<li><span class="num">${esc(spanText(e))}</span> <a href="${esc(e.source_url)}" rel="noopener">${esc(e.name)}</a></li>`).join('')}</ul></div>` : '';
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
    </dl>
    ${src ? `<details class="srcbox"><summary>出典と確度</summary><div class="src">${src}</div></details>` : ''}
    ${prof ? `<div class="box profile"><div class="bh">高度×距離の断面${others.length ? `（薄い線は同じ弾種の ${others.length} 発）` : ''}</div>${prof}</div>` : ''}
    ${habit}
    ${nearHtml}
    ${mk ? `<div class="links"><a class="pri" href="#specs=${esc(mk)}">弾種の諸元</a></div>` : ''}`;
  const go = (d) => select(S.byId[sibs[idx + d]]);
  if ($('c-prev')) $('c-prev').onclick = () => go(-1);
  if ($('c-next')) $('c-next').onclick = () => go(1);
}

// 年の棒：期間の外は薄く、年の一部だけが期間に入る年は、入る発を濃く・外の発を薄く重ねる
const yearClass = (y) => (y.state === 'in' ? '' : y.state);
const yearLabel = (y) => `${y.year} 年 ${y.shots} 発${y.state === 'part' ? `（期間内 ${y.inShots} 発）` : ''}`;
function yearBar(y, max, H) {
  const h = y.shots ? Math.max(2, Math.round(y.shots / max * H)) : 0;
  const inner = y.state === 'part' && y.shots ? `<i style="height:${Math.round(y.inShots / y.shots * 100)}%"></i>` : '';
  return `<span class="b" style="height:${h}px">${inner}</span>`;
}

function renderTimeline() {
  const ys = yearBars(S.L, S.f, S.years[0], S.years[1]);
  const max = Math.max(1, ...ys.map((y) => y.shots));
  const one = S.f.y0 != null && S.f.y0 === S.f.y1 ? S.f.y0 : null;
  $('tl-note').textContent = one ? `${one} 年に絞り込み中（もう一度押すと戻す）` : '年を押すとその年に絞る';
  $('bars').innerHTML = ys.map((y) => {
    return `<button type="button" data-y="${y.year}" aria-pressed="${one === y.year}" class="${yearClass(y)}" aria-label="${yearLabel(y)}"><span class="c">${y.shots || ''}</span>${yearBar(y, max, 56)}<span class="y">${String(y.year).slice(2)}</span></button>`;
  }).join('');
  $('bars').onclick = (e) => {
    const b = e.target.closest('button[data-y]'); if (!b) return;
    const y = +b.dataset.y;
    S.f = one === y ? { ...S.f, y0: null, y1: null, d0: null } : { ...S.f, y0: y, y1: y, d0: null };
    syncFilterInputs(); renderMap();
  };
  if (!renderTimeline.done) { renderTimeline.done = true; $('bars').scrollLeft = $('bars').scrollWidth; }
}

// ---- 傾向と分析 ----
// 出来事 1 系列の行。開くと、窓・期間ごとの比べ・区分ごとの数・出来事の一覧
function signRow(s, dates) {
  const doc = S.signs, first = s.periods[0], accompany = s.mode !== 'full';
  const cell = (p) => {
    const head = accompany ? `伴った ${countText(p).with}` : `${p.ratio == null ? '' : `<b class="r-${esc(p.verdict)}">${ratioText(p.ratio)}</b> `}<span class="vd v-${esc(p.verdict)}">${esc(verdictText(p))}</span>`;
    return `<span class="sp"><span class="per">${esc(periodLabel(p))}</span><span class="hd">${head}</span></span>`;
  };
  const cls = CLASSES.filter((c) => s.classes?.[c.key]).map((c) => { const x = s.classes[c.key], t = partText(x.with, x.launch_days); return [`<span class="nb">${esc(c.label)}</span>`, `${t.share ? `<b>${t.share}</b>` : ''}${t.count}`]; });
  const evs = eventsOf(doc, s, dates), until = isImagery(s) ? imageryUntil(doc, TODAY) : '';
  const said = s.periods.map((p) => [p, detailText(p)]).filter(([, t]) => t).map(([p, t]) => `<p class="note">${esc(periodLabel(p))}：${esc(t)}</p>`).join('');
  const nums = listTable(['', ...s.periods.map((p) => esc(periodLabel(p)))], detailRows(s).map(([k, xs]) => [esc(k), ...xs.map((x) => `<span class="num">${esc(x)}</span>`)]));
  return `<details class="sign"><summary><span class="nm">${esc(s.name)}${until ? `<small>${esc(until)}</small>` : ''}</span>${s.periods.map(cell).join('')}</summary><div class="body">
      <p class="note">窓は、${esc(windowText(s))}。${accompany ? '発射を受けて組まれた訓練が混ざるので、当たった数・倍率・判定は出さない。' : ''}</p>${isImagery(s) && doc.imagery ? `<p class="note">出典は <a href="${esc(doc.imagery.source_url)}" rel="noopener">${esc(doc.imagery.source_name)}</a>。日付は記事の公開日。${esc(imageryLine(doc))}</p><p class="note">${esc(IMAGERY_KIND)}</p>` : ''}${nums}${said}
      ${cls.length ? `<h3>区分ごとの、窓に入った発射日（${esc(periodLabel(first))}）</h3>${listTable(['区分', '伴った'], cls)}` : ''}
      <h3>出来事（${evs.length} 件）</h3>${listTable(['日付', isImagery(s) ? '場所' : '出来事', '窓の中の発射日'], evs.map((e) => [esc(spanText(e)).split(/(?<=〜)/).map((x) => `<span class="num nb">${x}</span>`).join('<wbr>'), `<a href="${esc(e.source_url)}" rel="noopener">${esc(eventLabel(s, e))}</a>`, e.launches.length ? e.launches.map(dateCell).join('・') : '<span class="muted">無い</span>']))}
    </div></details>`;
}
function signsHtml() {
  const doc = S.signs;
  if (!doc) return '';
  const dates = S.E.map((e) => e.date), first = doc.series[0].periods[0];
  return `<section class="sec pk t-before"><div class="sh">BEFORE // 発射の前後にあった出来事</div>
    ${movedSeries(doc).map((s) => `<p class="lead">${esc(signLine(s))}</p>`).join('')}
    <div class="signs">${doc.series.map((s) => signRow(s, dates)).join('')}</div>
    ${how(`<p class="note">${esc(first.from)}〜${esc(doc.asof)} の全部の発射日で数え、期間・弾種・発射地・成否の絞り込みは当てない。窓は、演習が始まりの 3 日前〜終わりの 3 日後、記念日・党の会議・最高人民会議・閲兵式が始まりの 3 日前〜終わりの日${doc.imagery ? '、試験場の画像の報告が報告の翌日〜14 日後。画像の報告は、最初の記事が出た 2018 年 4 月から数える' : ''}。「伴った」は、窓に入った発射日。「当たった」は、窓に発射日があった出来事で、キー・リゾルブとフォール・イーグルのように窓の重なる演習は、それぞれ数える。</p>
    <p class="note">発射は数日のうちに続くことがあり、年によって多さも違うので、続いた発射をひとまとまりのまま前後 ${doc.rule.move} 日の中で動かし、出来事の前後に今と同じくらい集まることがどれだけあるかを数えた。偶然ではめったに起きない集まり方（20 回に 1 回以下）なら「ふだんより多い」とし、件数が少なくて差を見つけられない出来事は「判断できない」とした。</p>
    <p class="note">「ふだん」は、同じ時期の前後 ${doc.rule.move} 日。倍率は、窓に入った発射日の数が、動かした時の平均の何倍か。「ふだんより多い」は 20 回に 1 回以下を弱い、200 回に 1 回以下を強いとし、「ふだんより少ない」は 40 回に 1 回以下を弱い、200 回に 1 回以下を強いとする。どちらでもない時は、発射が 2 倍なら半分以上の割合で「多い」と見つかる物を「2 倍の増えは見えない」、3 倍なら見つかる物を「3 倍の増えは見えない」、3 倍でも見つからない物を「件数が足りず判断できない」に分け、前の 2 つは行に「はっきりした差は無い」と出す。${esc(totalsText(doc))}${esc(missingLine(doc))}</p>`)}</section>`;
}
const WATCH = [
  '北朝鮮が出す航行警報・衛星打上げの予告の期間',
  { text: '米韓・日米韓の演習の日程と、それに向けた北朝鮮の声明', sign: 'exercise-command' },
  '米軍の弾道ミサイル観測機の日本海への展開の報道',
  '西海・新浦などの試験場の衛星画像の変化',
];
// 見るものの 1 行。突き合わせの数がある行には、その文を添える
function watchRow(w) {
  const s = w.sign && S.signs?.series.find((x) => x.key === w.sign);
  return `<li><span>${esc(w.text ?? w)}${s ? `<small>${esc(signLine(s, { newest: true }))}</small>` : ''}</span></li>`;
}
const pct = (x) => (x == null ? '—' : `${Math.round(x * 100)}%`);
// 朝・昼・夜と日の出からの差に数える回の名（頭の文・表の小さい字・年ごとの表の見出しで同じ名を使う）
const TIMED = '時刻の分かる';
const deg3 = (d) => String(Math.round(d)).padStart(3, '0') + '°';
function siteRowHtml(r) {
  const pk = r.peak ? `${pad(r.peak.start)}〜${pad(r.peak.end)} 時台 <b>${pct(r.peak.share)}</b><small>n=${r.timeN}${r.timeProv ? `・<span class="nb">推定 ${r.timeProv} を除く</span>` : ''}</small>` : '<span class="muted nb">時刻の記載なし</span>';
  const bg = r.bearing ? `${deg3(r.bearing.min)}〜${deg3(r.bearing.max)}<small>中央値 ${deg3(r.bearing.median)}・<span class="nb">n=${r.bearing.n}</span>${r.bearingProv ? `・<span class="nb">推定 ${r.bearingProv} を除く</span>` : ''}</small>` : '<span class="muted">—</span>';
  const ms = r.missiles.length ? r.missiles.map((m) => `${esc(shortName(m.key))} <b>${pct(m.share)}</b>`).join('<br>') + `<small>n=${r.launches} 発</small>` : '<span class="muted">弾種不明</span>';
  const rg = r.rangeMedian != null ? `<b>${nf(r.rangeMedian)} km</b><small>n=${r.rangeN}${r.rangeProv ? `・<span class="nb">推定 ${r.rangeProv} を除く</span>` : ''}</small>` : `<span class="muted">—</span>${r.rangeProv ? `<small class="nb">推定 ${r.rangeProv} を除く</small>` : ''}`;
  const others = placeOthers(r.key);
  const cs = CLASSES.filter((c) => r.classes[c.key] || c.key === NO_CLASS).map((c) => `<span class="nb">${esc(c.label)} <b>${r.classes[c.key]}</b></span>`).join('・');
  const dp = r.parts.n ? Object.keys(DAYPART_LABEL).map((k) => `<span class="nb">${DAYPART_LABEL[k]} <b>${r.parts[k]}</b></span>`).join('・') + `<small>${TIMED}回 ${r.parts.n}</small>` : '<span class="muted nb">時刻の記載なし</span>';
  const td = (label, html) => `<td data-l="${label}">${html}</td>`;
  return `<tr data-site="${esc(r.key)}"><th scope="row"><button type="button" data-site="${esc(r.key)}">${esc(placeName(r.key))}${others.length ? `<small>${esc(others.join('・'))}を含む</small>` : ''}</button></th>
    ${td('回数', `<b>${r.events}</b> 回<small>${r.launches} 発</small>`)}${td('最後に使った日', `<span class="num nb">${esc(r.last)}</span>`)}${td('区分ごとの発数', cs)}${td('朝・昼・夜の回数', dp)}${td('多い時間帯', pk)}${td('多い弾種', ms)}${td('方位の範囲', bg)}${td('飛距離の中央値', rg)}</tr>`;
}
// 日付・名前・数を並べる小さい表。rows は欄の HTML の並び
const listTable = (heads, rows) => `<table class="cmp list"><thead><tr>${heads.map((h) => `<th scope="col">${h}</th>`).join('')}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
// 数え方の説明は、節の終わりに畳む
const how = (html) => foldBox('数え方', html);
const foldBox = (title, body) => `<details class="yearbox"><summary>${title}</summary>${body}</details>`;
const dateCell = (d) => `<span class="num nb">${esc(d)}</span>`;
const placesCell = (ks) => (ks.length ? ks.map((k) => `<span class="nb">${esc(placeName(k))}</span>`).join('・') : '<span class="muted">発射地不明</span>');
function renderTrends() {
  const st = S.stats, el = $('v-trends');
  // 時刻・曜日・月・発射地・続けて撃つ傾向は、どれも絞り込みを当てた発と回から数える
  const T = trendsData(S.L, S.E, S.f, TODAY, S.missiles);
  const { F, EV } = T;
  const parts = filterParts(S.f, filterNames);
  const hs = T.hours, pk = hs.peak;
  const hot = (i) => hs.n && ((i - pk.start + 24) % 24) < PEAK_WIDTH;
  const wk = T.weekdays, wmax = Math.max(...wk);
  const rows = T.sites;
  const sg = T.salvo, fu = T.follow;
  // 今とその前（期間の絞り込みは当てない）。節の頭の文は、今の最多の区分の割合を今とその前で並べる
  const { now: nw, prev: pv } = T.shift;
  const dp = dominantPart(nw.parts);
  const nowLead = compareLine({ now: { k: dp ? nw.parts[dp] : 0, n: nw.parts.n }, prev: { k: dp ? pv.parts[dp] : 0, n: pv.parts.n }, fact: dp ? DAYPART_LABEL[dp] : '', scope: TIMED });
  const spanCell = (r) => `<small><span>${esc(r.from)}</span>〜<span>${esc(r.to)}</span></small>`;
  const countCell = (r) => `<td><b>${r.events}</b> 回・<b>${r.launches}</b> 発<small>${TIMED}回 ${r.parts.n}</small></td>`;
  // 朝・昼・夜の欄。文は partText が組む（母数が足りなければ数だけ、0 なら「—」）
  const partCell = (p, k) => { const s = partText(p[k], p.n); return `<td>${s.share ? `<b>${s.share}</b>` : ''}${s.count}</td>`; };
  const partRows = Object.keys(DAYPART_LABEL).map((k) => `<tr><th scope="row">${DAYPART_LABEL[k]}</th>${partCell(nw.parts, k)}${partCell(pv.parts, k)}</tr>`).join('');
  // 発射地と区分の行。区分の割合の母数は、区分の分かる発。今もその前も 0 発の区分は行にしない（不明の行は必ず出す）
  const pw = T.places, side = [[nw, pw.now], [pv, pw.prev]];
  const twoCells = (fn) => side.map(([r, p]) => `<td>${fn(r, p)}</td>`).join('');
  const placeRows = `<tr><th scope="row">発射地の数</th>${twoCells((r, p) => `<b>${p.rows.length}</b> か所<small>発射地の分かる回 ${p.n}</small>`)}</tr>
        <tr><th scope="row">うち初めて</th>${twoCells((r, p) => `<b>${p.fresh.length}</b> か所`)}</tr>`;
  // 「〇 発（〇%）」の欄。割合は母数が足りるときだけ
  const countShare = (k, n) => { const s = partText(k, n).share; return `<td><b>${k}</b> 発${s ? `<span class="muted">（${s}）</span>` : ''}</td>`; };
  const classRow = (c) => `<tr><th scope="row">${esc(c.label)}</th>${side.map(([r]) => countShare(r.classes.by[c.key], r.classes.known)).join('')}</tr>`;
  const classRows = `<tr class="sub"><th scope="row">区分の分かる発</th>${twoCells((r) => `<b>${r.classes.known}</b> 発`)}</tr>${CLASSES.filter((c) => c.key !== NO_CLASS && (nw.classes.by[c.key] || pv.classes.by[c.key])).map(classRow).join('')}
        <tr><th scope="row">区分が不明の発</th>${twoCells((r) => `<b>${r.classes.by[NO_CLASS]}</b> 発`)}</tr>`;
  const grouped = Object.keys(S.places.byKey).length ? '近い発射地（5 km 以内）は 1 か所と数える。' : '';
  // 発射地の入れ替わり
  const swapNew = pw.now.fresh.length ? listTable(['初めて使った日', '発射地', `直近 ${NOW_MONTHS} か月`], pw.now.fresh.map((r) => [dateCell(r.first), placesCell([r.key]), `<b>${r.events}</b> 回`])) : '<p class="note">無い。</p>';
  const swapGone = pw.gone.length ? listTable([`その前の ${PREV_MONTHS} か月`, '発射地', '最後に使った日'], pw.gone.map((r) => [`<b>${r.events}</b> 回`, placesCell([r.key]), dateCell(r.last)])) : '<p class="note">無い。</p>';
  const classPlaceRows = T.classPlaces.map((c) => [`<span class="nb">${esc(CLASS_LABEL[c.key])}</span><small>${c.n} 発</small>`,
    [...c.rows.map((r) => `<span class="nb">${esc(placeName(r.key))} <b>${r.n}</b></span>`), c.more ? `<span class="nb">同じ数がほかに ${c.more} か所</span>` : ''].filter(Boolean).join('・') + (c.unsited ? `<small>発射地不明 ${c.unsited} 発</small>` : '')]);
  const cnsCell = (e) => (e.cns_shots != null ? `<b>${e.cns_shots}</b> 発` : '記録なし');
  // 1 回の発数を、防衛省の発表と CNS の記録で並べる
  const sm = T.shots, sc = T.cnsShots, sb = T.shotsBoth;
  const shotRow = (label, k) => `<tr><th scope="row">${label}</th>${[sm, sc].map((x) => { const p = partText(x[k], x.n); return `<td>${p.share ? `<b>${p.share}</b>` : ''}${p.count}</td>`; }).join('')}</tr>`;
  const shotTable = `<table class="cmp"><thead><tr><td></td><th scope="col">防衛省の発表<small>${sm.n} 回</small></th><th scope="col">CNS の記録<small>${sc.n} 回</small></th></tr></thead>
        <tbody>${shotRow('1 発', 'one')}${shotRow('2 発', 'two')}${shotRow('3 発以上', 'more')}${sm.open ? shotRow('数字なし', 'open') : ''}</tbody></table>
        ${sb.n ? `<small>両方に発数のある ${sb.n} 回のうち、CNS の方が多い ${sb.more} 回・同じ ${sb.same} 回・少ない ${sb.less} 回</small>` : ''}${sm.n ? '<small>「少なくとも〇発」の発表は、その数で数える。</small>' : ''}`;
  // 何を撃つか
  const ty = T.types, seen = CLASSES.filter((c) => c.key === NO_CLASS || ty.some((y) => y.by[c.key])), ib = T.idBasis;
  const partDay = (y) => (y.from ? `${y.from.slice(5).replace('-', '/')}〜` : '');
  const typeTable = `<p class="note xhint" hidden>表は横に送れる →</p><div class="xscroll"><table class="cmp years"><thead><tr><th scope="col">年</th>${seen.map((c) => `<th scope="col">${esc(c.label)}</th>`).join('')}<th scope="col">計</th></tr></thead><tbody>${ty.map((y) => `<tr${y.n ? '' : ' class="zero"'}><th scope="row">${y.year}${y.from ? `<small>${partDay(y)}</small>` : ''}</th>${seen.map((c) => `<td>${y.by[c.key]}</td>`).join('')}<td>${y.n}</td></tr>`).join('')}</tbody></table></div>`;
  const pp = T.propellants;
  // 割合の母数は、推進方式の分かる発（NOW の区分と同じ形）。不明は発数だけ
  const propCells = (fn) => [pp.now, pp.prev].map((p) => `<td><b>${fn(p)}</b> 発</td>`).join('');
  const propRows = `<tr><th scope="row">推進方式の分かる発</th>${propCells((p) => p.known)}</tr>`
    + PROPELLANTS.filter((k) => k !== '不明').map((k) => `<tr><th scope="row">${k}</th>${countShare(pp.now.by[k], pp.now.known)}${countShare(pp.prev.by[k], pp.prev.known)}</tr>`).join('')
    + `<tr><th scope="row">不明の発</th>${propCells((p) => p.by['不明'])}</tr>`;
  const fm = T.firsts;
  // 年ごとの行。0 回の年は行ごと、朝・昼・夜に数える回が無い年は朝・昼・夜の欄を薄く描く
  const yearTr = (y) => `<tr${y.events ? (y.parts.n ? '' : ' class="nt"') : ' class="zero"'}><th scope="row">${y.year}</th><td>${y.events}</td><td>${y.launches}</td><td>${y.parts.morning}</td><td>${y.parts.day}</td><td>${y.parts.night}</td><td>${y.parts.n}</td></tr>`;
  // 日の出からの差。節の頭の文は日の出の前後の回の割合を今とその前で並べ、棒は絞り込みに追う
  const sun = T.sun;
  const sunLead = compareLine({ now: { k: nw.parts.core, n: nw.parts.n }, prev: { k: pv.parts.core, n: pv.parts.n }, fact: '日の出の 30 分前〜60 分後', scope: TIMED });
  const sunOut = [sun.skipped ? `時刻の記載が無い回・推定の時刻の回・発射地の座標が無い回（${sun.skipped} 回）` : '', sun.noRows ? `発ごとの記録が無い回（${sun.noRows} 回）` : ''].filter(Boolean).join('と');
  const periodOn = S.f.y0 != null || S.f.y1 != null || !!S.f.d0;
  // 月と、7 日以内に続く束。束の行の文は bundleText が組む
  const mo = T.months, mmax = Math.max(...mo);
  const bt = bundleText(T.clusters);
  const bundleHtml = bt
    ? `${esc(bt.head[0])}<b>${esc(bt.head[1])}</b>${esc(bt.head[2])}${bt.lines.map((s) => `<small>${esc(s)}</small>`).join('')}`
    : '<span class="muted">7 日以内に続いた発射日は無い</span>';
  // 年ごと（地図の年ごとの数と同じ数え方）
  const ys = yearBars(S.L, S.f, S.years[0], S.years[1]);
  const ymax = Math.max(1, ...ys.map((y) => y.shots));
  const part = ys.find((y) => y.state === 'part');
  // 次の発射の予想（すべての回の間隔から）
  const evs = S.E.slice().sort((a, b) => (a.id < b.id ? -1 : 1)), last = evs[evs.length - 1];
  const lastL = S.byId[last.launches[0]];
  const iv = intervalStats(S.E.map((e) => e.date));
  const q = st.days_between_events?.quartiles || iv.quartiles;
  const w = nextWindow(last.date, q, TODAY);
  const stateText = { before: `窓の前（窓の始まりまで ${w.q1 - w.elapsed} 日）`, in: '窓の中', after: `窓を過ぎた（窓の終わりから ${w.elapsed - w.q3} 日）` }[w.state];
  // 頭は結論の行だけ。押した行の下に、その根拠の図と表が開く（開いた行は、絞り込みで描き直しても開いたまま）
  const toLastYear = () => { const yb = el.querySelector('.ybars'); if (yb) yb.scrollLeft = yb.scrollWidth; };
  const open = renderTrends.open ??= new Set();
  const row = (key, label, r, body) => `<details class="fold" data-k="${key}"${open.has(key) ? ' open' : ''}><summary><span class="fk">${esc(label)}</span><span class="fh">${esc(r.head)}</span><span class="fs">${esc(r.sub)}</span></summary><div class="fbody">${body}</div></details>`;
  const filterHtml = `<div class="t-filter"><span>数える範囲：<b>${esc(parts.length ? parts.join('・') : 'すべての記録')}</b>（${EV.length} 回・${F.length} 発）</span>
    <span class="t-fbtn"><a href="#map" id="t-tomap">地図で絞り込む</a>${isEmptyFilter(S.f) ? '' : '<button type="button" id="t-clear">解除</button>'}</span></div>`;
  const filtered = !isEmptyFilter(S.f);
  el.innerHTML = `${filtered ? filterHtml : ''}<div class="folds">${[
    row('next', '次の発射', nextRow(w, last.date), `<section class="sec t-next"><div class="sh-row"><span class="sh">NEXT LAUNCH // 次の発射の予想</span>
      <span class="muted">前回 ${esc(last.date)} ${esc(v(lastL?.time_jst) || '')} ${esc(lastL ? siteName(lastL) : '')} ／ 経過 ${w.elapsed} 日</span></div>
    <div class="big"><span class="glow-n">${w.from.slice(5)} → ${w.to.slice(5)}</span><span>発射の間隔の中ほど半分（${w.q1}〜${w.q3} 日、${st.days_between_events?.n ?? iv.n} 回の間隔）。中央値なら ${w.mid.slice(5)}</span></div>
    ${windowRuler(w, matchMedia('(max-width: 760px)').matches ? { W: 400, fs: 16 } : { W: 820 })}
    <div class="state">今日は<b>${stateText}</b>。間隔は ${S.years[0]}〜${S.years[1]} 年のすべての回から数える。</div>
    <div class="sh" style="margin-top:14px">WATCH // 見るもの</div>
    <ul class="watch">${WATCH.map(watchRow).join('')}</ul></section>`),
    row('when', 'いつ撃つか', whenRow(T.shift), `<div class="t-top">
    <section class="sec pk t-now"><div class="sh">NOW // 朝・昼・夜</div>
      <p class="lead">${esc(nowLead)}</p>
      <table class="cmp"><thead><tr><td></td><th scope="col">直近 ${NOW_MONTHS} か月${spanCell(nw)}</th><th scope="col">その前の ${PREV_MONTHS} か月${spanCell(pv)}</th></tr></thead>
        <tbody><tr><th scope="row">回・発</th>${countCell(nw)}${countCell(pv)}</tr>${partRows}</tbody></table>
      <details class="yearbox"><summary>年ごとに見る</summary>
        <table class="cmp years"><thead><tr><th scope="col">年</th><th scope="col">回</th><th scope="col">発</th><th scope="col">朝</th><th scope="col">昼</th><th scope="col">夜</th><th scope="col">${TIMED}回</th></tr></thead>
          <tbody>${T.years.map(yearTr).join('')}</tbody></table></details>
      ${how(`<p class="note">朝は日の出の 30 分前〜180 分後、夜は日没の 30 分後〜日の出の 30 分前、昼はその間。回の 1 発目の時刻で数え、時刻の記載が無い回・推定の時刻の回・発射地の座標が無い回は朝・昼・夜に数えない。発の数は、発ごとの記録がある発だけで、記録の無い回の発は入らない。期間の絞り込みは当てない。</p>`)}</section>
    <section class="sec t-sun"><div class="sh">SUNRISE // 日の出からの差</div>
      <p class="lead">${esc(sunLead)}</p>
      ${hBars(sun.bins, { hot: (i) => sun.bins[i].label === '日の出', label: '日の出からの差ごとの回数（60 分刻み）' })}
      ${sun.today ? `<p class="sun-today">今日の${esc(placeName(sun.today.key))}の日の出は <b>${hhmm(sun.today.rise)}</b>、日没は <b>${hhmm(sun.today.set)}</b>。</p>` : ''}
      ${how(`<p class="note">棒は 60 分刻みで、「日の出」の行は日の出から 59 分後まで。棒の差し色と、値の後ろの差し色の数字は、直近 ${NOW_MONTHS} か月の分。${sunOut ? `${sunOut}は数えない。` : ''}${periodOn ? `「直近 ${NOW_MONTHS} か月は…」の行は期間の絞り込みを当てない。` : ''}</p>`)}</section>
  </div>
  <div class="t-habits">
    <section class="sec pk t-hour"><div class="sh">HOUR // 発射の時刻（日本時間）</div>
      <p class="lead">${hs.n ? `時刻の分かる ${hs.n} 発のうち <b>${pk.n} 発（${pct(pk.share)}）</b>が ${pad(pk.start)}〜${pad(pk.end)} 時台。` : '時刻の分かる発が無い。'}</p>
      ${hBars(hs.counts.map((n, i) => ({ label: pad(i), n })), { hot, label: '時刻ごとの発数（日本時間、0〜23 時）' })}
      ${how(`<p class="note">${[hs.missing ? `時刻の記載が無い ${hs.missing} 発` : '', hs.prov ? `推定の時刻の ${hs.prov} 発` : ''].filter(Boolean).join('と')}${hs.missing || hs.prov ? 'は数えない。' : ''}差し色は最も多い ${PEAK_WIDTH} 時間。</p>`)}</section>
    <div class="t-side">
      <section class="sec t-week"><div class="sh">WEEKDAY // 曜日（日本時間）</div>
        <p class="lead">${EV.length ? `${EV.length} 回のうち最多は<b>${esc(wk.map((n, i) => (n === wmax ? WEEKDAYS[i] + '曜' : null)).filter(Boolean).join('・'))}</b>（${wmax} 回）。` : esc(fewLine(0))}</p>
        ${hBars(wk.map((n, i) => ({ label: WEEKDAYS[i], n })), { hot: (i) => wk[i] === wmax && wmax > 0, label: '曜日ごとの回数' })}</section>
      <section class="sec t-month"><div class="sh">MONTH // 月</div>
        <p class="lead">${esc(monthLine(mo))}</p>
        ${hBars(mo.map((n, i) => ({ label: String(i + 1), n })), { hot: (i) => mo[i] === mmax && mmax > 0, label: '月ごとの回数（1〜12 月）' })}</section>
    </div>
  </div>`),
    row('where', 'どこから撃つか', whereRow(pw, placeName, S.f.site), `<section class="sec pk t-sites"><div class="sh-row"><span class="sh">SITES // 発射地ごとの癖</span><span class="muted">行を押すと地図でその発射地に絞る<span class="t-scrollhint" hidden>。表は横に送れる</span></span></div>
    ${rows.length ? `<div class="tscroll"><table class="habits"><thead><tr><th>発射地</th><th>回数</th><th>最後に使った日</th><th>区分ごとの発数</th><th>朝・昼・夜の回数</th><th>多い時間帯</th><th>多い弾種</th><th>方位の範囲</th><th>飛距離の中央値</th></tr></thead><tbody>${rows.map(siteRowHtml).join('')}</tbody></table></div>` : `<p class="note">数える範囲に ${SITE_MIN_EVENTS} 回以上の発射地が無い。</p>`}
    <table class="cmp"><thead><tr><td></td><th scope="col">直近 ${NOW_MONTHS} か月</th><th scope="col">その前の ${PREV_MONTHS} か月</th></tr></thead><tbody>${placeRows}</tbody></table>
    <div class="t-swap"><div><h3>直近 ${NOW_MONTHS} か月に初めて使った発射地</h3>${swapNew}</div>
      <div><h3>その前に ${GONE_MIN} 回以上使い、直近 ${NOW_MONTHS} か月は 0 回の発射地</h3>${swapGone}</div></div>
    ${foldBox('区分ごとの発射地（発の多い順に 3 つ）', classPlaceRows.length ? listTable(['区分', '発射地と発数'], classPlaceRows) : '<p class="note">無い。</p>')}
    ${foldBox(`同じ回に 2 つ以上の発射地から撃った回（${T.multi.length} 回）`, T.multi.length ? listTable(['日付', '発射地'], T.multi.map((x) => [dateCell(x.event.date), placesCell(x.places)])) : '<p class="note">無い。</p>')}
    ${how(`<p class="note">数える範囲で ${SITE_MIN_EVENTS} 回以上の発射地（${rows.length} か所）。${grouped}n は各欄の母数。時間帯は最も多い ${PEAK_WIDTH} 時間の割合。推定の時刻・方位・飛距離は数えず、除いた数を添える。「初めて」は、記録の中で最初に使った日がその期間に入る発射地。発射地の数と入れ替わりは期間の絞り込みを当てない。</p>`)}</section>`),
    row('what', '何を撃つか', whatRow(T.shift), `<section class="sec t-types"><div class="sh">TYPES // 何を撃つか</div>
    <table class="cmp"><thead><tr><td></td><th scope="col">直近 ${NOW_MONTHS} か月</th><th scope="col">その前の ${PREV_MONTHS} か月</th></tr></thead><tbody>${classRows}</tbody></table>
    <div class="t-types2"><div>
      ${ty.length ? `<p class="lead">${esc(typesLine(ty))}</p>${stackLegend(seen)}
      ${stackBars(ty.map((y) => ({ label: String(y.year), sub: partDay(y), by: y.by, n: y.n })), seen, { label: `年ごとの区分の発数（${TYPES_FROM} 年から）`, unit: ' 発' })}
      ${foldBox('年ごとの数を表で見る', typeTable)}` : `<p class="lead">数える範囲に ${TYPES_FROM} 年からの年が無い。</p>`}
      ${how(`<p class="note">弾種の同定：${ib.official ? `防衛省 ${ib.official} 発・` : ''}CNS ${ib.cns} 発${ib.other ? `・そのほか ${ib.other} 発` : ''}・不明 ${ib.none} 発${ib.classOnly ? `（うち ${ib.classOnly} 発は区分だけ分かる）` : ''}。数える範囲のすべての発（${F.length} 発）の内訳。</p>`)}
    </div><div>
      <h3>固体燃料と液体燃料</h3>
      <table class="cmp"><thead><tr><td></td><th scope="col">直近 ${NOW_MONTHS} か月<small>${pp.now.n} 発</small></th><th scope="col">その前の ${PREV_MONTHS} か月<small>${pp.prev.n} 発</small></th></tr></thead><tbody>${propRows}</tbody></table>
      ${how(`<p class="note">弾種の諸元の推進方式で分ける。弾種が不明の発と、推進方式の記載が無い弾種の発は不明。割合は、推進方式の分かる発の中の割合。${periodOn ? '期間の絞り込みは当てない。' : ''}</p>`)}
      ${foldBox(`${NEW_FROM} 年から初めて撃たれた弾種（${fm.length} 種）`, fm.length ? listTable(['初めての日', '弾種', '発射地'], fm.map((l) => [dateCell(l.date), esc(shortName(l.missile.key)), placesCell(l.place ? [l.place] : [])])) : '<p class="note">無い。</p>')}
    </div></div></section>
  <section class="sec t-years"><div class="sh">YEARS // 年ごとの発射数</div>
    <div class="ybars" role="img" aria-label="年ごとの発射数">${ys.map((y) => `<span class="${yearClass(y)}" title="${yearLabel(y)}"><span class="c">${y.shots || ''}</span>${yearBar(y, ymax, 64)}<span class="y">${String(y.year).slice(2)}</span></span>`).join('')}</div>
    ${how(`<p class="note">地図の画面の年ごとの数と同じ数え方（発の数）。弾種・発射地・成否の絞り込みを当て、期間の外の年は薄く描く。${part ? `一部だけ期間に入る ${part.year} 年は、${S.f.d0.slice(5).replace('-', '/')} から後の発だけを濃く描く。` : ''}</p>`)}</section>`),
    row('salvo', '続けて撃つか', salvoRow(T.clusters), `<section class="sec t-salvo"><div class="sh">SALVO // 続けて撃つ傾向</div>
    <dl class="kv">
      <dt>1 発目から 2 発目まで</dt><dd>${sg.n ? `中央値 <b>${nf(sg.median)} 分</b><small>中ほど半分は ${nf(sg.q1)}〜${nf(sg.q3)} 分・2 発の時刻が分かる ${sg.n} 回${sg.same ? `（2 発に同じ時刻が付いた ${sg.same} 回を除く）` : ''}</small>` : `<span class="muted">2 発の時刻が分かる回が無い</span>${sg.same ? `<small>2 発に同じ時刻が付いた ${sg.same} 回を除く</small>` : ''}`}</dd>
      <dt>1 回の発数</dt><dd>${shotTable}</dd>
      <dt>3 日以内に次の回</dt><dd><b>${pct(fu.share)}</b><small>前の回から 1〜3 日で次の回が来た ${fu.near} / ${fu.n} 回${fu.same ? `。同じ日の別の回は ${fu.same} 回` : ''}</small></dd>
      <dt>7 日以内に続く束</dt><dd>${bundleHtml}</dd>
    </dl>
    ${foldBox(`CNS の記録で ${BIG_SALVO} 発以上の回（${T.big.length} 回）`, T.big.length ? listTable(['日付', '防衛省', 'CNS', '発射地'], T.big.map((x) => [dateCell(x.event.date), esc(modShotsText(x.event)), cnsCell(x.event), placesCell(x.places)])) : '<p class="note">無い。</p>')}</section>`),
    S.signs ? row('events', '前後の出来事', eventsRow(S.signs), signsHtml()) : '',
  ].join('')}</div>${filtered ? '' : filterHtml}`;
  el.querySelectorAll('.fold').forEach((d) => d.addEventListener('toggle', () => { open[d.open ? 'add' : 'delete'](d.dataset.k); if (d.open) toLastYear(); }));
  el.querySelector('.habits')?.addEventListener('click', (e) => {
    const r = e.target.closest('[data-site]'); if (!r) return;
    S.f = { ...S.f, site: r.dataset.site }; syncFilterInputs();
    location.hash = '#map';
  });
  // 表が横に送れる幅のときだけ、送れることを書く
  const ts = el.querySelector('.tscroll'), hint = el.querySelector('.t-scrollhint');
  if (ts && hint) {
    const upd = () => { hint.hidden = ts.scrollWidth <= ts.clientWidth + 1; };
    upd();
    if (!renderTrends.ro) { renderTrends.ro = new ResizeObserver(() => { const t = $('v-trends').querySelector('.tscroll'), hh = $('v-trends').querySelector('.t-scrollhint'); if (t && hh) hh.hidden = t.scrollWidth <= t.clientWidth + 1; }); }
    renderTrends.ro.disconnect(); renderTrends.ro.observe(ts);
  }
  // 畳んだ表が横に送れるときは、送れることを書き、右の端を薄くする（送り切ったら戻す）
  const xs = el.querySelector('.xscroll'), xh = el.querySelector('.xhint');
  if (xs && xh) {
    const upd = () => { xh.hidden = xs.scrollWidth <= xs.clientWidth + 1; xs.classList.toggle('more', xs.scrollLeft + xs.clientWidth < xs.scrollWidth - 1); };
    xs.addEventListener('scroll', upd, { passive: true });
    xs.closest('details').addEventListener('toggle', upd);
    renderTrends.xro?.disconnect(); renderTrends.xro = new ResizeObserver(upd); renderTrends.xro.observe(xs);
  }
  toLastYear();
  if ($('t-clear')) $('t-clear').onclick = () => { S.f = { ...EMPTY_FILTER }; syncFilterInputs(); renderTrends(); };
}

// ---- 諸元 ----
function launchCount(key) { return S.L.filter((l) => l.missile?.key === key).length; }
function figHtml(imgs) {
  return imgs.map((im) => `<figure><a href="${esc(im.page_url || im.image_url)}" rel="noopener"><img src="${esc(BASE + im.file)}" alt="${esc(im.caption)}" loading="lazy"></a>
      <figcaption>${esc(im.caption)}</figcaption></figure>`).join('');
}
function creditHtml(im) {
  const lic = im.license_url ? `<a href="${esc(im.license_url)}" rel="noopener">${esc(im.license)}</a>` : esc(im.license);
  return `<li><a href="${esc(im.page_url || im.image_url)}" rel="noopener">${esc(im.caption)}</a> <span>${esc(im.author || im.media || '')}${im.author || im.media ? '、' : ''}${lic}</span></li>`;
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
  const credits = [...imgs, ...lnch.flatMap((x) => x.images || [])];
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
    <section class="sec"><div class="sh">SPLIT // 出典どうしの割れ</div><p class="split">${esc(m.notes || '出典どうしの割れの記載はない。')}</p>
      <details class="srcbox"><summary>出典</summary>
        <div class="fl">諸元</div><ul class="srcs">${srcs || '<li>—</li>'}</ul>
        ${credits.length ? `<div class="fl">画像（作者と利用条件）</div><ul class="srcs">${credits.map(creditHtml).join('')}</ul>` : ''}
      </details>
    </section>
  </div>`;
  $('s-pick').onchange = (e) => { location.hash = '#specs=' + e.target.value; };
  if ($('s-onmap')) $('s-onmap').onclick = (e) => { e.preventDefault(); S.f = { ...EMPTY_FILTER, est: S.f.est, missile: m.key }; syncFilterInputs(); const last = S.L.filter((l) => l.missile?.key === m.key).pop(); if (last) S.sel = last; location.hash = last ? '#launch=' + last.id : '#map'; };
}
const FIELD_JA = { range_km: '射程', range_flown_km: '実績の飛距離', propellant: '燃料', stages: '段数', launchers: '発射台', length_m: '全長', diameter_m: '直径', launch_mass_t: '発射重量', warhead: '弾頭', status: '配備', name_dprk: '北朝鮮の呼び名', first_flight: '初飛行', trajectory: '軌道', class: '区分', name_ja: '名前', names_other: '別名' };
const fieldName = (f) => FIELD_JA[f] || f;

main().catch((e) => {
  console.error(e);
  $('loading').textContent = 'データを読み込めませんでした。時間をおいて開き直してください。';
});
