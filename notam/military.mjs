// East Asian military / launch notices from NOTAM Watch, for the exercise tab
// of 世界情勢観測.
//
//   node notam/military.mjs OUTDIR [SNAPSHOT.json] [--now 2026-11-04T00:00:00Z]
//
// Without SNAPSHOT.json the current snapshot is read from
// https://notam-watch.pages.dev/data/ (manifest + the snapshot it names, the
// same static files and reader as notam/extract.mjs; no Cloudflare Worker is
// involved). NOTAM Watch's public files carry no CORS headers, so the browser
// cannot read them; this script runs in GitHub Actions and publishes a small
// summary to docs/data/notam/ (military.json, meta.json).
//
// Kept: notices that are valid now or become valid within 30 days, lie in
// East Asia (lon 100-150 E, lat 0-50 N) and are about launches, firing,
// exercises, other military activity, GNSS interference (NOTAM Watch's own
// rules, vendored unchanged) or, for aviation, a danger / restricted area by
// Q-code. Outputs are written only after validate() passes.
import {mkdir, readFile, writeFile, rename} from 'node:fs/promises';
import {dirname, join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {classifyAviationActivity, aviationBody} from './vendor/aviation-activity.mjs';
import {classifyMaritimeActivity} from './vendor/maritime-activity.mjs';
import {fetchSnapshot} from './extract.mjs';
import {maritimeWindowStatus, maritimeStartsWithin} from './vendor/maritime-window.mjs';

export const VERSION = 'military-1';
export const SITE = 'https://notam-watch.pages.dev/';
export const REGION = Object.freeze({lat_min: 0, lat_max: 50, lon_min: 100, lon_max: 150});
export const HORIZON_DAYS = 30;
const TEXT_MAX = 8000;
const FAA_SEARCH = 'https://notams.aim.faa.gov/notamSearch/nsapp.html#/';
// Source countries treated as East Asian when a notice has no drawable area.
const EA_COUNTRIES = new Set(['JP', 'CN', 'TW', 'KR', 'KP', 'PH', 'VN']);

export const CATEGORIES = Object.freeze({
  launch: 'ミサイル・ロケット発射（落下物の危険区域を含む）',
  firing: '射撃・爆撃',
  exercise: '軍事演習・訓練',
  military: '軍の活動・任務',
  gnss: 'GPS等の電波障害',
  danger_area: '危険区域・制限区域の設定（Q コードのみによる。軍事と確定していない）',
});
const ORDER = Object.keys(CATEGORIES);
// Same mapping as NOTAM Watch's military tab (notam-static-trial/src/military-items.mjs).
const MARITIME_KIND = {missile: 'launch', launch: 'launch', firing: 'firing', bombing: 'firing',
  'source-category': 'firing', exercise: 'exercise', military: 'military', drone: 'military'};
// ICAO Q-code subjects (2nd-3rd letters) and the category they imply.
export const Q_SUBJECTS = Object.freeze({
  WM: 'firing',      // missile, gun or rocket firing
  WE: 'exercise',    // exercises
  WF: 'military',    // air refuelling
  WT: 'military',    // mass movement of aircraft
  RD: 'danger_area', // danger area
  RR: 'danger_area', // restricted area
  RP: 'danger_area', // prohibited area
  RT: 'danger_area', // temporary restricted area
  RM: 'danger_area', // military operating area
  RA: 'danger_area', // airspace reservation
});
// Q-code conditions (4th-5th letters) meaning the area is no longer in force.
const Q_ENDED = new Set(['CD', 'CN']); // deactivated, cancelled
const CIVIL = /\bCLD\s+SEEDING\b|\bFIREWORKS?\b|\bMODEL\s+ROCKETS?\b|\bLASER\s+(?:LIGHT\s+)?SHOW\b|\bWATER\s+BOMBING\b|\bFIRE\s*FIGHTING\b|\bRAINMAKING\b|\bCLOUD\s+SEEDING\b/;

const iso = ms => (Number.isFinite(ms) ? new Date(ms).toISOString().replace(/\.\d{3}Z$/, 'Z') : null);
const round = v => +Number(v).toFixed(4);

/** Q-line of an ICAO NOTAM: {fir, code, subject, condition, lat, lon} or null. */
export function qLine(text = '') {
  const m = /Q\)\s*([A-Z]{4})\s*\/\s*(Q[A-Z]{4})\s*\/[^\n]*?\/\s*(\d{4})([NS])(\d{5})([EW])\d{0,3}/.exec(String(text));
  if (!m) {
    const c = /Q\)\s*([A-Z]{4})\s*\/\s*(Q[A-Z]{4})\b/.exec(String(text));
    return c ? {fir: c[1], code: c[2], subject: c[2].slice(1, 3), condition: c[2].slice(3, 5), lat: null, lon: null} : null;
  }
  const lat = (+m[3].slice(0, 2) + +m[3].slice(2) / 60) * (m[4] === 'S' ? -1 : 1);
  const lon = (+m[5].slice(0, 3) + +m[5].slice(3) / 60) * (m[6] === 'W' ? -1 : 1);
  return {fir: m[1], code: m[2], subject: m[2].slice(1, 3), condition: m[2].slice(3, 5), lat: round(lat), lon: round(lon)};
}

const pick = kinds => ORDER.filter(k => kinds.includes(k));

