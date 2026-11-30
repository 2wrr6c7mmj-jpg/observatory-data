import test from 'node:test';
import assert from 'node:assert/strict';
import {build, historyRecord, joinedArea, readText, textWindows} from './military.mjs';

const T = s => Date.parse(s);
const at = list => list && list.map(p => [new Date(p.start).toISOString().slice(0, 16), new Date(p.end).toISOString().slice(0, 16)]);

// HN240/2026 as NOTAM Watch gave it on 2026-11-30: one of the two windows, the area as four points.
const HN240 = {
  id: 'HN240/2026', issued: T('2026-11-28T08:59:00Z'), start: null, end: null, permanent: false, purpose: 'firing',
  sourceName: '洋浦海事局', sourceCountry: 'CN', countries: ['CN'], cancelled: false,
  shapes: [{kind: 'point', points: [[19.8333, 108.9]]}, {kind: 'point', points: [[20, 108.9]]},
    {kind: 'point', points: [[20, 108.55]]}, {kind: 'point', points: [[19.8333, 108.55]]}],
  staticSchedule: {cancelled: false, requiresReview: true,
    periods: [{start: T('2026-12-26T00:00:00Z'), end: T('2026-12-26T05:00:00Z'), text: 'FROM 260000 UTC TO 260500 UTC DEC', provenance: 'explicit-body-utc'}]},
  activity: {version: 1, tags: ['firing'], military: true, evidence: [{tag: 'firing', rule: 'firing', matched: 'GUNFIRING', military: true}]},
  text: 'HN240/26 BEIBU BAY GUNFIRING IN AREA BOUNDED BY THE LINES JOINING 19-50N 108-54E、20-00N 108-54E、20-00N 108-33E AND 19-50N 108-33E '
    + 'FROM 240200 UTC TO 241000 UTC AND FROM 260000 UTC TO 260500 UTC DEC. ENTERING PROHIBITED.HAINAN MSA CHINA.',
};

test('every window of the text, the month taken from the next month named', () => {
  assert.deepEqual(at(textWindows(HN240.text, HN240.issued)), [['2026-12-24T02:00', '2026-12-24T10:00'], ['2026-12-26T00:00', '2026-12-26T05:00']]);
  assert.deepEqual(at(textWindows('FROM 260200UTC TO 261000UTC,270100UTC TO 271000UTC NOV. WIDE BERTH REQUESTED.', T('2026-11-25T11:24Z'))),
    [['2026-11-26T02:00', '2026-11-26T10:00'], ['2026-11-27T01:00', '2026-11-27T10:00']]);
  // own months, a month before "TO" with a full stop, and a window running into the next month
  assert.deepEqual(at(textWindows('FROM 312230UTC OCT TO 011000UTC NOV', T('2026-10-29T14:00Z'))), [['2026-10-31T22:30', '2026-11-01T10:00']]);
  assert.deepEqual(at(textWindows('FROM 302300 UTC NOV. TO 010430 UTC DEC. KEEP CLEAR', T('2026-11-29T00:00Z'))), [['2026-11-30T23:00', '2026-12-01T04:30']]);
  assert.deepEqual(at(textWindows('FROM 302300 UTC TO 010430 UTC DEC', T('2026-11-29T00:00Z'))), [['2026-11-30T23:00', '2026-12-01T04:30']]);
  // the year nearest the issue: a December notice for January
  assert.deepEqual(at(textWindows('302300Z DEC TO 020100Z JAN', T('2026-12-20T00:00Z'))), [['2026-12-30T23:00', '2027-01-02T01:00']]);
  assert.deepEqual(at(textWindows('FROM 020000Z TO 030000Z JAN', T('2026-12-28T00:00Z'))), [['2027-01-02T00:00', '2027-01-03T00:00']]);
  // a window without a month before one in the next month (review, 2026-11-30)
  assert.deepEqual(at(textWindows('FROM 292300UTC TO 301000UTC,302300UTC TO 011000UTC DEC.', T('2026-11-28T00:00Z'))),
    [['2026-11-29T23:00', '2026-11-30T10:00'], ['2026-11-30T23:00', '2026-12-01T10:00']]);
  assert.deepEqual(at(textWindows('FROM 292300UTC TO 301000UTC,011000UTC TO 011500UTC DEC', T('2026-11-28T00:00Z'))),
    [['2026-11-29T23:00', '2026-11-30T10:00'], ['2026-12-01T10:00', '2026-12-01T15:00']]);
  assert.deepEqual(at(textWindows('FROM 302300UTC TO 311000UTC AND 010100UTC TO 011000UTC JAN', T('2026-12-28T00:00Z'))),
    [['2026-12-30T23:00', '2026-12-31T10:00'], ['2027-01-01T01:00', '2027-01-01T10:00']]);
  assert.deepEqual(at(textWindows('FROM 312200UTC TO 010600UTC AND 012200UTC TO 020600UTC JAN', T('2026-12-28T00:00Z'))),
    [['2026-12-31T22:00', '2027-01-01T06:00'], ['2027-01-01T22:00', '2027-01-02T06:00']]);
  // "CANCEL THIS MSG" is the warning's own end, not a window
  assert.deepEqual(at(textWindows('HAZARDOUS OPERATIONS 290600Z NOV TO \n041930Z DEC. AREAS BETWEEN 16-15N 18-15N.\nCANCEL THIS MSG 042030Z DEC.', T('2026-11-28T00:00Z'))),
    [['2026-11-29T06:00', '2026-12-04T19:30']]);
});

