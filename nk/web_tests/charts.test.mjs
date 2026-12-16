import test from 'node:test';
import assert from 'node:assert/strict';
import { hourDial, weekRings, windowRuler, checkBand, profile, rangePos, esc } from '../../nksite/js/charts.mjs';
import { nextWindow } from '../../nksite/js/stats.mjs';

test('射程の対数の目盛り', () => {
  assert.equal(rangePos(80), 0); assert.equal(rangePos(17000), 1);
  assert.ok(rangePos(300) < rangePos(1000) && rangePos(1000) < rangePos(10000));
  assert.equal(rangePos(10), 0); assert.equal(rangePos(1e6), 1);
});

test('図は SVG で、文字はエスケープする', () => {
  assert.equal(esc('<a&"b">'), '&lt;a&amp;&quot;b&quot;&gt;');
  const c = new Array(24).fill(1); c[6] = 30;
  for (const s of [hourDial(c, { start: 5, width: 4 }, '49%', '<05>'), weekRings(['月', '火', '水', '木', '金', '土', '日'], [1, 2, 3, 4, 5, 6, 0]),
    windowRuler(nextWindow('2026-12-10', [5, 14, 32], '2026-12-16')), windowRuler(nextWindow('2026-01-01', [5, 14, 32], '2026-06-01'), { W: 400, fs: 16 }),
    checkBand({ '一致': 58, '値の差': 0 }), profile({ range: 600, apogee: 70, estimated: true }, [{ range: 900, apogee: 50 }])]) {
    assert.match(s, /^<svg [^>]*viewBox="0 0 \d+ \d+"/);
    assert.ok(!s.includes('NaN') && !s.includes('undefined'), s.slice(0, 200));
  }
  assert.ok(hourDial(c, null, 'x', '<05>').includes('&lt;05&gt;'));
  assert.ok(profile({ range: 600, apogee: 70, estimated: true }).includes('stroke-dasharray'));
});
