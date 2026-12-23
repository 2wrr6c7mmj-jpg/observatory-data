// Read NOTAM Watch's published snapshot and keep the launch-related notices.
//
//   node notam/extract.mjs OUT.json [SNAPSHOT.json]
//
// Without SNAPSHOT.json it downloads https://notam-watch.pages.dev/data/manifest.json
// and the snapshot it names. Snapshots over 25 MiB are not published as one JSON
// file: the manifest then lists 8 MiB byte parts (`transport`) and optionally a
// gzip copy (`compressed`). NOTAM Watch's own reader (vendored) checks every
// part and the full snapshot against the manifest's SHA-256. These are static
// files: reading them does not start a Cloudflare Worker, so NOTAM Watch's
// free-tier request allowance is not used.
import {readFile, writeFile} from 'node:fs/promises';
import {classifyAviationActivity} from './vendor/aviation-activity.mjs';
import {classifyMaritimeActivity} from './vendor/maritime-activity.mjs';
import {readSnapshotBytes, SNAPSHOT_LIMIT} from './vendor/snapshot-transport.mjs';

const ORIGIN = 'https://notam-watch.pages.dev';
// The aviation items have no URL of their own: FAA NOTAM Search is the place to read them (as notam/military.mjs).
export const FAA_SEARCH = 'https://notams.aim.faa.gov/notamSearch/nsapp.html#/';
const UA = 'observatory-data/1';

export async function download(url, maxBytes, fetcher = fetch) {
  const response = await fetcher(url, {headers: {'User-Agent': UA}, redirect: 'error', signal: AbortSignal.timeout(60000)});
  if (!response.ok) throw Error(`${url}: HTTP ${response.status}`);
  const bytes = new Uint8Array(await response.arrayBuffer());
  if (bytes.length > maxBytes) throw Error(`${url}: ${bytes.length} bytes, larger than ${maxBytes}`);
  return bytes;
}

/** Reads the current snapshot named by the manifest (inline, byte parts or gzip). */
export async function fetchSnapshot(fetcher = fetch, origin = ORIGIN) {
  const manifest = JSON.parse(new TextDecoder().decode(await download(`${origin}/data/manifest.json`, 64 * 1024, fetcher)));
  if (!/^snapshot-[a-f0-9]{16}\.json$/.test(manifest.file ?? '')) throw Error(`Unexpected snapshot name in manifest: ${manifest.file}`);
  const fetched = [];
  const reader = (file, max) => { fetched.push(file); return download(`${origin}/data/${file}`, max, fetcher); };
  const bytes = await readSnapshotBytes(manifest, reader, {maxBytes: SNAPSHOT_LIMIT});
  const kinds = fetched.map(f => (/\.gzip-/.test(f) ? 'gzip' : /\.part-/.test(f) ? 'parts' : 'json'));
  const via = `${[...new Set(kinds)].join(' then ')}, ${fetched.length} file(s)`;
  return {data: JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(bytes)), file: manifest.file,
    builtAt: manifest.buildAt ?? manifest.builtAt ?? manifest.generatedAt ?? null, via, manifest};
}

async function snapshot(path) {
  if (path) return {data: JSON.parse(await readFile(path, 'utf8')), file: path, via: 'local file'};
  return fetchSnapshot();
}

const iso = ms => (Number.isFinite(ms) ? new Date(ms).toISOString().replace(/\.\d{3}Z$/, 'Z') : null);
const shapes = list => (Array.isArray(list) ? list : [])
  .filter(s => s && Array.isArray(s.points) && s.points.length)
  .map(s => ({kind: s.kind, points: s.points.map(([lat, lon]) => [+lat.toFixed(4), +lon.toFixed(4)]), ...(s.radius ? {radius: s.radius} : {})}));