/** Categories with their evidence; [] when the notice is not military / launch related. */
export function classify(item, dataset) {
  if (dataset === 'aviation') {
    const activity = classifyAviationActivity(item);
    const basis = activity.evidence.map(e => ({by: 'keyword', category: e.tag, rule: e.rule, matched: e.matched}));
    const q = qLine(item.text);
    const body = aviationBody(item.text);
    const qCat = q && Q_SUBJECTS[q.subject];
    if (qCat && !Q_ENDED.has(q.condition) && !CIVIL.test(body) && !/^\s*NOTAMC\b/m.test(String(item.text).split('\n')[0])) {
      // Q-code only adds a category the E) text did not give, so text evidence wins.
      if (!basis.some(b => b.category === qCat) && !(qCat === 'danger_area' && basis.length)) {
        basis.push({by: 'q-code', category: qCat, rule: `Q-${q.subject}`, matched: q.code});
      }
    }
    return {categories: pick(basis.map(b => b.category)), basis: unique(basis), q};
  }
  const activity = classifyMaritimeActivity(item);
  const basis = activity.evidence.filter(e => MARITIME_KIND[e.tag])
    .map(e => ({by: e.tag === 'source-category' ? 'source-category' : 'keyword', category: MARITIME_KIND[e.tag], rule: e.rule, matched: e.matched}));
  return {categories: pick(basis.map(b => b.category)), basis: unique(basis), q: null};
}
const unique = list => list.filter((b, i) => list.findIndex(o => o.category === b.category && o.rule === b.rule && o.matched === b.matched) === i);

const inRegion = ([lat, lon]) => lat >= REGION.lat_min && lat <= REGION.lat_max && lon >= REGION.lon_min && lon <= REGION.lon_max;

function shapesOf(item) {
  return (Array.isArray(item.shapes) ? item.shapes : [])
    .filter(s => s && ['point', 'line', 'polygon', 'circle'].includes(s.kind) && Array.isArray(s.points) && s.points.length
      && s.points.every(p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite)))
    .map(s => ({kind: s.kind, points: s.points.map(([a, b]) => [round(a), round(b)]),
      ...(s.kind === 'circle' && Number.isFinite(s.radius) ? {radius_m: s.radius} : {}),
      ...(s.approx || s.provenance === 'provider' ? {approximate: true} : {}), ...(s.joined ? {joined: true} : {})}));
}

/** {shapes, basis} when the notice lies in the region, else null. */
export function area(item, q) {
  const shapes = shapesOf(item);
  if (shapes.length) return shapes.some(s => s.points.some(inRegion)) ? {basis: 'shape', shapes} : null;
  if (q && q.lat !== null && inRegion([q.lat, q.lon])) return {basis: 'q-line', shapes: [{kind: 'point', points: [[q.lat, q.lon]], approximate: true}]};
  const country = item.sourceCountry || item.countries?.[0];
  if (country && EA_COUNTRIES.has(country)) return {basis: 'source-country', shapes: []};
  return null;
}

/** active / upcoming / unknown, or null when outside [now, now + 30 days] or cancelled (aviation: B/C fields). */
export function timeStatus(item, now) {
  if (item.cancelled) return null;
  const start = Number.isFinite(item.start) ? item.start : null;
  const end = item.permanent ? null : (Number.isFinite(item.end) ? item.end : null);
  if (end !== null && end < now) return null;
  if (start !== null && start > now + HORIZON_DAYS * 86400e3) return null;
  if (start === null && end === null && !item.permanent) return 'unknown';
  if (start !== null && start > now) return 'upcoming';
  return 'active';
}

const bounded = p => Number.isFinite(p?.start) && Number.isFinite(p?.end) && p.end > p.start;

// ---------- what NOTAM Watch left unread in a maritime warning's text (2026-11-30) ----------
// NOTAM Watch reads one window of "FROM 240200 UTC TO 241000 UTC AND FROM 260000 UTC TO 260500 UTC DEC" (the one next to
// the month), or none of "FROM 260200UTC TO 261000UTC,270100UTC TO 271000UTC NOV", and gives the vertices of an area
// "BOUNDED BY THE LINES JOINING …" as separate points. textWindows() reads every "ddhhmm UTC|Z [MON] TO ddhhmm UTC|Z [MON]"
// window. A window without a month takes the month of the next window's start, or the month before when it would
// otherwise end after that start ("292300UTC TO 301000UTC,011000UTC TO 011500UTC DEC" is 29-30 Nov). The windows are used
// only when they are the whole of the text's times (no daily hours, alternate days, UNTIL, clock times, dates or Chinese
// times left over) and they contain every window NOTAM Watch read; NOTAM Watch's own start/end are left as they are.
const MONTHS = 'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split(' ');
const MON_RE = MONTHS.join('|');
const STAMP = String.raw`(\d{2})(\d{2})(\d{2})\s*(?:Z|UTC)`;
const WINDOW = new RegExp(String.raw`(?<![\d.])${STAMP}\s*(?:(${MON_RE})\b\.?\s*)?TO\s*${STAMP}(?:\s*(${MON_RE})\b)?`, 'g');
const SELF_CANCEL = new RegExp(String.raw`CANCEL\s+THIS\s+(?:MSG|MESSAGE)\s+(\d{2})(\d{2})(\d{2})\s*(?:Z|UTC)\s*(${MON_RE})\b`);
// The Japan Coast Guard's header ("発表日時：2026年11月28日 09時") is the issue time, not a window.
const JP_HEADER = /発表日時[:：]\s*\d{4}年\d{1,2}月\d{1,2}日\s*\d{1,2}時/g;
// Times the windows do not cover: hours on their own (daily), alternate / reserve days, open ends, clock times, dates,
// local / Beijing time, Chinese and Japanese dates and hours.
const OTHER_TIME = new RegExp([
  String.raw`\d{4}\s*(?:Z|UTC)\b`, String.raw`\b\d{4}\s*[-–~]\s*\d{4}\b`, String.raw`\d{1,2}:\d{2}`, String.raw`\d{4}-\d{2}-\d{2}`,
  String.raw`\b(?:DAILY|ALTERNATE|ALTN|RESERVE|BACKUP|SPARE|UNTIL|UFN|H24|EVERY|EXCEPT|LOCAL|LT)\b`,
  String.raw`\b\d{1,2}\s+(?:${MON_RE})\b`, String.raw`\b(?:${MON_RE})\s+\d{1,2}\b`,
  String.raw`\d\s*[时時日]`, '备用|顺延|每日|每天|北京时间|当地时间',
].join('|'));
const MAX_WINDOW_MS = 62 * 86400e3;
const MAX_ROLLED_MS = 10 * 86400e3;   // a window whose start month is inferred from "31 … TO 01 … NOV"

