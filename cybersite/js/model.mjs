// 公開データ（graph・changes・meta）を、点と線と、画面で使う数に直す。画面には触らない（試験は cyber/web_tests/）。
export const COUNTRY = { CN: '中国', RU: 'ロシア', IR: 'イラン', KP: '北朝鮮', KR: '韓国', IN: 'インド', PK: 'パキスタン', VN: 'ベトナム', LB: 'レバノン', PS: 'パレスチナ', TR: 'トルコ', NG: 'ナイジェリア', AE: 'UAE', JP: '日本', US: '米国', RO: 'ルーマニア', BY: 'ベラルーシ', BR: 'ブラジル', UA: 'ウクライナ', IL: 'イスラエル', KZ: 'カザフスタン' };
export const AIM = { 諜: '情報収集', 金: '金銭', 壊: '破壊・妨害', 監: '個人の監視', 宣: '世論への働きかけ', 準: '有事に備えた潜入' };
export const BUILTIN = 'OS標準の機能';
export const VIEWS = { all: '全体', jp: '日本が標的', new: '新着', CN: '中国', RU: 'ロシア', KP: '北朝鮮', IR: 'イラン', US: '米国', unit: '各国の部隊', tool: 'よく使う道具', vul: 'よく突かれる弱点' };

/** 図と切り替えで 1 つの国として扱う国 */
export const SIDES = ['CN', 'RU', 'IR', 'KP', 'US'];