// China's launch closures: a temporary restricted or danger area of a Chinese FIR, surface to unlimited, for a few minutes to
// a few hours ("A6094/26 ... Q)ZXXX/QRTCA/IV/BO/W/000/999/..."). Their text names no launch, so the classifiers do not tag
// them; notam/launch_zones.py decides from their shape and time whether a launch is behind them.
// The Q code is an area (RT temporary restricted, RD danger, RR restricted, RP prohibited) that is activated (CA), closed
// (LC) or prohibited (LP: "THE AREA WITHIN A CIRCLE ... CLSD", A6674/26).
const CN_CLOSURE = /Q\)\s*Z(?!K)[A-Z]{3}\/QR[TDRP](?:CA|LC|LP)\/[^/]*\/[^/]*\/[^/]*\/000\/999\//;
const HOUR = 3600000, CLOSURE_HOURS = 4, CLOSURE_DAYS = 7;
export function cnClosure(item) {
  const text = String(item?.text ?? ''), span = Number(item?.end) - Number(item?.start);
  if (!CN_CLOSURE.test(text) || !Number.isFinite(span) || span <= 0) return false;
  if (span <= CLOSURE_HOURS * HOUR) return true;
  // a closure with a reserve day runs from the first slot to the last ("D)1300-1518 ON 17, 0220-0438 ON 18", A6547/26):
  // each of its slots has to be that short. "0100-0200(NEXT DAY)" is 25 hours; a day given without hours (H24, SR-SS) is not short
  const field = /\bD\)([\s\S]*?)\bE\)/.exec(text)?.[1] ?? '';
  if (/\bH24\b|\bS[RS]\b/.test(field)) return false;
  const slots = [...field.matchAll(/\b(\d{2})(\d{2})\s*[-/]\s*(\d{2})(\d{2})\b(\s*\(?NEXT DAY)?/g)].map(m => {
    const from = +m[1] * 60 + +m[2], to = +m[3] * 60 + +m[4];
    return to - from + (m[5] || to <= from ? 1440 : 0);
  });
  return slots.length > 0 && span <= CLOSURE_DAYS * 24 * HOUR && slots.every(min => min <= CLOSURE_HOURS * 60);
}

// The NGA's HYDROPAC warnings come as facts, without the original text: "内容：宇宙物体の落下・…" names a falling area.
const HYDROPAC_FALL = /^HYDROPAC [\s\S]*宇宙物体の落下/;
export const hydropacFall = item => String(item?.id ?? '').startsWith('HYDROPAC ') && HYDROPAC_FALL.test(String(item?.text ?? ''));
const crosses = (a, b, c, d) => {
  const side = (p, q, r) => Math.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]));
  return side(a, b, c) * side(a, b, d) < 0 && side(c, d, a) * side(c, d, b) < 0;
};
/** One area whose corners NOTAM Watch gave as single points: the ring through them in the order given, when no two sides cross
 * (longitudes 0-360, so that a ring over the date line is one piece). Otherwise the shapes as they are. */
export function joinCorners(list) {
  const pts = (list ?? []).filter(s => s?.kind === 'point' && s.points?.length === 1).map(s => s.points[0]);
  if (pts.length < 3 || pts.length > 60 || pts.length !== list.length) return list;
  // a corner given again closes an area: what follows it is another one
  const back = pts.findIndex((p, i) => i >= 3 && p[0] === pts[0][0] && p[1] === pts[0][1]);
  if (back > 0) {
    const first = joinCorners(list.slice(0, back)), rest = list.slice(back + 1);
    if (!rest.length) return first;
    const others = joinCorners(rest);
    return first[0].kind === 'polygon' && others[0].kind === 'polygon' ? [...first, ...others] : list;
  }
  const ring = pts.map(([lat, lon]) => [lat, (lon + 360) % 360]), n = ring.length;
  for (let i = 0; i < n; i++) for (let j = i + 2; j < n; j++)
    if (!(i === 0 && j === n - 1) && crosses(ring[i], ring[i + 1], ring[j], ring[(j + 1) % n])) return list;
  return [{kind: 'polygon', points: pts}];
}

