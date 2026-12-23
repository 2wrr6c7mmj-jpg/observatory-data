import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { parseHash } from '../../nksite/js/route.mjs';

const read = (p) => readFileSync(new URL('../../nksite/' + p, import.meta.url), 'utf8');
const html = read('index.html');
const app = read('js/app.mjs');
const all = [html, app, read('js/charts.mjs'), read('js/habits.mjs'), read('js/data.mjs'), read('js/stats.mjs'), read('js/route.mjs'),
  read('js/sun.mjs'), read('js/rhythm.mjs'), read('js/shift.mjs'), read('js/findings.mjs'), read('js/where.mjs'), read('js/signs.mjs'), read('js/summary.mjs')].join('\n');

test('古い #check は地図へ送る', () => {
  assert.deepEqual(parseHash('#check'), { view: 'map', redirect: '#map' });
  assert.deepEqual(parseHash('#trends'), { view: 'trends' });
  assert.deepEqual(parseHash('#specs=kn-25'), { view: 'specs', spec: 'kn-25' });
  assert.deepEqual(parseHash('#launch=2026-12-10-a-1'), { view: 'map', launch: '2026-12-10-a-1' });
  assert.deepEqual(parseHash(''), { view: 'map' });
});

test('照合の画面と切り替えの項目は無い', () => {
  assert.ok(!html.includes('#check') && !html.includes('v-check') && !html.includes('照合'));
  assert.ok(!app.includes('#check') && !app.includes('crosscheck') && !app.includes('CROSSCHECK'));
  assert.equal((html.match(/data-view="/g) || []).length, 3);
});

test('「見積もり」は画面に無く、「傾向と分析」にそろえる', () => {
  assert.ok(!all.includes('見積もり'));
  assert.match(html, /<a href="#trends" data-view="trends">傾向と分析<\/a>/);
  assert.match(html, /aria-label="傾向と分析"/);
  assert.match(html, /<meta name="description" content="[^"]*分析/);
  assert.ok(app.includes('次の発射の予想'));
});

test('出典は閉じた details に入れる', () => {
  assert.match(html, /<footer[^>]*>[\s\S]*<details class="srcbox"><summary>出典<\/summary>[\s\S]*<\/details>\s*<\/footer>/);
  assert.ok(!/<details[^>]*\sopen/.test(html));
  assert.ok(app.includes('<details class="srcbox"><summary>出典と確度</summary>'));
  assert.ok(app.includes('<details class="srcbox"><summary>出典</summary>'));
  // 画像の下には作者と利用条件を出さない
  assert.ok(!/<figcaption>[^`]*license/.test(app));
});

test('絞り込みは地図の上から開け、年の札・中身の 1 行・解除がある', () => {
  const i = html.indexOf('class="fpanel"'), j = html.indexOf('class="stage"');
  assert.ok(i > 0 && i < j, '絞り込みは地図より前に置く');
  for (const id of ['filter-toggle', 'f-sum', 'f-clear', 'f-years', 'f-y0', 'f-y1', 'f-missile', 'f-site', 'f-outcome']) assert.ok(html.includes(`id="${id}"`), id);
  const css = read('css/nk.css');
  const mob = css.slice(css.indexOf('@media (max-width: 760px)'));
  assert.match(mob, /\.fpanel \{ order: 0;/);
  assert.match(mob, /\.chips-f button, \.seg button, \.filters \.est \{ min-height: 44px;/);
  assert.match(mob, /\.filters select \{ height: 48px;/);
});

test('傾向と分析は、結論の 6 行だけを出し、図・表・数え方はその下に畳む', () => {
  const t = app.slice(app.indexOf('function renderTrends'), app.indexOf('// ---- 諸元'));
  const at = ['next', 'when', 'where', 'what', 'salvo', 'events'].map((k) => t.indexOf(`row('${k}',`));
  assert.ok(at.every((p) => p > 0), String(at));
  assert.deepEqual([...at].sort((a, b) => a - b), at);
  // 節はどれも行の中にある（行の外に出るのは、数える範囲の 1 行だけ）
  const rows = t.slice(at[0], t.indexOf("].join('')}</div>${filtered"));
  for (const k of ['NEXT LAUNCH //', 'WATCH //', 'NOW //', 'SUNRISE //', 'HOUR //', 'WEEKDAY //', 'MONTH //', 'SITES //', 'TYPES //', 'YEARS //', 'SALVO //', 'signsHtml()']) assert.ok(rows.includes(k), k);
  // 初めは閉じている。描き直しても、開いた行は開いたまま
  assert.ok(t.includes("open.has(key) ? ' open' : ''") && t.includes('renderTrends.open ??= new Set()'));
});

test('画面の文に保身の言い回しと裏方の名前を書かない', () => {
  for (const w of ['とは限りません', 'とは限らない', 'ではありません', '保証', 'GitHub Pages', 'リポジトリ', 'observatory-data']) assert.ok(!html.includes(w), w);
});

test('傾向と分析の数は絞り込みを当てて数える（trendsData に S.f を渡す）', () => {
  const t = app.slice(app.indexOf('function renderTrends'), app.indexOf('// ---- 諸元'));
  assert.ok(t.includes('trendsData(S.L, S.E, S.f, TODAY, S.missiles)'));
  for (const fn of ['hourStats(', 'siteHabits(', 'salvoGaps(', 'shotsPerEvent(', 'weekdayCounts(', 'eventsFor(',
    'sunOffset(', 'daypartCounts(', 'sunriseBins(', 'clusters(', 'nowAndBefore(', 'yearRows(', 'statedShots(', 'placeShift(', 'classPlaces(', 'typeYears(', 'bigSalvos(']) assert.ok(!t.includes(fn), fn);
  assert.ok(!/minEvents:\s*\d/.test(t), '閾値は SITE_MIN_EVENTS だけで決める');
  assert.ok(t.includes('<th>最後に使った日</th>') && !t.includes('<th>最近</th>'));
});

test('スマホの絞り込み：欄の下に「地図を見る」、表の横送りの添え書きは送れる幅のときだけ', () => {
  const i = html.indexOf('id="f-est"'), j = html.indexOf('id="f-go"'), k = html.indexOf('</form>');
  assert.ok(i > 0 && i < j && j < k);
  assert.match(html, /id="f-go"[^>]*>地図を見る</);
  assert.ok(app.includes('<span class="t-scrollhint" hidden>'));
  assert.ok(app.includes('ts.scrollWidth <= ts.clientWidth'));
});

test('上の帯にほかの 3 サイトへのリンクがある', () => {
  const head = html.slice(html.indexOf('<header'), html.indexOf('</header>'));
  for (const u of ['https://notam-watch.pages.dev/', 'https://observatory-watch.pages.dev/', 'https://eastasia-forces.pages.dev/']) {
    assert.match(head, new RegExp(`<a href="${u.replace(/[.\/]/g, '\\$&')}" target="_blank" rel="noopener"`), u);
  }
});

test('所見と新しい節に、評価の語と保身の言い回しを書かない', () => {
  const t = app.slice(app.indexOf('function renderTrends'), app.indexOf('// ---- 諸元')) + read('js/findings.mjs');
  for (const w of ['狙い', 'とみられる', '可能性', '注意', 'とは限ら', 'おそらく']) assert.ok(!t.includes(w), w);
  assert.ok(t.includes('年ごとに見る') && t.includes('日の出') && t.includes('日没'));
});

// ---- ここから下は計画の試験に足した分 ----
test('新しい表は、発射地の表の仕掛け（行を押して絞る・横送りの添え書き）より前に同じ class を置かない', () => {
  const t = app.slice(app.indexOf('function renderTrends'), app.indexOf('// ---- 諸元'));
  const sites = t.indexOf('SITES //');
  for (const c of ['class="habits"', 'class="tscroll"']) {
    assert.equal(t.split(c).length - 1, 1, c);
    assert.ok(t.indexOf(c) > sites, c);
  }
  assert.ok(t.includes('<table class="cmp"') && t.includes('<details class="yearbox"><summary>年ごとに見る</summary>'));
});

test('NOW と SUNRISE の見た目：今の分は棒の左端から重ね、狭い幅では 1 列にし、スマホでは表の余白を詰める', () => {
  const css = read('css/nk.css');
  assert.match(css, /\.hbars \.b\.now i \{ position: absolute; left: 0;[^}]*width: calc\(100% \* var\(--p\)\);[^}]*background: var\(--pink\);/);
  const mid = css.slice(css.indexOf('@media (max-width: 1180px)'), css.indexOf('@media (max-width: 1300px)'));
  assert.match(mid, /\.t-top \{ grid-template-columns: minmax\(0, 1fr\); \}/);
  const mob = css.slice(css.indexOf('@media (max-width: 760px)'));
  assert.match(mob, /table\.cmp th, table\.cmp td \{ padding: 8px 6px; \}/);
  assert.match(mob, /\.yearbox summary \{ min-height: 44px; \}/);
  // 日の出の行は札の字で示し、棒の差し色は今の分だけに使う
  assert.match(css, /\.t-sun \.hbars li\.hot \.b:not\(\.now\) \{ background: var\(--cyan\);/);
  assert.match(css, /\.hbars li \.b\.now \{ position: relative; opacity: 1;/);
  assert.ok(css.indexOf('.hbars li .b.now {') > css.indexOf('.hbars li.hot .b {'), '今の分を重ねる棒の地は、差し色の行の決まりより後に書く');
});

test('0 回の範囲では、曜日の行も「数える範囲に発射が無い。」と書く', () => {
  const t = app.slice(app.indexOf('function renderTrends'), app.indexOf('// ---- 諸元'));
  const week = t.slice(t.indexOf('WEEKDAY //'), t.indexOf('MONTH //'));
  assert.match(week, /<p class="lead">\$\{EV\.length \? `[^`]*最多は[^`]*` : esc\(fewLine\(0\)\)\}<\/p>/);
});

test('SUNRISE の注：期間で絞っているときは、どの行が絞り込みに追わないかを行の書き出しで示す', () => {
  const t = app.slice(app.indexOf('function renderTrends'), app.indexOf('// ---- 諸元'));
  const sun = t.slice(t.indexOf('SUNRISE //'), t.indexOf('HOUR //'));
  assert.ok(sun.includes('periodOn ? `「直近 ${NOW_MONTHS} か月は…」の行は期間の絞り込みを当てない。` : \'\''));
  assert.ok(!t.includes('上の 1 行'), '「上の 1 行」は、すぐ上の今日の日の出の行と取り違える');
});

test('年ごとの表：時刻の分かる回が無い年の印は、画面と見た目の両方にある', () => {
  const css = read('css/nk.css');
  assert.ok(app.includes(' class="nt"') && css.includes('table.cmp.years tr.nt td:nth-child(n+4)'));
  assert.ok(app.includes(' class="zero"') && css.includes('table.cmp.years tr.zero td'));
});

// ---- ここから下は審査の後の直しで足した分 ----
test('NOW と SUNRISE の頭の文は、母数の名（時刻の分かる）を渡して組み、表の小さい字も同じ名にする', () => {
  const t = app.slice(app.indexOf('function renderTrends'), app.indexOf('// ---- 諸元'));
  const calls = t.match(/compareLine\(\{[^;]*\}\);/g) || [];
  assert.equal(calls.length, 2);
  for (const c of calls) assert.ok(c.includes('scope: TIMED'), c.slice(0, 60));
  assert.ok(app.includes("const TIMED = '時刻の分かる';"));
  assert.ok(t.includes('<small>${TIMED}回 ${r.parts.n}</small>') && t.includes('<th scope="col">${TIMED}回</th>'));
  assert.ok(!t.includes('時刻の分かる回'), '名は 1 か所の定数から作る');
});

test('朝・昼・夜の欄と束の行は、文を findings で組み、画面は印を付けるだけにする', () => {
  const t = app.slice(app.indexOf('function renderTrends'), app.indexOf('// ---- 諸元'));
  assert.ok(t.includes('partText(') && t.includes('bundleText(T.clusters)'));
  assert.ok(!t.includes('/${p.n}') && !t.includes('cl.max') && !t.includes('toFixed('), '文の組み立てを画面に残さない');
  assert.ok(t.includes('7 日以内に続いた発射日は無い'));
});

test('NOW の注：座標の無い回も朝・昼・夜に数えないことと、発の数え方を言い切る', () => {
  const t = app.slice(app.indexOf('function renderTrends'), app.indexOf('// ---- 諸元'));
  const now = t.slice(t.indexOf('NOW //'), t.indexOf('SUNRISE //'));
  assert.ok(now.includes('回の 1 発目の時刻で数え、時刻の記載が無い回・推定の時刻の回・発射地の座標が無い回は朝・昼・夜に数えない。'));
  assert.ok(now.includes('発の数は、発ごとの記録がある発だけで、記録の無い回の発は入らない。'));
  assert.ok(now.includes('期間の絞り込みは当てない。'));
});

test('棒の今の分は、色だけでなく数字でも読める（値の後ろに差し色の小さい数字）', () => {
  const css = read('css/nk.css');
  assert.match(css, /\.hbars \.nw \{[^}]*font-size: 11px;[^}]*color: var\(--pink2\);/);
  // 数字 2 つ分の場所を棒の右に空ける（日の出からの差の棒だけ。行ごとに棒の縮尺を変えない）
  assert.match(css, /\.t-sun \.hbars \.b \{ width: calc\(\(100% - 64px\) \* var\(--w\)\); \}/);
  const t = app.slice(app.indexOf('function renderTrends'), app.indexOf('// ---- 諸元'));
  const sun = t.slice(t.indexOf('SUNRISE //'), t.indexOf('HOUR //'));
  assert.ok(sun.includes('棒の差し色と、値の後ろの差し色の数字は、直近 ${NOW_MONTHS} か月の分。'));
});

// ---- どこから何を撃つか（癖 2） ----
test('発射地のまとまり：読めなければ空で進み、絞り込みと表は同じ数え方にする', () => {
  assert.ok(app.includes("getJson(BASE + 'places.json').catch(() => null)"));
  assert.ok(app.includes('site: resolvePlace(S.places, f.site)'), '地点の鍵は、そのまとまりとして開く');
  assert.ok(!/sc\[l\.site\.key\]/.test(app), '発射地の選択もまとまりで数える');
});

test('出典の欄：日の出・日没は計算値で、弾種の防衛省の表への URL がある', () => {
  const foot = html.slice(html.indexOf('<footer'));
  assert.ok(foot.includes('https://www.mod.go.jp/j/surround/pdf/dprk_bm_a.pdf'));
  assert.match(foot, /日の出・日没は、[^。]*計算値。/);
});

test('スマホの発射地の表：欄の名を data-l から出して札にする', () => {
  const css = read('css/nk.css'), mob = css.slice(css.indexOf('@media (max-width: 760px)'));
  assert.match(mob, /table\.habits tbody td::before \{ content: attr\(data-l\);/);
  assert.ok(app.includes('<td data-l="${label}">'));
});

test('区分の色は、積み棒に出る全部の区分にある', async () => {
  const { CLASSES } = await import('../../nksite/js/where.mjs');
  const css = read('css/nk.css');
  for (const c of CLASSES) assert.ok(css.includes(`.c-${c.key} {`), c.key);
});

test('一部だけ期間に入る年は、棒の行と表の行の両方に始まりの日を付ける', () => {
  assert.ok(app.includes('sub: partDay(y)') && app.includes('<small>${partDay(y)}</small>'));
});

test('0 の時の文は「無い」の形にする', () => {
  assert.ok(!/がない[。<]/.test(app + read('js/findings.mjs')));
});

test('出来事との突き合わせ：読めなければ節と欄を出さず、WATCH の演習の行だけに数を添える', () => {
  assert.ok(app.includes("getJson(BASE + 'signs2.json').catch(() => null)"));
  assert.ok(app.includes("if (!doc) return '';") && app.includes('S.signs ? eventsBefore('));
  const w = app.slice(app.indexOf('const WATCH = ['), app.indexOf('// 見るものの 1 行'));
  assert.equal((w.match(/sign:/g) || []).length, 1);
  const t = app.slice(app.indexOf('function signRow'), app.indexOf('const WATCH = ['));
  assert.ok(t.includes('BEFORE // 発射の前後にあった出来事'));
  for (const x of ['反発', '対抗', '牽制', '狙い', 'とみられる', '可能性', 'とは限', '前触れ']) assert.ok(!(t + read('js/signs.mjs')).includes(x), x);
});
