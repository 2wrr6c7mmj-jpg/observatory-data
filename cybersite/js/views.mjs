// 画面の文と一覧（HTML の文字列）。show(住所) が { title, html } を返す。
import { AIM, COUNTRY, LANDS, SIDE, SPANS, VIEWS, WAYS, bundle, counts, entries, esc, jd, listUrl, md, next, pick, safeUrl, shifts, sides, tally, ties, word, ym } from './model.mjs';

export function views(D, C, I, M) {
  const { nodes: N, near } = M, NOW = +I.updated.slice(0, 4), num = (n) => n.toLocaleString('ja-JP');
  const to = (key, html, cls = '') => `<a href="#${esc(encodeURIComponent(key).replaceAll('%3D', '='))}"${cls ? ` class="${cls}"` : ''}>${html}</a>`;
  const cc = (g) => (LANDS[g?.cc] ? g.cc : 'o'), land = (g) => COUNTRY[g?.cc] || '国の名指しなし';
  const out = (u, t) => (safeUrl(u) ? `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(t)}</a>` : '');
  const name = (g) => to(g.path, esc(g.name), 'who');
  const dot = (g) => `<i class="d" style="--c:var(--${cc(g)})"></i>`;
  const more = (n, inner, unit = '件') => (n > 0 ? `<details><summary>ほか${num(n)}${unit}</summary>${inner}</details>` : '');
  const cut = (list, n, f, wrap = (s) => s) => wrap(list.slice(0, n).map(f).join('')) + more(list.length - n, wrap(list.slice(n).map(f).join('')));
  const sec = (t, inner, sub = '') => (inner ? `<section><h2>${t}</h2>${sub ? `<p class="sub">${sub}</p>` : ''}${inner}</section>` : '');
  const head = (t, s = '') => `<div class="top"><h1 tabindex="-1">${esc(t)}</h1>${s ? `<p>${s}</p>` : ''}</div>`;
  const dl = (rows) => `<dl>${rows.filter((r) => r[1]).map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>`;
  const notes = (rows, cls = 'notes') => (rows?.length ? `<div class="${cls}">${rows.map(([t, d]) => `<div><h3>${esc(t)}</h3><p>${esc(d)}</p></div>`).join('')}</div>` : '');
  const bars = (rows, key) => { const max = Math.max(1, ...rows.map((r) => r[1])); return `<div class="bars">${rows.map(([k, n, label]) => to(key(k), `<span>${esc(label || k)}</span><u style="width:${n / max * 100}%"></u><b class="n">${num(n)}</b>`)).join('')}</div>`; };
  const src = (rows) => (rows.length ? sec('出典', `<div class="src">${rows.join('')}</div>`) : '');
  const product = (n) => esc(n.product || '悪用の確認済み一覧に無い脆弱性');

  // 事件：上から 誰が → 手口 → 誰に、どうなった
  const route = (e, big) => {
    const g = e.who[0], x = e.crime, who = x ? `<b>${actor(e)}</b><small>${x.a ? (x.c ? 'と名乗る集団' : '身代金型の犯罪集団') : ''}</small>` : `<b>${(big ? e.who : e.who.slice(0, 2)).map(name).join('、')}</b><small>${esc([...new Set(e.who.map(land))].join('、'))}</small>`;
    const lands = big ? e.to.map((c) => to(`to=${c}`, esc(c))) : e.to.slice(0, 3).map(esc), fields = big ? e.at.map((t) => to(`at=${t}`, esc(t))) : e.at.slice(0, 2).map(esc), aim = [lands.join('、') + (lands.length < e.to.length ? 'ほか' : ''), fields.join('、')].filter(Boolean);
    return `<div class="path${big ? ' big' : ''}" style="--c:var(--${cc(g)});--t:var(--${e.jp ? 'JP' : 'w'})"><div class="wire"><i></i><span>${e.way && e.way !== 'other' ? WAYS[e.way][0] : esc(e.kind)}</span><i></i></div><div class="ends"><p><span class="sr">誰が：</span>${who}</p><p><span class="sr">誰に：</span><b>${esc(e.victim) || aim[0] || '標的は不明'}</b><small>${(e.victim ? aim : aim.slice(1)).join('・')}</small></p></div></div>`;
  };
  const card = (e) => `<article class="case"><time>${ym(e.date)}</time><h3>${to(`e=${e.id}`, esc(e.title))}</h3>${route(e)}${e.how ? `<p>${esc(e.how)}</p>` : ''}${e.result ? `<p class="end">${esc(e.result)}</p>` : ''}</article>`;
  const actor = (e) => (e.crime.a ? `${esc(e.crime.a)}` : '犯人の公表なし');
  const row = (e, who = true) => to(`e=${e.id}`, `<time>${ym(e.date)}</time><span><b>${esc(e.title)}</b><small>${e.crime ? `<i class="d" style="--c:var(--o)"></i>${who ? actor(e) : ''}` : who ? `${e.who.slice(0, 1).map((g) => `${dot(g)}${esc(g.name)}`).join('')}` : ''}<em>${esc(e.kind)}</em></small></span>`, 'line');
  const thing = (id, right = '') => to(N[id].path, `<span><b>${esc(N[id].name)}</b><small>${N[id].t === 'c' ? product(N[id]) : esc(N[id].kind)}</small></span>${right ? `<b class="n">${right}</b>` : ''}`, 'line two');
  const tags = (list) => `<div class="tags">${list.map((g) => to(g.path, `${dot(g)}${esc(g.name)}`)).join('')}</div>`;
  const FROM = Math.min(NOW, ...M.events.map((e) => +e.date.slice(0, 4) || NOW));
  const byYear = (list, c = 'hot') => { const T = Object.fromEntries(tally(list, (e) => e.date.slice(0, 4))), Y = Object.keys(T).map(Number); if (Y.length < 3 || list.length < 6) return ''; const a = Math.min(...Y), max = Math.max(...Object.values(T)); return `<div class="yr" style="--c:var(--${c})" role="img" aria-label="${Y.map((y) => `${y}年 ${T[y]}件`).join('、')}">${Array.from({ length: NOW - a + 1 }, (_, i) => a + i).map((y) => `<div><s style="height:${(T[y] || 0) / max * 84}px"></s><em>${y === a || (y % 5 === 0 && y - a > 2) ? y : ''}</em></div>`).join('')}</div>`; };
  // 集団の活動の跡：2005 年から今年まで、事件のあった年に線を立てる
  const trace = (g) => { if (!g.ev.length) return ''; const T = Object.fromEntries(tally(g.ev, (e) => e.date.slice(0, 4))); return `<svg class="trace" viewBox="0 0 ${(NOW - FROM + 1) * 4} 20" aria-hidden="true">${Array.from({ length: NOW - FROM + 1 }, (_, i) => { const n = T[FROM + i] || 0, h = n ? Math.min(20, 6 + n * 3) : 1; return `<rect x="${i * 4}" y="${20 - h}" width="2" height="${h}"${n ? '' : ' class="z"'}/>`; }).join('')}</svg>`; };
  // 最初の画面の部品（ops.mjs が、選んだものに合わせて差し替える）
  const MAIN = ['CN', 'RU', 'KP', 'IR'];
  const ops = {
    list: (f) => M.events.filter((e) => !e.crime && (!f.from || (f.from === 'other' ? !e.who.some((g) => MAIN.includes(g.cc)) : sides(e).includes(f.from))) && (!f.to || e.to.includes(f.to)) && (!f.year || e.date.startsWith(f.year))),
    years: (f) => Object.fromEntries(tally(ops.list({ ...f, year: '' }), (e) => e.date.slice(0, 4))),
    now: (f, L) => `<b class="n">${num(L.length)}</b>件<span>${[f.year ? `${f.year}年` : '', f.from ? (LANDS[f.from] ? `${LANDS[f.from]}から` : 'ほかの国、名指しなし') : '', f.to ? `${esc(f.to)}へ` : ''].filter(Boolean).join(' ') || `${FROM}〜${NOW}年`}</span>`,
    log: (L, i) => { const a = Math.max(0, Math.min(i - 2, L.length - 8)); return L.slice(a, a + 8).map((e) => `<button type="button" data-id="${e.id}"${e === L[i] ? ' aria-current="true"' : ''} style="--c:var(--${cc(e.who[0])})"><time>${e.date.replace('-', '.')}</time><span>${esc(e.title)}</span></button>`).join('') || '<p>当てはまる事件はありません。</p>'; },
    brief(e, i, L) {
      if (!e) return ''; const go = (t, o) => `<button type="button"${o ? ` data-id="${o.id}"` : ' disabled'}>${t}</button>`;
      return `<div class="step">${go('‹ 前の事件', L[i + 1])}${go('次の事件 ›', L[i - 1])}</div><p class="when">${ym(e.date)}</p><h2>${esc(e.title)}</h2>${route(e)}${dl([['手口', esc(e.how)], ['被害', esc(e.result || e.kind)]])}${to(`e=${e.id}`, 'この事件を詳しく', 'btn')}`;
    },
  };
  const press = (set, t, n = '', c = '') => `<button type="button" data-set="${set}" aria-pressed="false"${c ? ` style="--c:var(--${c})"` : ''}>${t}${n !== '' ? `<b class="n">${num(n)}</b>` : ''}</button>`;
  function opsBox() {
    const all = ops.list({}), T = Object.fromEntries(tally(all, (e) => e.date.slice(0, 4))), top = Math.max(1, ...Object.values(T)), n = Object.fromEntries(tally(all, sides));
    return `<div class="ops"><div class="fil"><div class="set" role="group" aria-label="誰が">${press('from:', 'すべて', all.length)}${MAIN.map((k) => press(`from:${k}`, LANDS[k], n[k] || 0, k)).join('')}${press('from:other', 'ほか', ops.list({ from: 'other' }).length, 'o')}</div><div class="set two" role="group" aria-label="誰を">${press('to:', '標的：すべて')}${press('to:日本', '標的：日本', '', 'JP')}</div></div>`
      + `<div class="stage"><canvas role="img" aria-label="日本の近くを中心にした世界の地図。攻撃したとされる国から標的の国へ、事件を1件ずつ線で描いている。横になぞると回り、線を押すとその事件を選ぶ"></canvas><i class="tl"></i><i class="tr"></i><i class="bl"></i><i class="br"></i><p class="now" aria-live="polite"></p><div class="ctrl"><button type="button" data-view='{"zoom":1.35}' aria-label="拡大">＋</button><button type="button" data-view='{"zoom":0.74}' aria-label="縮小">−</button><button type="button" data-view='{"home":1}' aria-label="初めの向きに戻す">⌂</button></div></div>`
      + `<div class="time"><h2>年ごとの事件</h2><div class="years" data-on="">${Array.from({ length: NOW - FROM + 1 }, (_, i) => String(FROM + i)).map((y) => `<button type="button" data-set="year:${y}" aria-pressed="false" aria-label="${y}年 ${T[y] || 0}件"><em>${T[y] || 0}</em><s style="--v:${((T[y] || 0) / top).toFixed(3)}"></s><small>${y.slice(2)}</small></button>`).join('')}</div></div>`
      + '<aside class="brief" aria-label="選んだ事件"></aside><div class="logbox"><h2>事件の一覧</h2><div class="log"></div></div></div>'
      + '<p class="sub key">線1本が、過去の事件1件と標的1か国です。白い線は、いま選んでいる事件。◆は攻撃したとされる側、○は標的、数字は事件の数。◆の国が標的になった数は、「標的」の画面にあります。攻撃した側か標的の国が書かれていない事件、「世界」「アジア」のように場所を1つに決められない標的、この地図の外にある南米や南アフリカなどには、線を引いていません。2025年からは主な事件だけを集めています。日本の身代金型の被害は、別の画面で数えています。</p>';
  }

  const trend = (list) => shifts(list).map((o) => { const [a, , c] = o.n, max = Math.max(...o.n), k = o.of === 'at' ? `${o.name}を狙う事件` : (o.name.endsWith('攻撃') ? o.name : `${o.name}の事件`); return `<div class="shift"><h3>${esc(k)}が、${c > a ? '増えた' : '減った'}</h3>${o.n.map((n, i) => `<div><span class="n">${SPANS[i].join('–')}</span><u style="width:${n / max * 72}%"${i === 2 ? ' class="hot"' : ''}></u><b class="n">${n}</b></div>`).join('')}</div>`; }).join('');
  const groupList = (list) => [...list].sort((a, b) => b.ev.length - a.ev.length || a.name.localeCompare(b.name));
  const groupRow = (g) => to(g.path, `<span><b>${dot(g)}${esc(g.name)}</b><small>${esc(g.deep?.lead || g.p.w)}</small></span>${g.ev.length ? `<span class="act" style="--c:var(--${cc(g)})">${trace(g)}<b class="n">${g.ev.length}</b></span>` : ''}`, 'line two');
  const kindOf = (list) => bars(tally(list, (e) => e.kind).slice(0, 6), (k) => listUrl({ kind: k }));

  function events(f = {}) {
    const L = pick(M, f), opt = (n, label, vals) => `<label><span>${label}</span><select name="${n}"><option value="">すべて</option>${vals.map(([v, t]) => `<option value="${esc(v)}"${f[n] === v ? ' selected' : ''}>${esc(t)}</option>`).join('')}</select></label>`;
    const some = (get, n) => tally(M.events, get).slice(0, n).map(([v, c]) => [v, `${v}（${c}）`]);
    const lands = tally(M.events, sides).map(([v, c]) => [v, `${SIDE(v)}（${c}）`]);
    return { title: '事件', html: head('事件', `${num(L.length)}件。新しい順。`) + `<form id="filter">${opt('from', '誰が', lands)}${opt('to', '標的の国', some((e) => e.to, 40))}${opt('at', '標的の分野', some((e) => e.at, 40))}${opt('kind', '何をした', some((e) => e.kind, 20))}${opt('way', '入口', tally(M.events, (e) => e.way).map(([v, c]) => [v, `${WAYS[v][0]}（${c}）`]))}${opt('year', '年', tally(M.events, (e) => e.date.slice(0, 4)).sort((a, b) => b[0] - a[0]).map(([v, c]) => [v, `${v}年（${c}）`]))}${Object.values(f).some(Boolean) ? to('events', '条件を外す', 'btn') : ''}</form>`
      + (L.length ? `<div id="rows">${L.slice(0, 40).map((e) => row(e)).join('')}</div>${L.length > 40 ? `<button type="button" class="btn" data-more="40">次の${Math.min(40, L.length - 40)}件</button>` : ''}` : '<p>当てはまる事件はありません。</p>'), rows: (a) => ({ html: L.slice(a, a + 40).map((e) => row(e)).join(''), left: L.length - a - 40 }) };
  }

  const VIEW = {
    all: () => ({ title: '', html: `<h1 class="sr" tabindex="-1">Cyber-Watch</h1>${opsBox()}` }),
    menu() {
      const jp = M.events.filter((e) => e.jp).length, lands = tally(M.events, (e) => e.to).length, known = entries(M.events).known.reduce((a, b) => a + b, 0), under = (u) => [...u[2], ...u[3].flatMap(under)], door = (k, t, d) => to(k, `<b>${t}</b><small>${d}</small>`);
      return { title: '一覧', html: head('一覧') + `<nav class="doors" aria-label="入口">${door('events', '事件', `${num(M.events.length)}件`)}${door('groups', '集団', `${M.groups.length}集団`)}${door('jp', '日本が標的', `${jp}件`)}${door('ransom', '身代金型の被害', `日本の${M.events.filter((e) => e.crime).length}件`)}${door('targets', '標的の国と分野', `${lands}の国と地域`)}${door('way', '入口', `${num(known)}件を分類`)}${door('unit', '背後の組織', `${M.org.flatMap((o) => o[1]).flatMap(under).length}集団のつながり`)}${door('tool', 'マルウェア・ソフト', `${num(M.tools)}種類`)}${door('vul', '脆弱性', `${num(M.cves)}件`)}${door('new', '新着', '直近30日')}</nav>`
        + sec('詳しく読める事件', M.events.filter((e) => e.deep?.steps).map((e) => row(e)).join('')) };
    },
    events: () => events(),
    groups() {
      const by = tally(M.groups, (g) => (LANDS[g.cc] ? g.cc : g.cc ? 'other' : 'none')), label = { ...LANDS, other: 'ほかの国', none: '国の名指しなし' };
      return { title: '集団', html: head('集団', `${M.groups.length}集団。数字は起こしたとされる事件の数です。`) + by.sort((a, b) => ['CN', 'RU', 'KP', 'IR', 'US', 'other', 'none'].indexOf(a[0]) - ['CN', 'RU', 'KP', 'IR', 'US', 'other', 'none'].indexOf(b[0])).map(([k, n]) => {
        const L = groupList(M.groups.filter((g) => (LANDS[g.cc] ? g.cc : g.cc ? 'other' : 'none') === k)); return sec(LANDS[k] ? to(k, `${label[k]}とされる集団`) : label[k], cut(L, 6, groupRow), `${n}集団`);
      }).join('') };
    },
    targets: () => ({ title: '標的', html: head('標的', '国と分野ごとの事件の数です。') + sec(`${SPANS[0].join('〜')}年と${SPANS.at(-1).join('〜')}年の変化`, trend(M.events), '3年ごとの、公表された事件の数') + '<div class="cols"><div>' + sec('国', cutBars(tally(M.events, (e) => e.to), 'to')) + '</div><div>' + sec('分野', cutBars(tally(M.events, (e) => e.at), 'at')) + '</div></div>' }),
    jp() {
      const L = M.events.filter((e) => e.jp), crime = L.filter((e) => e.crime), named = L.filter((e) => e.victim && !e.crime), rest = L.filter((e) => !e.victim);
      return { title: '日本が標的', html: head('日本が標的', `事件${L.length}件。狙われただけで、侵入が確かめられていないものも入っています。`) + byYear(L, 'JP') + sec('被害先の名前が分かる事件', cut(named, 12, card), `${named.length}件`)
        + sec('身代金型の被害', crime.length ? crime.slice(0, 6).map((e) => row(e)).join('') + to('ransom', `${crime.length}件をすべて見る`, 'btn') : '', `${crime.length}件`)
        + sec('誰が狙ったか', bars(tally(L, sides).map(([k, n]) => [k, n, SIDE(k)]), (k) => listUrl({ from: k, to: '日本' }))) + sec('狙われた分野', bars(tally(L, (e) => e.at).slice(0, 8), (k) => listUrl({ to: '日本', at: k })))
        + sec('ほかの事件', cut(rest, 10, (e) => row(e)), `${rest.length}件`) + sec('日本を狙った集団', tags(groupList(M.groups.filter((g) => g.jp)))) };
    },
    ransom() {
      const L = M.events.filter((e) => e.crime), R = M.stats, top = Math.max(1, ...(R?.half || []).map((h) => h[1]));
      const share = (rows) => { const max = Math.max(...rows.map((r) => r[1])); return `<div class="bars">${rows.map(([k, n]) => `<div><span>${esc(k)}</span><u style="width:${n / max * 100}%"></u><b class="n">${num(n)}</b></div>`).join('')}</div>`; };
      const by = R ? `<div class="src">${out(R.url, R.by)}</div>` : '';
      return { title: '身代金型の攻撃', html: head('身代金型の攻撃', 'データを使えなくしたり盗んだりして、金を要求する攻撃です。ここには日本で起きた主な被害を載せています。')
        + sec('警察に届いた被害の件数', R ? `<div class="mon n" style="grid-template-columns:repeat(${R.half.length},minmax(0,1fr))">${R.half.map(([h, n]) => `<div>${n}<s style="height:${n / top * 70}%"></s><em>${h.endsWith('上') ? h.slice(2, 4) : '&nbsp;'}</em></div>`).join('')}</div>${by}` : '', '半年ごと。下の数字は年（21は2021年）で、その上が1〜6月、右どなりが7〜12月')
        + (R ? '<div class="cols"><div>' + sec('どこから入られたか', share(R.entry), R.entry_note) + '</div><div>' + sec('被害を受けた組織', share(R.size), R.size_note) + '</div></div><div class="cols"><div>' + sec('元に戻るまでの期間', share(R.time), R.time_note) + '</div><div>' + sec('かかった費用', share(R.cost), R.cost_note) + '</div></div>' : '')
        + sec('主な被害', cut(L, 8, card), `${L.length}件。会社が身代金型と公表していない、HOYA、日本交通、ニチレイを含みます`)
        + '<div class="cols"><div>' + sec('被害を受けた分野', bars(tally(L, (e) => e.at).slice(0, 8), (k) => listUrl({ from: 'crime', at: k }))) + '</div><div>' + sec('名前の挙がった犯罪集団', share(tally(L, (e) => e.crime.a)), 'この一覧の事件の数') + '</div></div>' };
    },
    way() {
      const { rows, known, all } = entries(M.events), span = SPANS.map((s) => s.join('–')), pct = (n, i) => Math.round(n / Math.max(1, known[i]) * 100);
      return { title: '入口', html: head('どこから入られたか', `${span[2]}年に最も多いのは「${rows.length ? WAYS[rows[0][0]][0] : ''}」で、${rows.length ? pct(rows[0][1][2], 2) : 0}%です。${SPANS[0][0]}〜${SPANS.at(-1)[1]}年の、入口が分かる事件${num(known.reduce((a, b) => a + b, 0))}件を分けました。`)
        + rows.filter(([k]) => k !== 'other').map(([k, n]) => `<section class="way"><h2>${to(listUrl({ way: k }), WAYS[k][0])}</h2><p>${WAYS[k][1]}</p><div class="shift">${n.map((v, i) => `<div><span class="n">${span[i]}</span><u style="width:${pct(v, i) * .6}%"${i === 2 ? ' class="hot"' : ''}></u><b class="n">${pct(v, i)}%</b><small>${v}件</small></div>`).join('')}</div><p class="sub">防ぐには：${WAYS[k][2]}</p></section>`).join('')
        + sec('数えた事件', `<p>${span.map((s, i) => `${s}年は${num(all[i])}件のうち${num(known[i])}件`).join('、')}で入口が分かっています。手口が複数ある事件は、最初に使われたものに入れています。日本の身代金型の被害はここに含めず、${to('ransom', '身代金型')}の画面で数えています。見出しを押すと、ほかの年と身代金型も含めた一覧が開きます。</p>`) };
    },
    tool: () => ({ title: 'マルウェア・ソフト', html: head('マルウェア・ソフト', '数字は使った集団の数です。') + '<div class="cols"><div>' + ['マルウェア', '悪用されたソフト'].map((t, i) => { const L = Object.values(N).filter((n) => n.t === 's' && n.virus === !i).sort((a, b) => near[b.id].length - near[a.id].length || a.name.localeCompare(b.name)); return sec(t, cut(L, 20, (n) => thing(n.id, near[n.id].length)), `${num(L.length)}種類`); }).join('</div><div>') + '</div></div>' }),
    vul: () => { const L = Object.values(N).filter((n) => n.t === 'c').sort((a, b) => near[b.id].length - near[a.id].length || b.name.localeCompare(a.name)); return { title: '脆弱性', html: head('脆弱性', '攻撃に使われた、ソフトや機器の弱い所です。数字は突いた集団の数です。') + cut(L, 20, (n) => thing(n.id, near[n.id].length)) }; },
    new() {
      const at = Object.fromEntries(Object.values(N).filter((n) => n.t === 'c').map((n) => [n.name, n.path]));
      const cve = (o) => `<div class="line two"><span><b>${esc(o.name)}</b><small>${[o.list.length > 1 ? `${o.list.length}件` : '', o.list.some((k) => k[4]) ? '身代金型の攻撃で使用' : '', o.list.slice(0, 3).map((k) => (at[k[0]] ? to(at[k[0]], esc(k[0])) : esc(k[0]))).join('、') + (o.list.length > 3 ? ` ほか${o.list.length - 3}` : '')].filter(Boolean).join('。')}</small></span><b class="n">${md(o.day)}</b></div>`;
      const added = C.events.toReversed().map((c) => M.event[c[8]]).filter(Boolean), top = Math.max(1, ...D.m.map((m) => m[1])), last = String(I.kev_version).split('.').map(Number);
      return { title: '新着', html: head('新着', `直近30日（${md(next(C.since))}から${md(C.until)}）に加わったものです。`) + sec('事件', added.map((e) => row(e)).join('')) + sec('集団', C.groups.length ? tags(C.groups.map((g) => M.byName[g[1]]).filter(Boolean)) : '')
        + sec('悪用が確認された脆弱性', C.cves.length ? cut(bundle(C.cves), 12, cve) : '<p>この30日の追加はありません。</p>', `${C.cves.length}件`)
        + sec('月ごとの追加', D.m.length ? `<div class="mon n">${D.m.map(([m, v]) => `<div>${v}<s style="height:${v / top * 70}%"></s><em>${+m.slice(5)}月</em></div>`).join('')}</div>` : '', `累計${num(D.kt)}件${last.length === 3 && !last.some(Number.isNaN) ? `。${last[1]}月は${last[2]}日まで` : ''}`) };
    },
    unit() {
      const L = D.n || [], one = ([, n, kind, role, by, s, groups, claims]) => `<div class="unit"><h3>${esc(n)}<small>${esc(kind)}</small></h3><p>${esc(role)}。</p><p class="sub">${esc(by)} ${s.map((x) => out(x[1], x[0])).join(' ')}</p>${groups.length ? tags(groups.map((g) => M.byName[g]).filter(Boolean)) : ''}${claims.map((c) => `<p class="sub">${ym(c[0])}：${esc(c[1])}（${esc(c[2])}） ${out(c[3], '出典')}</p>`).join('')}</div>`;
      const leaf = ([g, by, url, more]) => (M.byName[g] ? `<li class="leaf">${to(M.byName[g].path, `${dot(M.byName[g])}${esc(g)}`)}<small>${esc(by)} ${out(url, '出典')} ${out(more, '出典2')}</small></li>` : '');
      const org = ([n, note, groups, units]) => `<li><b>${esc(n)}</b>${note ? `<small>${esc(note)}</small>` : ''}${groups.length + units.length ? `<ul>${groups.map(leaf).join('')}${units.map(org).join('')}</ul>` : ''}</li>`;
      const names = (o) => [...o[2].map((g) => g[0]), ...o[3].flatMap(names)];
      const chart = M.org.map(([c, os]) => { const has = new Set(os.flatMap(names)), rest = M.groups.filter((g) => g.cc === c && !has.has(g.name)).length; return sec(`${esc(COUNTRY[c])}`, `<ul class="org" style="--c:var(--${LANDS[c] ? c : 'o'})">${os.map(org).join('')}</ul>${rest && LANDS[c] ? to(c, `この図に載せていない集団 ${rest}`, 'btn') : ''}`); }).join('');
      return { title: '背後の組織', html: head('背後の組織', '攻撃集団が、どの国のどの組織の下にいるとみられているか。集団ごとに、誰の評価かを添えています。') + chart + '<div class="top"><h1>部隊と機関の説明</h1><p>国の組織として知られる部隊と機関です。その国の公表か、ほかの国の評価かを書いています。</p></div>' + [...new Set(L.map((u) => u[0]))].map((c) => sec(esc(COUNTRY[c] || c), L.filter((u) => u[0] === c).map(one).join(''))).join('') };
    },
  };
  const cutBars = (T, key) => bars(T.slice(0, 15), (k) => `${key}=${k}`) + more(T.length - 15, bars(T.slice(15), (k) => `${key}=${k}`), key === 'to' ? 'の国と地域' : 'の分野');

  function land_(k) {
    const L = M.groups.filter((g) => g.cc === k), E = M.events.filter((e) => e.who.some((g) => g.cc === k)), aims = tally(L, (g) => [...g.p.a]);
    const note = k === 'US' ? '米国との結びつきは、どれも調査会社、研究機関、報道の評価です。' : '';
    return { title: `${LANDS[k]}とされる集団`, html: head(`${LANDS[k]}とされる集団`, `${L.length}集団、事件${num(E.length)}件。${note}`) + dl([['狙い', aims.map(([a, n]) => `${AIM[a]} ${n}`).join('、')]]) + byYear(E, k) + sec('変化', trend(E), '3年ごとの、公表された事件の数')
      + '<div class="cols"><div>' + sec('狙った国', bars(tally(E, (e) => e.to).slice(0, 8), (t) => listUrl({ from: k, to: t }))) + '</div><div>' + sec('狙った分野', bars(tally(E, (e) => e.at).slice(0, 8), (t) => listUrl({ from: k, at: t }))) + '</div></div>'
      + sec('集団', cut(groupList(L), 12, groupRow)) + sec('最近の事件', E.slice(0, 8).map((e) => row(e)).join('') + (E.length > 8 ? to(listUrl({ from: k }), `${num(E.length)}件をすべて見る`, 'btn') : '')) + sec('よく使うマルウェア・ソフト', counts(M, L, 's').filter((t) => t[1] > 1).slice(0, 8).map(([o, n]) => thing(o, n)).join('')) + sec('突いた脆弱性', counts(M, L, 'c').slice(0, 6).map(([o, n]) => thing(o, n)).join('')) };
  }

  function target(key, v) {
    const E = pick(M, { [key]: v }), G = tally(E, (e) => e.who.map((g) => g.name)), other = key === 'to' ? 'at' : 'to';
    return { title: `${v}が標的の事件`, html: head(`${v}が標的の事件`, `${num(E.length)}件。`) + byYear(E) + sec('変化', E.length > 40 ? trend(E) : '', '3年ごとの、公表された事件の数')
      + '<div class="cols"><div>' + sec('誰が狙ったか', bars(tally(E, sides).slice(0, 8).map(([k, n]) => [k, n, SIDE(k)]), (k) => listUrl({ from: k, [key]: v }))) + '</div><div>' + sec(key === 'to' ? '狙われた分野' : '狙われた国', bars(tally(E, (e) => e[other]).slice(0, 8), (k) => listUrl({ [key]: v, [other]: k }))) + '</div></div>'
      + sec('何をされたか', kindOf(E)) + sec('多く狙った集団', G.slice(0, 6).map(([n, c]) => to(M.byName[n].path, `<span><b>${dot(M.byName[n])}${esc(n)}</b><small>${esc(land(M.byName[n]))}</small></span><b class="n">${c}</b>`, 'line two')).join('')) + sec('事件', E.slice(0, 10).map((e) => row(e)).join('') + (E.length > 10 ? to(listUrl({ [key]: v }), `${num(E.length)}件をすべて見る`, 'btn') : '')) };
  }

  function event(e) {
    const d = e.deep || {}, g = e.who[0], step = (s) => `<li><time>${esc(s[0])}</time><h3>${esc(s[1])}</h3><p>${esc(s[2])}</p></li>`;
    const x = e.crime, mine = g ? g.ev.filter((o) => o !== e) : x?.a ? M.events.filter((o) => o !== e && o.crime?.a === x.a) : [], near_ = M.events.filter((o) => o !== e && !mine.includes(o) && o.to.some((c) => e.to.includes(c)) && o.at.some((t) => e.at.includes(t)));
    const S = d.sources ? d.sources.map((s) => out(s[1], s[0])) : [out(e.url, e.by || '元の資料を読む')].filter(Boolean);
    return { title: e.title, html: `<div class="top" style="--c:var(--${cc(g)})"><time>${ym(e.date)}</time><h1 tabindex="-1">${esc(e.title)}</h1></div>${route(e, true)}`
      + dl([['手口', esc(e.how)], ['入口', e.way && e.way !== 'other' ? to(listUrl({ way: e.way }), WAYS[e.way][0]) : ''], [x ? '被害' : '何をした', esc(e.result || e.kind)], ['補足', e.deep ? '' : esc(e.note)]])
      + (d.nums ? `<div class="nums">${d.nums.map(([v, k]) => `<div><b class="n">${esc(v)}</b><span>${esc(k)}</span></div>`).join('')}</div>` : '')
      + (x ? sec('犯人側の主張と、認められた被害', notes([['犯人側の主張', x.c], ['被害を受けた側の公表', x.f], ['身代金', x.p]].filter((r) => r[1]))) : '')
      + sec('どう進んだか', d.steps ? `<ol class="steps" style="--c:var(--${cc(g)})">${d.steps.map(step).join('')}</ol>` : '')
      + sec('その後', d.after ? d.after.map(([w, t]) => `<div class="after"><time>${esc(w)}</time><span>${esc(t)}</span></div>`).join('') : '')
      + sec('隙になった所', notes(d.gaps)) + sec('誰の犯行と言えるか', notes(d.basis)) + src(S)
      + (mine.length ? sec('同じ集団の事件', mine.slice(0, 5).map((o) => row(o, false)).join('') + (g && mine.length > 5 ? to(g.path, `${esc(g.name)} の頁へ`, 'btn') : '')) : '') + sec(x ? '同じ分野が狙われた事件' : '同じ相手を狙った、ほかの集団の事件', near_.slice(0, 5).map((o) => row(o)).join('')) };
  }

  function group(g) {
    const p = g.p, d = g.deep || {}, S = near[g.id].filter((o) => N[o].t === 's').sort((a, b) => near[b].length - near[a].length), V = near[g.id].filter((o) => N[o].t === 'c'), T = ties(M, g), aims = [...p.a].map((a) => AIM[a]).join('、');
    const basis = [...(d.basis || [])], ext = [...(d.sources || []).map((s) => out(s[1], s[0])), g.ext ? out(`https://attack.mitre.org/groups/${g.ext}/`, 'MITRE ATT&CK（英語）') : out(p.u, '元の報告')].filter(Boolean);
    const link = (list) => tags(list.slice(0, 8)) + (list.length > 8 ? `<p class="sub">ほか${list.length - 8}集団</p>` : '');
    const tie = [...T.same.length ? [['同じ事件で名前が挙がった', '', T.same.slice(0, 5).map((o) => to(`e=${o.e.id}`, `<span><b>${dot(o.g)}${esc(o.g.name)}</b><small>${esc(o.e.title)}</small></span>`, 'line two')).join('')]] : [],
      ...T.soft.slice(0, 4).map((s) => ['同じマルウェアを使う', `${to(s.node.path, esc(s.node.name))}（${esc(s.node.kind)}）を使う、ほかの${s.who.length}集団。`, link(s.who)]),
      ...T.aim.length ? [['同じ相手を狙う', '', T.aim.map((o) => to(o.g.path, `<span><b>${dot(o.g)}${esc(o.g.name)}</b><small>${esc(o.why.slice(0, 3).join('、'))}</small></span>`, 'line two')).join('')]] : []];
    return { title: g.name, html: `<div class="top" style="--c:var(--${cc(g)})"><h1 class="g" tabindex="-1">${esc(g.name)}</h1>${g.aka.length ? `<p>別名 ${esc(g.aka.join('、'))}</p>` : ''}${d.lead ? `<p class="lead">${esc(d.lead)}</p>` : ''}</div>`
      + dl(p.p && !d.lead ? [['説明', '日本語の説明は準備中です。']] : [['背後', esc(d.behind || word(p.w))], ['狙い', esc(d.want || aims || '記載なし')], ['相手', esc(d.who || word(p.t))], ['活動', esc(d.active || (p.s ? `${p.s}年から` : ''))], ['規模', esc(word(p.r))], ['実績', d.lead ? '' : esc(word(p.d))]])
      + sec('起こしたとされる事件', g.ev.length ? byYear(g.ev, cc(g)) + cut(g.ev, 6, (e) => `<li><time>${ym(e.date)}</time><h3>${to(`e=${e.id}`, esc(e.title))}</h3>${e.how || e.result ? `<p>${esc(e.how)}${esc(e.result)}</p>` : ''}</li>`, (s) => (s ? `<ol class="steps" style="--c:var(--${cc(g)})">${s}</ol>` : '')) : '', g.ev.length ? `${g.ev.length}件` : '')
      + sec('攻め方の癖', notes(d.habits)) + sec('誰の犯行と言えるか', notes(basis) + (p.b ? `<div class="src">${p.b.map((o) => out(o[1], o[0])).join('')}</div>` : ''))
      + sec('ほかの集団とのつながり', tie.map(([t, s, h]) => `<div class="tie"><h3>${t}</h3>${s ? `<p>${s}</p>` : ''}${h}</div>`).join(''))
      + (g.ev.length > 5 ? '<div class="cols"><div>' + sec('狙った国', bars(tally(g.ev, (e) => e.to).slice(0, 6), (k) => `to=${k}`)) + '</div><div>' + sec('狙った分野', bars(tally(g.ev, (e) => e.at).slice(0, 6), (k) => `at=${k}`)) + '</div></div>' : '')
      + sec('公式の発表', p.o ? p.o.toReversed().map((o) => `<div class="after"><time>${ym(o[0])}</time><span>${out(o[2], word(o[1]))}</span></div>`).join('') : '')
      + sec('名前の付いた作戦', cut(p.c, 5, (c) => `<div class="after"><time>${ym(c[0])}</time><span>${esc(word(c[3] || c[2]))}<small>${esc(c[2])}（${ym(c[1])}まで）</small></span></div>`))
      + sec('使ったマルウェア・ソフト', cut(S, 6, (o) => thing(o)), S.length ? `${S.length}種類` : '') + sec('突いた脆弱性', cut(V, 5, (o) => thing(o))) + src(ext) };
  }

  function item(n) {
    const L = near[n.id].map((i) => N[i]), by = tally(L, (g) => land(g));
    return { title: n.name, html: head(n.name, n.t === 'c' ? `${product(n)}${n.date ? `。${jd(n.date)}に悪用の確認済み一覧へ追加${n.ransom ? '。身代金型の攻撃でも使用' : ''}` : ''}` : esc(n.kind))
      + sec(n.t === 'c' ? '突いた集団' : '使った集団', groupList(L).map(groupRow).join(''), `${L.length}集団。${by.map(([k, v]) => `${esc(k)} ${v}`).join('、')}`) + (n.t === 'c' ? src([out(`https://nvd.nist.gov/vuln/detail/${encodeURIComponent(n.name)}`, 'NVD（英語）')]) : '') };
  }

  const about = () => `<p>集団とマルウェアのつながりは MITRE ATT&CK、2024年までの事件は EuRepoC、2025年以降の事件と詳しい説明は各国当局、企業の発表、報道から作っています。国の名前は、どこかの政府か調査会社がそう名指ししている、という意味です。事件の数は、公表されて記録に載ったものを数えています。地図の陸地は Natural Earth のデータ（パブリックドメイン）を、world-atlas（ISC ライセンス）から切り出しました。</p>`
    + I.sources.map((s) => `<p>${s.url ? out(s.url, s.name) : esc(s.name)}：${esc(word(s.use).replaceAll('弱点', '脆弱性'))}${s.terms ? `。${esc(s.terms)}` : ''}</p>`).join('') + `<p>最後に確かめた日：脆弱性 ${jd(I.checked.kev || I.updated)}、集団 ${jd(I.checked.attack || I.updated)}（ATT&CK ${esc(I.attack_version)}）</p>`;

  const show = (r) => (r.node ? (N[r.node].t === 'g' ? group(N[r.node]) : item(N[r.node])) : r.event ? event(M.event[r.event]) : r.to ? target('to', r.to) : r.at ? target('at', r.at) : r.f ? events(r.f) : LANDS[r.view] ? land_(r.view) : VIEW[r.view]());
  return { show, about, ops, nav: Object.entries(VIEWS) };
}
