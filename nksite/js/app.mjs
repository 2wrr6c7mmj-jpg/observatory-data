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
import { routeText, neighbors, byMonth } from './mapui.mjs';
import { DAYPART_LABEL } from './rhythm.mjs';
import { NOW_MONTHS, PREV_MONTHS } from './shift.mjs';
const NOW = `この ${NOW_MONTHS / 12} 年`, PREV = `その前の ${PREV_MONTHS / 12} 年`;
import { nextRow, whenRow, whereRow, whatRow, salvoRow, eventsRow } from './summary.mjs';
import { tight, fewLine, compareLine, monthLine, partText, bundleText, typesLine, modShotsText, shotsText, sharedText } from './findings.mjs';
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

const S = { L: [], E: [], stats: null, status: null, specs: null, sites: {}, places: placeIndex(null), signs: null, geo: null, f: { ...EMPTY_FILTER }, sel: null, view: 'map', specKey: null, specOpen: false, specTap: null, jumpAt: -1e9, step: null, listN: 20, back: false, fKey: '', more: false };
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
  $('counts').innerHTML = `<span>${S.E.length}回</span><span>${S.L.length}発</span><span>最新 ${esc(S.status.last)}</span>`;
  map = new MissileMap($('map'), { land: land, sites: sites.sites, bases: sites.bases }, { onSelect: (l) => select(l, true) });
  setupFilters();
  setupMapButtons();
  S.sel = S.L[S.L.length - 1];
  $('loading').hidden = true;
  window.addEventListener('hashchange', route);
  document.addEventListener('click', (e) => { if (e.target.closest?.('a[href^="#"], [data-site], #s-onmap')) S.jumpAt = performance.now(); }, true);
  route();
}

// ---- 名前 ----
const shortName = (key) => (S.missiles[key]?.name_ja || key).replace(/（.*?）/g, '');
function missileLabel(l) {
  const k = l.missile?.key;
  if (k) return S.missiles[k]?.name_ja || k;
  if (l.kind === 'slv') return '衛星の打ち上げ（ロケットの種類は不明）';
  const c = classOf(l);
  if (c !== NO_CLASS) return `${CLASS_FULL[c]}（名前は不明）`;
  return l.missile?.text || '種類不明';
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
const ID_BASIS = { official: '防衛省の表', dprk: '北朝鮮の発表', hq: 'このサイトの推定', cns: 'CNS の記録' };

const CLASS_FULL = { SRBM: '短距離弾道ミサイル', MRBM: '準中距離弾道ミサイル', IRBM: '中距離弾道ミサイル', ICBM: '大陸間弾道ミサイル（ICBM）', SLBM: '潜水艦発射弾道ミサイル', HGV: '極超音速滑空ミサイル', SLV: '衛星打ち上げロケット' };
const FLIGHT = { 通常: '山なりに飛ぶ', '変則（引き起こし）': '落ちる途中で再び上昇する', 滑空: '滑空して飛ぶ' };
const KIND_JA = { 装輪の発射台付き車両: 'タイヤ式の車両', 装軌の発射台付き車両: 'キャタピラ式の車両', 固定の発射台: '地上に固定した発射台', サイロ: '地下の発射施設', 水中の発射台: '水中の設備' };
const EDITION = { 初報: '第 1 報', 続報: '続報', 落下推定: '落下したとみられるとの発表' };
// 推定の札を押さえた時に出す、値の出どころ（データの qual から）
function estWhy(q) {
  const m = /^弾種の実績の中央値（n=(\d+)）/.exec(q || '');
  if (m) return `同じミサイルの過去 ${m[1]} 発から推定`;
  if (/^諸元の射程/.test(q || '')) return 'このミサイルの射程から推定';
  if (/^飛距離/.test(q || '')) return '飛んだ距離から推定';
  if (/^最高高度/.test(q || '')) return '最高高度から推定';
  if (/^変則軌道/.test(q || '')) return '低く飛ぶミサイルなので 50 km までと推定';
  return 'このサイトの推定';
}

// ---- 切り替え ----
function route() {
  const r = parseHash(location.hash);
  if (r.redirect) history.replaceState(null, '', r.redirect);
  if (r.launch) { const l = S.byId[r.launch]; if (l) { S.sel = l; ensureVisible(l); } }
  if (r.view === 'specs') S.specOpen = !!S.missiles[r.spec];
  if (S.specOpen && r.view === 'specs') S.specKey = r.spec;
  const view = r.view, moved = view !== S.view;
  S.view = view;
  if (view !== 'map') S.back = false;
  for (const n of ['map', 'trends', 'specs']) $('v-' + n).hidden = n !== view;
  document.querySelectorAll('.tabs a').forEach((a) => a.setAttribute('aria-current', a.dataset.view === view ? 'page' : 'false'));
  if (view === 'map') renderMap();
  if (view === 'trends') renderTrends();
  if (view === 'specs') renderSpecs();
  // 画面の中のリンクやボタンで別の画面へ移ったら上から見せる（「戻る」では、ブラウザが戻した位置のままにする。
  // ミサイルを名指しで開いた時は、renderSpecs がその行を出す）
  const jumped = performance.now() - S.jumpAt < 1000; S.jumpAt = -1e9;
  if (moved && jumped && !(view === 'specs' && S.specOpen && ONECOL.matches)) window.scrollTo(0, 0);
}

// 直接開いた発が絞り込みで隠れていれば、絞り込みを戻す
function ensureVisible(l) {
  if (!filterLaunches([l], S.f).length) { S.f = { ...EMPTY_FILTER, est: S.f.est }; syncFilterInputs(); }
}

const PHONE = matchMedia('(max-width: 760px)');
const ONECOL = matchMedia('(max-width: 1180px)');   // ミサイルの画面が 1 列になる幅（nk.css と合わせる）
const LIST_STEP = 20;   // スマホの一覧で、一度に足す回の数
function select(l, fromMap) {
  // スマホの一覧で選んだ時は、押した行が指の下から動かないようにする
  const row = () => $('recent').querySelector(`button[data-id="${CSS.escape(l.id)}"]`);
  const y0 = fromMap === 'list' && PHONE.matches ? row()?.getBoundingClientRect().top : null;
  S.sel = l;
  const h = '#launch=' + l.id;
  if (location.hash !== h) history.replaceState(null, '', h);
  renderMap();
  if (y0 != null) { const b = row(); if (b) { window.scrollBy(0, b.getBoundingClientRect().top - y0); b.focus({ preventScroll: true }); } }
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
  $('f-missile').innerHTML = `<option value="">すべて（${ms.length} 種）</option>` + ms.map((k) => `<option value="${esc(k)}">${esc(shortName(k))}（${mc[k]}）</option>`).join('') + `<option value="_none">種類不明（${none}）</option>`;
  const sc = {};
  for (const l of S.L) if (l.place) sc[l.place] = (sc[l.place] || 0) + 1;
  const ss = Object.keys(sc).sort((a, b) => sc[b] - sc[a]);
  $('f-site').innerHTML = `<option value="">すべて（${ss.length} か所）</option>` + ss.map((k) => `<option value="${esc(k)}">${esc(placeFull(k))}（${sc[k]}）</option>`).join('');
  // スマホ：4 つの条件を、欄を開かずに 1 つずつ選ぶ
  $('q-years').innerHTML = '<option value="all">期間</option>' + YEAR_PRESETS.filter((p) => p.key !== 'all').map((p) => `<option value="${p.key}">${esc(tight(p.label))}</option>`).join('')
    + '<option value="range" hidden disabled>年の範囲</option><optgroup label="1年だけ見る">' + yrs.map((y) => `<option value="y${y}">${y}年</option>`).join('') + '</optgroup>';
  for (const [k, name] of [['missile', 'ミサイル'], ['site', '発射地']]) {
    $('q-' + k).innerHTML = $('f-' + k).innerHTML; $('q-' + k).options[0].textContent = name;
    $('q-' + k).addEventListener('change', () => setFilter({ ...S.f, [k]: $('q-' + k).value }));
  }
  $('q-outcome').addEventListener('change', () => setFilter({ ...S.f, outcome: $('q-outcome').value }));
  $('q-years').addEventListener('change', () => {
    const k = $('q-years').value;
    if (k === 'range') return;
    setFilter(/^y\d/.test(k) ? { ...S.f, d0: null, y0: +k.slice(1), y1: +k.slice(1) } : applyYearPreset(S.f, k, TODAY));
  });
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
  $('q-years').value = yp || (S.f.y0 != null && S.f.y0 === S.f.y1 ? 'y' + S.f.y0 : 'range');
  $('q-missile').value = S.f.missile; $('q-site').value = S.f.site; $('q-outcome').value = S.f.outcome;
  for (const [k, on] of [['years', yp !== 'all'], ['missile', S.f.missile], ['site', S.f.site], ['outcome', S.f.outcome]]) $('q-' + k).classList.toggle('on', !!on);
  $('f-outcome').querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.v === S.f.outcome)));
  $('f-est').setAttribute('aria-pressed', String(S.f.est));
  const parts = filterParts(S.f, filterNames);
  $('f-sum').textContent = parts.length ? parts.join('・') : 'すべて';
  $('f-clear').hidden = isEmptyFilter(S.f);
}