test('no windows when the text has times they do not cover', () => {
  for (const text of [
    'GUNFIRING 210000 UTC TO 221100 UTC DAILY FROM 21 OCT TO 22 OCT IN AREA',
    'ROCKET LAUNCHING. 040500Z TO 040900Z NOV, ALTERNATE 0500Z TO 0900Z DAILY 02, 03 AND 05 TO 30 NOV.',
    'FROM 0000 UTC TO 0700 UTC DAILY FROM 26 NOV TO 27 NOV',
    'FROM 260200UTC TO 261000UTC NOV，备用时间 270200UTC TO 271000UTC NOV',
    'FROM 270000UTC TO 30 NOV',
    'GUNFIRING IN AREA BOUNDED BY 19-50N 108-54E AND 20-00N 108-33E.',
    'FROM 310000Z TO 310800Z NOV',          // November has no 31st
    'FROM 240200 UTC TO 241000 UTC',        // no month anywhere
    'FROM 260200UTC TO 261000UTC. VESSELS MAY TRANSIT.',   // a month word that is not a window's month
    'FROM 260200UTC TO 261000UTC NOV 每日 0100-0500 作业',
    'FROM 260200UTC TO 261000UTC NOV, 北京时间 08:00 至 18:00',
    'FROM 260200UTC TO 261000UTC NOV, 0100-0500 LOCAL',
    'FROM 260200UTC TO 261000UTC NOV, 2026-11-30 以后另行通知',
    '280000Z TO 270000Z NOV',               // the wrong way round
    'FROM 260000UTC TO 260500UTC DEC AND FROM 240200UTC TO 241000UTC',   // out of order
  ]) assert.equal(textWindows(text, T('2026-11-20T00:00Z')), null, text);
});

test('readText adds the windows NOTAM Watch left unread, and only those', () => {
  const r = readText(HN240, T('2026-11-30T00:00Z'));
  assert.deepEqual(at(r.staticSchedule.periods), [['2026-12-24T02:00', '2026-12-24T10:00'], ['2026-12-26T00:00', '2026-12-26T05:00']]);
  assert.equal(r.staticSchedule.textPeriods, 1);
  assert.equal(HN240.staticSchedule.periods.length, 1, 'the input is not changed');
  // NOTAM Watch read a window the text does not give the same way: its reading stands
  const other = {...HN240, staticSchedule: {...HN240.staticSchedule, periods: [{start: T('2026-12-26T01:00Z'), end: T('2026-12-26T05:00Z')}]}};
  assert.equal(readText(other).staticSchedule, other.staticSchedule);
  // NOTAM Watch's own start/end stand
  const dated = {...HN240, start: T('2026-12-24T02:00Z'), end: T('2026-12-26T05:00Z')};
  assert.equal(readText(dated).staticSchedule, dated.staticSchedule);
  // the text's own cancel time becomes NOTAM Watch's selfCancelAt when it had none
  const navarea = {id: 'NAVAREA XI 26-0530', issued: T('2026-11-28T00:00Z'), start: null, end: null, shapes: [], staticSchedule: {periods: [], requiresReview: true},
    text: 'NO.26-0530 　　　発表日時：2026年11月28日 09時\n\nNORTH PACIFIC.\nHAZARDOUS OPERATIONS 290600Z NOV TO \n041930Z DEC.\nCANCEL THIS MSG 042030Z DEC.'};
  const nr = readText(navarea);
  assert.deepEqual(at(nr.staticSchedule.periods), [['2026-11-29T06:00', '2026-12-04T19:30']]);
  assert.equal(nr.staticSchedule.selfCancelAt, T('2026-12-04T20:30Z'));
  // nothing new in the text
  const same = {...HN240, text: 'GUNFIRING FROM 260000 UTC TO 260500 UTC DEC.', shapes: []};
  assert.equal(readText(same), same);
});

