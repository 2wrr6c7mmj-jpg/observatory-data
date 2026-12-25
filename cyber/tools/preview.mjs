// 画面（cybersite/）と公開データを 1 枚の HTML にまとめた見本を作る。公開の前に見せるためのもの。
//   node cyber/tools/preview.mjs <出す先.html>
import { readFileSync, writeFileSync } from 'node:fs';
const at = (p) => readFileSync(new URL('../../' + p, import.meta.url), 'utf8');
const data = Object.fromEntries(['graph', 'events', 'changes', 'meta'].map((n) => [n, JSON.parse(at(`docs/data/cyber/${n}.json`))]));
const js = ['model', 'views', 'world', 'places', 'atlas', 'ops', 'app'].map((n) => at(`cybersite/js/${n}.mjs`).replace(/^import .*$/gm, '').replace(/^export /gm, '')).join('\n');
const html = at('cybersite/index.html')
  .replace(/<link rel="stylesheet"[^>]*>/, () => `<style>${at('cybersite/css/cyber.css').replace(/url\(([\w-]+\.woff2)\)/g, (_, f) => `url(data:font/woff2;base64,${readFileSync(new URL(`../../cybersite/css/${f}`, import.meta.url)).toString('base64')})`)}</style>`)
  .replace(/<script type="module"[^>]*><\/script>/, '')
  .replace('</body>', () => `<script>globalThis.CYBER_DATA=${JSON.stringify(data).replaceAll('<', '\\u003c')}</script><script type="module">${js}</script></body>`);
writeFileSync(process.argv[2], html);