// "2400" is the end of the day; a day the month does not have is no time at all.
const utc = (y, mon, d, h, m) => (d >= 1 && d <= new Date(Date.UTC(y, mon + 1, 0)).getUTCDate() && m < 60 && (h < 24 || (h === 24 && m === 0))
  ? Date.UTC(y, mon, d, h, m) : NaN);
const between = (ya, a, yb, b, [d1, h1, n1, d2, h2, n2]) => {
  const start = utc(ya, a, d1, h1, n1), end = utc(yb, b, d2, h2, n2);
  return Number.isFinite(start) && Number.isFinite(end) && end > start && end - start <= MAX_WINDOW_MS ? {start, end} : null;
};
const span = (y, a, b, n) => between(y, a, b < a ? y + 1 : y, b, n);   // the start in year y, a December-January window runs over
const nearest = (ref, make) => {
  const y0 = new Date(ref).getUTCFullYear();
  return [y0 - 1, y0, y0 + 1].map(make).filter(Boolean).sort((p, q) => Math.abs(p.start - ref) - Math.abs(q.start - ref))[0] ?? null;
};
/** The "CANCEL THIS MSG ddhhmmZ MON" time, by the year nearest `ref`, or null. */
export function selfCancel(text, ref) {
  const m = SELF_CANCEL.exec(String(text ?? '').toUpperCase().replace(/\s+/g, ' '));
  if (!m || !Number.isFinite(ref)) return null;
  const at = nearest(ref, y => { const t = utc(y, MONTHS.indexOf(m[4]), +m[1], +m[2], +m[3]); return Number.isFinite(t) ? {start: t} : null; });
  return at ? at.start : null;
}
/** [{start, end}] of the text's "ddhhmm UTC TO ddhhmm UTC MON" windows, dated by the year nearest `ref`; null when the text has other times. */
export function textWindows(text, ref) {
  const t = String(text ?? '').toUpperCase().replace(JP_HEADER, ' ').replace(/\s+/g, ' ');
  if (!Number.isFinite(ref)) return null;
  const found = [...t.matchAll(WINDOW)];
  if (!found.length) return null;
  let rest = t.replace(new RegExp(SELF_CANCEL.source, 'g'), ' ');
  for (const m of found) rest = rest.replace(m[0], ' ');
  if (OTHER_TIME.test(rest)) return null;
  const out = [];
  let next = null;   // the following window, already dated (the text is read from the end)
  for (const m of found.reverse()) {
    const [, d1, h1, n1, mon1, d2, h2, n2, mon2] = m;
    const n = [d1, h1, n1, d2, h2, n2].map(Number);
    const rolled = +d1 > +d2;
    let w = null;
    if (mon2) {
      const b = MONTHS.indexOf(mon2), a = mon1 ? MONTHS.indexOf(mon1) : rolled ? (b + 11) % 12 : b;
      w = nearest(ref, y => span(y, a, b, n));
    } else if (mon1) {
      const a = MONTHS.indexOf(mon1);
      w = nearest(ref, y => span(y, a, rolled ? (a + 1) % 12 : a, n));
    } else if (next) {
      // no month: the month of the next window's start, or the one before, ending by the time the next window starts
      const ns = new Date(next.start);
      for (const back of [0, 1]) {
        const k = ns.getUTCFullYear() * 12 + ns.getUTCMonth() - back;   // months since year 0: the end's month
        const j = rolled ? k - 1 : k;                                     // the start's month
        const c = between(Math.floor(j / 12), j % 12, Math.floor(k / 12), k % 12, n);
        if (c && c.end <= next.start) { w = c; break; }
      }
    }
    if (!w || (rolled && !(mon1 && mon2) && w.end - w.start > MAX_ROLLED_MS)) return null;
    if (next && w.end > next.start && !(w.start === next.start && w.end === next.end)) return null;   // out of order
    out.push(w);
    next = w;
  }
  return out.filter((p, i) => out.findIndex(o => o.start === p.start && o.end === p.end) === i).sort((x, y) => x.start - y.start);
}

