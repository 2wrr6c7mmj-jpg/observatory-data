// 公開データ（graph・changes・meta）を、集団・事件・マルウェアのつながりに直す。画面には触らない（試験は cyber/web_tests/）。
export const COUNTRY = { CN: '中国', RU: 'ロシア', IR: 'イラン', KP: '北朝鮮', KR: '韓国', IN: 'インド', PK: 'パキスタン', VN: 'ベトナム', LB: 'レバノン', PS: 'パレスチナ', TR: 'トルコ', NG: 'ナイジェリア', AE: 'UAE', JP: '日本', US: '米国', RO: 'ルーマニア', BY: 'ベラルーシ', BR: 'ブラジル', UA: 'ウクライナ', IL: 'イスラエル', KZ: 'カザフスタン' };
export const AIM = { 諜: '情報収集', 金: '金銭', 壊: '破壊・妨害', 監: '個人の監視', 宣: '世論への働きかけ', 準: '有事に備えた潜入' };
/** 上の帯に並ぶ画面。国の画面（CN など）は住所だけ持つ */
export const VIEWS = { all: '最初', events: '事件', groups: '集団', targets: '標的', jp: '日本', ransom: '身代金型', way: '入口', tool: 'マルウェア・ソフト', vul: '脆弱性', new: '新着', unit: '背後の組織' };
/** 絞り込みの「誰が」に使う印。身代金型の犯罪集団は国でなく crime、国の名指しが無い集団は none */
export const sides = (e) => (e.crime ? ['crime'] : e.who.map((g) => g.cc || 'none'));
export const SIDE = (k) => (k === 'crime' ? '犯罪集団' : COUNTRY[k] || '名指しなし');
export const LANDS = { CN: '中国', RU: 'ロシア', KP: '北朝鮮', IR: 'イラン', US: '米国' };

/** 色を持つ国 */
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
/** 同じ日に加わった同じ製品の脆弱性を 1 行にまとめる：[{ name, day, list }] */
export function bundle(rows) {
  const out = []; for (const k of rows) { const name = maker(`${k[1]} ${k[2]}`), o = out.find((b) => b.name === name && b.day === k[3]); if (o) o.list.push(k); else out.push({ name, day: k[3], list: [k] }); }
  return out;
}

/** 種類の名前を、画面で使う言葉に直す */
export const word = (s) => String(s || '').replaceAll('身代金型ウイルス', '\u0001').replaceAll('ウイルス', 'マルウェア').replaceAll('道具', 'ソフト').replaceAll('\u0001', '身代金型ウイルス');
/** 「米国、日本ほか」→ ['米国', '日本'] */
export const parts = (s) => String(s || '').replace(/^日本を含む.*/, '日本、世界').replace(/ほか$/, '').split('、').filter(Boolean);

/** 分野と種類の呼び方をそろえる（元の資料ごとに細かさが違うため） */
const FIELD = { '政府・政治': '政府', 行政機関: '政府', 公的機関: '政府', 組織: '企業', ソフトの利用者: '企業', 貿易の関係者: '企業', 組織の採用窓口: '企業', 経済団体: '企業', 防衛: '防衛産業', 電力: 'エネルギー', 物流: '運輸', 製薬: '医療', 無人機の部品供給: '防衛産業', 政党: '政党・政治家', 政治家: '政党・政治家', 地方の政治家: '政党・政治家', 学術: '研究', 研究機関: '研究', シンクタンク: '研究', 宇宙開発の研究機関: '宇宙', 大手通信4社: '通信', 空港: '運輸', 自動車工場: '製造', 技術者: '個人', 'WPS Office の利用者': '個人', 延辺の住民が使うゲーム配信元: '個人', 安全保障の関係団体: '市民団体' };
export const field = (s) => FIELD[s] || (/^暗号資産/.test(s) ? '暗号資産' : s);
export const deed = (s) => (/^身代金型/.test(s) ? '身代金型の攻撃' : /^妨害/.test(s) ? '妨害・破壊' : /^暴露/.test(s) ? '暴露' : /探索$/.test(s) ? '探索' : /(暗号資産|金銭)の窃取$/.test(s) ? '金銭の窃取' : /メール$/.test(s) ? 'だましのメール' : s.replace(/^侵入・/, ''));