// 一覧の、今の発射の行へ戻る。地図で前後の発射へ移っていれば、その行が出るまで一覧を延ばす
function backToList() {
  const i = recentEvents(filterLaunches(S.L, S.f)).findIndex((e) => e.event === S.sel?.event);
  S.back = false;
  S.listN = Math.max(S.listN, Math.ceil((i + 1) / LIST_STEP) * LIST_STEP);
  renderMap();
  const b = $('recent').querySelector('[aria-current="true"]');
  if (b) { b.scrollIntoView({ block: 'center' }); b.focus({ preventScroll: true }); }
}

function setupMapButtons() {
  $('m-in').onclick = () => map.zoomBy(1.3);
  $('m-out').onclick = () => map.zoomBy(1 / 1.3);
  $('m-rl').onclick = () => map.rotateBy(-15);
  $('m-rr').onclick = () => map.rotateBy(15);
  $('m-tilt').onclick = () => map.cycleTilt();
  $('m-home').onclick = () => map.resetView();
  $('m-legend').onclick = () => { const o = $('legend').classList.toggle('open'); $('m-legend').setAttribute('aria-expanded', String(o)); $('m-legend').textContent = o ? '閉じる' : '凡例'; };
  $('more-list').onclick = () => { S.listN += LIST_STEP; renderMap(); };
  PHONE.addEventListener('change', () => renderMap());
  ONECOL.addEventListener('change', () => { if (S.view === 'specs') renderSpecs(); });
  // スマホで 1 本指でなぞった時（ページが動く）に、地図の動かし方を知らせる
  let t = 0;
  $('map').addEventListener('onefinger', () => { $('hint2').hidden = false; clearTimeout(t); t = setTimeout(() => { $('hint2').hidden = true; }, 1500); });
}

// ---- 地図の画面 ----
function renderMap() {
  if (S.view !== 'map') return;
  const F = filterLaunches(S.L, S.f);
  // 条件が変わったら（どの画面から変えても）、一覧は初めから並べる
  const fKey = JSON.stringify(S.f);
  if (fKey !== S.fKey) { S.fKey = fKey; S.listN = LIST_STEP; S.back = false; }
  // 選んだ発が絞り込みから外れたら、選択を解いて絞り込みの中の最新の発へ移す
  // （当てはまる発射が無くて選択が空になった後も、条件を戻せばまた選ぶ）
  if (!F.includes(S.sel) && (S.sel || F.length)) {
    S.sel = F[F.length - 1] || null;
    const h = S.sel ? '#launch=' + S.sel.id : '#map';
    if (location.hash !== h) history.replaceState(null, '', h);
  }
  const sel = S.sel;
  map.setData(F, sel, S.f);
  const hidden = F.filter((l) => !drawable(l, S.f)).length;
  $('f-count').textContent = `${F.length === S.L.length ? '' : `${S.L.length}発のうち `}${F.length}発${hidden ? `（うち ${hidden}発は推定の線なので、地図では隠した）` : ''}`;
  // 一覧
  const ev = recentEvents(F);
  S.step = neighbors(ev, sel?.event);
  const rowHtml = (e) => {
    const l0 = e.launches[0], cur = sel && sel.event === e.event;
    const evn = S.evById[e.event], n = evn?.shots ?? (evn?.shots_text?.startsWith('数発') ? '数' : evn?.min_shots ?? e.launches.length), more = evn?.shots == null && evn?.min_shots != null && n !== '数';
    const open = cur && PHONE.matches ? `<div class="pick"><p>${esc(missileLabel(l0))}<br>${esc(routeText(l0, l0.site?.key || l0.site?.text ? siteName(l0) : ''))}</p><button type="button" data-tomap>地図で見る ↑</button></div>` : '';
    return `<li><button type="button" data-id="${esc(l0.id)}" aria-current="${cur}"><span class="d"><span class="full">${esc(e.date)}</span><span class="day">${+e.date.slice(8)}日</span></span><span class="s">${esc(siteName(l0))}</span><span class="n">${esc(n)}発${more ? '以上' : ''}</span></button>${open}</li>`;
  };
  // スマホは月ごとに区切り、20 回ずつ出す。パソコンは欄の中で送れるので全部を並べる
  const shown = PHONE.matches ? ev.slice(0, S.listN) : ev;
  $('recent').innerHTML = !ev.length ? '<li class="empty">当てはまる発射はありません</li>'
    : PHONE.matches ? byMonth(shown, ev).map((m) => `<li class="mon"><span>${m.label}</span><span>${m.n}回</span></li>${m.events.map(rowHtml).join('')}`).join('') : ev.map(rowHtml).join('');
  $('more-list').hidden = shown.length === ev.length;
  $('more-list').textContent = `さらに${Math.min(LIST_STEP, ev.length - shown.length)}回を表示（残り${ev.length - shown.length}回）`;
  $('recent').onclick = (e) => {
    if (e.target.closest('[data-tomap]')) { S.back = true; renderCard(S.sel); $('v-map').querySelector('.stage').scrollIntoView({ block: 'start' }); $('c-back').focus({ preventScroll: true }); return; }
    const b = e.target.closest('button[data-id]'); if (b) select(S.byId[b.dataset.id], 'list');
  };
  const cur = $('recent').querySelector('[aria-current="true"]');
  if (cur && !PHONE.matches) cur.scrollIntoView({ block: 'nearest' });
  renderCard(sel);
  renderTimeline();
}

function valTag(x) {
  const b = basisOf(x);
  if (!b) return '';
  if (b === 'provisional') return `<span class="tag prov" title="${esc(estWhy(x.qual))}">推定</span>`;
  return `<span class="tag">${BASIS_LABEL[b] || b}</span>`;
}
function kmVal(x) {
  const n = v(x);
  if (n == null) return '<span class="muted">不明</span>';
  const approx = x.qual && x.qual.includes('約') ? '約 ' : '';
  const over = x.qual && x.qual.includes('超え') ? ' 超' : '';
  return `<span class="num">${approx}${nf(n)} km${over}</span>${valTag(x)}`;
}