test('one bounded area given as points becomes one polygon', () => {
  assert.deepEqual(joinedArea(HN240), [{kind: 'polygon', points: HN240.shapes.map(s => s.points[0]), joined: true}]);
  const cn = {text: '粤航警871/26，南海，“南洋新船236”在以下五点连线水域范围进行试航活动： （1）21-36-20.59N/113-16-23.39E；'
    + '（2）21-27-47.83N/112-54-33.27E, （3）21-13-31.38N/113-0-19.33E，（4）21-23-37.03N/113-23-21.13E。希各航船注意。', shapes: HN240.shapes};
  assert.ok(joinedArea(cn));
  for (const text of [
    'MILITARY ACTIVITIES IN AREA A BOUNDED BY THE LINES JOINING 34-55N 119-14E, 34-55N 119-17E, 34-52N 119-17E AND AREA B BOUNDED BY 34-50N 119-10E',
    'SEA TRIAL IN AREA 1 WITHIN 2 NM RADIUS OF 36-18N 120-54E;AERA 2 BOUNDED BY THE LINES JOINING 36-01N 121-40E',
    'THE AREAS ARE BOUNDED BY: AREA NO.1, 24-03N 118-32E',
    'TRIAL WORK FROM 38-56N 117-47E TO 38-19N 123-30E, VIA 38-50N 118-00E',
  ]) assert.equal(joinedArea({text, shapes: HN240.shapes}), null, text);
  assert.equal(joinedArea({text: HN240.text, shapes: HN240.shapes.slice(0, 2)}), null, 'two points');
  assert.equal(joinedArea({text: HN240.text, shapes: [{kind: 'polygon', points: [[1, 1], [1, 2], [2, 2]]}, ...HN240.shapes]}), null, 'not all points');
  const inLine = [[20, 108], [20, 108.5], [20, 109]].map(p => ({kind: 'point', points: [p]}));
  assert.equal(joinedArea({text: HN240.text.replace('AND 19-50N 108-33E ', ''), shapes: inLine}), null, 'no area');
  // a fifth position in the text (here a reference point) that is not one of the four points
  assert.equal(joinedArea({text: HN240.text.replace('ENTERING', 'CENTRE 19-55N 108-43E. ENTERING'), shapes: HN240.shapes}), null, 'latitudes and points differ');
  // vertices out of boundary order: the ring crosses itself
  const bowtie = [[19.8, 108.5], [20.0, 108.9], [20.0, 108.5], [19.9, 108.9]].map(p => ({kind: 'point', points: [p]}));
  assert.equal(joinedArea({text: HN240.text, shapes: bowtie}), null, 'crossing ring');
});

test('build: both windows, the polygon and the count of windows read from the text', () => {
  const [it] = build({maritime: {items: [HN240]}}, {now: T('2026-11-30T12:00Z')});
  assert.equal(it.valid.status, 'upcoming');
  assert.equal(it.valid.start_utc, '2026-12-24T02:00:00Z');
  assert.equal(it.valid.end_utc, '2026-12-26T05:00:00Z');
  assert.deepEqual(it.valid.periods, [{start_utc: '2026-12-24T02:00:00Z', end_utc: '2026-12-24T10:00:00Z'}, {start_utc: '2026-12-26T00:00:00Z', end_utc: '2026-12-26T05:00:00Z'}]);
  assert.equal(it.valid.periods_from_text, 1);
  assert.deepEqual(it.area.shapes.map(s => [s.kind, s.points.length, s.joined]), [['polygon', 4, true]]);
  // during the first window NOTAM Watch's own rule (vendor/maritime-window.mjs) now sees it as active
  assert.equal(build({maritime: {items: [HN240]}}, {now: T('2026-12-24T05:00Z')})[0].valid.status, 'active');
  // between the windows it is upcoming, after the last one it is gone
  assert.equal(build({maritime: {items: [HN240]}}, {now: T('2026-12-25T00:00Z')})[0].valid.status, 'upcoming');
  assert.equal(build({maritime: {items: [HN240]}}, {now: T('2026-12-26T06:00Z')}).length, 0);
  const h = historyRecord(HN240, 'maritime', T('2026-11-30T12:00Z'));
  assert.equal(h.start_utc, '2026-12-24T02:00:00Z');
  assert.equal(h.periods.length, 2);
});
