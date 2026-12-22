import test from 'node:test';
import assert from 'node:assert/strict';
import { cpSync, existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, symlinkSync, writeFileSync, appendFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { pack, stages, readLive, refsOf, reach } from '../tools/site_pack.mjs';

const SRC = fileURLToPath(new URL('../../nksite', import.meta.url));
const tmp = (t) => { const d = mkdtempSync(join(tmpdir(), 'nkpack-')); t.after(() => rmSync(d, { recursive: true, force: true })); return d; };
const copy = (t, edit) => { const d = join(tmp(t), 'site'); cpSync(SRC, d, { recursive: true }); edit?.(d); return d; };
const text = (d, p) => readFileSync(join(d, p), 'utf8');

// Cloudflare Pages と同じに、無いパスには index.html を 200 で返す
const serve = (dir) => async (url) => {
  const p = new URL(url).pathname.slice(1) || 'index.html', ok = existsSync(join(dir, p));
  const f = ok ? p : 'index.html';
  return new Response(readFileSync(join(dir, f)), { headers: { 'content-type': f.endsWith('.html') ? 'text/html; charset=utf-8' : 'text/plain' } });
};
const live = (t, dir) => readLive('https://example.test', join(tmp(t), 'live'), ['geo/land.json', 'geo/sites.json'], serve(dir));

// 隣り合う 2 つの公開のどちらの index.html を受け取り、残りをどちらから受け取っても、同じ版のファイルがそろう
function mixes(a, b) {
  for (const from of [a, b]) {
    const files = reach(text(from, 'index.html'), (p) => text(from, p));
    assert.ok(files.length > 10);
    for (const p of files) for (const at of [a, b]) {
      assert.ok(existsSync(join(at, p)), `${p} が無い`);
      assert.equal(text(at, p), text(from, p), p);
    }
  }
}

test('同じ中身なら同じ名前、1 字変われば違う名前', (t) => {
  const a = pack(SRC, join(tmp(t), 'o')), b = pack(copy(t), join(tmp(t), 'o'));
  assert.deepEqual(a, b);
  assert.match(a.js, /^js-[0-9a-f]{10}$/);
  assert.match(a.css, /^css-[0-9a-f]{10}$/);
  const c = pack(copy(t, (d) => appendFileSync(join(d, 'js/sun.mjs'), ' ')), join(tmp(t), 'o'));
  assert.notEqual(c.js, a.js);
  assert.equal(c.css, a.css);
  const e = pack(copy(t, (d) => appendFileSync(join(d, 'css/nk.css'), ' ')), join(tmp(t), 'o'));
  assert.notEqual(e.css, a.css);
  assert.equal(e.js, a.js);
});

test('組み立てた物：index.html は新しい名前だけを指し、ほかの字と、geo・_headers は変わらない', (t) => {
  const out = join(tmp(t), 'o'), n = pack(SRC, out), html = text(out, 'index.html');
  assert.deepEqual(refsOf(html), { js: `${n.js}/app.mjs`, css: `${n.css}/nk.css` });
  assert.equal(html.replace(n.js, 'js').replace(n.css, 'css'), text(SRC, 'index.html'));
  assert.deepEqual(readdirSync(out).sort(), ['_headers', n.css, 'geo', 'index.html', n.js].sort());
  assert.deepEqual(readdirSync(join(out, n.js)).sort(), readdirSync(join(SRC, 'js')).sort());
});

test('js/ のファイルはどれも app.mjs からたどれる（公開中の版は、たどって控える）', () => {
  const got = reach(text(SRC, 'index.html'), (p) => text(SRC, p)).filter((p) => p.startsWith('js/')).map((p) => p.slice(3)).sort();
  assert.deepEqual(got, readdirSync(join(SRC, 'js')).sort());
});

test('続けて 2 回変えて公開しても、切り替えのどの途中でも版が混ざらない', async (t) => {
  const legacy = copy(t);                                   // 名前を付ける前の公開（js/・css/）
  const v2 = copy(t, (d) => { appendFileSync(join(d, 'js/signs.mjs'), '\n// 2'); appendFileSync(join(d, 'css/nk.css'), '\n/* 2 */'); });
  const v3 = copy(t, (d) => appendFileSync(join(d, 'js/app.mjs'), '\n// 3'));
  let now = legacy;
  for (const v of [v2, v3]) {
    const dirs = stages(v, await live(t, now), join(tmp(t), 'o'));
    assert.equal(dirs.length, 2);
    assert.equal(text(dirs[0], 'index.html'), text(now, 'index.html'), '1 段目は公開中の index.html のまま');
    mixes(now, dirs[0]);
    mixes(dirs[0], dirs[1]);
    now = dirs[1];
  }
  assert.ok(!existsSync(join(now, 'js')), '2 つ前の版は残さない');
});

test('1 段目の geo は公開中の版、2 段目は新しい版', async (t) => {
  const v2 = copy(t, (d) => { appendFileSync(join(d, 'js/app.mjs'), '\n// 2'); writeFileSync(join(d, 'geo/sites.json'), '{"sites":[]}'); });
  const [a, b] = stages(v2, await live(t, SRC), join(tmp(t), 'o'));
  assert.equal(text(a, 'geo/sites.json'), text(SRC, 'geo/sites.json'));
  assert.equal(text(b, 'geo/sites.json'), '{"sites":[]}');
});

test('js・css が公開中と同じ、または公開中の版が無いときは 1 段で出す', async (t) => {
  const out = join(tmp(t), 'o'); pack(SRC, out);
  assert.equal(stages(SRC, await live(t, out), join(tmp(t), 'p')).length, 1);
  assert.equal(stages(SRC, null, join(tmp(t), 'p')).length, 1);
});

test('公開中の版が欠けて読めたら止める（欠けた控えで公開しない）', async (t) => {
  const broken = copy(t, (d) => rmSync(join(d, 'js/sun.mjs')));
  await assert.rejects(live(t, broken), /js\/sun\.mjs/);
  const other = copy(t, (d) => writeFileSync(join(d, 'index.html'), '<title>error</title>'));
  await assert.rejects(live(t, other), /index\.html/);
});

test('記号リンクの先から呼んでも、組み立てて場所を書き出し、元の nksite に書き込まない', (t) => {
  const d = tmp(t), site = copy(t), before = readdirSync(site);
  symlinkSync(site, join(d, 'nksite'));
  symlinkSync(fileURLToPath(new URL('../tools', import.meta.url)), join(d, 'tools'));
  const got = execFileSync(process.execPath, [join(d, 'tools/site_pack.mjs'), '--src', join(d, 'nksite'), '--out', join(d, 'o')], { encoding: 'utf8' });
  assert.equal(got, `${join(d, 'o', 'last')}\n`);
  assert.deepEqual(readdirSync(site), before);
});
