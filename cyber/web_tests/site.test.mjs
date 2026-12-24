// Cyber-Watch の画面（cybersite/）の試験。公開データは形だけを見る（数や中身との一致は求めない）。
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { VIEWS, alike, bundle, japanEvents, maker, model, next, route, safeUrl, search, slug } from '../../cybersite/js/model.mjs';
import { views } from '../../cybersite/js/views.mjs';
import { sectors } from '../../cybersite/js/graph.mjs';

const at = (p) => readFileSync(new URL('../../' + p, import.meta.url), 'utf8');
const data = (n) => JSON.parse(at(`docs/data/cyber/${n}.json`));
const P = (o = {}) => ({ w: '主体', a: '諜', t: '', d: '', r: '', s: 0, R: [], I: [], n: 0, c: [], e: [], k: 0, ...o });
const small = () => ({ f: ['OS標準の機能', '裏口を作るウイルス'], s: [['Net', 'S1', 0, 0, 0, 0], ['Bad RAT', 'S2', 1, 1, 5, 5], ['Bad-RAT', 'S3', 1, 1]], c: [['CVE-2026-1', 'A B', '2026-12-01', 1, 9, 9]],
  g: [['One', 'G1', 'CN', ['Uno'], [0, 1], [0], 1, 1, 1, P({ e: [['2026-04', '日本', '政治家', '侵入', 'https://a.example/', 99, 1, 'ESET', '']] })], ['Two', 'G2', 'KP', [], [0, 1, 2], [], 0, 2, 2, P({ e: [['2026-04', '日本', '政治家', '侵入', 'https://a.example/', 99, 1, 'ESET', '']] })], ['Three', '', '', [], [0], [], 0, 3, 3, P({ p: 1, w: '準備中', a: '', u: 'javascript:alert(1)' })]],
  k: [['CVE-2026-1', 'A', '<img src=x>', '2026-12-01', 1]], m: [['2026-12', 1]], kt: 1, u: { core: [0, 0, 0], CN: [-300, 0, 100], KP: [0, 200, 80], none: [300, 0, 100] } });
const C = { since: '2026-11-23', until: '2026-12-23', groups: [['2026-12-20', 'Two']], cves: [['CVE-2026-1', 'A', '<img src=x>', '2026-12-01', 1]], events: [] };
const I = { updated: '2026-12-23', kev_version: '2026.12.22', attack_version: '20.1', checked: { kev: '2026-12-23', attack: '2026-12-23' }, sources: [{ name: 'MITRE ATT&CK', url: 'https://attack.mitre.org/', use: 'つながり', terms: '© MITRE' }] };

test('住所：集団ごとに持ち、同じ綴りになる名前は分け、知らない住所は最初の画面', () => {
  const M = model(small());
  assert.equal(M.nodes[route('#g=one', M).node].name, 'One');
  assert.notEqual(route('#t=bad-rat', M).node, route('#t=bad-rat-2', M).node);
  assert.equal(route('#v=cve-2026-1', M).node, 'c0');
  for (const h of ['', '#nothing', '#%E0%A4%A', '#__proto__', '#constructor']) assert.equal(route(h, M).view, 'all');
  for (const v of Object.keys(VIEWS)) assert.equal(route('#' + v, M).view, v);
});

test('似た集団は OS 標準の機能の重なりを数えない。日本の同じ事件は 1 回', () => {
  const M = model(small());
  assert.deepEqual(alike(M, 'g0'), []);   // 重なりは Bad RAT だけ
  const D = small(); D.g[1][5] = [0]; assert.deepEqual(alike(model(D), 'g0').map((o) => o.g.name), ['Two']);
  assert.equal(japanEvents(M).length, 1);
  assert.deepEqual(search(M, 'uno').map((n) => n.name), ['One']);
  assert.deepEqual(search(M, '中国').map((n) => n.key), ['CN', 'g=one']);
  assert.deepEqual(search(M, 'mitel', [['CVE-2026-9', 'Mitel', 'MiCollab', '2026-12-18', 0]]).map((n) => [n.key, n.name]), [['new', 'Mitel MiCollab']]);
  assert.deepEqual(search(M, '  '), []);
});

test('配布元の文字は無害にし、https でないリンクは出さない', () => {
  const D = small(), M = model(D), S = views(D, C, I, M);
  assert.equal(safeUrl('javascript:alert(1)') + safeUrl('http://a/') + safeUrl('https://a/" onclick="'), '');
  const all = [...Object.keys(VIEWS).map((v) => S.show({ view: v }).html), ...Object.keys(M.nodes).map((n) => S.show({ node: n }).html), S.about()].join('');
  assert.ok(!all.includes('<img') && !all.includes('javascript:'));
  assert.ok(S.show({ node: 'g2' }).html.includes('準備中'));
});