/** 公開データ（graph と events）→ 点とつながりと事件 */
export function model(D, T) {
  const nodes = {}, near = {}, path = {};
  const add = (id, key, o) => {
    let k = key; for (let i = 2; path[k]; i++) k = `${key}-${i}`;   // 同じ綴りになる名前には番号を付ける
    nodes[id] = { id, path: k, ...o }; near[id] = []; path[k] = id;
  };
  D.s.forEach((s, i) => add(`s${i}`, `t=${slug(s[0])}`, { t: 's', name: s[0], virus: Boolean(s[2]), kind: word(D.f[s[3]]) }));
  D.c.forEach((c, i) => add(`c${i}`, `v=${slug(c[0])}`, { t: 'c', name: c[0], product: maker(c[1]), date: c[2], ransom: c[3] }));
  D.g.forEach((g, i) => {
    const id = `g${i}`;
    add(id, `g=${slug(g[0])}`, { t: 'g', name: g[0], ext: g[1], cc: g[2], aka: g[3], p: g[9], ev: [], deep: T.g[g[0]] });
    for (const [k, list] of [['s', g[4]], ['c', g[5]]]) for (const j of list) { near[id].push(k + j); near[k + j].push(id); }
  });
  const groups = Object.values(nodes).filter((n) => n.t === 'g'), byName = Object.fromEntries(groups.map((g) => [g.name, g]));
  const events = T.e.map(([id, date, country, target, act, url, by, who, victim, title, how, result, impact, note, way, crime]) => {
    const kind = deed(act), e = { id, crime, way: way || '', date, country, target, kind, url, by, who: who.map((n) => byName[n]).filter(Boolean), victim, title: title || `${[country, target].filter(Boolean).join('の') || '標的は不明'}（${kind}）`, how, result, impact, note, deep: T.d[id], jp: country.includes('日本'), to: parts(country), at: [...new Set(parts(target).map(field))] };
    for (const g of e.who) g.ev.push(e);
    return e;
  });
  for (const g of groups) g.jp = g.ev.some((e) => e.jp) || Boolean(D.g[+g.id.slice(1)][6]);
  return { nodes, near, path, groups, byName, events, stats: T.r, org: T.o || [], event: Object.fromEntries(events.map((e) => [e.id, e])), tools: D.s.length, cves: D.c.length };
}

