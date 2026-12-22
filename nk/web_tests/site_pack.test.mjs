import test from 'node:test';
import assert from 'node:assert/strict';
import { chmodSync, cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, symlinkSync, writeFileSync, appendFileSync } from 'node:fs';
import { execFile, execFileSync } from 'node:child_process';
import { createServer } from 'node:http';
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
const live = (t, dir) => readLive('https://example.test', join(tmp(t), 'live'), ['geo/land.json', 'geo/sites.json'], { get: serve(dir), waits: [0, 0] });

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

test('1 回目に HTML、2 回目に js が返れば通る（前の公開が行き渡る途中）', async (t) => {
  const n = {}, ok = serve(SRC);
  const get = (url) => { const p = new URL(url).pathname; n[p] = (n[p] || 0) + 1; return ok(p === '/js/signs.mjs' && n[p] === 1 ? 'https://example.test/none.mjs' : url); };
  const dir = await readLive('https://example.test', join(tmp(t), 'live'), [], { get, waits: [0] });
  assert.equal(n['/js/signs.mjs'], 2);
  assert.equal(text(dir, 'js/signs.mjs'), text(SRC, 'js/signs.mjs'));
});

// ワークフローの「公開」の段の中身を取り出し、アップロードだけを代役に替えて流す
function publishStep() {
  const yml = readFileSync(new URL('../../.github/workflows/nk-site.yml', import.meta.url), 'utf8');
  const step = yml.slice(yml.indexOf('      - name: 公開\n')), run = step.slice(step.indexOf('        run: |\n') + 15);
  return run.split('\n').map((l) => l.replace(/^ {10}/, '')).join('\n');
}
async function publish(t, dir, env) {
  const d = tmp(t), get = serve(dir);
  const s = createServer(async (q, r) => { const f = await get(`http://x${q.url}`); r.writeHead(200, Object.fromEntries(f.headers)); r.end(Buffer.from(await f.arrayBuffer())); });
  await new Promise((ok) => s.listen(0, '127.0.0.1', ok));
  t.after(() => s.close());
  for (const n of ['nk', 'nksite']) symlinkSync(fileURLToPath(new URL(`../../${n}`, import.meta.url)), join(d, n));
  mkdirSync(join(d, 'bin'));
  writeFileSync(join(d, 'bin/npx'), '#!/bin/sh\necho "$5" >> uploaded.txt\necho https://abc.example.pages.dev\n');
  chmodSync(join(d, 'bin/npx'), 0o755);
  const vars = { ...process.env, PATH: `${join(d, 'bin')}:${process.env.PATH}`, RUNNER_TEMP: d, WRANGLER: 'w', PAGES_PROJECT: 'p',
    LIVE: `http://127.0.0.1:${s.address().port}`, SKIP_LIVE: '', SETTLE_SECONDS: '0', RETRY_SECONDS: '0', ...env };
  const { code, out } = await new Promise((ok) => execFile('bash', ['-e', '-c', publishStep()], { cwd: d, env: vars }, (e, o) => ok({ code: e ? e.code : 0, out: o })));
  const up = existsSync(join(d, 'uploaded.txt')) ? text(d, 'uploaded.txt').trim().split('\n').map((p) => p.split('/').pop()) : [];
  return { code, out, up };
}

test('公開の段：公開中の版が壊れていれば止まって出し方を注釈に書き、skip_live なら 1 段で出る', async (t) => {
  const noJs = copy(t, (d) => rmSync(join(d, 'js/sun.mjs')));
  const noRef = copy(t, (d) => writeFileSync(join(d, 'index.html'), '<title>error</title>'));
  for (const dir of [noJs, noRef]) {
    const a = await publish(t, dir, { SKIP_LIVE: 'false' });
    assert.equal(a.code, 1);
    assert.deepEqual(a.up, []);
    assert.match(a.out, /::error::組み立て：Error: /);
    assert.match(a.out, /::error::.*skip_live/);
    const b = await publish(t, dir, { SKIP_LIVE: 'true' });
    assert.equal(b.code, 0, b.out);
    assert.deepEqual(b.up, ['last']);
  }
});

test('公開の段：公開中の版が読めれば、push の起動（入力なし）で 2 段で出る', async (t) => {
  const old = copy(t, (d) => appendFileSync(join(d, 'js/app.mjs'), '\n// 前'));
  const a = await publish(t, old, {});
  assert.equal(a.code, 0, a.out);
  assert.deepEqual(a.up, ['first', 'last']);
});

test('手動の起動の入力は既定で切、値は env で渡し、shell に直に埋め込まない', () => {
  const yml = readFileSync(new URL('../../.github/workflows/nk-site.yml', import.meta.url), 'utf8');
  assert.match(yml, /skip_live:\n(?: {8}.*\n)*? {8}default: false\n/);
  assert.match(yml, /SKIP_LIVE: \$\{\{ inputs\.skip_live \}\}/);
  assert.ok(!publishStep().includes('${{'));
});