// One area whose vertices NOTAM Watch gave as separate points ("AREA BOUNDED BY THE LINES JOINING A、B、C AND D",
// "以下五点连线水域"): one "BOUNDED BY" or "点连线…水域" in the text, no circle, no numbered areas, no route, 3-40 points,
// as many points as latitudes in the text, and a ring that does not cross itself.
const ONE_AREA = /BOUNDED BY|点(?:依次|顺序)?连线(?:围成)?的?(?:水域|海域|区域|范围)/g;
const NOT_ONE_AREA = /RADIUS|CIRCLE|\bAREAS\b|\bAREA\s*(?:NO\.?\s*)?[0-9]+\b|\bAREA\s+[A-H]\b|\bTRACK\b|\bROUTE\b|\bVIA\b|半径|圆|区域[一二三四五1-9]|[A-H１-９]区/;
const LATITUDE = /\d(?:\.\d+)?\s*[″"′']?\s*[NS](?![A-Z])/g;
const ringArea = pts => Math.abs(pts.reduce((s, [la, lo], i) => { const [la2, lo2] = pts[(i + 1) % pts.length]; return s + lo * la2 - lo2 * la; }, 0)) / 2;
const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
const meets = (p1, p2, q1, q2) => cross(p1, p2, q1) * cross(p1, p2, q2) < 0 && cross(q1, q2, p1) * cross(q1, q2, p2) < 0;
const selfCrossing = pts => pts.some((p, i) => pts.some((q, j) => j > i + 1 && !(i === 0 && j === pts.length - 1)
  && meets(p, pts[(i + 1) % pts.length], q, pts[(j + 1) % pts.length])));
const goodRing = pts => {
  const lat = pts.map(p => p[0]), lon = pts.map(p => p[1]);
  return pts.length >= 3 && pts.length <= 40 && Math.max(...lat) - Math.min(...lat) <= 15 && Math.max(...lon) - Math.min(...lon) <= 15
    && ringArea(pts) >= 1e-6 && !selfCrossing(pts);
};
// Several areas, each "BOUNDED BY THE LINES JOINING …" with its own vertices (LN432/2026: two, LN435/2026: three, LYG153/2026:
// "AREA A BOUNDED BY … AND AREA B BOUNDED BY …"; 2026-12-03 these were left as 8–12 loose points): the points are cut where
// the text starts the next area. Every latitude of the text lies after a "BOUNDED BY", every area has 3-40 of them, and no
// ring crosses itself; no circle or route in the text.
const BOUNDED = /BOUNDED BY/g;
const NOT_AREAS = /RADIUS|CIRCLE|\bTRACK\b|\bROUTE\b|\bVIA\b|半径|圆/;
function joinedAreas(text, pts) {
  const marks = [...text.matchAll(BOUNDED)];
  if (marks.length < 2 || NOT_AREAS.test(text) || (text.slice(0, marks[0].index).match(LATITUDE) || []).length) return null;
  const out = [];
  let i = 0;
  for (const [k, m] of marks.entries()) {
    const n = (text.slice(m.index, k + 1 < marks.length ? marks[k + 1].index : text.length).match(LATITUDE) || []).length;
    const ring = pts.slice(i, i + n);
    if (!goodRing(ring)) return null;
    out.push({kind: 'polygon', points: ring, joined: true});
    i += n;
  }
  return i === pts.length ? out : null;
}
export function joinedArea(item) {
  const shapes = Array.isArray(item.shapes) ? item.shapes : [];
  const text = String(item.text ?? '').toUpperCase();
  if (shapes.length < 3 || shapes.length > 120 || !shapes.every(s => s?.kind === 'point' && Array.isArray(s.points) && s.points.length === 1)) return null;
  if ((text.match(LATITUDE) || []).length !== shapes.length) return null;
  const pts = shapes.map(s => s.points[0]);
  if (!pts.every(p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite))) return null;
  if ((text.match(BOUNDED) || []).length >= 2) return joinedAreas(text, pts);
  if ((text.match(ONE_AREA) || []).length !== 1 || NOT_ONE_AREA.test(text)) return null;
  return goodRing(pts) ? [{kind: 'polygon', points: pts, joined: true}] : null;
}

/** The warning with the text's windows and its joined area added where NOTAM Watch left them unread (see above). */
export function readText(item, now = Date.now()) {
  if (!item || typeof item !== 'object') return item;
  let out = item;
  const s = item.staticSchedule || {};
  if (!Number.isFinite(item.start) && !Number.isFinite(item.end) && !item.permanent && !s.cancelled) {
    const ref = Number.isFinite(item.issued) ? item.issued : now;
    const nw = (s.periods || []).filter(bounded);
    const wins = textWindows(item.text, ref);
    const covers = wins && nw.every(p => wins.some(w => w.start === p.start && w.end === p.end));
    if (covers && wins.length > nw.length) {
      // the text's own "CANCEL THIS MSG" time, when NOTAM Watch did not set it, ends the warning in NOTAM Watch's rule too
      const cancelAt = Number.isFinite(s.selfCancelAt) ? null : selfCancel(item.text, ref);
      out = {...out, staticSchedule: {...s, periods: wins.map(w => ({...w, provenance: 'observatory-text'})), textPeriods: wins.length - nw.length,
        ...(cancelAt !== null ? {selfCancelAt: cancelAt} : {})}};
    }
  }
  const joined = joinedArea(item);
  if (joined) out = {...out, shapes: joined};
  return out;
}

/** Every dated window NOTAM Watch compiled for a maritime warning. */
export function maritimePeriods(item) {
  const s = item.staticSchedule || {};
  return [...(s.periods || []), ...(s.validityPeriods || []), ...(s.semanticTime?.calendarPeriods || []), ...(s.conditionalPeriods || [])]
    .filter(bounded).map(p => ({start: p.start, end: p.end}));
}

/**
 * Maritime warnings: NOTAM Watch's own window rules (vendor/maritime-window.mjs) at the evaluation time.
 * {status, basis} or null. A warning whose every known window has ended is dropped even when
 * NOTAM Watch still lists it as "needs review".
 */
