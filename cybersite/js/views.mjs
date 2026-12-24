// 画面の文と一覧（HTML の文字列）。返り値の main は図で強く、lit は図で光らせる点。lit が null なら全部。
import { AIM, COUNTRY, SIDES, VIEWS, alike, bundle, counts, esc, japanEvents, jd, md, next, safeUrl, ym } from './model.mjs';

export function views(D, C, I, M) {
  const { nodes: N, near } = M, NOW = +I.updated.slice(0, 4);
  const mark = (n) => (n.t === 'g' ? `<i class="d" style="--c:var(--${SIDES.includes(n.cc) ? n.cc : 'o'})"></i>` : n.t === 'c' ? '<i class="d v"></i>' : `<i class="d s${n.virus ? '' : ' pub'}"></i>`);
  const row = (id, right = '', sub = '', bar = 0) => `<button type="button" class="row" data-id="${id}"><b>${mark(N[id])}${esc(N[id].name)}</b><span class="n">${right}</span>${sub ? `<small>${sub}</small>` : ''}${bar ? `<u style="width:${bar}%"></u>` : ''}</button>`;
  const tag = (id, quiet) => `<button type="button" data-id="${id}"${quiet ? ' class="q"' : ''}>${mark(N[id])}${esc(N[id].name)}</button>`;
  const head = (t, s) => `<div class="top"><div><h2 tabindex="-1">${esc(t)}</h2><p>${s}</p></div><button type="button" data-back hidden>戻る</button></div>`;
  const link = (u, t) => (safeUrl(u) ? `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(t)}</a>` : '');
  const more = (n, inner) => (n ? `<details><summary>ほか${n}件</summary>${inner}</details>` : '');
  const product = (n) => esc(n.product || '悪用の確認済み一覧に無い弱点');
  const who = (n) => (n.cc ? `${esc(COUNTRY[n.cc] || n.cc)}とされる集団` : '国の名指しなし');
  const event = (e, g) => `<div class="ev"><time>${ym(e[0])}</time><div>${e[9] ? `<b>${esc(e[9])}</b>` : esc([e[1], e[2]].filter(Boolean).join('の') || '標的は不明')}${e[10] ? `<p>${esc(e[10])}。</p>` : ''}<small><span>${esc(e[3])}</span>${g ? `<button type="button" data-id="${g.id}">${esc(g.name)}</button>` : ''}${link(e[4], e[7] || '出典')}${e[8] ? `<em>${esc(e[8])}</em>` : ''}</small></div></div>`;

  const years = (p) => {
    const R = Object.fromEntries(p.R), E = Object.fromEntries(p.I), ys = [...p.R, ...p.I].map((a) => a[0]), seen = [...p.I.map((a) => a[0]), ...p.c.map((c) => +c[0].slice(0, 4))]; if (p.s) ys.push(p.s); if (!ys.length) return '';
    const a = Math.min(...ys, 2020), Y = Array.from({ length: NOW - a + 1 }, (_, i) => a + i), me = Math.max(1, ...p.I.map((i) => i[1])), mr = Math.max(1, ...p.R.map((i) => i[1]));
    const late = Y.some((y) => y > 2024 && E[y]);
    return `<h3>活動の歴史<span>${p.s && !seen.some((y) => y < p.s) ? `${p.s}年から` : ''}</span></h3><div class="yr" role="img" aria-label="${Y.filter((y) => E[y] || R[y]).map((y) => `${y}年 事件${E[y] || 0} 報告${R[y] || 0}`).join('、')}">${Y.map((y) => `<div>${!p.k && y > 2024 && !E[y] ? '<s class="na"></s>' : `<s style="height:${(E[y] || 0) / me * 46}px"></s>`}<s style="height:${(R[y] || 0) / mr * 28}px"></s><em class="n">${y === a || (y % 5 === 0 && y - a > 2) ? y : ''}</em></div>`).join('')}</div>`
      + `<div class="lg"><span><i></i>始まった事件（最大 ${p.I.length ? me : 0}）</span><span><i class="rep"></i>出た報告（最大 ${p.R.length ? mr : 0}）</span>${p.k ? (late ? '' : '<span>2025年以降の事件は見つかっていない</span>') : '<span><i class="na"></i>事件は未収集</span>'}</div>`;
  };
  const events = (list) => {
    if (!list.length) return '';
    const fresh = list.filter((e) => e[7] || e[9]), pick = [...fresh, ...list.filter((e) => !fresh.includes(e)).sort((a, b) => b[5] - a[5]).slice(0, 6)], rest = list.filter((e) => !pick.includes(e));
    return `<h3>関わったとされる事件<span>${rest.length ? (fresh.length ? '最近の分、被害先の名前が分かる分、影響の大きい6件' : '影響の大きい6件') : ''}</span></h3>${list.filter((e) => pick.includes(e)).map((e) => event(e)).join('')}${more(rest.length, rest.map((e) => event(e)).join(''))}`;
  };

  const set = (title, sub, list, extra = '') => {
    const main = new Set(list.map((g) => g.id)), T = counts(M, list, 's'), V = counts(M, list, 'c').slice(0, 6), lit = new Set(main), aims = {};
    for (const [o, n] of [...T, ...counts(M, list, 'c')]) if (n > 1 && N[o].x != null) lit.add(o);
    for (const g of list) for (const a of g.p.a) aims[a] = (aims[a] || 0) + 1;
    const shared = T.filter((t) => t[1] > 1).slice(0, 8);
    return { main, lit, html: head(title, sub) + `<dl><dt>意図</dt><dd>${Object.entries(aims).sort((a, b) => b[1] - a[1]).map(([a, v]) => `${AIM[a]} ${v}`).join('、')}</dd></dl>${extra}`
      + (shared.length ? `<h3>よく使う道具<span>使った集団の数</span></h3>${shared.map(([o, n]) => row(o, n, esc(N[o].kind), n / shared[0][1] * 100)).join('')}` : '')
      + (V.length ? `<h3>突いた弱点</h3>${V.map(([o, n]) => row(o, n > 1 ? `${n}集団` : '', product(N[o]))).join('')}` : '')
      + `<h3>集団<span class="n">${list.length}</span></h3><div class="tags">${list.map((g) => tag(g.id)).join('')}</div>` };
  };
  const country = (c, note = '') => { const L = M.groups.filter((g) => g.cc === c); return set(`${COUNTRY[c]}とされる集団`, `${L.length}集団。${note}`, L); };
  const rank = (t, title, sub) => {
    const L = M.dots.filter((n) => n.t === t).sort((a, b) => near[b.id].length - near[a.id].length).slice(0, 12), max = L.length ? near[L[0].id].length : 1;
    const main = new Set(L.map((n) => n.id));
    return { main, lit: new Set([...main, ...L.flatMap((n) => near[n.id])]), html: head(title, sub) + L.map((n) => row(n.id, near[n.id].length, t === 'c' ? product(n) : esc(n.kind), near[n.id].length / max * 100)).join('') };
  };

  const VIEW = {
    jp() {
      const L = M.groups.filter((g) => g.jp), cn = L.filter((g) => g.cc === 'CN').length, E = japanEvents(M), named = E.filter(([e]) => e[9]), other = E.filter(([e]) => !e[9]), f = (l) => l.map(([e, g]) => event(e, g)).join('');
      return set('日本が標的の集団', `${L.length}集団のうち${cn}が中国とされる集団です。`, L, `<h3>名前が公表された被害と標的<span class="n">${named.length}</span></h3>${f(named)}<h3>名前が伏せられている記録<span class="n">${other.length}</span></h3>${f(other.slice(0, 6))}${more(other.length - 6, f(other.slice(6)))}`);
    },
    new() {
      const at = Object.fromEntries(M.dots.filter((n) => n.t === 'c').map((n) => [n.name, n.id])), byName = Object.fromEntries(M.groups.map((g) => [g.name, g.id]));
      const main = new Set([...C.cves.map((k) => at[k[0]]), ...C.groups.map((g) => byName[g[1]]), ...C.events.map((e) => byName[e[1]])].filter(Boolean));
      const cve = (o) => {
        const known = o.list.filter((k) => at[k[0]]), ids = o.list.filter((k) => !at[k[0]]).map((k) => esc(k[0]));
        return `<div class="row"><b><i class="d v"></i>${esc(o.name)}</b><span class="n">${md(o.day)}</span><small>${[o.list.length > 1 ? `${o.list.length}件` : '', o.list.some((k) => k[4]) ? '身代金型の攻撃で使用' : '', ids.slice(0, 3).join('、') + (ids.length > 3 ? ` ほか${ids.length - 3}` : '')].filter(Boolean).join('。')}</small></div>`
          + (known.length ? `<div class="tags">${known.map((k) => tag(at[k[0]])).join('')}</div>` : '');
      }, V = bundle(C.cves), first = V.slice(0, 12), rest = V.slice(12);
      const top = Math.max(1, ...D.m.map((m) => m[1])), last = String(I.kev_version).split('.').map(Number);
      return { main, lit: main.size ? new Set([...main, ...[...main].flatMap((i) => near[i].filter((o) => N[o].x != null))]) : null, html: head('新着', `直近30日（${md(next(C.since))}から${md(C.until)}）に加わったものです。`)
        + (C.events.length ? `<h3>事件<span class="n">${C.events.length}</span></h3>${C.events.toReversed().map((e) => event([e[2], e[3], e[4], e[5], e[6], 0, 0, e[7]], N[byName[e[1]]])).join('')}` : '')
        + (C.groups.length ? `<h3>集団<span class="n">${C.groups.length}</span></h3><div class="tags">${C.groups.map((g) => (byName[g[1]] ? tag(byName[g[1]]) : '')).join('')}</div>` : '')
        + `<h3>悪用が確認された弱点<span class="n">${C.cves.length}</span></h3>${C.cves.length ? first.map(cve).join('') + more(rest.reduce((a, o) => a + o.list.length, 0), rest.map(cve).join('')) : '<p>この30日の追加はありません。</p>'}`
        + `<h3>月ごとの追加<span>${last.length === 3 && !last.some(Number.isNaN) ? `${last[1]}月は${last[2]}日まで` : ''}</span></h3><div class="mon n">${D.m.map(([m, v]) => `<div>${v}<s style="height:${v / top * 70}%"></s><em>${+m.slice(5)}</em></div>`).join('')}</div><p>累計 ${D.kt.toLocaleString('ja-JP')} 件。</p>` };
    },
    CN: () => country('CN', '同じウイルスを使い回すつながりが濃く出ます。'), RU: () => country('RU'), KP: () => country('KP'), IR: () => country('IR'),
    US: () => country('US', '米国との結びつきは、どれも調査会社、研究機関、報道の評価です。'),
    unit() {
      const id = Object.fromEntries(M.groups.map((g) => [g.name, g.id])), L = D.n || [], main = new Set(L.flatMap((u) => u[6].map((g) => id[g])).filter(Boolean));
      const one = ([, name, kind, role, by, src, groups, claims]) => `<div class="unit"><b>${esc(name)}</b><span>${esc(kind)}</span><p>${esc(role)}。</p><small><span>${esc(by)}</span>${src.map((s) => link(s[1], s[0])).join('')}</small>`
        + (groups.length ? `<div class="tags">${groups.filter((g) => id[g]).map((g) => tag(id[g])).join('')}</div>` : '')
        + claims.map((c) => `<div class="ev"><time>${ym(c[0])}</time><div>${esc(c[1])}<small><span>${esc(c[2])}</span>${link(c[3], '出典')}</small></div></div>`).join('') + '</div>';
      return { main, lit: main.size ? new Set([...main, ...[...main].flatMap((i) => near[i].filter((o) => N[o].x != null))]) : null,
        html: head('各国の部隊', '国の組織として知られる部隊と機関。その国の公表か、ほかの国の評価かを、それぞれに書いています。集団の名前は、評価した政府が同じ組織とみているものです。')
          + [...new Set(L.map((u) => u[0]))].map((c) => `<h3>${esc(COUNTRY[c] || c)}</h3>${L.filter((u) => u[0] === c).map(one).join('')}`).join('') };
    },
    tool: () => rank('s', 'よく使われる道具', '数字は使った集団の数です。'),
    vul: () => rank('c', 'よく突かれる弱点', '数字は突いた集団の数です。'),
    all: () => ({ main: new Set(), lit: null, html: head('全体', `${M.groups.length}の集団、${M.tools}の道具、${M.cves}の弱点。円周の線が集団で、長いほど多くの道具と弱点を使っています。中心にあるのは、国をまたいで使われるものです。国の名前を押すと、その国が広がります。`) + '<h3>つながりの多い集団</h3>' + [...M.groups].sort((a, b) => near[b.id].length - near[a.id].length).slice(0, 10).map((g) => row(g.id, near[g.id].length)).join('') }),
  };

  function group(n) {
    const p = n.p, S = near[n.id].filter((o) => N[o].t === 's').sort((a, b) => near[b].length - near[a].length), V = near[n.id].filter((o) => N[o].t === 'c'), K = alike(M, n.id), F = {};
    for (const o of S) (F[N[o].kind] ||= []).push(o);
    const items = p.p ? '<dt>説明</dt><dd>日本語の説明は準備中です。</dd>'
      : `<dt>推定主体</dt><dd>${esc(p.w)}</dd><dt>意図</dt><dd>${[...p.a].map((a) => AIM[a]).join('、') || '記載なし'}</dd>${p.t ? `<dt>標的</dt><dd>${esc(p.t)}</dd>` : ''}`;
    const src = n.ext ? link(`https://attack.mitre.org/groups/${n.ext}/`, 'MITRE ATT&CK で読む（英語）') : link(p.u, '元の報告を読む');
    return head(n.name, `${who(n)}${n.jp ? '。日本が標的になった記録あり' : ''}${n.aka.length ? `<br>別名：${esc(n.aka.join('、'))}` : ''}`)
      + `<dl>${items}<dt>規模</dt><dd>${p.r ? `${esc(p.r)}。` : ''}記録は道具 ${S.length}、事件 ${p.e.length}、公開の報告 ${p.n}</dd>${p.d ? `<dt>実績</dt><dd>${esc(p.d)}</dd>` : ''}</dl>` + years(p)
      + (p.o ? `<h3>公式の発表</h3>${p.o.toReversed().map((o) => `<div class="ev"><time>${ym(o[0])}</time><div>${link(o[2], o[1])}</div></div>`).join('')}` : '')
      + (p.b ? `<h3>${n.cc ? `${esc(COUNTRY[n.cc] || n.cc)}と結びつける根拠` : '国についての見方'}</h3>${p.b.map((o) => `<div class="ev full"><div>${link(o[1], o[0])}</div></div>`).join('')}` : '')
      + events(p.e)
      + (p.c.length ? `<h3>名前の付いた作戦</h3>${p.c.map((c) => `<div class="ev"><time>${ym(c[0])}</time><div>${esc(c[3] || c[2])}<small>${esc(c[2])}（${ym(c[1])}まで）</small></div></div>`).join('')}` : '')
      + (K.length ? `<h3>似た集団<span>重なる道具と弱点</span></h3>${K.map((o) => row(o.g.id, '', o.both.slice(0, 4).map((i) => esc(N[i].name)).join('、') + (o.both.length > 4 ? ` ほか${o.both.length - 4}` : ''))).join('')}` : '')
      + (S.length ? `<h3>使った道具<span>${S.length}。灰色はこの集団だけ</span></h3>${Object.entries(F).sort((a, b) => b[1].length - a[1].length).map(([f, l]) => `<div class="fam"><span>${esc(f)}</span><div class="tags">${l.map((o) => tag(o, near[o].length === 1)).join('')}</div></div>`).join('')}` : '')
      + (V.length ? `<h3>突いた弱点<span class="n">${V.length}</span></h3>${V.map((o) => row(o, '', product(N[o]))).join('')}` : '')
      + `<p style="margin-top:16px">${src}</p>`;
  }
  function thing(n) {
    const L = near[n.id].map((i) => N[i]).sort((a, b) => (a.cc || '~').localeCompare(b.cc || '~') || a.name.localeCompare(b.name)), by = {};
    for (const g of L) { const k = g.cc ? COUNTRY[g.cc] || g.cc : '国の名指しなし'; by[k] = (by[k] || 0) + 1; }
    return head(n.name, n.t === 'c' ? `${product(n)}${n.date ? `<br>${jd(n.date)}に悪用の確認済み一覧へ追加${n.ransom ? '。身代金型の攻撃でも使用' : ''}` : ''}` : esc(n.kind))
      + `<h3>${n.t === 'c' ? '突いた' : '使った'}集団<span class="n">${L.length}</span></h3><p>${Object.entries(by).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${esc(k)} ${v}`).join('、')}</p><div class="tags">${L.map((g) => tag(g.id)).join('')}</div>`
      + (n.t === 'c' ? `<p style="margin-top:16px">${link(`https://nvd.nist.gov/vuln/detail/${n.name}`, '米国の脆弱性データベースで読む（英語）')}</p>` : '');
  }

  const about = () => {
    const [mitre] = I.sources, when = I.checked || {};
    return `<p>線は、その集団が使ったと公開の報告に書かれた道具と弱点です。国の色は、公開の情報で名指しされた国を表します。推定主体は、評価した組織の名前が無いものは MITRE の説明によります。日本が標的の集団は、MITRE の説明か事件の記録で、標的に日本が入っているものです。規模は、記録された道具・事件・報告の数と、届いた範囲で表します。事件は2024年までが EuRepoC の記録、2025年以降は日本が標的の集団を中心に、各国政府と調査会社の発表から集めました。年は始まった年です。道具は種類だけを載せています。似た集団は、道具や弱点が2つ以上重なる集団を、使う集団の少ないものが重なる順に並べています。</p>`
      + I.sources.map((s) => `<p>${s.url ? link(s.url, s.name) : esc(s.name)}：${esc(s.use)}${s === mitre ? `（v${esc(I.attack_version)}）` : ''}${s === mitre || !s.terms ? '' : `。${esc(s.terms)}`}</p>`).join('')
      + (when.kev ? `<p>弱点は${jd(when.kev)}、集団と道具は${jd(when.attack || when.kev)}に配布元を確認しました。</p>` : '') + `<p lang="en">${esc(mitre.terms)}</p>`;
  };
  return { mark, about, nav: Object.entries(VIEWS).map(([k, t]) => [k, (COUNTRY[k] ? `<i class="d" style="--c:var(--${k})"></i>` : '') + esc(t)]), show: (r) => (r.view ? VIEW[r.view]() : { main: new Set([r.node]), lit: new Set([r.node, ...near[r.node].filter((o) => N[o].x != null)]), html: N[r.node].t === 'g' ? group(N[r.node]) : thing(N[r.node]) }) };
}
