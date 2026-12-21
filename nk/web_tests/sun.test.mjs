import test from 'node:test';
import assert from 'node:assert/strict';
import { sunTimesJst, hhmm } from '../../nksite/js/sun.mjs';

const near = (a, b, tol = 3) => assert.ok(Math.abs(a - b) <= tol, `${a} と ${b}`);

test('日の出と日没：暦の値と 3 分以内', () => {
  let s = sunTimesJst('2026-12-22', 35.68, 139.77);        // 東京 06:47・16:32
  near(s.rise, 407); near(s.set, 992);
  s = sunTimesJst('2026-06-21', 35.68, 139.77);            // 東京 04:25・19:00
  near(s.rise, 265); near(s.set, 1140);
  s = sunTimesJst('2026-12-22', 39.2002, 125.6733);        // 平壌国際空港
  near(s.rise, 473); near(s.set, 1038);
  s = sunTimesJst('2026-06-21', 39.2002, 125.6733);
  near(s.rise, 311); near(s.set, 1207);
  s = sunTimesJst('2026-03-20', 39.1667, 127.4833);        // 元山
  near(s.rise, 395); near(s.set, 1121);
});

test('太陽が出ない日は null、hhmm は四捨五入', () => {
  assert.equal(sunTimesJst('2026-12-22', 80, 20), null);
  assert.equal(hhmm(473.4), '07:53');
  assert.equal(hhmm(1038), '17:18');
  assert.equal(hhmm(5), '00:05');
});