export function maritimeStatus(item, now) {
  const s = item.staticSchedule || {};
  if (item.cancelled || s.cancelled) return null;
  const top = timeStatus(item, now);
  if (Number.isFinite(item.start) || Number.isFinite(item.end)) return top ? {status: top, basis: 'item'} : null;
  const w = maritimeWindowStatus(item, now, now);
  if (w === 'active') return {status: 'active', basis: 'activity-period'};
  if (w === 'validity') return {status: 'active', basis: 'validity-period'};
  if (maritimeStartsWithin(item, now, HORIZON_DAYS * 24)) return {status: 'upcoming', basis: 'period'};
  if (w === 'inactive') return null;
  const periods = maritimePeriods(item);
  const open = (s.openEndedPeriods || []).some(p => Number.isFinite(p.start) && p.end === null);
  if (periods.length && !open && periods.every(p => p.end < now)) return null;
  if (periods.length && !open && periods.every(p => p.start > now + HORIZON_DAYS * 86400e3)) return null;
  return {status: 'unknown', basis: periods.length ? 'period-unresolved' : 'none'};
}

function source(item, dataset) {
  if (dataset === 'aviation') {
    return {name: 'FAA NOTAM Search（各国の航空当局が出した NOTAM）', url: item.sourceUrl || FAA_SEARCH,
      via: 'NOTAM Watch', note: 'NOTAM Watch の詳細画面の「公式原文」と同じ参照先'};
  }
  return {name: item.sourceName ?? null, url: item.sourceUrl ?? null, country: item.sourceCountry ?? null, via: 'NOTAM Watch'};
}

function original(item) {
  const text = String(item.text ?? '');
  const out = {text: text.slice(0, TEXT_MAX), ...(text.length > TEXT_MAX ? {truncated: true} : {})};
  if (Array.isArray(item.originals) && item.originals.length) {
    out.originals = item.originals.map(o => ({source_name: o.sourceName ?? null, text: String(o.text ?? '').slice(0, TEXT_MAX),
      links: (o.sourceLinks || []).filter(l => typeof l === 'string')}));
  }
  return out;
}

/** Launch history keys (docs/data/launches) -> {notice_key, event_index}. */
export function launchIndex(notices = {}, events = []) {
  const byKey = new Map();
  for (const key of Object.keys(notices?.notices ?? {})) byKey.set(key, {notice_key: key, event_index: null});
  events.forEach((e, i) => {
    for (const key of e.notices || []) {
      const ref = byKey.get(key) ?? {notice_key: key, event_index: null};
      if (ref.event_index === null) ref.event_index = i;
      ref.site = e.site ?? null;
      ref.method = e.method ?? null;
      ref.window_start_utc = e.window_start_utc ?? null;
      ref.window_end_utc = e.window_end_utc ?? null;
      byKey.set(key, ref);
    }
  });
  return byKey;
}

export function build(data, {now = Date.now(), snapshot = {}, launches = new Map()} = {}) {
  const items = [];
  for (const dataset of ['aviation', 'maritime']) {
    for (const raw of data?.[dataset]?.items ?? []) {
      if (!raw || typeof raw.id !== 'string') continue;
      const item = dataset === 'maritime' ? readText(raw, now) : raw;
      const when = dataset === 'aviation' ? (st => st && {status: st, basis: 'item'})(timeStatus(item, now)) : maritimeStatus(item, now);
      if (!when) continue;
      const status = when.status;
      const {categories, basis, q} = classify(item, dataset);
      if (!categories.length) continue;
      const where = area(item, q);
      if (!where) continue;
      const key = `${dataset}:${item.id}`;
      const periods = dataset === 'maritime' ? maritimePeriods(item) : [];
      const start = Number.isFinite(item.start) ? item.start : periods.length ? Math.min(...periods.map(p => p.start)) : null;
      const endMs = item.permanent ? null : Number.isFinite(item.end) ? item.end : periods.length ? Math.max(...periods.map(p => p.end)) : null;
      items.push({
        key, id: item.id, dataset, type: dataset === 'aviation' ? '航空' : '海上',
        issuer: dataset === 'aviation'
          ? {code: item.location ?? q?.fir ?? null, name: null, country: item.countries?.[0] ?? null}
          : {code: null, name: item.sourceName ?? null, country: item.sourceCountry ?? item.countries?.[0] ?? null},
        q_code: q?.code ?? null,
        category: categories[0], categories, basis,
        valid: {start_utc: iso(start), end_utc: iso(endMs), permanent: !!item.permanent, status, basis: when.basis,
          ...(periods.length ? {periods: periods.slice(0, 30).map(p => ({start_utc: iso(p.start), end_utc: iso(p.end)}))} : {}),
          ...(item.staticSchedule?.textPeriods ? {periods_from_text: item.staticSchedule.textPeriods} : {}),
          schedule: dataset === 'aviation' ? (item.staticSchedule?.diagnostic?.raw || null) : null,
          estimated_end: item.staticSchedule?.estimatedEnd === true || undefined},
        area: where,
        original: original(item),
        source: source(item, dataset),
        notam_watch: {url: SITE, dataset, id: item.id, snapshot: snapshot.file ?? null},
        launch: launches.get(key) ?? null,
      });
    }
  }
  // NOTAM Watch's files can hold the same id twice in one dataset (2026-11-04: aviation A5720/26 stopped every build).
  // One item per key: the later start (a re-issue), else the first. The count goes to meta (duplicates_merged).
  const byKey = new Map();
  let duplicates = 0;
  for (const it of items) {
    const prev = byKey.get(it.key);
    if (!prev) { byKey.set(it.key, it); continue; }
    duplicates++;
    if (String(it.valid.start_utc ?? '') > String(prev.valid.start_utc ?? '')) byKey.set(it.key, it);
  }
  items.length = 0;
  items.push(...byKey.values());
  build.lastDuplicates = duplicates;
  for (const it of items) if (it.valid.estimated_end === undefined) delete it.valid.estimated_end;
  items.sort((a, b) => ORDER.indexOf(a.category) - ORDER.indexOf(b.category)
    || String(a.valid.start_utc ?? '').localeCompare(String(b.valid.start_utc ?? '')) || a.key.localeCompare(b.key));
  return items;
}

