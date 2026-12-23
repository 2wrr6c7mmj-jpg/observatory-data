// 地図の画面の操作：前後の発射・月ごとの一覧・2 本指・発射の 1 行
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { routeText, neighbors, byMonth, twoFinger } from '../../nksite/js/mapui.mjs';

const read = (p) => readFileSync(new URL('../../nksite/' + p, import.meta.url), 'utf8');
const evs = [{ event: 'c', date: '2026-12-10' }, { event: 'b', date: '2026-12-01' }, { event: 'a', date: '2026-10-29' }];

test('前の発射は古い方、次の発射は新しい方。端では無い', () => {
  assert.equal(neighbors(evs, 'b').older.event, 'a'); assert.equal(neighbors(evs, 'b').newer.event, 'c');
  assert.equal(neighbors(evs, 'c').newer, null); assert.equal(neighbors(evs, 'a').older, null);
  assert.deepEqual(neighbors(evs, 'z'), { older: null, newer: null });
  assert.deepEqual(neighbors([], undefined), { older: null, newer: null });
});

test('一覧は月ごとに区切る。後ろを省いても、月の数は全部で数える', () => {
  assert.deepEqual(byMonth(evs).map((m) => [m.label, m.n, m.events.length]), [['2026年12月', 2, 2], ['2026年10月', 1, 1]]);
  assert.deepEqual(byMonth(evs.slice(0, 1), evs).map((m) => [m.label, m.n, m.events.length]), [['2026年12月', 2, 1]]);
});

test('発射の 1 行：分からない所は書かず、推定の距離には印を付ける', () => {
  const l = { bearing_deg: { v: 46 }, range_km: { v: 250, basis: 'cns' } };
  assert.equal(routeText(l, '元山'), '元山から北東へ 250 km');
  assert.equal(routeText({ ...l, range_km: { v: 1250, basis: 'provisional' } }, '元山'), '元山から北東へ 1,250 km（推定）');
  assert.equal(routeText({ impact: { area_text: '黄海' } }, '定州'), '定州から黄海へ');
  assert.equal(routeText({ impact: { area_text: '我が国の排他的経済水域(EEZ)外' } }, '定州'), '定州から発射');
  assert.equal(routeText({ range_km: { v: 130, basis: 'jcs' }, impact: { area_text: 'いずれも黄海' } }, '東林'), '東林から黄海へ 130 km');
  assert.equal(routeText({}, ''), '発射地は不明');
  assert.equal(routeText({ range_km: { v: 80, basis: 'cns' } }, ''), '発射地は不明。80 km');
});

test('2 本指：中心の動き・拡大の比・回す角（180 度をまたいでも小さい角）', () => {
  const r = twoFinger({ mx: 10, my: 20, d: 100, a: Math.PI - 0.01 }, { mx: 15, my: 12, d: 150, a: -Math.PI + 0.01 });
  assert.deepEqual([r.dx, r.dy, r.k], [5, -8, 1.5]); assert.ok(Math.abs(r.da) < 2);
});

test('スマホ：1 本指はページを送り、2 本指で地図を動かす。パソコンとタブレットは 1 本指のまま', () => {
  const css = read('css/nk.css'), i = css.indexOf('@media (max-width: 760px)');
  assert.match(css.slice(0, i), /\.stage canvas \{[^}]*touch-action: none/);
  assert.match(css.slice(i), /\.stage canvas \{ touch-action: pan-y; \}/);
  assert.match(css.slice(i), /\.quick select \{[^}]*font-size: 16px/);
});

test('ミサイルの画面：1 列になる幅は、画面と見た目で同じにする。射程の無いミサイルも一覧に載せる', () => {
  const css = read('css/nk.css'), app = read('js/app.mjs');
  const w = app.match(/const ONECOL = matchMedia\('\(max-width: (\d+)px\)'\)/)[1];
  const i = css.indexOf(`@media (max-width: ${w}px)`), block = css.slice(i, css.indexOf('@media', i + 10));
  assert.ok(i > 0 && block.includes('.v-specs { grid-template-columns: minmax(0, 1fr); }') && block.includes('.s-pick'));
  assert.ok(app.includes('const rest = all.filter((x) => !rows.some((r) => r.x === x));') && app.includes('<ol class="ranges rest">'));
});