function renderCard(l) {
  const el = $('card');
  if (!l) { el.innerHTML = '<p class="muted">発射を選んでください</p>'; return; }
  const ev = S.evById[l.event], sibs = ev ? ev.launches : [l.id], idx = sibs.indexOf(l.id);
  const t = v(l.time_jst), g = launchGeom(l);
  const shots = ev ? shotsText(ev) : '—';
  const shared = (x) => (v(x) != null && sharedText(ev) ? `<span class="muted">（${esc(sharedText(ev))}）</span>` : '');
  const brg = v(l.bearing_deg);
  const orbit = l.irregular === true ? '変則的（途中で上昇するなど）' : l.irregular === false ? '通常（山なり）' : '<span class="muted">不明</span>';
  const ft = fallText(l.impact);
  const fall = ft.none ? `<span class="muted">${esc(ft.text)}</span>` : `${esc(ft.text)}${ft.prov ? '<span class="tag prov">推定</span>' : ''}`;
  const src = (l.sources || []).map((s) => {
    return `<div><a href="${esc(s.url)}" rel="noopener">${esc(s.org)}</a>${s.edition ? `（${esc(EDITION[s.edition] || s.edition)}）` : ''}</div>`;
  }).join('');
  const mk = l.missile?.key;
  const idb = l.missile?.id_basis ? ID_BASIS[l.missile.id_basis] || '' : '';
  const mc = l.missile || {};
  const by = idb || (!mk && mc.class ? { official: '防衛省の表', jcs: '韓国軍の発表' }[mc.class_basis] || 'CNS の記録' : '');
  // 発表の言葉は、その発に防衛省か韓国軍の発表がある時だけ出す（CNS で足した発の言葉は CNS の呼び名）
  const org = ['防衛省', '韓国軍'].find((o) => (l.sources || []).some((x) => x.org.startsWith(o)));
  const said = org && l.kind_text && l.kind_text !== '弾道ミサイル' ? `${org}の発表では「${l.kind_text}」${l.kind_certain === false && !/可能性|何らか/.test(l.kind_text) ? 'と推定' : ''}` : null;
  const listed = mc.text && mc.text !== missileLabel(l) ? `防衛省の表では「${mc.text}」` : null;
  const shown = (by === '防衛省の表' && listed) || (by === '韓国軍の発表' && said);
  const kindLine = [said, listed, by && !shown ? `ミサイルの種類は${by.startsWith('CNS') ? ' ' : ''}${by}による` : null].filter(Boolean).join('。');
  // 断面
  const others = mk ? S.L.filter((x) => x.missile?.key === mk && x.id !== l.id).map(launchGeom).filter(Boolean) : [];
  const prof = g ? profile({ range: g.range, apogee: g.apogee, estimated: g.estimated }, others.slice(0, 60).map((o) => ({ range: o.range, apogee: o.apogee, estimated: o.estimated }))) : '';
  // 地点の癖
  let habit = '';
  if (l.site?.lat != null) {
    const h = siteHabit(S.L, l.site.lat, l.site.lon, 30);
    const pk = h.peak ? `${Math.round(h.peak.share * 100)}%` : '—';
    const pkl = h.peak ? `${pad(h.peak.start)}〜${pad(h.peak.end)} 時台` : '時刻は不明';
    const bm = h.bearingMedian != null ? `${dirName(h.bearingMedian)}` : '—';
    const parts = [];
    const provNote = h.rangeProvN ? `（推定の ${h.rangeProvN} 発を除く）` : '';
    if (h.rangeMin != null) parts.push(`飛んだ距離は ${nf(h.rangeMin)}〜${nf(h.rangeMax)} km、真ん中の値は ${nf(h.rangeMedian)} km${provNote}。`);
    else if (h.rangeProvN) parts.push('飛んだ距離が分かる発射はない。');
    if (h.topMissile) parts.push(`いちばん多いのは${esc(shortName(h.topMissile.key))}（${h.topMissile.n} 発）。`);
    habit = `<div class="box"><div class="bh">この付近からの発射（30 km 以内）</div><div class="habit">
      <div><b>${h.events}</b><span>回（${h.firstYear} 年から）</span></div>
      <div><b>${pk}</b><span>${h.peak ? `${pkl}に撃った` : pkl}</span></div>
      <div><b>${bm}</b><span>飛んだ方向（真ん中の値）</span></div></div>${parts.length ? `<p>${parts.join('')}</p>` : ''}</div>`;
  }
  // 発射の前 14 日〜当日に掛かる出来事
  const near = S.signs ? eventsBefore(S.signs, l.date) : [];
  const nearHtml = near.length ? `<div class="box"><div class="bh">発射までの ${CARD_BEFORE} 日間にあった出来事</div><ul class="near">${near.map((e) => `<li><span class="num">${esc(spanText(e))}</span> <a href="${esc(e.source_url)}" rel="noopener">${esc(e.name)}</a></li>`).join('')}</ul></div>` : '';
  const step = (k, d, label) => `<button type="button" id="c-${k}" ${d ? '' : 'disabled'}>${label}</button>`;
  el.innerHTML = tight(`
    <div class="steps">${step('older', S.step?.older, '‹ 前の発射')}${step('newer', S.step?.newer, '次の発射 ›')}</div>
    ${S.back ? '<button type="button" class="back" id="c-back">一覧に戻る ↓</button>' : ''}
    <div class="top-row"><span class="tid">選んだ発射</span>
      <span class="nav"${sibs.length > 1 ? '' : ' hidden'}><button type="button" id="c-prev" aria-label="同じ日の前の 1 発" ${idx <= 0 ? 'disabled' : ''}>‹</button>${sibs.length} 発のうち ${idx + 1} 発目<button type="button" id="c-next" aria-label="同じ日の次の 1 発" ${idx >= sibs.length - 1 ? 'disabled' : ''}>›</button></span></div>
    <div>
      <div class="when">${+l.date.slice(5, 7)}月${+l.date.slice(8)}日 ${t ? esc(t) : ''}<small>${esc(l.date.slice(0, 4))}年${t ? '' : '・時刻は不明'}</small>${t ? valTag(l.time_jst) : ''}</div>
      <div class="what">${esc(missileLabel(l))}</div>
      <div class="route">${esc(routeText(l, l.site?.key || l.site?.text ? siteName(l) : ''))}</div>
      ${g ? '' : '<div class="what-sub">落ちた位置が分からないので、地図に線は出ない。</div>'}
    </div>
    <details class="more"${!PHONE.matches || S.more ? ' open' : ''}><summary>詳しく見る</summary><div class="more-b">
    ${kindLine ? `<div class="what-sub">${esc(kindLine)}</div>` : ''}
    <dl>
      <dt>撃った数</dt><dd>${esc(shots)}</dd>
      <dt>発射地</dt><dd>${esc(siteName(l))}${l.site?.text && l.site.text !== siteName(l) ? `<span class="muted">（${esc(l.site.text)}）</span>` : ''}${l.site?.basis ? valTag(l.site) : ''}</dd>
      <dt>飛んだ方向</dt><dd>${brg != null ? `${dirName(brg)}<span class="muted">（真北から右回りに ${Math.round(brg)} 度）</span>${valTag(l.bearing_deg)}` : `<span class="muted">${esc(l.direction_text || '不明')}</span>`}</dd>
      <dt>最高高度</dt><dd>${kmVal(l.apogee_km)}${shared(l.apogee_km)}</dd>
      <dt>飛んだ距離</dt><dd>${kmVal(l.range_km)}${shared(l.range_km)}</dd>
      <dt>飛び方</dt><dd>${orbit}</dd>
      <dt>落ちた場所</dt><dd>${fall}</dd>
      <dt>結果</dt><dd>${OUTCOME_LABEL[outcomeOf(l)]}</dd>
    </dl>
    ${src ? `<details class="srcbox"><summary>出典</summary><div class="src">${src}</div></details>` : ''}
    ${prof ? `<div class="box profile"><div class="bh">飛んだ高さと距離${others.length ? `（薄い線は、同じミサイルのほかの ${others.length} 発）` : ''}</div>${prof}</div>` : ''}
    ${habit}
    ${nearHtml}
    ${mk ? `<div class="links"><a class="pri" href="#specs=${esc(mk)}">このミサイルの性能を見る</a></div>` : ''}
    </div></details>`);
  el.querySelector('.more').addEventListener('toggle', (e) => { if (PHONE.matches) S.more = e.target.open; });
  // 続けて押せるように、描き直した後も同じボタンに焦点を戻す
  for (const [k, e] of [['older', S.step?.older], ['newer', S.step?.newer]]) $('c-' + k).onclick = () => { select(S.byId[e.launches[0].id]); ($('c-' + k).disabled ? $(k === 'older' ? 'c-newer' : 'c-older') : $('c-' + k)).focus({ preventScroll: true }); };
  if ($('c-back')) $('c-back').onclick = backToList;
  const go = (d) => select(S.byId[sibs[idx + d]]);
  if ($('c-prev')) $('c-prev').onclick = () => go(-1);
  if ($('c-next')) $('c-next').onclick = () => go(1);
}