// ---------- history (2026-11-24) ----------
// Every classified East Asian notice ever seen, past ones included, so the exercise screen can learn where and when firing and
// exercise areas recur (by sea area and month). Compact: the times, the issuer, the categories, the areas' centre and box and the
// first 300 characters of the text. Kept HISTORY_YEARS years by the notice's start; merged run to run (a notice keeps its
// first sighting). NOTAM Watch's snapshot still holds past notices (2026-11-24: 419 Chinese ones), which seed the history.
export const HISTORY_YEARS = 3;
const r2 = v => Math.round(v * 100) / 100;
export function historyRecord(raw, dataset, now) {
  if (!raw || typeof raw.id !== 'string' || raw.cancelled) return null;
  const item = dataset === 'maritime' ? readText(raw, now) : raw;
  const {categories, q} = classify(item, dataset);
  if (!categories.length) return null;
  const where = area(item, q);
  if (!where) return null;
  const periods = dataset === 'maritime' ? maritimePeriods(item) : [];
  const start = Number.isFinite(item.start) ? item.start : periods.length ? Math.min(...periods.map(p => p.start)) : null;
  const end = item.permanent ? null : Number.isFinite(item.end) ? item.end : periods.length ? Math.max(...periods.map(p => p.end)) : null;
  const pts = where.shapes.flatMap(s => s.points);
  const lat = pts.map(p => p[0]), lon = pts.map(p => p[1]);
  return {
    key: `${dataset}:${item.id}`, id: item.id, dataset,
    issuer: dataset === 'aviation' ? (item.location ?? q?.fir ?? null) : (item.sourceName ?? null),
    country: dataset === 'aviation' ? (item.countries?.[0] ?? null) : (item.sourceCountry ?? item.countries?.[0] ?? null),
    category: categories[0], categories,
    start_utc: iso(start), end_utc: iso(end), permanent: !!item.permanent,
    ...(periods.length ? {periods: periods.slice(0, 30).map(p => [iso(p.start), iso(p.end)])} : {}),
    centre: pts.length ? [r2(lat.reduce((a, b) => a + b, 0) / lat.length), r2(lon.reduce((a, b) => a + b, 0) / lon.length)] : null,
    box: pts.length ? [r2(Math.min(...lat)), r2(Math.min(...lon)), r2(Math.max(...lat)), r2(Math.max(...lon))] : null,
    area_basis: where.basis,
    text: String(item.text ?? '').slice(0, 300),
    first_seen_utc: iso(now), last_seen_utc: iso(now),
  };
}
export function mergeHistory(prev, data, now) {
  const out = new Map(Object.entries(prev?.notices ?? {}));
  let added = 0;
  for (const dataset of ['aviation', 'maritime']) {
    for (const item of data?.[dataset]?.items ?? []) {
      const r = historyRecord(item, dataset, now);
      if (!r) continue;
      const old = out.get(r.key);
      if (!old) added++;
      out.set(r.key, old ? {...r, first_seen_utc: old.first_seen_utc} : r);
    }
  }
  const cut = iso(now - HISTORY_YEARS * 365 * 86400e3);
  for (const [k, r] of out) if (r.start_utc && r.start_utc < cut) out.delete(k);
  const notices = Object.fromEntries([...out.entries()].sort((a, b) => String(a[1].start_utc ?? '').localeCompare(String(b[1].start_utc ?? '')) || a[0].localeCompare(b[0])));
  return {history: {generated_utc: iso(now), years: HISTORY_YEARS,
    note: '分類済みの東アジアの告知の履歴（過去の告知も含む）。区域は中心と範囲だけ。原文は先頭 300 字。first_seen_utc は初めて取り込んだ時刻（2026-11-24 以前の分は NOTAM Watch のスナップショットに残っていたもの）',
    notices}, added};
}

export function counts(items) {
  const by = f => items.reduce((o, it) => ({...o, [f(it)]: (o[f(it)] || 0) + 1}), {});
  return {total: items.length, by_category: Object.fromEntries(ORDER.map(c => [c, items.filter(i => i.category === c).length])),
    by_dataset: {aviation: 0, maritime: 0, ...by(i => i.dataset)}, by_status: {active: 0, upcoming: 0, unknown: 0, ...by(i => i.valid.status)},
    with_launch_ref: items.filter(i => i.launch).length};
}

