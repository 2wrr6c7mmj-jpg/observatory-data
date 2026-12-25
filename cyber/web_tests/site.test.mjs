// Cyber-Watch の画面（cybersite/）の試験。公開データは形だけを見る（数や中身との一致は求めない）。
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { LANDS, VIEWS, bundle, deed, entries, field, flow, listUrl, maker, model, next, parts, pick, route, safeUrl, search, shifts, slug, ties, word } from '../../cybersite/js/model.mjs';
import { lanes } from '../../cybersite/js/flow.mjs';
import { views } from '../../cybersite/js/views.mjs';

const at = (p) => readFileSync(new URL('../../' + p, import.meta.url), 'utf8');
const data = (n) => JSON.parse(at(`docs/data/cyber/${n}.json`));
const P = (o = {}) => ({ w: '主体', a: '諜', t: '', d: '', r: '', s: 0, R: [], I: [], n: 0, c: [], e: [], k: 0, ...o });
const small = () => ({ f: ['OS標準の機能', '裏口を作るウイルス'], s: [['Net', 'S1', 0, 0, 0, 0], ['Bad RAT', 'S2', 1, 1, 5, 5], ['Bad-RAT', 'S3', 1, 1]], c: [['CVE-2026-1', 'A B', '2026-12-01', 1, 9, 9]],
  g: [['One', 'G1', 'CN', ['Uno'], [0, 1], [0], 1, 1, 1, P({ e: [['2026-04', '日本', '政治家', '侵入', 'https://a.example/', 99, 1, 'ESET', '']] })], ['Two', 'G2', 'KP', [], [0, 1, 2], [], 0, 2, 2, P({ e: [['2026-04', '日本', '政治家', '侵入', 'https://a.example/', 99, 1, 'ESET', '']] })], ['Three', '', '', [], [0], [], 0, 3, 3, P({ p: 1, w: '準備中', a: '', u: 'javascript:alert(1)' })]],
  k: [['CVE-2026-1', 'A', '<img src=x>', '2026-12-01', 1]], m: [['2026-12', 1]], kt: 1, u: { core: [0, 0, 0], CN: [-300, 0, 100], KP: [0, 200, 80], none: [300, 0, 100] } });
const C = { since: '2026-11-23', until: '2026-12-23', groups: [['2026-12-20', 'Two']], cves: [['CVE-2026-1', 'A', '<img src=x>', '2026-12-01', 1]], events: [] };
const I = { updated: '2026-12-23', kev_version: '2026.12.22', attack_version: '20.1', checked: { kev: '2026-12-23', attack: '2026-12-23' }, sources: [{ name: 'MITRE ATT&CK', url: 'https://attack.mitre.org/', use: 'つながり', terms: '© MITRE' }] };

const ev = (id, date, country, target, who, o = {}) => [id, date, country, target, o.kind || '侵入', o.url ?? 'https://a.example/', 'ESET', who, o.victim || '', o.title ?? '見出し' + id, o.how || '', o.result || '', 1, o.note || ''];
const tales = () => ({ e: [ev('aa', '2026-04', '日本', '地方の政治家', ['One', 'Two'], { how: '<img src=x>近づいた。' }), ev('bb', '2023', '日本、米国ほか', '政府ほか', ['Two'], { victim: '某社', kind: '身代金型・妨害', url: 'javascript:alert(1)' }), ev('cc', '2017', '', '', ['Three'], { title: '' })],
  d: { bb: { nums: [['3', '台']], steps: [['4月', '近づく', '説明。']], sources: [['庁', 'https://b.example/'], ['悪い', 'javascript:alert(1)']] } }, g: { Two: { lead: '一言。', habits: [['癖', '文。']], sources: [] } } });
const all = (S, M) => [...Object.keys(VIEWS), ...Object.keys(LANDS)].map((v) => ['#' + v, S.show(route('#' + v, M))]).concat(Object.values(M.nodes).map((n) => ['#' + n.path, S.show({ node: n.id })]), M.events.map((e) => ['#e=' + e.id, S.show({ event: e.id })]),
  [...new Set(M.events.flatMap((e) => e.to))].map((c) => ['#to=' + c, S.show({ to: c })]), [...new Set(M.events.flatMap((e) => e.at))].map((c) => ['#at=' + c, S.show({ at: c })]));