test('弱点が 1 件も無くても描け、壊れた時期は出さない', () => {
  const D = small(); D.c = []; D.k = []; D.m = []; for (const g of D.g) g[5] = []; D.g[0][9].c = [['<b>x', '2024-01', 'Camp', '']];
  const M = model(D), S = views(D, { ...C, cves: [] }, I, M);
  for (const v of Object.keys(VIEWS)) S.show({ view: v });
  assert.ok(!S.show({ node: 'g0' }).html.includes('<b>x'));
});

test('新着は、加わった弱点と集団を図で光らせる', () => {
  const D = small(), M = model(D), v = views(D, C, I, M).show({ view: 'new' });
  assert.ok(v.main.has('c0') && v.main.has('g1'));
  const none = views(D, { ...C, groups: [], cves: [] }, I, M).show({ view: 'new' });
  assert.equal(none.lit, null); assert.ok(none.html.includes('この30日の追加はありません'));
});

test('製品名は会社名を重ねず、同じ日の同じ製品はまとめる', () => {
  assert.deepEqual(['Acronis Acronis Backup', 'Microsoft Office', 'Zoho Zoho', 'Apple Apple TV'].map(maker), ['Acronis Backup', 'Microsoft Office', 'Zoho', 'Apple TV']);
  const k = (n, d) => [n, 'Mitel', 'MiCollab', d, 0];
  assert.deepEqual(bundle([k('a', '2026-12-18'), k('b', '2026-12-18'), k('c', '2026-12-01')]).map((o) => o.list.length), [2, 1]);
  assert.equal(next('2026-12-31'), '2027-01-01');
});

test('公開データ：全部の画面と全部の点が、空の値なしで描ける', () => {
  const D = data('graph'), M = model(D), S = views(D, data('changes'), data('meta'), M);
  const bad = /\bundefined\b|\bNaN\b|\[object Object/;
  for (const v of Object.keys(VIEWS)) assert.doesNotMatch(S.show({ view: v }).html.replace(/href="[^"]*"/g, ''), bad, v);
  for (const n of Object.values(M.nodes)) {
    const s = S.show({ node: n.id });
    assert.doesNotMatch(s.html.replace(/href="[^"]*"/g, '').replaceAll(n.name, ''), bad, n.name);
    assert.equal(route('#' + n.path, M).node, n.id, n.name);
    assert.ok([...s.lit].every((i) => M.nodes[i]));
  }
});

test('道具の解説へのリンクと、裏方の言葉を画面に出さない', () => {
  const files = ['cybersite/index.html', ...readdirSync(new URL('../../cybersite/js', import.meta.url)).map((f) => 'cybersite/js/' + f)].map(at).join('\n');
  assert.ok(!files.includes('attack.mitre.org/software'));
  const D = small(), M = model(D), S = views(D, C, I, M);
  const text = [at('cybersite/index.html').replace(/<head>[\s\S]*<\/head>/, ''), S.about(), ...Object.keys(VIEWS).map((v) => S.show({ view: v }).html)].join('').replace(/<[^>]*>/g, '');
  for (const w of ['GitHub', 'リポジトリ', 'KEV', '試作', 'とは限']) assert.ok(!text.includes(w), w);
  assert.equal(slug('admin@338'), 'admin-338');
});

test('円周：国の範囲は重ならず 1 周に収まり、選んだ国は狭くならず向きも変わらない', () => {
  const n = { CN: 55, RU: 14, IR: 19, none: 68, other: 18, KP: 8 }, base = sectors(n), mid = (a) => (a[0] + a[1]) / 2;
  for (const f of ['', ...Object.keys(n)]) {
    const T = sectors(n, f), L = Object.values(T).sort((a, b) => a[0] - b[0]);
    L.forEach((a, i) => { assert.ok(a[1] > a[0]); if (i) assert.ok(a[0] > L[i - 1][1]); }); assert.ok(L.at(-1)[1] - L[0][0] < 360);
    if (f) { assert.ok(T[f][1] - T[f][0] >= base[f][1] - base[f][0] - 1e-9); assert.ok(Math.abs(mid(T[f]) - mid(base[f])) < 1e-9); }
  }
  assert.deepEqual(Object.keys(sectors({ CN: 3, KP: 0 }, 'CN')), ['CN']);
});