export function meta({items, now, snapshot, retrievedAt, duplicates = 0}) {
  return {
    dataset: 'notam', version: VERSION,
    title: '東アジアの軍事演習・射撃・発射・危険区域の NOTAM と航行警報（NOTAM Watch 経由）',
    retrieved_utc: retrievedAt, evaluated_at_utc: iso(now),
    source_snapshot: {site: SITE, file: snapshot.file ?? null, sha256: snapshot.sha256 ?? null,
      built_utc: snapshot.builtAt ?? null, counts: snapshot.counts ?? null, via: snapshot.via ?? null},
    source: {name: 'NOTAM Watch（notam-watch.pages.dev）が公開する航空 NOTAM と航行警報',
      origin: '航空：各国の航空当局が出した NOTAM（FAA NOTAM Search 経由）。海上：海上保安庁の航行警報、中国海事局の航行警告、台湾・韓国・フィリピン等の水路当局の告知など。各項目の source に NOTAM Watch が示す元の出典を記載',
      position: '公式の告知。演習・射撃・発射などを予告するもので、実施を示すものではない'},
    files: {'military.json': '条件に合う告知の一覧（items）。meta.json：本ファイル', 'history.json': '分類済みの告知の履歴（過去分も含む、3年、中心と範囲と原文の先頭）'},
    counts: counts(items),
    duplicates_merged: duplicates,
    region: {...REGION, note: '区域の頂点（円は中心）のどれかがこの範囲内にあれば採る。図形がない場合は航空は Q 行の座標、海上は発出元の国（JP・CN・TW・KR・KP・PH・VN）で判断し、area.basis に記す'},
    joined_areas: '海上の告知で、NOTAM Watch が「AREA BOUNDED BY THE LINES JOINING …」「…点连线水域」の頂点を別々の点で出したものは、本文の区域が 1 つ（BOUNDED BY が 1 回、円・番号付きの区域・航路がない）で 3〜40 点、本文の緯度の数と点の数が同じで、本文の順に結んだ辺が交わらないとき、その順の多角形にする（shape.joined=true）。「BOUNDED BY」が 2 回以上ある英文の告知は、区域ごとに本文の緯度の数で点を区切り、どの区域も 3〜40 点で辺が交わらず、円・航路がないとき、区域ごとの多角形にする',
    period: `取得時点で有効なもの（status=active）と、${HORIZON_DAYS}日以内に有効になるもの（upcoming）。期間を確定できないもの（unknown）も含める。取消済みと、分かっている期間がすべて過去のものは除く。時刻は UTC`,
    time_rules: {
      aviation: 'B)・C) 欄（NOTAM Watch の start/end）。D) 欄の時間帯は valid.schedule に原文のまま',
      maritime: 'NOTAM Watch が本文から解釈した期間（staticSchedule）を、NOTAM Watch と同じ判定（notam/vendor/maritime-window.mjs）で現在時刻に当てる。start_utc/end_utc は分かっている期間の最初と最後、periods に個別の期間',
      maritime_text: '本文の「ddhhmm UTC TO ddhhmm UTC 月」の期間を NOTAM Watch が読み残したとき（"FROM 240200 UTC TO 241000 UTC AND FROM 260000 UTC TO 260500 UTC DEC" の前の回など）、本文から読んで足す。月のない回は次の回の始まりの月（それでは次の回より後に終わるなら、その前の月）、年は発出日に近い年。本文の時刻がそれで全部のとき（DAILY・ALTERNATE・UNTIL・時だけの時刻・時計の時刻・日付・地方時・中国語の時刻が残らない）で、NOTAM Watch が読んだ期間をすべて含むときだけ。本文の CANCEL THIS MSG の時刻は、NOTAM Watch が読んでいなければ告知の終わりとして当てる。足した数を valid.periods_from_text に記す',
      basis: {item: '告知の開始・終了', 'activity-period': '実施時間の期間内', 'validity-period': '有効期間（告知の効力の範囲）内。実施中とは限らない', period: '今後30日以内に始まる期間がある', 'period-unresolved': '期間の一部しか解釈できず、現在が期間内か確定できない', none: '期間を読み取れない（NOTAM Watch でも「要確認」）'},
    },
    classification: {
      categories: CATEGORIES,
      rules: [
        'キーワード：NOTAM Watch の軍事タブと同じ判定（notam/vendor/aviation-activity.mjs・maritime-activity.mjs。NOTAM Watch の shared/ から変更なしで複製）。航空は E) 欄、海上は本文で判定',
        `Q コード（航空のみ）：${Object.entries(Q_SUBJECTS).map(([k, v]) => `Q${k}**=${v}`).join('、')}。キーワードで分類できなかった場合だけ追加する。花火・模型ロケット等の民間の語がある NOTAM と NOTAMC は除く`,
        'danger_area は Q コードだけで採ったもの。軍の使用が多いが、軍事と確定したものではない',
        '複数に当たる場合、category は launch > firing > exercise > military > gnss > danger_area の順で最初のもの。categories にすべてを記す。basis に根拠（by=keyword / q-code / source-category）',
      ],
    },
    launch_matching: 'docs/data/launches/notices.json に同じ key（"aviation:B5829/26" など）がある項目に launch を付ける。events.json の発射候補に含まれる場合は event_index（events の添字）と推定発射場を付ける',
    cautions: [
      '0 件は警告や演習がないことを意味しない。NOTAM Watch が取得できた当局・範囲だけが対象で、取得の失敗や未対応の当局もある',
      '告知は予定であり、実施・中止は別に確かめる必要がある',
      '時刻・区域は NOTAM Watch の解釈による。D) 欄の時間帯や日出・日没の条件は valid.schedule と原文を確認すること',
      '原文（original.text）が正。要約や分類は機械判定で誤りがありうる',
      'NOTAM Watch に個別の告知を開く URL はない。notam_watch.url はサイトの入口で、id で検索する',
    ],
    null_rule: 'null は不明を表す（終了時刻が null で permanent=false なら終了不明）',
    schedule: '2時間ごと（UTC の奇数時 50 分）。NOTAM Watch の公開（偶数時 13 分から）を避ける',
  };
}