test('住所：前からある集団の住所を保ち、同じ綴りの名前は分け、知らない住所は最初の画面', () => {
  const M = model(small(), tales());
  assert.equal(M.nodes[route('#g=one', M).node].name, 'One');
  assert.notEqual(route('#t=bad-rat', M).node, route('#t=bad-rat-2', M).node);
  assert.equal(route('#v=cve-2026-1', M).node, 'c0');
  for (const h of ['', '#nothing', '#%E0%A4%A', '#__proto__', '#constructor', '#e=zz', '#e=constructor', '#to=火星']) assert.equal(route(h, M).view, 'all', h);
  for (const v of [...Object.keys(VIEWS), ...Object.keys(LANDS)]) assert.equal(route('#' + v, M).view, v);
  assert.equal(route('#e=aa', M).event, 'aa'); assert.equal(route('#to=' + encodeURIComponent('日本'), M).to, '日本');
  assert.deepEqual(route('#' + encodeURIComponent(listUrl({ from: 'KP', to: '日本', at: '' })), M).f, { from: 'KP', to: '日本' });
});

test('絞り込みと検索：同じ事件は 1 件で、関わった集団のどれからもたどれる', () => {
  const M = model(small(), tales()), ids = (f) => pick(M, f).map((e) => e.id);
  assert.deepEqual(ids({ to: '日本' }), ['aa', 'bb']); assert.deepEqual(ids({ from: 'CN' }), ['aa']); assert.deepEqual(ids({ from: 'none' }), ['cc']);
  assert.deepEqual(ids({ to: '米国', kind: '身代金型の攻撃' }), ['bb']); assert.deepEqual(ids({ year: '2017' }), ['cc']); assert.deepEqual(ids({ q: '某社' }), ['bb']);
  assert.deepEqual(M.byName.Two.ev.map((e) => e.id), ['aa', 'bb']);
  assert.ok(search(M, '某社').some((o) => o.key === 'e=bb')); assert.ok(search(M, 'uno').some((o) => o.name === 'One')); assert.deepEqual(search(M, '  '), []);
  assert.ok(search(M, '中国').some((o) => o.key === 'CN'));
  assert.deepEqual(search(M, 'mitel', [['CVE-2026-9', 'Mitel', 'MiCollab', '2026-12-18', 0]]).map((n) => [n.key, n.name]), [['new', 'Mitel MiCollab']]);
});

test('呼び方をそろえる：分野、種類、使わない言葉', () => {
  assert.deepEqual(['行政機関', '地方の政治家', '暗号資産取引所 X', '通信'].map(field), ['政府', '政党・政治家', '暗号資産', '通信']);
  assert.deepEqual(['身代金型・暴露', '妨害・情報の窃取', '弱点の探索', '侵入・情報の窃取', '侵入'].map(deed), ['身代金型の攻撃', '妨害・破壊', '探索', '情報の窃取', '侵入']);
  assert.equal(word('裏口を作るウイルス、内部を調べる道具、身代金型ウイルス'), '裏口を作るマルウェア、内部を調べるソフト、身代金型ウイルス');
  assert.deepEqual(parts('日本、米国ほか'), ['日本', '米国']); assert.deepEqual(parts(''), []);
});

test('つながりは理由ごと。変化は 3 年ごとの数から', () => {
  const D = small(), M = model(D, tales()), T = ties(M, M.byName.One);
  assert.deepEqual(T.soft.map((s) => [s.node.name, s.who.map((g) => g.name)]), [['Bad RAT', ['Two']]]);
  assert.deepEqual(T.same.map((o) => o.g.name), ['Two']);
  const L = [...Array(12)].map((_, i) => ({ date: i < 2 ? '2017' : '2023-01', at: ['通信'], kind: '侵入' }));
  assert.deepEqual(shifts(L), [{ name: '通信', of: 'at', n: [2, 0, 10] }]); assert.deepEqual(shifts([]), []);
});

test('配布元の文字は無害にし、https でないリンクは出さない', () => {
  const M = model(small(), tales()), S = views(small(), C, I, M);
  assert.equal(safeUrl('javascript:alert(1)') + safeUrl('http://a/') + safeUrl('https://a/" onclick="'), '');
  const html = all(S, M).map(([, v]) => v.html).join('') + S.about();
  assert.ok(!html.includes('<img') && !html.includes('javascript:'));
  assert.ok(S.show({ event: 'cc' }).html.includes('標的は不明')); assert.ok(S.show({ node: 'g2' }).html.includes('準備中'));
});

test('脆弱性や事件が 1 件も無くても描ける', () => {
  const D = small(); D.c = []; D.k = []; D.m = []; for (const g of D.g) g[5] = [];
  const M = model(D, { e: [], d: {}, g: {} }), S = views(D, { ...C, cves: [] }, I, M);
  for (const [, v] of all(S, M)) assert.ok(v.html);
  assert.ok(S.show({ view: 'new' }).html.includes('この30日の追加はありません'));
});