// The NOTAMs of the Pacific (KZAK, Guam: notam-collector pacific.mjs) that close an area for a launch or a re-entry: "SPACEX HAS
// PLANNED A ROCKET LAUNCH. DEBRIS FM THIS LAUNCH WILL FALL W..." (A6151/26), "ZAK AIRSPACE DCC STARSHIP FLT 16 STLK 31-3 STNR ALT
// RESERVATION REENTRY WI AN AREA DEFINED AS ..." (A6119/26). Not the tracks that go round it ("TDM TRK"), nor other reservations.
const PACIFIC = 'https://raw.githubusercontent.com/2wrr6c7mmj-jpg/notam-collector/data/public/api/nms-pacific.json';
const PACIFIC_FALL = /\bSTARSHIP\b|\bSPACEX\b|\bFALCON\b|\bSTARLINK\b|\bSTLK\b|\bROCKET\b|\bMISSILE\b|\bSPACE\s?(?:CRAFT|DEBRIS|LAUNCH|VEHICLE|FLIGHT)|\bLAUNCH VEHICLE\b|\bRE-?ENTRY\b/i;
export function pacificNotices(payload) {
  const out = [];
  for (const item of payload?.items ?? []) {
    const text = String(item?.text ?? ''), found = PACIFIC_FALL.exec(text);
    if (!found || /\bNOTAMC\b|\bTDM TRK\b/.test(text) || !(item.shapes ?? []).some(s => s?.kind === 'polygon' || s?.kind === 'circle')) continue;
    out.push({
      // another state's NOTAM can have the same number (A6189/26 of KZAK and of China): the location is part of the key
      key: `aviation:${item.location}:${item.id}`, source: 'aviation', id: item.id, authority: item.location, url: FAA_SEARCH, location: item.location,
      start_utc: iso(item.start), end_utc: iso(item.end), evidence: ['pacific-fall', found[0]], shapes: shapes(item.shapes), text: text.slice(0, 1500),
    });
  }
  return out;
}
/** The locations whose last reading failed or is old: their stored notices are not taken for withdrawn. */
export const pacificMissing = (payload, now = Date.now()) => (payload?.statuses ?? [{code: 'KZAK'}, {code: 'PGZU'}, {code: 'PGUM'}])
  .filter(s => !(s.fetchedAt && now - s.fetchedAt < 6 * 3600000)).map(s => s.code);

/** The publisher's page for an item (http(s) only); for aviation FAA NOTAM Search when the item names none. */
export function sourceUrl(item, source) {
  const url = typeof item?.sourceUrl === 'string' ? item.sourceUrl.trim() : '';
  if (/^https?:\/\/[^\s/]+/i.test(url)) return url;
  return source === 'aviation' ? FAA_SEARCH : null;
}

/** The times a maritime warning is in force when it names several (NOTAM Watch validityPeriods: "每日1540时至1740时" over two
 * days is two periods); none for a single period, which start_utc / end_utc already give. */
export function periodsOf(item) {
  const list = (Array.isArray(item?.validityPeriods) ? item.validityPeriods : [])
    .filter(p => Number.isFinite(p?.start) && Number.isFinite(p?.end) && p.end > p.start)
    .map(p => ({start_utc: iso(p.start), end_utc: iso(p.end)}));
  return list.length > 1 ? list : null;
}

/** NOTAMs that another NOTAM cancels or replaces ("P6152/26 NOTAMC P6086/26", "P5747/26 NOTAMR P3998/26"), from every
 * aviation item of the snapshot: {key of the old NOTAM: [{by: the one that ends it, how, location: where that one was
 * issued, at: when it took effect (its field B)}]}. A list, because the same number is used by more than one office
 * (A6150/26 of 中国 and of another state). The cancelling NOTAM is often not about a launch in its own words ("NEW NOTAM
 * TO FLW"), so this is read from all items, not only the launch notices. */
