import test from 'node:test';
import assert from 'node:assert/strict';
import {FAA_SEARCH, launchNotices} from './extract.mjs';

test('keeps launch notices from both sources with the shared rules', () => {
  const data = {
    aviation: {items: [
      {id: 'A1', location: 'ZSHA', start: Date.UTC(2026, 10, 1, 1), end: Date.UTC(2026, 10, 1, 3),
       text: 'A1 NOTAMN E) AEROSPACE FLT ACT WILL TAKE PLACE. ROCKET DEBRIS FALL AREA', shapes: [{kind: 'polygon', points: [[30.1234567, 125.1], [30.2, 125.2], [30.3, 125.1]]}]},
      {id: 'A2', text: 'A2 NOTAMN E) FIREWORKS DISPLAY', shapes: []},
      {id: 'A3', text: 'A3 NOTAMN E) MILITARY EXER', shapes: []},
    ]},
    maritime: {items: [{id: 'M1', text: '火箭残骸坠落 危险区域', start: Date.UTC(2026, 10, 1, 1), shapes: [{kind: 'circle', points: [[31, 126]], radius: 9000}]}]},
  };
  const out = launchNotices(data);
  assert.deepEqual(out.map(n => n.key), ['aviation:A1', 'maritime:M1']);
  assert.equal(out[0].start_utc, '2026-11-01T01:00:00Z');
  assert.deepEqual(out[0].shapes[0].points[0], [30.1235, 125.1]);
  assert.ok(out[0].evidence.length > 0);
  assert.equal(out[0].location, 'ZSHA');
  assert.equal(out[1].location, null);
});

test("keeps the publisher's URL of each notice (FAA NOTAM Search for aviation items without one)", () => {
  const text = 'E) ROCKET DEBRIS FALL AREA';
  const data = {
    aviation: {items: [{id: 'A1', location: 'RJJJ', text, shapes: []}, {id: 'A2', text, shapes: [], sourceUrl: 'javascript:alert(1)'}]},
    maritime: {items: [
      {id: 'M1', text, shapes: [], sourceUrl: 'https://www1.kaiho.mlit.go.jp/TUHO/keiho/cgi/disp_warnings.cgi?TYPE=NAVAREA11&TANA=260486&LANG=JP'},
      {id: 'M2', text, shapes: []},
      {id: 'M3', text, shapes: [], sourceUrl: 'ftp://example.test/x'},
    ]},
  };
  const out = launchNotices(data);
  assert.deepEqual(out.map(n => [n.id, n.url, n.location]), [
    ['A1', FAA_SEARCH, 'RJJJ'], ['A2', FAA_SEARCH, null],
    ['M1', 'https://www1.kaiho.mlit.go.jp/TUHO/keiho/cgi/disp_warnings.cgi?TYPE=NAVAREA11&TANA=260486&LANG=JP', null],
    ['M2', null, null], ['M3', null, null],
  ]);
});

test("keeps China's short surface-to-unlimited closures, which name no launch", () => {
  const q = 'Q)ZXXX/QRTCA/IV/BO/W/000/999/3812N11017E516';
  const data = {aviation: {items: [
    {id: 'A6094/26', start: Date.UTC(2026, 10, 25, 0, 8), end: Date.UTC(2026, 10, 25, 0, 48), text: `A6094/26 NOTAMN ${q} A)ZLHW ZBPE E) A TEMPORARY RESTRICTED AREA ESTABLISHED`, shapes: []},
    {id: 'LONG', start: Date.UTC(2026, 10, 25), end: Date.UTC(2026, 10, 26), text: `LONG NOTAMN ${q} E) A TEMPORARY RESTRICTED AREA`, shapes: []},
    {id: 'LOW', start: Date.UTC(2026, 10, 25, 0), end: Date.UTC(2026, 10, 25, 1), text: 'LOW NOTAMN Q)ZSHA/QRTCA/IV/BO/W/000/120/3433N12236E121 E) AREA', shapes: []},
    {id: 'KP', start: Date.UTC(2026, 10, 25, 0), end: Date.UTC(2026, 10, 25, 1), text: 'KP NOTAMN Q)ZKKP/QRTCA/IV/BO/W/000/999/3900N12500E050 E) AREA', shapes: []},
  ]}, maritime: {items: []}};
  const out = launchNotices(data);
  assert.deepEqual(out.map(n => n.id), ['A6094/26']);
  assert.deepEqual(out[0].evidence, ['cn-closure']);
});