const FILTERS = ['from', 'to', 'at', 'kind', 'way', 'year', 'q'];
/** 住所（# の後ろ）→ { view, f? } か { node } か { event } か { to } か { at }。知らない住所は最初の画面 */
export function route(hash, M) {
  let k = ''; try { k = decodeURIComponent(String(hash).replace(/^#/, '')); } catch { /* 壊れた住所 */ }
  if (Object.hasOwn(M.path, k)) return { key: k, tab: { g: 'groups', s: 'tool', c: 'vul' }[M.nodes[M.path[k]].t], node: M.path[k] };
  if (Object.hasOwn(VIEWS, k)) return { key: k, tab: k, view: k };
  if (Object.hasOwn(LANDS, k)) return { key: k, tab: 'groups', view: k };
  const [a, b] = [k.slice(0, k.indexOf('=')), k.slice(k.indexOf('=') + 1)];
  if (a === 'e' && Object.hasOwn(M.event, b)) return { key: k, tab: 'events', event: b };
  if ((a === 'to' || a === 'at') && M.events.some((e) => e[a].includes(b))) return { key: k, tab: 'targets', [a]: b };
  if (k.startsWith('events?')) return { key: k, tab: 'events', view: 'events', f: Object.fromEntries([...new URLSearchParams(k.slice(7))].filter(([n]) => FILTERS.includes(n))) };
  return { key: 'all', tab: 'all', view: 'all' };
}
export const listUrl = (f) => { const u = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString(); return u ? `events?${u}` : 'events'; };

/** 絞り込み。from は国の記号（none は名指しなし） */
export const pick = (M, f) => M.events.filter((e) => (!f.from || sides(e).includes(f.from)) && (!f.to || e.to.includes(f.to)) && (!f.at || e.at.includes(f.at))
  && (!f.kind || e.kind === f.kind) && (!f.way || e.way === f.way) && (!f.year || e.date.startsWith(f.year)) && (!f.q || fold([e.title, e.victim, e.country, e.target, e.how, e.result, e.crime?.a, ...e.who.map((g) => g.name)].join('|')).includes(fold(f.q))));

/** 値ごとの件数。多い順 [[値, 件数]] */
export function tally(list, get) {
  const n = {}; for (const e of list) for (const v of new Set([get(e)].flat().filter(Boolean))) n[v] = (n[v] || 0) + 1;
  return Object.entries(n).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

/** 誰が誰を狙ったか：流れの図の材料。名前の位置は全期間の数で決め、年を替えても動かさない。身代金型の被害は日本の分だけなので混ぜない。
    { left, right: [{ k, name, c, n, y, h }], links: [[左, 右, 件数]], total }（y・h は 0〜1） */
export function flow(M, { by = 'to', to = '', year = '' } = {}) {
  const base = M.events.filter((e) => !e.crime && (!to || e.to.includes(to))), list = base.filter((e) => !year || e.date.startsWith(year)), side = (e) => [...new Set(sides(e).map((k) => (k === 'none' || LANDS[k] ? k : 'other')))];
  const lk = ['CN', 'RU', 'KP', 'IR', 'US', 'other', 'none'].filter((k) => base.some((e) => side(e).includes(k)));
  const top = tally(base, (e) => e[by]).map((r) => r[0]).filter((k) => k !== to).slice(0, 7); if (by === 'to' && !to && !top.includes('日本') && base.some((e) => e.jp)) top[6] = '日本';
  const rk = [...top, ''], ends = (e) => { const r = new Set(e[by].filter((k) => k !== to).map((k) => (top.includes(k) ? k : ''))); return r.size ? [...r] : ['']; };
  const place = (keys, get) => {
    const v = keys.map((k) => base.filter((e) => get(e).includes(k)).length), min = .076, gap = .012, rest = 1 - keys.length * min - (keys.length - 1) * gap, sum = Math.max(1, v.reduce((a, b) => a + b, 0)); let y = 0;
    return keys.map((k, i) => { const h = min + rest * v[i] / sum, o = { k, n: list.filter((e) => get(e).includes(k)).length, y, h }; y += h + gap; return o; });
  };
  const left = place(lk, side).map((o) => ({ ...o, c: LANDS[o.k] ? o.k : 'o', name: { other: 'ほかの国', none: '名指しなし' }[o.k] || LANDS[o.k] })), right = place(rk, ends).map((o) => ({ ...o, c: o.k === '日本' ? 'JP' : 'w', name: o.k || 'ほか・不明' }));
  const n = {}; for (const e of list) for (const a of side(e)) for (const b of ends(e)) { const k = `${lk.indexOf(a)},${rk.indexOf(b)}`; n[k] = (n[k] || 0) + 1; }
  return { left, right, links: Object.entries(n).map(([k, v]) => [...k.split(',').map(Number), v]).sort((a, b) => a[0] - b[0] || a[1] - b[1]), total: list.length, span: [base.at(-1)?.date.slice(0, 4), base[0]?.date.slice(0, 4)] };
}

/** どこから入られたか：[呼び名, 手口, 防ぎ方] */
export const WAYS = {
  mail: ['メールやSNSでだます', '取引先、記者、採用担当者などになりすまし、ファイルやリンクを開かせる。', '頼みごとの連絡は、別の手段で本人に確かめる。'],
  hole: ['機器やソフトの隙', '外から社内につなぐ機器や、仕事で使うソフトの弱い所から入る。', '使っている機器を一覧にし、更新が出たらすぐ当てる。古くなった機器は替える。'],
  supply: ['取引先や更新を経由', '守りの弱い取引先や、ソフトの更新の仕組みを先に乗っ取る。', '取引先に渡す権限を絞り、つながりを定期的に見直す。'],
  login: ['ログイン情報の悪用', '盗んだり当てたりしたパスワードで、本人のふりをして入る。', 'ログインの確認を二重にする。パスワードを使い回さない。'],
  trap: ['わなのサイトやアプリ', '標的がよく見るサイトを改ざんしたり、本物に似せたアプリを配ったりする。', 'アプリは公式の配信元から入れ、閲覧ソフトを新しく保つ。'],
  other: ['そのほか', '', ''],
};
/** 入口ごとの 3 年ごとの件数。{ rows: [[印, [前, 中, 後]]], known: [入口の分かる件数], all: [全部の件数] } */
export function entries(all) {
  const part = SPANS.map(([a, b]) => all.filter((e) => !e.crime && +e.date.slice(0, 4) >= a && +e.date.slice(0, 4) <= b)), has = part.map((l) => l.filter((e) => e.way));
  return { rows: Object.keys(WAYS).map((k) => [k, has.map((l) => l.filter((e) => e.way === k).length)]).filter((r) => r[1].some(Boolean)).sort((a, b) => b[1][2] - a[1][2]), known: has.map((l) => l.length), all: part.map((l) => l.length) };
}

/** 3 年ごとの変化。増えた 2 つと減った 1 つ：[{ name, of: 'at' | 'kind', n: [前, 中, 後] }] */
export const SPANS = [[2016, 2018], [2019, 2021], [2022, 2024]];
export function shifts(all) {
  const list = all.filter((e) => !e.crime);   // 日本の身代金型の被害は 2021 年から別に集めたもの。混ぜると増えたように見える
  const part = SPANS.map(([a, b]) => list.filter((e) => +e.date.slice(0, 4) >= a && +e.date.slice(0, 4) <= b)), out = [];
  for (const of of ['at', 'kind']) {
    const T = part.map((l) => Object.fromEntries(tally(l, (e) => e[of])));
    for (const name of new Set(T.flatMap(Object.keys))) { const n = T.map((t) => t[name] || 0); if (Math.max(...n) >= 10 && !['侵入', '情報の窃取'].includes(name)) out.push({ name, of, n }); }
  }
  const up = out.filter((o) => o.n[2] - o.n[0] >= 5).sort((a, b) => b.n[2] / (b.n[0] + 2) - a.n[2] / (a.n[0] + 2)).slice(0, 2);
  const down = out.filter((o) => o.n[0] - o.n[2] >= 5).sort((a, b) => (b.n[0] - b.n[2]) - (a.n[0] - a.n[2])).slice(0, 1);
  return [...up, ...down];
}

/** 集団どうしのつながりを、理由ごとに：{ soft: [{ node, who }], aim: [{ g, why }], same: [{ g, e }] } */
export function ties(M, g) {
  const other = (l) => l.filter((o) => o !== g), key = (e) => e.to.flatMap((c) => e.at.map((t) => `${c}の${t}`));
  const soft = M.near[g.id].map((i) => M.nodes[i]).filter((n) => n.t === 's' && n.virus && M.near[n.id].length > 1 && M.near[n.id].length <= 15)
    .sort((a, b) => M.near[a.id].length - M.near[b.id].length).map((node) => ({ node, who: M.near[node.id].map((i) => M.nodes[i]).filter((o) => o !== g) }));
  const mine = new Set(g.ev.flatMap(key)), seen = new Map(), same = new Map();
  for (const e of g.ev) for (const o of other(e.who)) if (!same.has(o)) same.set(o, e);
  for (const o of other(M.groups)) { const why = [...new Set(o.ev.flatMap(key))].filter((k) => mine.has(k)); if (why.length) seen.set(o, why); }
  return { soft, same: [...same].map(([o, e]) => ({ g: o, e })), aim: [...seen].map(([o, why]) => ({ g: o, why })).sort((a, b) => b.why.length - a.why.length || a.g.name.localeCompare(b.g.name)).slice(0, 5) };
}

/** 何集団が使ったか。多い順 */
export function counts(M, list, t) {
  const n = {}; for (const g of list) for (const o of M.near[g.id]) if (M.nodes[o].t === t) n[o] = (n[o] || 0) + 1;
  return Object.entries(n).sort((a, b) => b[1] - a[1] || M.near[a[0]].length - M.near[b[0]].length);
}

/** 検索。[{ key: 住所, node?, name, sub }]。国・切り替えの名前、マルウェアの種類、事件、新しい脆弱性も拾う */
export function search(M, text, fresh = [], max = 14) {
  const s = fold(text); if (!s) return [];
  const out = Object.entries(VIEWS).filter(([, t]) => fold(t).includes(s)).map(([key, name]) => ({ key, name, sub: '一覧' })).concat(Object.entries(LANDS).filter(([, t]) => fold(t).includes(s)).map(([key, t]) => ({ key, name: `${t}とされる集団`, sub: '一覧' })));
  const kana = Object.entries(KANA).filter(([k]) => fold(k).includes(s)).map(([, v]) => v);
  const score = (n) => (kana.includes(n.name) ? 4 : 0) + (fold(n.name).startsWith(s) ? 2 : 0) + (fold(n.name).includes(s) ? 1 : 0);
  const nodes = Object.values(M.nodes).filter((n) => kana.includes(n.name) || fold([n.name, ...(n.aka || []), n.product || '', n.kind || '', COUNTRY[n.cc] || ''].join('|')).includes(s))
    .sort((a, b) => score(b) - score(a) || M.near[b.id].length - M.near[a.id].length);
  out.push(...nodes.map((n) => ({ key: n.path, node: n, name: n.name, sub: n.kind || n.product || '' })));
  const hit = M.events.filter((e) => fold(`${e.victim}|${e.title}|${e.country}|${e.target}|${e.crime?.a || ''}`).includes(s)).sort((a, b) => fold(b.victim + b.target).includes(s) - fold(a.victim + a.target).includes(s));
  out.splice(6, 0, ...hit.slice(0, 6).map((e) => ({ key: `e=${e.id}`, name: e.title, sub: `${ym(e.date)}の事件` })));
  const seen = new Set(nodes.map((n) => n.name));
  for (const o of bundle(fresh.filter((k) => !seen.has(k[0]) && fold(`${k[0]}|${k[1]} ${k[2]}`).includes(s)))) out.push({ key: 'new', name: o.name, sub: `新着の脆弱性 ${o.list.length > 1 ? `${o.list.length}件` : o.list[0][0]}` });
  return out.slice(0, max);
}