export function replacedNotams(data) {
  const out = {};
  for (const item of data?.aviation?.items ?? []) {
    const m = /^\s*([A-Z]\d{4}\/\d{2})\s+NOTAM([CR])\s+([A-Z]\d{4}\/\d{2})\b/.exec(String(item?.text ?? ''));
    if (!m || m[1] !== item.id) continue;
    (out[`aviation:${m[3]}`] ??= []).push({by: m[1], how: m[2] === 'C' ? 'cancelled' : 'replaced', location: item.location ?? null, at: iso(item.start)});
  }
  return out;
}

/** The same for the Pacific, by its own keys. */
export function pacificReplaced(payload) {
  const out = {};
  for (const item of payload?.items ?? [])
    for (const [key, list] of Object.entries(replacedNotams({aviation: {items: [item]}}))) (out[key.replace('aviation:', `aviation:${item.location}:`)] ??= []).push(...list);
  return out;
}

/** All that is taken from the file of the Pacific; throws on a file of another shape, before anything is used. */
export const readPacific = payload => ({notices: pacificNotices(payload), replaced: pacificReplaced(payload), missing: pacificMissing(payload)});

export function launchNotices(data) {
  const out = [];
  for (const [source, classify] of [['aviation', classifyAviationActivity], ['maritime', classifyMaritimeActivity]]) {
    for (const item of data?.[source]?.items ?? []) {
      const activity = classify(item);
      const closure = source === 'aviation' && !activity.tags.includes('launch') && cnClosure(item);
      const fall = source === 'maritime' && hydropacFall(item);
      if (!activity.tags.includes('launch') && !closure && !fall) continue;
      const evidence = [...activity.evidence, ...(closure ? [{tag: 'launch', matched: 'cn-closure'}] : []), ...(fall ? [{tag: 'launch', matched: 'hydropac-fall'}] : [])];
      out.push({
        key: `${source}:${item.id}`, source, id: item.id,
        authority: item.location ?? item.source ?? item.sourceId ?? null,
        url: sourceUrl(item, source), location: item.location ?? null,
        start_utc: iso(item.start), end_utc: iso(item.end),
        ...(periodsOf(item) ? {periods: periodsOf(item)} : {}),
        ...(item.cancelled === true ? {cancelled: true} : {}),
        evidence: evidence.filter(e => e.tag === 'launch').map(e => e.matched),
        shapes: shapes(fall ? joinCorners(item.shapes) : item.shapes),
        text: String(item.text ?? '').slice(0, 1500),
      });
    }
  }
  return out;
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const [out, input] = process.argv.slice(2);
  try {
    const {data, file, builtAt, via} = await snapshot(input);
    // The Pacific is read beside the snapshot; without it the rest goes on.
    let pacific = readPacific(null);
    if (!input) try { pacific = readPacific(JSON.parse(new TextDecoder().decode(await download(PACIFIC, 16 * 1024 * 1024)))); }
    catch (error) { console.log(`::warning title=nms-pacific::${String(error?.message ?? error).slice(0, 200)}`); }
    const notices = [...launchNotices(data), ...pacific.notices];
    await writeFile(out, JSON.stringify({snapshot: file, snapshot_built: builtAt, retrieved_utc: iso(Date.now()), notices,
      replaced: {...replacedNotams(data), ...pacific.replaced}, pacific_missing: pacific.missing}) + '\n');
    console.log(`::notice::launch notices: ${notices.length} from ${file} (${via})`);
  } catch (error) {
    // Without this the runner only reports "exit code 1" and the reason stays in the log.
    const cause = error?.cause ? ` (cause: ${error.cause.code ?? ''} ${error.cause.message ?? error.cause})` : '';
    console.log(`::error title=NOTAM Watch snapshot::${`${error?.message ?? error}${cause}`.replace(/%/g, '%25').replace(/\r?\n/g, '%0A')}`);
    console.error(error);
    process.exit(1);
  }
}
