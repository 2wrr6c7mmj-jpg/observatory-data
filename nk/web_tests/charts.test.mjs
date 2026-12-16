import test from 'node:test';
import assert from 'node:assert/strict';
import { hBars, windowRuler, profile, rangePos, esc } from '../../nksite/js/charts.mjs';
import { nextWindow } from '../../nksite/js/stats.mjs';

test('射程の対数の目盛り', () => {
  assert.equal(rangePos(80), 0); assert.equal(rangePos(17000), 1);
  assert.ok(rangePos(300) < rangePos(1000) && rangePos(1000) < rangePos(10000));
  assert.equal(rangePos(10), 0); assert.equal(rangePos(1e6), 1);
});

test('図は SVG で、文字はエスケープする', () => {
  assert.equal(esc('<a&"b">'), '&lt;a&amp;&quot;b&quot;&gt;');
  const c = new Array(24).fill(1); c[6] = 30;
  for (const s of [windowRuler(nextWindow('2026-12-10', [5, 14, 32], '2026-12-16')), windowRuler(nextWindow('2026-01-01', [5, 14, 32], '2026-06-01'), { W: 400, fs: 16 }),
    profile({ range: 600, apogee: 70, estimated: true }, [{ range: 900, apogee: 50 }])]) {
    assert.match(s, /^<svg [^>]*viewBox="0 0 \d+ \d+"/);
    assert.ok(!s.includes('NaN') && !s.includes('undefined'), s.slice(0, 200));
  }
  assert.ok(profile({ range: 600, apogee: 70, estimated: true }).includes('stroke-dasharray'));
});

test('時刻の横の棒グラフ：0〜23 時を縦に並べ、棒は右へ、値は棒の端、多い時間帯は差し色', () => {
  const c = new Array(24).fill(0); c[5] = 25; c[6] = 21; c[7] = 32; c[16] = 13;
  const html = hBars(c.map((n, i) => ({ label: String(i).padStart(2, '0'), n })), { hot: (i) => i >= 5 && i <= 7, label: '時刻<x>' });
  const li = html.match(/<li[^>]*>.*?<\/li>/g);
  assert.equal(li.length, 24);
  assert.match(li[0], /<span class="k">00<\/span>/); assert.match(li[23], /<span class="k">23<\/span>/);
  // 最多の行は幅 1、0 の行は幅 0。値は棒（b）の直後
  assert.match(li[7], /--w:1\.0000"><\/span><span class="n">32<\/span>/);
  assert.match(li[0], /--w:0\.0000/);
  assert.deepEqual(li.map((x, i) => (x.startsWith('<li class="hot"') ? i : -1)).filter((i) => i >= 0), [5, 6, 7]);
  assert.ok(html.includes('aria-label="時刻&lt;x&gt;"'));
  assert.ok(!html.includes('<svg'));
});