test('keeps a closure given as prohibited, and one whose reserve day makes the period long', () => {
  const t = (d, h, m = 0) => Date.UTC(2026, 11, d, h, m);
  const item = (id, q, start, end, rest, alt = '000/999') => ({id, start, end, shapes: [], text: `${id} NOTAMN\r\nQ)ZLHW/${q}/IV/BO/W/${alt}/3951N10132E027\r\nA)ZLHW B)x C)y\r\n${rest}`});
  const data = {aviation: {items: [
    item('A6674/26', 'QRTLP', t(23, 12), t(23, 12, 20), 'E) THE AREA WITHIN A CIRCLE CENTERED AT N413245E0862222 WITH RADIUS OF 55KM CLSD.'),
    item('A6547/26', 'QRDCA', t(17, 13), t(18, 4, 38), 'D)1300-1518 ON 17, 0220-0438 ON 18\r\nE) A TEMPORARY DANGER AREA ESTABLISHED'),
    item('NIGHT', 'QRDCA', t(17, 23), t(20, 1), 'D)2300-0100 DLY\r\nE) A TEMPORARY DANGER AREA'),
    item('NEXTDAY', 'QRDCA', t(17, 1), t(18, 2), 'D)0100-0200(NEXT DAY) ON 17\r\nE) A TEMPORARY DANGER AREA'),
    item('MIXED', 'QRDCA', t(17, 1), t(18, 23), 'D)0100-0200 ON 17, H24 ON 18\r\nE) A TEMPORARY DANGER AREA'),
    item('CNL', 'QRDXX', t(22, 2), t(22, 3), 'E) CNL NTM.'),
    item('ALLDAY', 'QRDCA', t(17, 0), t(19, 12), 'D)0000-1200 DLY\r\nE) A TEMPORARY DANGER AREA'),
    item('NODFIELD', 'QRDCA', t(17, 0), t(18, 12), 'E) A TEMPORARY DANGER AREA 1300-1400'),
    item('WEEKS', 'QRDCA', t(1, 1), t(20, 2), 'D)0100-0200 DLY\r\nE) A TEMPORARY DANGER AREA'),
    item('AIRSHOW', 'QRTCA', t(7, 2, 20), t(13, 7), 'D)0220-0620 ON DEC 07\r\nE) AIRSHOW', '000/187'),
  ]}, maritime: {items: []}};
  assert.deepEqual(launchNotices(data).map(n => n.id), ['A6674/26', 'A6547/26', 'NIGHT']);
});

test('keeps the falling areas of HYDROPAC, whose text is only facts, and joins the corners given as points', async () => {
  const {joinCorners} = await import('./extract.mjs');
  const point = (lat, lon) => ({kind: 'point', points: [[lat, lon]]});
  const corners = [point(30, 178), point(31, -178), point(29, -178), point(28, 178)];
  const data = {aviation: {items: []}, maritime: {items: [
    {id: 'HYDROPAC 3711/2026', text: 'HYDROPAC 3711/2026\n海域：NORTH PACIFIC\n内容：宇宙物体の落下・危険な作業・活動', shapes: corners},
    {id: 'HYDROPAC 3490/2026', text: 'HYDROPAC 3490/2026\n海域：NORTH PACIFIC\n内容：射撃訓練', shapes: corners},
  ]}};
  const out = launchNotices(data);
  assert.deepEqual(out.map(n => [n.id, n.evidence.at(-1), n.shapes.length, n.shapes[0].kind, n.shapes[0].points.length]), [['HYDROPAC 3711/2026', 'hydropac-fall', 1, 'polygon', 4]]);
  const bow = [point(30, 178), point(29, -178), point(31, -178), point(28, 178)];
  assert.equal(joinCorners(bow), bow);   // sides that cross: not an area in this order
  const two = [...corners, corners[0], point(10, 160), point(11, 161), point(10, 162), point(10, 160)];
  assert.deepEqual(joinCorners(two).map(s => [s.kind, s.points.length]), [['polygon', 4], ['polygon', 3]]);
  assert.equal(joinCorners(corners.slice(0, 2)).length, 2);
  const mixed = [...corners, {kind: 'circle', points: [[30, 178]], radius: 1000}];
  assert.equal(joinCorners(mixed), mixed);
});

