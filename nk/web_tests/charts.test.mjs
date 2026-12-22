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

test('横の棒：今の分は棒の中に重ね、無い行は今のまま', () => {
  const h = hBars([{ label: '日の出', n: 38, now: 2 }, { label: '+1h', n: 7 }]);
  assert.match(h, /--p:0\.0526/);
  assert.match(h, /title="うち直近 24 か月 2"/);
  assert.equal((h.match(/<i /g) || []).length, 1);
  assert.equal(hBars([{ label: 'a', n: 3 }]), hBars([{ label: 'a', n: 3, now: undefined }]));
});

// ---- ここから下は計画の試験に足した分 ----
test('横の棒：今の分のある行だけ、行に title・棒に now の印と割合・値の後ろに今の数を付ける（差し色の行でも同じ）', () => {
  const li = hBars([{ label: 'a', n: 4, now: 4 }, { label: 'b', n: 8, now: 0 }, { label: 'c', n: 2 }], { hot: (i) => i === 0 }).match(/<li[^>]*>.*?<\/li>/g);
  assert.equal(li[0], '<li class="hot" title="うち直近 24 か月 4"><span class="k">a</span><span class="t"><span class="b now" style="--w:0.5000"><i style="--p:1.0000"></i></span><span class="n">4</span><span class="nw">4</span></span></li>');
  assert.equal(li[1], '<li class=""><span class="k">b</span><span class="t"><span class="b" style="--w:1.0000"></span><span class="n">8</span></span></li>');
  assert.equal(li[2], '<li class=""><span class="k">c</span><span class="t"><span class="b" style="--w:0.2500"></span><span class="n">2</span></span></li>');
});

test('積み棒：並びは区分の順、数は幅の足りる区切りだけに書き、title には全部書く。0 の区切りは描かない', async () => {
  const { stackBars, stackLegend } = await import('../../nksite/js/charts.mjs');
  const cats = [{ key: 'A', label: '甲<' }, { key: 'B', label: '乙' }, { key: 'C', label: '丙' }];
  const li = stackBars([{ label: '2025', by: { A: 90, B: 1, C: 9 }, n: 100 }, { label: '2026', by: { A: 0, B: 0, C: 0 }, n: 0 }], cats, { unit: ' 発' }).match(/<li>.*?<\/li>/g);
  assert.match(li[0], /c-A" style="--w:0\.9000" title="2025 甲&lt; 90 発">90<\/span><span class="sg c-B" style="--w:0\.0100" title="2025 乙 1 発"><\/span><span class="sg c-C"[^>]*>9<\/span><span class="n">100</);
  assert.ok(!li[1].includes('class="sg') && li[1].includes('<span class="n">0</span>'));
  assert.equal((stackLegend(cats).match(/<li>/g) || []).length, 3);
  const part = stackBars([{ label: '2025', sub: '12/22〜', by: { A: 1, B: 0, C: 0 }, n: 1 }], cats);
  assert.ok(part.includes('<span class="k">2025<small>12/22〜</small></span>') && part.includes('title="2025 12/22〜 甲&lt; 1"'));
});

test('物差しの字：近い 2 つは離し、離れている物は動かさず、端からはみ出さない', async () => {
  const { spreadLabels } = await import('../../nksite/js/charts.mjs');
  assert.deepEqual(spreadLabels([{ x: 50, w: 40 }, { x: 200, w: 40 }], 400), [50, 200]);
  for (const xs of [[30, 200, 190], [30, 200, 200], [30, 35, 40], [360, 365, 370]]) {
    const at = spreadLabels(xs.map((x) => ({ x, w: 54 })), 400);
    const s = [...at].sort((a, b) => a - b);
    for (let i = 1; i < 3; i++) assert.ok(s[i] - s[i - 1] >= 53.5, `${xs} → ${at}`);
    assert.ok(s[0] >= 26.9 && s[2] <= 373.1, String(at));
  }
  assert.ok(spreadLabels([{ x: 200, w: 54 }, { x: 190, w: 54 }], 400)[0] > spreadLabels([{ x: 200, w: 54 }, { x: 190, w: 54 }], 400)[1], '左右の順は変えない');
});