export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
export const safeUrl = (u) => (/^https:\/\/[^\s"'<>]+$/.test(u || '') ? u : '');
// よく使われる片仮名の呼び名
const KANA = { ラザルス: 'Lazarus Group', キムスキー: 'Kimsuky', サンドワーム: 'Sandworm Team', ミラーフェイス: 'MirrorFace', ボルトタイフーン: 'Volt Typhoon', ソルトタイフーン: 'Salt Typhoon', フラックスタイフーン: 'Flax Typhoon', ファンシーベア: 'APT28', コージーベア: 'APT29', エクエーション: 'Equation', ロングホーン: 'Longhorn', ミミカッツ: 'Mimikatz', コバルトストライク: 'Cobalt Strike' };
export const fold = (s) => String(s).toLowerCase().replace(/[\s_\-.]/g, '');
export const slug = (s) => String(s).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '');
export const ym = (d) => { if (!/^\d{4}(-\d\d)?$/.test(d)) return '時期不明'; const [y, m] = String(d).split('-'); return m ? `${y}年${+m}月` : `${y}年`; };
export const jd = (d) => { const [y, m, k] = String(d).split('-'); return `${y}年${+m}月${+k}日`; };
export const md = (d) => { const [, m, k] = String(d).split('-'); return `${+m}月${+k}日`; };

/** 会社名で始まる製品名は、会社名を重ねない（Acronis Acronis Backup → Acronis Backup） */
export const maker = (s) => String(s || '').replace(/^(.+?) (?=\1(\s|$))/i, '');
/** 日付の翌日 */
export const next = (d) => new Date(Date.parse(`${d}T00:00:00Z`) + 864e5).toISOString().slice(0, 10);
/** 同じ日に加わった同じ製品の弱点を 1 行にまとめる：[{ name, day, list }] */
export function bundle(rows) {
  const out = []; for (const k of rows) { const name = maker(`${k[1]} ${k[2]}`), o = out.find((b) => b.name === name && b.day === k[3]); if (o) o.list.push(k); else out.push({ name, day: k[3], list: [k] }); }
  return out;
}

export function model(D) {
  const nodes = {}, edges = [], near = {}, path = {};
  const add = (id, key, o) => {
    let k = key; for (let i = 2; path[k]; i++) k = `${key}-${i}`;   // 同じ綴りになる名前には番号を付ける
    nodes[id] = { id, path: k, ...o }; near[id] = []; path[k] = id;
  };
  D.s.forEach((s, i) => add(`s${i}`, `t=${slug(s[0])}`, { t: 's', name: s[0], virus: s[2] && !D.f[s[3]].endsWith('の道具'), kind: D.f[s[3]], x: s[4], y: s[5] }));
  D.c.forEach((c, i) => add(`c${i}`, `v=${slug(c[0])}`, { t: 'c', name: c[0], product: maker(c[1]), date: c[2], ransom: c[3], x: c[4], y: c[5] }));
  D.g.forEach((g, i) => {
    const id = `g${i}`;
    add(id, `g=${slug(g[0])}`, { t: 'g', name: g[0], ext: g[1], cc: g[2], aka: g[3], jp: g[6], x: g[7], y: g[8], p: g[9] });
    for (const [k, list] of [['s', g[4]], ['c', g[5]]]) for (const j of list) {
      const o = k + j; near[id].push(o); near[o].push(id);
      if (nodes[o].x != null) edges.push([id, o]);
    }
  });
  const all = Object.values(nodes);
  return { nodes, edges, near, path, groups: all.filter((n) => n.t === 'g'), dots: all.filter((n) => n.x != null), galaxies: D.u, tools: D.s.length, cves: D.c.length };
}

/** 住所（# の後ろ）→ { view } か { node }。知らない住所は最初の画面 */
export function route(hash, M) {
  let k = ''; try { k = decodeURIComponent(String(hash).replace(/^#/, '')); } catch { /* 壊れた住所 */ }
  if (Object.hasOwn(M.path, k)) return { key: k, node: M.path[k] };
  if (Object.hasOwn(VIEWS, k)) return { key: k, view: k };
  return { key: 'all', view: 'all' };
}

/** 似た集団。使う人の少ない道具・弱点が重なるほど上。重なりが 1 つだけの集団と、OS 標準の機能は数えない */
export function alike(M, id, top = 5) {
  const use = (i) => M.nodes[i].kind !== BUILTIN, w = (i) => Math.log(M.groups.length / M.near[i].length);
  const sum = (l) => l.reduce((a, i) => a + w(i), 0), mine = new Set(M.near[id].filter(use)), A = sum([...mine]);
  return M.groups.filter((g) => g.id !== id).map((g) => {
    const both = M.near[g.id].filter((i) => mine.has(i)).sort((a, b) => w(b) - w(a)), s = sum(both);
    return { g, both, v: s / (A + sum(M.near[g.id].filter(use)) - s || 1) };
  }).filter((o) => o.both.length > 1).sort((a, b) => b.v - a.v || a.g.name.localeCompare(b.g.name)).slice(0, top);
}

/** 何集団が使ったか。多い順 */
export function counts(M, list, t) {
  const n = {}; for (const g of list) for (const o of M.near[g.id]) if (M.nodes[o].t === t) n[o] = (n[o] || 0) + 1;
  return Object.entries(n).sort((a, b) => b[1] - a[1] || M.near[a[0]].length - M.near[b[0]].length);
}

/** 日本が標的に入った事件。同じ事件は 1 回だけ、新しい順 */
export function japanEvents(M) {
  const seen = new Set();
  return M.groups.flatMap((g) => g.p.e.filter((e) => e[6]).map((e) => [e, g])).sort((a, b) => b[0][0].localeCompare(a[0][0]))
    .filter(([e]) => { const k = e.slice(0, 5).join('|'); return !seen.has(k) && seen.add(k); });
}

/** 検索。[{ key: 住所, node?, name, sub }]。国・切り替えの名前、道具の種類、新しい弱点も拾う */
export function search(M, text, fresh = [], max = 12) {
  const s = fold(text); if (!s) return [];
  const out = Object.entries(VIEWS).filter(([, t]) => fold(t).includes(s)).map(([key, name]) => ({ key, name, sub: '一覧' }));
  const kana = Object.entries(KANA).filter(([k]) => fold(k).includes(s)).map(([, v]) => v);
  const score = (n) => (kana.includes(n.name) ? 4 : 0) + (fold(n.name).startsWith(s) ? 2 : 0) + (fold(n.name).includes(s) ? 1 : 0);
  const nodes = Object.values(M.nodes).filter((n) => kana.includes(n.name) || fold([n.name, ...(n.aka || []), n.product || '', n.kind || '', COUNTRY[n.cc] || ''].join('|')).includes(s))
    .sort((a, b) => score(b) - score(a) || M.near[b.id].length - M.near[a.id].length);
  out.push(...nodes.map((n) => ({ key: n.path, node: n, name: n.name, sub: n.kind || n.product || '' })));
  const seen = new Set(nodes.map((n) => n.name));
  for (const o of bundle(fresh.filter((k) => !seen.has(k[0]) && fold(`${k[0]}|${k[1]} ${k[2]}`).includes(s)))) out.push({ key: 'new', name: o.name, sub: `新着の弱点 ${o.list.length > 1 ? `${o.list.length}件` : o.list[0][0]}` });
  return out.slice(0, max);
}