// 年の棒：期間の外は薄く、年の一部だけが期間に入る年は、入る発を濃く・外の発を薄く重ねる
const yearClass = (y) => (y.state === 'in' ? '' : y.state);
const yearLabel = (y) => `${y.year} 年 ${y.shots} 発${y.state === 'part' ? `（選んだ期間は ${y.inShots} 発）` : ''}`;
function yearBar(y, max, H) {
  const h = y.shots ? Math.max(2, Math.round(y.shots / max * H)) : 0;
  const inner = y.state === 'part' && y.shots ? `<i style="height:${Math.round(y.inShots / y.shots * 100)}%"></i>` : '';
  return `<span class="b" style="height:${h}px">${inner}</span>`;
}

function renderTimeline() {
  const ys = yearBars(S.L, S.f, S.years[0], S.years[1]);
  const max = Math.max(1, ...ys.map((y) => y.shots));
  const one = S.f.y0 != null && S.f.y0 === S.f.y1 ? S.f.y0 : null;
  $('tl-note').textContent = one ? `${one} 年だけを表示中（もう一度押すと戻る）` : '年を押すと、その年だけを表示';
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
    const head = accompany ? `前後に撃った日 ${countText(p).with}` : `${p.ratio == null ? '' : `<b class="r-${esc(p.verdict)}">${ratioText(p.ratio)}</b> `}<span class="vd v-${esc(p.verdict)}">${esc(verdictText(p))}</span>`;
    return `<span class="sp"><span class="per">${esc(periodLabel(p))}</span><span class="hd">${head}</span></span>`;
  };
  const cls = CLASSES.filter((c) => s.classes?.[c.key]).map((c) => { const x = s.classes[c.key], t = partText(x.with, x.launch_days); return [`<span class="nb">${esc(c.label)}</span>`, `${t.share ? `<b>${t.share}</b>` : ''}${t.count}`]; });
  const evs = eventsOf(doc, s, dates), until = isImagery(s) ? imageryUntil(doc, TODAY) : '';
  const says = s.periods.map((p) => [periodLabel(p), detailText(p)]).filter(([, t]) => t), one = says.length > 1 && says.every(([, t]) => t === says[0][1]);
  const said = (one ? [['', says[0][1]]] : says).map(([k, t]) => `<p class="note">${k ? `${esc(k)}：` : ''}${esc(t)}</p>`).join('');
  const nums = listTable(['', ...s.periods.map((p) => esc(periodLabel(p)))], detailRows(s).map(([k, xs]) => [esc(k), ...xs.map((x) => `<span class="num">${esc(x)}</span>`)]));
  return `<details class="sign"><summary><span class="nm">${esc(s.name)}${until ? `<small>${esc(until)}</small>` : ''}</span>${s.periods.map(cell).join('')}</summary><div class="body">
      <p class="note">${esc(windowText(s))}の発射を数えた。${accompany ? '発射を受けて行われた訓練も含まれるので、倍率は出していない。' : ''}</p>${isImagery(s) && doc.imagery ? `<p class="note">出典は <a href="${esc(doc.imagery.source_url)}" rel="noopener">${esc(doc.imagery.source_name)}</a>。日付は記事の公開日。${esc(imageryLine(doc))}</p><p class="note">${esc(IMAGERY_KIND)}</p>` : ''}${nums}${said}
      ${cls.length ? `<h3>撃ったミサイルの種類（${esc(periodLabel(first))}）</h3>${listTable(['種類', '撃った日のうち、出来事と重なった割合'], cls)}` : ''}
      <h3>出来事（${evs.length} 件）</h3>${listTable(['日付', isImagery(s) ? '場所' : '出来事', '前後の発射'], evs.map((e) => [esc(spanText(e)).split(/(?<=〜)/).map((x) => `<span class="num nb">${x}</span>`).join('<wbr>'), `<a href="${esc(e.source_url)}" rel="noopener">${esc(eventLabel(s, e))}</a>`, e.launches.length ? e.launches.map(dateCell).join('・') : '<span class="muted">なし</span>']))}
    </div></details>`;
}
function signsHtml() {
  const doc = S.signs;
  if (!doc) return '';
  const dates = S.E.map((e) => e.date), first = doc.series[0].periods[0];
  return `<section class="sec pk t-before"><div class="sh">演習や記念日の前後の発射</div>
    ${movedSeries(doc).map((s) => `<p class="lead">${esc(signLine(s))}</p>`).join('')}
    <div class="signs">${doc.series.map((s) => signRow(s, dates)).join('')}</div>
    ${how(`<p class="note">${esc(first.from)}〜${esc(doc.asof)} の発射で計算した。地図の絞り込みは反映しない。演習は始まる 3 日前から終わった 3 日後まで、記念日・会議・閲兵式は 3 日前から当日（最終日）まで${doc.imagery ? '、衛星画像の報告は翌日から 14 日後まで' : ''}の発射を数えた。</p>
    <p class="note">「ふだん」は、その前後 ${doc.rule.move} 日の発射の多さ。北朝鮮は数日続けて撃つことがあるので、続いた発射は 1 つのまとまりとして扱い、偶然でも起きる程度の差かどうかを確かめた。多い方は 20 回に 1 回、少ない方は 40 回に 1 回も起きない差なら「やや多い」「やや少ない」、200 回に 1 回も起きない差なら「多い」「少ない」とした。</p>
    <p class="note">${esc(totalsText(doc))}${esc(missingLine(doc))}</p>`)}</section>`;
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
const TIMED = '時刻が分かる';
const deg3 = (d) => String(Math.round(d)).padStart(3, '0') + '°';
function siteRowHtml(r) {
  const pk = r.peak ? `${pad(r.peak.start)}〜${pad(r.peak.end)} 時台 <b>${pct(r.peak.share)}</b><small>${r.timeN} 発で計算${r.timeProv ? `・<span class="nb">推定 ${r.timeProv} を除く</span>` : ''}</small>` : '<span class="muted nb">時刻は不明</span>';
  const bg = r.bearing ? `${deg3(r.bearing.min)}〜${deg3(r.bearing.max)}<small>真ん中 ${deg3(r.bearing.median)}・<span class="nb">${r.bearing.n} 発で計算</span>${r.bearingProv ? `・<span class="nb">推定 ${r.bearingProv} を除く</span>` : ''}</small>` : '<span class="muted">—</span>';
  const ms = r.missiles.length ? r.missiles.map((m) => `${esc(shortName(m.key))} <b>${pct(m.share)}</b>`).join('<br>') + `<small>${r.launches} 発で計算</small>` : '<span class="muted">種類不明</span>';
  const rg = r.rangeMedian != null ? `<b>${nf(r.rangeMedian)} km</b><small>${r.rangeN} 発で計算${r.rangeProv ? `・<span class="nb">推定 ${r.rangeProv} を除く</span>` : ''}</small>` : `<span class="muted">—</span>${r.rangeProv ? `<small class="nb">推定 ${r.rangeProv} を除く</small>` : ''}`;
  const others = placeOthers(r.key);
  const cs = CLASSES.filter((c) => r.classes[c.key] || c.key === NO_CLASS).map((c) => `<span class="nb">${esc(c.label)} <b>${r.classes[c.key]}</b></span>`).join('・');
  const dp = r.parts.n ? Object.keys(DAYPART_LABEL).map((k) => `<span class="nb">${DAYPART_LABEL[k]} <b>${r.parts[k]}</b></span>`).join('・') + `<small>${TIMED}回 ${r.parts.n}</small>` : '<span class="muted nb">時刻は不明</span>';
  const td = (label, html) => `<td data-l="${label}">${html}</td>`;
  return `<tr data-site="${esc(r.key)}"><th scope="row"><button type="button" data-site="${esc(r.key)}">${esc(placeName(r.key))}${others.length ? `<small>${esc(others.join('・'))}を含む</small>` : ''}</button></th>
    ${td('回数', `<b>${r.events}</b> 回<small>${r.launches} 発</small>`)}${td('最後に使った日', `<span class="num nb">${esc(r.last)}</span>`)}${td('種類ごとの発数', cs)}${td('朝・昼・夜の回数', dp)}${td('多い時間帯', pk)}${td('多いミサイル', ms)}${td('撃った方向（北0°・東90°）', bg)}${td('飛距離（真ん中の値）', rg)}</tr>`;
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
  const spanCell = (r) => `<small><span>${esc(r.from)}</span>〜<span>${esc(r.to)}</span></small>`;
  const countCell = (r) => `<td><b>${r.events}</b> 回・<b>${r.launches}</b> 発<small>${TIMED}回 ${r.parts.n}</small></td>`;
  // 朝・昼・夜の欄。文は partText が組む（母数が足りなければ数だけ、0 なら「—」）
  const partCell = (p, k) => { const s = partText(p[k], p.n); return `<td>${s.share ? `<b>${s.share}</b>` : ''}${s.count}</td>`; };
  const partRows = Object.keys(DAYPART_LABEL).map((k) => `<tr><th scope="row">${DAYPART_LABEL[k]}</th>${partCell(nw.parts, k)}${partCell(pv.parts, k)}</tr>`).join('');
  // 発射地と区分の行。区分の割合の母数は、区分の分かる発。今もその前も 0 発の区分は行にしない（不明の行は必ず出す）
  const pw = T.places, side = [[nw, pw.now], [pv, pw.prev]];
  const twoCells = (fn) => side.map(([r, p]) => `<td>${fn(r, p)}</td>`).join('');
  const placeRows = `<tr><th scope="row">発射地の数</th>${twoCells((r, p) => `<b>${p.rows.length}</b> か所<small>${p.n} 回のうち</small>`)}</tr>
        <tr><th scope="row">初めて使った所</th>${twoCells((r, p) => `<b>${p.fresh.length}</b> か所`)}</tr>`;
  // 「〇 発（〇%）」の欄。割合は母数が足りるときだけ
  const countShare = (k, n) => { const s = partText(k, n).share; return `<td><b>${k}</b> 発${s ? `<span class="muted">（${s}）</span>` : ''}</td>`; };
  const classRow = (c) => `<tr><th scope="row">${esc(c.label)}</th>${side.map(([r]) => countShare(r.classes.by[c.key], r.classes.known)).join('')}</tr>`;
  const classRows = `<tr class="sub"><th scope="row">種類が分かる発射</th>${twoCells((r) => `<b>${r.classes.known}</b> 発`)}</tr>${CLASSES.filter((c) => c.key !== NO_CLASS && (nw.classes.by[c.key] || pv.classes.by[c.key])).map(classRow).join('')}
        <tr><th scope="row">種類が分からない発射</th>${twoCells((r) => `<b>${r.classes.by[NO_CLASS]}</b> 発`)}</tr>`;
  const grouped = Object.keys(S.places.byKey).length ? '5 km 以内の発射地は 1 か所にまとめた。' : '';
  // 発射地の入れ替わり
  const swapNew = pw.now.fresh.length ? listTable(['初めて使った日', '発射地', NOW], pw.now.fresh.map((r) => [dateCell(r.first), placesCell([r.key]), `<b>${r.events}</b> 回`])) : '<p class="note">なし</p>';
  const swapGone = pw.gone.length ? listTable([PREV, '発射地', '最後に使った日'], pw.gone.map((r) => [`<b>${r.events}</b> 回`, placesCell([r.key]), dateCell(r.last)])) : '<p class="note">なし</p>';
  const classPlaceRows = T.classPlaces.map((c) => [`<span class="nb">${esc(CLASS_LABEL[c.key])}</span><small>${c.n} 発</small>`,
    [...c.rows.map((r) => `<span class="nb">${esc(placeName(r.key))} <b>${r.n}</b></span>`), c.more ? `<span class="nb">同じ数がほかに ${c.more} か所</span>` : ''].filter(Boolean).join('・') + (c.unsited ? `<small>発射地不明 ${c.unsited} 発</small>` : '')]);
  const cnsCell = (e) => (e.cns_shots != null ? `<b>${e.cns_shots}</b> 発` : '記録なし');
  // 1 回の発数を、防衛省の発表と CNS の記録で並べる
  const sm = T.shots, sc = T.cnsShots, sb = T.shotsBoth;
  const shotRow = (label, k) => `<tr><th scope="row">${label}</th>${[sm, sc].map((x) => { const p = partText(x[k], x.n); return `<td>${p.share ? `<b>${p.share}</b>` : ''}${p.count}</td>`; }).join('')}</tr>`;
  const shotTable = `<table class="cmp"><thead><tr><td></td><th scope="col">防衛省の発表<small>${sm.n} 回</small></th><th scope="col">CNS の記録<small>${sc.n} 回</small></th></tr></thead>
        <tbody>${shotRow('1 発', 'one')}${shotRow('2 発', 'two')}${shotRow('3 発以上', 'more')}${sm.open ? shotRow('数は不明（「複数発」など）', 'open') : ''}</tbody></table>
        ${sb.more ? `<small>${sb.more} 回は、CNS の方が防衛省より多く数えている。</small>` : ''}`;
  // 何を撃つか
  const ty = T.types, seen = CLASSES.filter((c) => c.key === NO_CLASS || ty.some((y) => y.by[c.key])), ib = T.idBasis;
  const partDay = (y) => (y.from ? `${y.from.slice(5).replace('-', '/')}〜` : '');
  const typeTable = `<p class="note xhint" hidden>表は横に送れる →</p><div class="xscroll"><table class="cmp years"><thead><tr><th scope="col">年</th>${seen.map((c) => `<th scope="col">${esc(c.label)}</th>`).join('')}<th scope="col">計</th></tr></thead><tbody>${ty.map((y) => `<tr${y.n ? '' : ' class="zero"'}><th scope="row">${y.year}${y.from ? `<small>${partDay(y)}</small>` : ''}</th>${seen.map((c) => `<td>${y.by[c.key]}</td>`).join('')}<td>${y.n}</td></tr>`).join('')}</tbody></table></div>`;
  const pp = T.propellants;
  // 割合の母数は、燃料が分かる発射（NOW の区分と同じ形）。不明は発数だけ
  const propCells = (fn) => [pp.now, pp.prev].map((p) => `<td><b>${fn(p)}</b> 発</td>`).join('');
  const propRows = `<tr><th scope="row">燃料が分かる発射</th>${propCells((p) => p.known)}</tr>`
    + PROPELLANTS.filter((k) => k !== '不明').map((k) => `<tr><th scope="row">${k}</th>${countShare(pp.now.by[k], pp.now.known)}${countShare(pp.prev.by[k], pp.prev.known)}</tr>`).join('')
    + `<tr><th scope="row">分からない発射</th>${propCells((p) => p.by['不明'])}</tr>`;
  const fm = T.firsts;
  // 年ごとの行。0 回の年は行ごと、朝・昼・夜に数える回が無い年は朝・昼・夜の欄を薄く描く
  const yearTr = (y) => `<tr${y.events ? (y.parts.n ? '' : ' class="nt"') : ' class="zero"'}><th scope="row">${y.year}</th><td>${y.events}</td><td>${y.launches}</td><td>${y.parts.morning}</td><td>${y.parts.day}</td><td>${y.parts.night}</td><td>${y.parts.n}</td></tr>`;
  // 日の出からの差。節の頭の文は日の出の前後の回の割合を今とその前で並べ、棒は絞り込みに追う
  const sun = T.sun;
  const sunLead = compareLine({ now: { k: nw.parts.core, n: nw.parts.n }, prev: { k: pv.parts.core, n: pv.parts.n }, fact: '日の出の前後（30 分前〜1 時間後）' });
  const sunOut = [sun.skipped ? `時刻か発射地が分からない ${sun.skipped} 回` : '', sun.noRows ? `詳しい記録がない ${sun.noRows} 回` : ''].filter(Boolean).join('と');
  const periodOn = S.f.y0 != null || S.f.y1 != null || !!S.f.d0;
  // 月と、7 日以内に続く束。束の行の文は bundleText が組む
  const mo = T.months, mmax = Math.max(...mo);
  const bt = bundleText(T.clusters);
  const bundleHtml = bt
    ? `${esc(bt.head[0])}<b>${esc(bt.head[1])}</b>${esc(bt.head[2])}${bt.lines.map((s) => `<small>${esc(s)}</small>`).join('')}`
    : '<span class="muted">1 週間以内に続いた発射はない</span>';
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
  const stateText = { before: `この期間まであと ${w.q1 - w.elapsed} 日`, in: 'この期間に入っている', after: `この期間を ${w.elapsed - w.q3} 日過ぎた` }[w.state];
  // 頭は結論の行だけ。押した行の下に、その根拠の図と表が開く（開いた行は、絞り込みで描き直しても開いたまま）
  const toLastYear = () => { const yb = el.querySelector('.ybars'); if (yb) yb.scrollLeft = yb.scrollWidth; };
  const open = renderTrends.open ??= new Set();
  const row = (key, label, r, body) => `<details class="fold" data-k="${key}"${open.has(key) ? ' open' : ''}><summary><span class="fk">${esc(label)}</span><span class="fh">${esc(r.head)}</span><span class="fs">${esc(r.sub)}</span></summary><div class="fbody">${body}</div></details>`;
  const filtered = !isEmptyFilter(S.f);
  const filterHtml = `<div class="t-filter"><span><b>${esc(parts.length ? parts.join('・') : `${S.years[0]} 年から`)}</b>の ${EV.length} 回・${F.length} 発を集計${filtered ? `。「次はいつ？」と「演習や記念日」は、全部の発射での答え${periodOn ? `。「${NOW}」の数も、期間を絞っても変わらない` : ''}` : ''}</span>
    <span class="t-fbtn"><a href="#map" id="t-tomap">条件を選ぶ</a>${isEmptyFilter(S.f) ? '' : '<button type="button" id="t-clear">解除</button>'}</span></div>`;
    el.innerHTML = tight(`${filtered ? filterHtml : ''}<div class="folds">${[
    row('next', '次はいつ？', nextRow(w, last.date), `<section class="sec t-next"><div class="sh-row"><span class="sh">次の発射の予想</span>
      <span class="muted">前回 ${esc(last.date)} ${esc([v(lastL?.time_jst), lastL && `${siteName(lastL)}から`].filter(Boolean).join('、'))}、${w.elapsed} 日前</span></div>
    <div class="big"><span class="glow-n">${w.from.slice(5)} → ${w.to.slice(5)}</span><span>これまでの発射の半分は、前回から ${w.q1}〜${w.q3} 日後だった。ちょうど真ん中は ${w.mid.slice(5)}。</span></div>
    ${windowRuler(w, matchMedia('(max-width: 760px)').matches ? { W: 400, fs: 16 } : { W: 820 })}
    <div class="state">いまは<b>${stateText}</b>。${S.years[0]}〜${S.years[1]} 年の全部の発射から計算した。</div>
    <div class="sh" style="margin-top:14px">撃つ前に注目するもの</div>
    <ul class="watch">${WATCH.map(watchRow).join('')}</ul></section>`),
    row('when', '何時ごろ撃つ？', whenRow(T.shift), `<div class="t-top">
    <section class="sec pk t-now"><div class="sh">朝・昼・夜の割合</div>
      <table class="cmp"><thead><tr><td></td><th scope="col">${NOW}${spanCell(nw)}</th><th scope="col">${PREV}${spanCell(pv)}</th></tr></thead>
        <tbody><tr><th scope="row">発射</th>${countCell(nw)}${countCell(pv)}</tr>${partRows}</tbody></table>
      <details class="yearbox"><summary>年ごとに見る</summary>
        <table class="cmp years"><thead><tr><th scope="col">年</th><th scope="col">回</th><th scope="col">発</th><th scope="col">朝</th><th scope="col">昼</th><th scope="col">夜</th><th scope="col">${TIMED}回</th></tr></thead>
          <tbody>${T.years.map(yearTr).join('')}</tbody></table></details>
      ${how(`<p class="note">朝は日の出の 30 分前から 3 時間後まで、夜は日没の 30 分後から日の出の 30 分前まで、昼はその間。1 日に何発も撃ったときは、最初の 1 発の時刻で数えた。時刻か発射地が分からない発射は除いた。</p>`)}</section>
    <section class="sec t-sun"><div class="sh">日の出から何時間後か</div>
      <p class="lead">${esc(sunLead)}</p>
      ${hBars(sun.bins, { hot: (i) => sun.bins[i].label === '日の出', label: '日の出からの差ごとの回数（60 分刻み）' })}
      ${sun.today ? `<p class="sun-today">今日の${esc(placeName(sun.today.key))}の日の出は <b>${hhmm(sun.today.rise)}</b>、日没は <b>${hhmm(sun.today.set)}</b>。</p>` : ''}
      ${how(`<p class="note">「日の出」は、日の出から 1 時間以内。ピンクは${NOW}の発射。${sunOut ? `${sunOut}は除いた。` : ''}</p>`)}</section>
  </div>
  <div class="t-habits">
    <section class="sec pk t-hour"><div class="sh">発射の時刻（日本時間）</div>
      <p class="lead">${hs.n ? `最も多いのは <b>${pk.start}〜${pk.end} 時台</b>で、${hs.n} 発のうち ${pk.n} 発（${pct(pk.share)}）。` : '時刻が分かる発射はない。'}</p>
      ${hBars(hs.counts.map((n, i) => ({ label: pad(i), n })), { hot, label: '時刻ごとの発数（日本時間、0〜23 時）' })}
      ${how(`<p class="note">${hs.missing || hs.prov ? `時刻が分からない ${hs.missing + hs.prov} 発は除いた。` : ''}ピンクは最も多い ${PEAK_WIDTH} 時間。</p>`)}</section>
    <div class="t-side">
      <section class="sec t-week"><div class="sh">曜日</div>
        <p class="lead">${EV.length ? `最も多いのは<b>${esc(wk.map((n, i) => (n === wmax ? WEEKDAYS[i] + '曜' : null)).filter(Boolean).join('と'))}</b>（${wmax} 回）。` : esc(fewLine(0))}</p>
        ${hBars(wk.map((n, i) => ({ label: WEEKDAYS[i], n })), { hot: (i) => wk[i] === wmax && wmax > 0, label: '曜日ごとの回数' })}</section>
      <section class="sec t-month"><div class="sh">月</div>
        <p class="lead">${esc(monthLine(mo))}</p>
        ${hBars(mo.map((n, i) => ({ label: String(i + 1), n })), { hot: (i) => mo[i] === mmax && mmax > 0, label: '月ごとの回数（1〜12 月）' })}</section>
    </div>
  </div>`),
    row('where', 'どこから撃つ？', whereRow(pw, placeName, S.f.site), `<section class="sec pk t-sites"><div class="sh-row"><span class="sh">主な発射地</span><span class="muted">押すと、その発射地だけを地図に表示<span class="t-scrollhint" hidden>。表は横に動かせる</span></span></div>
    ${rows.length ? `<div class="tscroll"><table class="habits"><thead><tr><th>発射地</th><th>回数</th><th>最後に使った日</th><th>種類ごとの発数</th><th>朝・昼・夜の回数</th><th>多い時間帯</th><th>多いミサイル</th><th>撃った方向（北0°・東90°）</th><th>飛距離（真ん中の値）</th></tr></thead><tbody>${rows.map(siteRowHtml).join('')}</tbody></table></div>` : `<p class="note">${SITE_MIN_EVENTS} 回以上撃った発射地はない。</p>`}
    <table class="cmp"><thead><tr><td></td><th scope="col">${NOW}</th><th scope="col">${PREV}</th></tr></thead><tbody>${placeRows}</tbody></table>
    <div class="t-swap"><div><h3>${NOW}に初めて使った発射地</h3>${swapNew}</div>
      <div><h3>${NOW}は使っていない発射地（以前は ${GONE_MIN} 回以上）</h3>${swapGone}</div></div>
    ${foldBox('種類ごとの主な発射地', classPlaceRows.length ? listTable(['種類', '発射地と発数'], classPlaceRows) : '<p class="note">なし</p>')}
    ${foldBox(`2 か所以上から同時に撃った日（${T.multi.length} 回）`, T.multi.length ? listTable(['日付', '発射地'], T.multi.map((x) => [dateCell(x.event.date), placesCell(x.places)])) : '<p class="note">なし</p>')}
    ${how(`<p class="note">${rows.length ? `${SITE_MIN_EVENTS} 回以上撃った ${rows.length} か所を載せた。` : ''}${grouped}時刻・方位・飛距離が推定の値のものは、計算から除いた。</p>`)}</section>`),
    row('what', '何を撃つ？', whatRow(T.shift), `<section class="sec t-types"><div class="sh">ミサイルの種類</div>
    <table class="cmp"><thead><tr><td></td><th scope="col">${NOW}</th><th scope="col">${PREV}</th></tr></thead><tbody>${classRows}</tbody></table>
    <div class="t-types2"><div>
      ${ty.length ? `<p class="lead">${esc(typesLine(ty))}</p>${stackLegend(seen)}
      ${stackBars(ty.map((y) => ({ label: String(y.year), sub: partDay(y), by: y.by, n: y.n })), seen, { label: `年ごとの種類別の発数（${TYPES_FROM} 年から）`, unit: ' 発' })}
      ${foldBox('年ごとの数を表で見る', typeTable)}` : `<p class="lead">${TYPES_FROM} 年から後の発射はない。</p>`}
      ${how(`<p class="note">上の表の割合は、種類が分かる発射の中での割合。${ib.official || ib.cns ? 'ミサイルの名前は、' : ''}${ib.official ? `${ib.official} 発を防衛省${ib.cns ? '、' : 'の表で確かめた。'}` : ''}${ib.cns ? `${ib.cns} 発を米国の研究機関 CNS の記録で確かめた。` : ''}${ib.none ? `${ib.none} 発は分からない。` : ''}</p>`)}
    </div><div>
      <h3>固体燃料と液体燃料</h3>
      <table class="cmp"><thead><tr><td></td><th scope="col">${NOW}<small>${pp.now.n} 発</small></th><th scope="col">${PREV}<small>${pp.prev.n} 発</small></th></tr></thead><tbody>${propRows}</tbody></table>
      ${how(`<p class="note">ミサイルの名前から燃料を調べた。割合は、燃料が分かる発射の中での割合。</p>`)}
      ${foldBox(`${NEW_FROM} 年から後に登場したミサイル（${fm.length} 種）`, fm.length ? listTable(['初めて撃った日', 'ミサイル', '発射地'], fm.map((l) => [dateCell(l.date), esc(shortName(l.missile.key)), placesCell(l.place ? [l.place] : [])])) : '<p class="note">なし</p>')}
    </div></div></section>
  <section class="sec t-years"><div class="sh">年ごとの発射数</div>
    <div class="ybars" role="img" aria-label="年ごとの発射数">${ys.map((y) => `<span class="${yearClass(y)}" title="${yearLabel(y)}"><span class="c">${y.shots || ''}</span>${yearBar(y, ymax, 64)}<span class="y">${String(y.year).slice(2)}</span></span>`).join('')}</div>
    ${how(`<p class="note">撃った数（発）。${part ? `${part.year} 年は、${S.f.d0.slice(5).replace('-', '/')} より後の発射だけを濃く描いた。` : ''}</p>`)}</section>`),
    row('salvo', '続けて撃つ？', salvoRow(T.follow, T.clusters, !!(S.f.missile || S.f.site || S.f.outcome)), `<section class="sec t-salvo"><div class="sh">続けて撃つとき</div>
    <dl class="kv">
      <dt>2 発目を撃つまで</dt><dd>${sg.n ? `約 <b>${nf(sg.median)} 分</b><small>${sg.n === 1 ? '1 回だけの記録' : `半分は ${nf(sg.q1)}〜${nf(sg.q3)} 分（2 発の時刻が分かる ${sg.n} 回）`}</small>` : `<span class="muted">2 発の時刻が分かる発射はない</span>`}</dd>
      <dt>1 回に撃つ数</dt><dd>${shotTable}</dd>
      <dt>1 週間以内にまた撃った</dt><dd><b>${pct(fu.share)}</b><small>${fu.n} 回のうち ${fu.near} 回</small></dd>
      <dt>発射が続いた時期</dt><dd>${bundleHtml}</dd>
    </dl>
    ${foldBox(`一度に ${BIG_SALVO} 発以上撃った日（CNS の記録、${T.big.length} 回）`, T.big.length ? listTable(['日付', '防衛省', 'CNS', '発射地'], T.big.map((x) => [dateCell(x.event.date), esc(modShotsText(x.event)), cnsCell(x.event), placesCell(x.places)])) : '<p class="note">なし</p>')}</section>`),
    S.signs ? row('events', '演習や記念日に合わせて撃つ？', eventsRow(S.signs), signsHtml()) : '',
  ].join('')}</div>${filtered ? '' : filterHtml}`);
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
  if ($('t-clear')) $('t-clear').onclick = () => { S.f = { ...EMPTY_FILTER }; syncFilterInputs(); renderTrends(); $('t-tomap').focus({ preventScroll: true }); };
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
const orUnknown = (t) => (t === '—' ? '不明' : t);
function renderSpecs() {
  const el = $('v-specs'), one = ONECOL.matches, opened = !one || S.specOpen;
  const all = S.specs.missiles;
  if (!S.specKey) S.specKey = S.sel?.missile?.key || 'hwasong-11a';
  const m = S.missiles[S.specKey] || all[0];
  const rows = all.filter((x) => x.class !== 'SLV' && (lo(x.range_km) != null || hi(x.range_km) != null))
    .map((x) => ({ x, a: lo(x.range_km), b: hi(x.range_km), n: launchCount(x.key) }))
    .sort((p, q) => (p.b ?? p.a) - (q.b ?? q.a) || (p.a ?? p.b) - (q.a ?? q.b));
  const pct = (km) => (rangePos(km) * 100).toFixed(2) + '%';
  const rowLink = (x) => `<a href="#specs=${esc(x.key)}" data-spec="${esc(x.key)}" ${one ? `aria-expanded="${opened && x.key === m.key}"` : `aria-current="${x.key === m.key}"`}>`;
  // 射程を比べられないもの：衛星を打ち上げるロケットと、射程の資料がないミサイル
  const rest = all.filter((x) => !rows.some((r) => r.x === x));
  const restRows = rest.map((x) => { const n = launchCount(x.key); return `<li>${rowLink(x)}<span class="nm">${esc(x.name_ja)}<small>${esc(CLASS_FULL[x.class] || '種類不明')}${n ? `・${n} 発` : ''}</small></span></a></li>`; }).join('');
  const ticks = [100, 300, 1000, 3000, 10000];
  const rangeRows = rows.map((r) => {
    const a = r.a ?? r.b, b = r.b ?? r.a;
    const open = r.b == null ? `<span class="open" style="left:${pct(a)};width:8%"></span>` : '';
    return `<li>${rowLink(r.x)}<span class="nm">${esc(shortName(r.x.key))}<small>${fmtRange(r.x.range_km, ' km')}${r.n ? `・${r.n} 発` : ''}</small></span>
      <span class="tr"><span class="base" style="width:${pct(a)}"></span><span class="band" style="left:${pct(a)};width:calc(${pct(b)} - ${pct(a)})"></span>${open}
      <span class="cnt" style="${rangePos(b) > 0.62 ? `right:calc(100% - ${pct(a)} + 6px)` : `left:calc(${pct(b)} + ${r.b == null ? '9%' : '6px'})`}">${fmtRange(r.x.range_km)}${r.n ? ` · ${r.n} 発` : ''}</span></span></a></li>`;
  }).join('');
  const chips = [m.propellant ? m.propellant + '燃料' : null, m.stages ? `${m.stages} 段` : null, m.trajectory ? FLIGHT[m.trajectory] || m.trajectory : null].filter(Boolean);
  const imgs = m.images || [];
  const lnch = (m.launchers || []).map((k) => S.launchers[k]).filter(Boolean);
  const n = launchCount(m.key);
  const flown = m.range_flown_km != null ? `<span class="num">${nf(m.range_flown_km)} km</span>` : '<span class="muted">不明</span>';
  const credits = [...imgs, ...lnch.flatMap((x) => x.images || [])];
  const srcs = (m.sources || []).map((s) => `<li><a href="${esc(s.url)}" rel="noopener">${esc(s.org)}</a> <span>${esc((s.field || []).map(fieldName).join('・'))}</span></li>`).join('');
  const axis = ticks.map((t) => `<span style="left:${pct(t)}">${t.toLocaleString('ja-JP')}</span>`).join('');
  el.innerHTML = tight(`
  <section class="sec pk">
    <div class="sh-row"><span class="sh">射程の比較</span><span class="muted" style="font-size:11px">帯の幅は、資料による数字の違い。薄い線は、上限が分からないもの。目盛りは、右へ行くほど同じ幅が長い距離を表す</span></div>
    ${one ? `<p class="lead">ミサイルの名前を押すと、説明が開く。</p><div class="axis top-ax" aria-hidden="true"><b>射程 km</b>${axis}</div>` : ''}
    <div class="rwrap"><div class="grid-lines">${ticks.map((t) => `<i style="left:${pct(t)}"></i>`).join('')}</div>
    <ol class="ranges">${rangeRows}</ol></div>
    <div class="axis bottom">${axis}</div>
    <p class="note unit" style="text-align:right">射程 km</p>
    <h3>射程を比べられないもの</h3><p class="note">衛星を打ち上げるロケットと、射程の数字が大きく分かれるか資料がないミサイル。</p>
    <ol class="ranges rest">${restRows}</ol>
  </section>
  <div class="s-main">
    <div class="s-pick"><label>ミサイルを選ぶ<select id="s-pick">${all.map((x) => `<option value="${esc(x.key)}"${x.key === m.key ? ' selected' : ''}>${esc(x.name_ja)}</option>`).join('')}</select></label></div>
    <div class="s-title">
      <div class="sh" style="color:var(--pink2)">${esc(CLASS_FULL[m.class] || '種類不明')}</div>
      <h2>${esc(m.name_ja)}</h2>
      <div class="alt">${esc([...(m.names_other || []), m.name_dprk].filter(Boolean).join(' ／ '))}</div>
      <div class="chips">${chips.map((c) => `<span>${esc(c)}</span>`).join('')}${m.status ? `<span class="c">${esc(m.status === '配備' ? '配備済み' : m.status)}</span>` : ''}</div>
    </div>
    ${imgs.length ? `<div class="figs">${figHtml(imgs)}</div>` : ''}
    <section class="sec"><div class="sh">このミサイルについて</div><p class="split">${esc(m.notes || '説明はない。')}</p></section>
    <section class="sec spec"><div class="sh">性能</div>
      <dl>
        <dt>射程</dt><dd class="num">${orUnknown(fmtRange(m.range_km, ' km'))}</dd>
        <dt>実際に飛んだ距離</dt><dd>${flown}</dd>
        <dt>全長</dt><dd class="num">${orUnknown(fmtRange(m.length_m, ' m'))}</dd>
        <dt>直径</dt><dd class="num">${orUnknown(fmtRange(m.diameter_m, ' m'))}</dd>
        <dt>発射時の重さ</dt><dd class="num">${orUnknown(fmtRange(m.launch_mass_t, ' t'))}</dd>
        <dt>初めての発射</dt><dd class="num">${esc(m.first_flight || '不明')}</dd>
        <dt>燃料・段数</dt><dd>${esc(m.propellant || '不明')} ／ ${m.stages ? m.stages + ' 段' : '不明'}</dd>
        <dt>弾頭</dt><dd>${esc(m.warhead || '不明')}</dd>
        <dt>これまでの発射</dt><dd class="wide"><span class="num" style="color:#fff">${n}</span> 発 ${n ? `<a href="#map" id="s-onmap">地図で見る</a>` : ''}</dd>
      </dl></section>
    ${lnch.length ? `<section class="sec"><details class="lbox"${one ? '' : ' open'}><summary class="sh">発射に使う車両や設備（${lnch.length}）</summary><div class="launchers">${lnch.map((x) => `<div class="lc"><span class="k">${esc(KIND_JA[x.kind] || x.kind || '')}${x.axles ? ` ／ ${x.axles} 軸` : ''}</span>${esc(x.name_ja)}${x.notes ? `<span class="muted" style="font-size:12px">${esc(x.notes)}</span>` : ''}${(x.images || []).length ? `<div class="figs">${figHtml(x.images)}</div>` : ''}</div>`).join('')}</div></details></section>` : ''}
    <section class="sec">
      <details class="srcbox"><summary>出典</summary>
        <div class="fl">性能</div><ul class="srcs">${srcs || '<li>—</li>'}</ul>
        ${credits.length ? `<div class="fl">画像（作者とライセンス）</div><ul class="srcs">${credits.map(creditHtml).join('')}</ul>` : ''}
      </details>
    </section>
    ${one ? '<button type="button" class="s-close" id="s-close">閉じる ↑</button>' : ''}
  </div>`);
  const main = el.querySelector('.s-main'), row = [...el.querySelectorAll('a[data-spec]')].find((a) => a.dataset.spec === m.key);
  if (one) {
    // 1 列の幅では、押した行のすぐ下に説明を開く。もう一度押すと閉じる
    if (opened && row) row.after(main); else main.remove();
    el.querySelectorAll('a[data-spec]').forEach((a) => {
      a.onclick = (e) => {
        if (e.ctrlKey || e.metaKey || e.shiftKey) return;   // 別のタブで開く
        const k = a.dataset.spec;
        S.specTap = { k, top: a.getBoundingClientRect().top };
        if (S.specOpen && k === S.specKey) { e.preventDefault(); S.specOpen = false; history.replaceState(null, '', '#specs'); renderSpecs(); }
      };
    });
    // 押した行は指の下から動かさない。ほかの画面から名指しで開いた時は、その行まで送る
    const at = [...el.querySelectorAll('a[data-spec]')].find((a) => a.dataset.spec === (S.specTap?.k ?? (opened ? m.key : null)));
    if (at && S.specTap) { window.scrollBy(0, at.getBoundingClientRect().top - S.specTap.top); at.focus({ preventScroll: true }); }
    else if (at) at.scrollIntoView({ block: 'start' });
    S.specTap = null;
    if (!opened) return;
    // 下まで読んでから閉じた時は、その行へ戻す
    $('s-close').onclick = () => { S.specOpen = false; history.replaceState(null, '', '#specs'); renderSpecs(); const a = [...el.querySelectorAll('a[data-spec]')].find((x) => x.dataset.spec === m.key); a?.scrollIntoView({ block: 'center' }); a?.focus({ preventScroll: true }); };
  }
  $('s-pick').onchange = (e) => { location.hash = '#specs=' + e.target.value; };
  if ($('s-onmap')) $('s-onmap').onclick = (e) => { e.preventDefault(); S.f = { ...EMPTY_FILTER, est: S.f.est, missile: m.key }; syncFilterInputs(); const last = S.L.filter((l) => l.missile?.key === m.key).pop(); if (last) S.sel = last; location.hash = last ? '#launch=' + last.id : '#map'; };
}
const FIELD_JA = { range_km: '射程', range_flown_km: '実際に飛んだ距離', propellant: '燃料', stages: '段数', launchers: '発射台', length_m: '全長', diameter_m: '直径', launch_mass_t: '発射時の重さ', warhead: '弾頭', status: '配備', name_dprk: '北朝鮮の呼び名', first_flight: '初めての発射', trajectory: '飛び方', class: '種類', name_ja: '名前', names_other: '別名' };
const fieldName = (f) => FIELD_JA[f] || f;

main().catch((e) => {
  console.error(e);
  $('loading').textContent = 'データを読み込めませんでした。時間をおいて開き直してください。';
});
