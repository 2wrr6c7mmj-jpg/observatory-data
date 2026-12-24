// 画面（北朝鮮の発射記録 nksite/、Cyber-Watch cybersite/）を公開の形に組み立てる（nk-site.yml・cyber-site.yml が呼ぶ）。
//   node nk/tools/site_pack.mjs --src nksite --out <空の置き場> [--live https://…]
//   --live が無ければ 1 段で出す。読み直しの間（秒）は環境変数 RETRY_SECONDS（例：'5 10 20 40'）で変えられる。
// 出す順に、公開するディレクトリを 1 行ずつ書き出す。
//
// 公開が行き渡るまでの間、ブラウザは index.html・js・css を別々の版から受け取る。版が混ざると画面が止まるので、
// js/・css/ を中身で決まる名前（js-<ハッシュ>/）にし、2 段で出す。
//   1 段目：公開中の index.html のまま、新しい js・css を足す
//   2 段目：index.html を新しくし、公開中だった js・css も残す
// 隣り合う公開のどちらにも、両方の index.html が指すファイルがある。段の間は、前の段が行き渡るまで待つ。
// 無いパスには index.html が 200 で返るので、js-*・css-* に長いキャッシュを付けない（誤った中身が残る）。
import { createHash } from 'node:crypto';
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, realpathSync, writeFileSync } from 'node:fs';
import { dirname, join, posix } from 'node:path';
import { pathToFileURL } from 'node:url';

const WAITS = [5, 10, 20, 40];

function nameOf(src, dir) {
  const h = createHash('sha256');
  for (const f of readdirSync(join(src, dir)).sort()) {
    const b = readFileSync(join(src, dir, f));
    h.update(`${f}\0${b.length}\0`).update(b);
  }
  return `${dir}-${h.digest('hex').slice(0, 10)}`;
}

/** index.html が指す js と css。どちらも 1 つずつでなければ止める */
export function refsOf(html) {
  const js = [...html.matchAll(/<script\b[^>]*\ssrc="([^"]+)"/g)], css = [...html.matchAll(/<link rel="stylesheet" href="([^"]+)"/g)];
  if (js.length !== 1 || css.length !== 1) throw new Error('index.html の js・css の参照が 1 つずつでない');
  return { js: js[0][1], css: css[0][1] };
}

const importsOf = (code, path) => [...code.matchAll(/\b(?:from|import)\s*\(?\s*['"](\.[^'"]+)['"]/g)].map((m) => posix.join(posix.dirname(path), m[1]));

/** index.html から js の import をたどって届くファイルの一覧 */
export function reach(html, read) {
  const { js, css } = refsOf(html), seen = [css, js];
  for (let i = 1; i < seen.length; i++) for (const p of importsOf(read(seen[i]), seen[i])) if (!seen.includes(p)) seen.push(p);
  return seen;
}

/** from を out に組み立て、js・css に付けた名前を返す */
export function pack(from, out) {
  const src = realpathSync(from);             // 記号リンクのまま写すと、out が元の場所を指す
  const n = { js: nameOf(src, 'js'), css: nameOf(src, 'css') };
  cpSync(src, out, { recursive: true, filter: (p) => p !== join(src, 'js') && p !== join(src, 'css') });
  cpSync(join(src, 'js'), join(out, n.js), { recursive: true });
  cpSync(join(src, 'css'), join(out, n.css), { recursive: true });
  const html = readFileSync(join(src, 'index.html'), 'utf8'), r = refsOf(html);
  writeFileSync(join(out, 'index.html'), html.replace(`src="${r.js}"`, `src="${r.js.replace(/^js\//, `${n.js}/`)}"`)
    .replace(`href="${r.css}"`, `href="${r.css.replace(/^css\//, `${n.css}/`)}"`));
  return n;
}

/**
 * 公開中の版を dir に控える。extra は一緒に控えるファイル（公開中の版に無ければ飛ばす）。
 * 前の公開が行き渡る途中では、js の代わりに HTML が返ることがある。waits（秒）の間を置いて読み直し、尽きたら止める。
 */
export async function readLive(base, dir, extra = [], { get = fetch, waits = WAITS } = {}) {
  const load = async (p, check) => {
    for (let i = 0; ; i++) {
      try {
        const r = await get(new URL(p, `${base}/`).href, { cache: 'no-store', signal: AbortSignal.timeout(20000) });
        if (!r.ok) throw new Error(`公開中の ${p || 'index.html'} が HTTP ${r.status}`);
        const f = { body: Buffer.from(await r.arrayBuffer()), html: (r.headers.get('content-type') || '').startsWith('text/html') };
        check?.(f);
        return f;
      } catch (e) {
        if (i >= waits.length) throw e;
        await new Promise((ok) => setTimeout(ok, waits[i] * 1000));
      }
    }
  };
  const save = (p, body) => { mkdirSync(dirname(join(dir, p)), { recursive: true }); writeFileSync(join(dir, p), body); };
  const index = (await load('', (f) => refsOf(f.body.toString('utf8')))).body;
  save('index.html', index);
  const { js, css } = refsOf(index.toString('utf8')), seen = [css, js];
  for (let i = 0; i < seen.length; i++) {
    const { body } = await load(seen[i], (f) => { if (f.html) throw new Error(`公開中の ${seen[i]} が無い`); });
    save(seen[i], body);
    if (i > 0) for (const p of importsOf(body.toString('utf8'), seen[i])) if (!seen.includes(p)) seen.push(p);
  }
  for (const p of extra) {
    const f = await load(p);
    if (!f.html) save(p, f.body);
  }
  return dir;
}

/** 出す順のディレクトリ。live は readLive の控え（無ければ null） */
export function stages(src, live, out) {
  const last = join(out, 'last'), n = pack(src, last);
  if (!live) return [last];
  const old = refsOf(readFileSync(join(live, 'index.html'), 'utf8')), now = refsOf(readFileSync(join(last, 'index.html'), 'utf8'));
  if (old.js === now.js && old.css === now.css) return [last];
  const first = join(out, 'first');
  cpSync(last, first, { recursive: true });
  cpSync(live, first, { recursive: true });
  for (const d of new Set([posix.dirname(old.js), posix.dirname(old.css)])) {
    if (d !== n.js && d !== n.css) cpSync(join(live, d), join(last, d), { recursive: true });
  }
  return [first, last];
}

if (process.argv[1] && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  const a = process.argv.slice(2), opt = (k) => (a.includes(k) ? a[a.indexOf(k) + 1] : null);
  const src = opt('--src'), out = opt('--out'), url = opt('--live');
  if (!src || !out) throw new Error('--src と --out が要る');
  const geo = existsSync(join(src, 'geo')) ? readdirSync(join(src, 'geo')).map((f) => `geo/${f}`) : [];   // Cyber-Watch の画面には無い
  const waits = process.env.RETRY_SECONDS ? process.env.RETRY_SECONDS.trim().split(/\s+/).map(Number) : WAITS;
  for (const d of stages(src, url ? await readLive(url, join(out, 'live'), geo, { waits }) : null, out)) console.log(d);
}
