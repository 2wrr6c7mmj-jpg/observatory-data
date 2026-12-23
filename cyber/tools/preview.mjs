// 画面（cybersite/）と公開データを 1 枚の HTML にまとめた見本を作る。公開の前に見せるためのもの。
//   node cyber/tools/preview.mjs <出す先.html>
import { readFileSync, writeFileSync } from 'node:fs';
const at = (p) => readFileSync(new URL('../../' + p, import.meta.url), 'utf8');
const data = Object.fromEntries(['graph', 'changes', 'meta'].map((n) => [n, JSON.parse(at(`docs/data/cyber/${n}.json`))]));
const js = ['model', 'views', 'graph', 'app'].map((n) => at(`cybersite/js/${n}.mjs`).replace(/^import .*$/gm, '').replace(/^export /gm, '')).join('\n');
const html = at('cybersite/index.html')
  .replace(/<link rel="stylesheet"[^>]*>/, () => `<style>${at('cybersite/css/cyber.css')}</style>`)
  .replace(/<script type="module"[^>]*><\/script>/, '')
  .replace('</body>', () => `<script>globalThis.CYBER_DATA=${JSON.stringify(data).replaceAll('<', '\\u003c')}</script><script type="module">${js}</script></body>`);
writeFileSync(process.argv[2], html);