const ISO = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/;
/** Throws when the output does not have the published shape. */
export function validate(items, m) {
  const fail = msg => { throw Error(`military.json validation: ${msg}`); };
  if (!Array.isArray(items)) fail('items is not an array');
  const keys = new Set();
  for (const it of items) {
    const at = it?.key ?? '?';
    if (keys.has(it.key)) fail(`duplicate ${at}`);
    keys.add(it.key);
    if (!['aviation', 'maritime'].includes(it.dataset) || it.key !== `${it.dataset}:${it.id}`) fail(`dataset/key ${at}`);
    if (!CATEGORIES[it.category] || it.categories[0] !== it.category || !it.categories.every(c => CATEGORIES[c])) fail(`category ${at}`);
    if (!it.basis.length) fail(`basis ${at}`);
    if (!['active', 'upcoming', 'unknown'].includes(it.valid.status) || typeof it.valid.basis !== 'string') fail(`status ${at}`);
    for (const t of [it.valid.start_utc, it.valid.end_utc]) if (t !== null && !ISO.test(t)) fail(`time ${at}`);
    if (!['shape', 'q-line', 'source-country'].includes(it.area.basis)) fail(`area basis ${at}`);
    for (const s of it.area.shapes) {
      if (!['point', 'line', 'polygon', 'circle'].includes(s.kind) || !s.points.length) fail(`shape ${at}`);
      if (!s.points.every(p => Math.abs(p[0]) <= 90 && Math.abs(p[1]) <= 180)) fail(`coordinates ${at}`);
      if (s.kind === 'circle' && !(s.radius_m > 0)) fail(`radius ${at}`);
    }
    if (it.area.basis !== 'source-country' && !it.area.shapes.some(s => s.points.some(inRegion))) fail(`outside region ${at}`);
    if (typeof it.original?.text !== 'string' || !it.original.text) fail(`original text ${at}`);
    if (it.source?.via !== 'NOTAM Watch' || it.notam_watch?.url !== SITE) fail(`source ${at}`);
  }
  if (m) {
    if (m.counts.total !== items.length) fail('meta count');
    if (!m.cautions.some(c => c.startsWith('0 件は'))) fail('meta caution');
    if (!ISO.test(m.retrieved_utc ?? '')) fail('meta retrieved_utc');
  }
  return true;
}

async function readJson(path, fallback) {
  try { return JSON.parse(await readFile(path, 'utf8')); } catch { return fallback; }
}
async function writeAtomic(path, value) {
  await writeFile(`${path}.tmp`, JSON.stringify(value, null, 1) + '\n');
  await rename(`${path}.tmp`, path);
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const args = process.argv.slice(2);
  const nowAt = args.indexOf('--now');
  const now = nowAt >= 0 ? Date.parse(args.splice(nowAt, 2)[1]) : Date.now();
  const [outDir, input] = args;
  const root = join(dirname(fileURLToPath(import.meta.url)), '..');
  try {
    let data, snapshot;
    if (input) {
      data = JSON.parse(await readFile(input, 'utf8'));
      snapshot = {file: input.split('/').pop(), builtAt: data.buildAt ?? null, via: 'local file'};
    } else {
      const s = await fetchSnapshot();
      data = s.data;
      snapshot = {file: s.file, sha256: s.manifest?.sha256 ?? null, builtAt: s.builtAt, counts: s.manifest?.counts ?? null, via: s.via};
    }
    const notices = await readJson(join(root, 'docs/data/launches/notices.json'), {});
    const events = (await readJson(join(root, 'docs/data/launches/events.json'), {})).events ?? [];
    const items = build(data, {now, snapshot, launches: launchIndex(notices, events)});
    const m = meta({items, now, snapshot, retrievedAt: iso(Date.now()), duplicates: build.lastDuplicates ?? 0});
    validate(items, m);
    await mkdir(outDir, {recursive: true});
    await writeAtomic(join(outDir, 'military.json'), {generated_utc: m.retrieved_utc, snapshot: snapshot.file ?? null, items});
    await writeAtomic(join(outDir, 'meta.json'), m);
    const h = mergeHistory(await readJson(join(outDir, 'history.json'), {}), data, now);
    await writeAtomic(join(outDir, 'history.json'), h.history);
    console.log(`::notice title=NOTAM history::${Object.keys(h.history.notices).length} notices (${h.added} new)`);
    if (process.env.NOTAM_PROBE_CANDIDATES) {
      // Probe only: classified East Asian notices before the time filter, to check the time rules offline.
      const keep = ['id', 'start', 'end', 'cancelled', 'permanent', 'staticSchedule', 'sourceName', 'sourceCountry', 'countries', 'location', 'shapes', 'text', 'publicProjection', 'purpose', 'topic'];
      const cand = {};
      for (const dataset of ['aviation', 'maritime']) {
        cand[dataset] = {items: (data?.[dataset]?.items ?? []).filter(item => { const c = classify(item, dataset); return c.categories.length && area(item, c.q); })
          .map(item => Object.fromEntries(keep.filter(k => k in item).map(k => [k, item[k]])))};
      }
      await writeFile(join(outDir, 'candidates.json'), JSON.stringify({buildAt: data.buildAt ?? null, ...cand}) + '\n');
    }
    const c = m.counts;
    console.log(`::notice title=NOTAM military::${c.total} items (${Object.entries(c.by_category).map(([k, v]) => `${k}=${v}`).join(' ')}; launch refs ${c.with_launch_ref}) from ${snapshot.file} (${snapshot.via})`);
  } catch (error) {
    const cause = error?.cause ? ` (cause: ${error.cause.code ?? ''} ${error.cause.message ?? error.cause})` : '';
    console.log(`::error title=NOTAM military::${`${error?.message ?? error}${cause}`.replace(/%/g, '%25').replace(/\r?\n/g, '%0A')}`);
    console.error(error);
    process.exit(1);
  }
}