test('the Pacific: reservations for launches and re-entries, under keys of their own', async () => {
  const {pacificNotices, pacificReplaced, pacificMissing, readPacific} = await import('./extract.mjs');
  const area = [{kind: 'polygon', points: [[22, -170], [23, -160], [21, -160], [20, -170]]}];
  const it = (id, body, shapes = area, type = 'NOTAMN') => ({id, location: 'KZAK', start: Date.UTC(2026, 11, 22, 20), end: Date.UTC(2026, 11, 23), shapes, text: `${id} ${type}\nQ) KZAK/QRAXX/IV/NBO/W/000/999/\nA) KZAK E) ${body}`});
  const payload = {items: [
    it('A6119/26', 'ZAK AIRSPACE DCC STARSHIP FLT 16 STLK 31-3 STNR ALT RESERVATION REENTRY WI AN AREA DEFINED AS ...'),
    it('A6151/26', 'SPACEX HAS PLANNED A ROCKET LAUNCH. DEBRIS FM THIS LAUNCH WILL FALL WI AN AREA ...'),
    it('A6131/26', 'ZAK AIRSPACE DCC BRAVO THREE STNR ALT RESERVATION WI AN AREA DEFINED AS ...'),
    it('A6179/26', '(TDM TRK A ... FOR STARSHIP REENTRY)'),
    it('A6192/26', 'AIRSPACE W237J ACT', [{kind: 'point', points: [[47, -125]]}]),
    it('A6148/26', 'ZAK AIRSPACE SPACEX HAS PLANNED A ROCKET LAUNCH. CANCELED', [], 'NOTAMC A6120/26'),
  ], statuses: [{code: 'KZAK', fetchedAt: 1e12}, {code: 'PGZU', fetchedAt: null}]};
  assert.deepEqual(pacificNotices(payload).map(n => n.key), ['aviation:KZAK:A6119/26', 'aviation:KZAK:A6151/26']);
  assert.deepEqual(Object.keys(pacificReplaced(payload)), ['aviation:KZAK:A6120/26']);
  assert.deepEqual([pacificMissing(payload, 1e12 + 3600000), pacificMissing(payload, 1e12 + 7 * 3600000)], [['PGZU'], ['KZAK', 'PGZU']]);
  assert.equal(pacificNotices({items: [it('A1/26', 'DCC STLK 17-30 STNR ALT RESERVATION'), it('A2/26', 'FALCON 9 GRP 17-30')]}).length, 2);
  for (const broken of [{items: 5}, {items: [], statuses: 5}, {items: {a: 1}}]) assert.throws(() => readPacific(broken));
  assert.deepEqual([pacificNotices(null), pacificMissing(null)], [[], ['KZAK', 'PGZU', 'PGUM']]);
});

// The transport cases below build manifests with NOTAM Watch's own (vendored) writer.
import {fetchSnapshot} from './extract.mjs';
import {makeSnapshotTransport, snapshotHash} from './vendor/snapshot-transport.mjs';

const ORIGIN = 'https://example.test';
function site(files) {
  const asked = [];
  const fetcher = async url => {
    asked.push(url.slice(ORIGIN.length + 6));
    const body = files.get(url.slice(ORIGIN.length + 6));
    return body ? new Response(body) : new Response('Not found', {status: 404});
  };
  return {fetcher, asked};
}
async function publish(data, {compression = false, pad = 0} = {}) {
  const json = JSON.stringify({...data, padding: 'x'.repeat(pad)});
  const bytes = new TextEncoder().encode(json);
  const sha256 = await snapshotHash(bytes);
  const file = `snapshot-${sha256.slice(0, 16)}.json`;
  const {transport, parts, compressed} = await makeSnapshotTransport(bytes, {compression});
  const files = new Map(parts);
  if (!transport) files.set(file, bytes);
  const manifest = {schemaVersion: 1, file, sha256, buildAt: '2026-10-30T05:20:00.000Z', counts: {},
    ...(transport ? {transport} : {}), ...(compressed ? {compressed} : {})};
  files.set('manifest.json', JSON.stringify(manifest));
  return {files, manifest};
}
const DATA = {aviation: {items: [{id: 'A1', text: 'E) ROCKET DEBRIS FALL AREA', shapes: []}]}, maritime: {items: []}};

test('reads an inline snapshot', async () => {
  const {files} = await publish(DATA);
  const {fetcher} = site(files);
  const got = await fetchSnapshot(fetcher, ORIGIN);
  assert.equal(got.data.aviation.items[0].id, 'A1');
  assert.equal(got.builtAt, '2026-10-30T05:20:00.000Z');
});

test('reads a snapshot over 25 MiB from its byte parts (no single JSON file is published)', async () => {
  const {files, manifest} = await publish(DATA, {pad: 26 * 1024 * 1024});
  assert.equal(manifest.transport.parts.length, 4);
  assert.ok(!files.has(manifest.file));
  const {fetcher, asked} = site(files);
  const got = await fetchSnapshot(fetcher, ORIGIN);
  assert.equal(got.data.aviation.items[0].id, 'A1');
  assert.ok(!asked.includes(manifest.file));
});