test('製品名は会社名を重ねず、同じ日の同じ製品はまとめる', () => {
  assert.deepEqual(['Acronis Acronis Backup', 'Microsoft Office', 'Zoho Zoho', 'Apple Apple TV'].map(maker), ['Acronis Backup', 'Microsoft Office', 'Zoho', 'Apple TV']);
  const k = (n, d) => [n, 'Mitel', 'MiCollab', d, 0];
  assert.deepEqual(bundle([k('a', '2026-12-18'), k('b', '2026-12-18'), k('c', '2026-12-01')]).map((o) => o.list.length), [2, 1]);
  assert.equal(next('2026-12-31'), '2027-01-01');
});

test('公開データ：全部の画面が空の値なしで描け、画面の中のリンクはどれも行き先がある', () => {
  const D = data('graph'), M = model(D, data('events')), S = views(D, data('changes'), data('meta'), M), bad = /\bundefined\b|\bNaN\b|\[object Object/, seen = new Set();
  for (const [key, v] of all(S, M)) {
    assert.doesNotMatch(v.html.replace(/href="[^"]*"/g, '').replaceAll(v.title, ''), bad, key);
    for (const m of v.html.matchAll(/href="(#[^"]*)"/g)) seen.add(m[1]);
  }
  for (const h of seen) if (h !== '#all') assert.notEqual(route(h, M).key, 'all', h);
  for (const n of Object.values(M.nodes)) assert.equal(route('#' + n.path, M).node, n.id, n.name);
});

test('道具の解説へのリンクと、裏方の言葉、前の言い方を画面に出さない', () => {
  const files = ['cybersite/index.html', ...readdirSync(new URL('../../cybersite/js', import.meta.url)).map((f) => 'cybersite/js/' + f)].map(at).join('\n');
  assert.ok(!files.includes('attack.mitre.org/software'));
  const D = data('graph'), M = model(D, data('events')), S = views(D, data('changes'), data('meta'), M);
  const text = [at('cybersite/index.html').replace(/<head>[\s\S]*<\/head>/, ''), ...all(S, M).map(([, v]) => v.html), S.about().replace(/The MITRE[\s\S]*?<\/p>/, '')].join('\n').replace(/<[^>]*>/g, '');
  for (const w of ['GitHub', 'リポジトリ', 'KEV', '試作', 'とは限', '道具', '弱点', '星図']) { const i = text.indexOf(w); assert.ok(i < 0, `${w}：${text.slice(Math.max(0, i - 30), i + 30)}`); }
  assert.equal(slug('admin@338'), 'admin-338');
});

test('身代金型の被害は別に数える：変化と入口の割合に混ぜず、名乗った集団の名前で探せる', () => {
  const T = tales(), n = shifts(model(small(), T).events), way = entries(model(small(), T).events);
  const extra = Array.from({ length: 30 }, (_, i) => [`r${i}`, '2023-05', '日本', '製造', '身代金型の攻撃', 'https://a.example/', '某社', [], '某社', '工場が止まった', '', '止まった。', 99, '', 'hole', { a: '甲団', c: '盗んだと主張した。', f: '認めていない。' }]);
  const M = model(small(), { ...T, e: [...T.e, ...extra] }), S = views(small(), C, I, M);
  assert.deepEqual(shifts(M.events), n); assert.deepEqual(entries(M.events), way);
  assert.ok(S.show({ view: 'way' }).html.includes(`入口が分かる事件${way.known.reduce((x, y) => x + y, 0)}件`));
  assert.equal(pick(M, { from: 'crime' }).length, 30); assert.equal(pick(M, { q: '甲団' }).length, 30);
  const h = S.show({ event: 'r0' }).html; assert.ok(h.includes('犯人側の主張') && h.includes('認めていない'));
});

test('流れの図：身代金型を混ぜず、年を替えても名前の位置は動かず、帯は名前の枠からはみ出さない', () => {
  const M = model(data('graph'), data('events')), years = [...new Set(M.events.map((e) => e.date.slice(0, 4)))];
  for (const o of [{ by: 'to' }, { by: 'at' }, { by: 'at', to: '日本' }]) {
    const all = flow(M, o); assert.equal(all.total, pick(M, { to: o.to }).filter((e) => !e.crime).length);
    for (const year of ['', ...years]) {
      const F = flow(M, { ...o, year }), H = 440, L = lanes(F, H);
      assert.deepEqual(F.left.concat(F.right).map((n) => [n.k, n.y, n.h]), all.left.concat(all.right).map((n) => [n.k, n.y, n.h]));
      for (const l of L) for (const [n, at] of [[F.left[l.i], l.a], [F.right[l.j], l.b]]) assert.ok(at - l.w / 2 >= n.y * H - .01 && at + l.w / 2 <= (n.y + n.h) * H + .01);
      for (const n of F.left.concat(F.right)) assert.ok(n.y + n.h <= 1.001);
    }
  }
  const E = model(small(), { e: [], d: {}, g: {} }); assert.deepEqual(flow(E).links, []);
});