test('prefers the gzip copy and falls back to the parts when it is broken', async () => {
  const {files, manifest} = await publish(DATA, {pad: 26 * 1024 * 1024, compression: true});
  assert.ok(manifest.compressed);
  let {fetcher, asked} = site(files);
  assert.equal((await fetchSnapshot(fetcher, ORIGIN)).data.aviation.items[0].id, 'A1');
  assert.deepEqual(asked, ['manifest.json', manifest.compressed.file]);
  files.delete(manifest.compressed.file);
  ({fetcher, asked} = site(files));
  assert.equal((await fetchSnapshot(fetcher, ORIGIN)).data.aviation.items[0].id, 'A1');
  assert.equal(asked.length, 2 + manifest.transport.parts.length);
});

test('rejects a part that does not match the manifest', async () => {
  const {files, manifest} = await publish(DATA, {pad: 26 * 1024 * 1024});
  const first = manifest.transport.parts[0].file;
  const broken = new Uint8Array(files.get(first)); broken[0] ^= 1;
  files.set(first, broken);
  await assert.rejects(fetchSnapshot(site(files).fetcher, ORIGIN), /part hash or length mismatch/);
});

test('reports a missing file with its URL and status', async () => {
  const {files, manifest} = await publish(DATA);
  files.delete(manifest.file);
  await assert.rejects(fetchSnapshot(site(files).fetcher, ORIGIN), /snapshot-[a-f0-9]{16}\.json: HTTP 404/);
});

test('carries the daily periods of a warning, its cancelled mark, and the NOTAMs another NOTAM ends', async () => {
  const {periodsOf, replacedNotams} = await import('./extract.mjs');
  const day = (d, h, m = 0) => Date.UTC(2026, 11, d, h, m);
  const two = {id: '琼航警263/2026', text: '琼航警263/26，南海，自12月10日至12月11日，每日1540时至1740时，在以…为中心的圆形区域内进行火箭发射', start: day(10, 7, 40), end: day(11, 9, 40),
    validityPeriods: [{start: day(10, 7, 40), end: day(10, 9, 40)}, {start: day(11, 7, 40), end: day(11, 9, 40)}],
    shapes: [{kind: 'circle', points: [[19.5975, 110.9363]], radius: 10000}]};
  assert.deepEqual(periodsOf(two), [{start_utc: '2026-12-10T07:40:00Z', end_utc: '2026-12-10T09:40:00Z'}, {start_utc: '2026-12-11T07:40:00Z', end_utc: '2026-12-11T09:40:00Z'}]);
  assert.equal(periodsOf({validityPeriods: [{start: day(14, 5), end: day(14, 11)}]}), null);   // one period: start and end say it
  assert.equal(periodsOf({validityPeriods: null}), null);
  const data = {
    aviation: {items: [
      {id: 'P6267/26', location: 'RJJJ', start: day(11, 3, 52), text: 'P6267/26 NOTAMC P6201/26\nQ)RJJJ/QXXXX/IV/NBO/E/000/999/2804N15815E366\nE)AN AEROSPACE FLIGHT ACTIVITY NOTAM CNL'},
      {id: 'P5747/26', location: 'RJJJ', text: 'P5747/26 NOTAMR P3998/26\nQ)RJJJ/QRTCA/IV/BO/W/000/999/2530N12516E164'},
      {id: 'A8699/26', location: 'UEEE', text: 'A8699/26 NOTAMR A6150/26'}, {id: 'A6151/26', location: 'ZWUQ', text: 'A6151/26 NOTAMC A6150/26'},
      {id: 'P1/26', location: 'RJJJ', text: 'P1/26 NOTAMN\nE) SEE P6201/26'},
      {id: 'X9/26', location: 'RJJJ', text: 'P7/26 NOTAMC P8/26'},   // the id and the text disagree: not read
    ]},
    maritime: {items: [two, {id: 'NAVPHIL-2026-240', text: 'SULU SEA. HAZARDOUS OPERATIONS, ROCKET DEBRIS', cancelled: true, shapes: []}]},
  };
  assert.deepEqual(replacedNotams(data), {
    'aviation:P6201/26': [{by: 'P6267/26', how: 'cancelled', location: 'RJJJ', at: '2026-12-11T03:52:00Z'}],
    'aviation:P3998/26': [{by: 'P5747/26', how: 'replaced', location: 'RJJJ', at: null}],
    // the same number at two offices: both are kept, and the reader takes the one of the notice's own state
    'aviation:A6150/26': [{by: 'A8699/26', how: 'replaced', location: 'UEEE', at: null}, {by: 'A6151/26', how: 'cancelled', location: 'ZWUQ', at: null}],
  });
  const out = launchNotices(data);
  const warning = out.find(n => n.id === '琼航警263/2026');
  assert.equal(warning.periods.length, 2);
  assert.equal(out.find(n => n.id === 'NAVPHIL-2026-240')?.cancelled, true);
  assert.equal('cancelled' in warning, false);
});
