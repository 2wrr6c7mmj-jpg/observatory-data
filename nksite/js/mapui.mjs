// 地図の画面の操作に使う計算（画面に依らない純粋な計算）
import { v } from './data.mjs';
import { dirName } from './geo.mjs';

// 選んだ発射の 1 行：どこから、どちらへ、どれだけ飛んだか。分からない所は書かない
export function routeText(l, site) {
  const from = site ? `${site}から` : '発射地は不明。';
  const brg = v(l.bearing_deg), km = v(l.range_km), area = l.impact?.area_text;
  const dir = brg != null ? `${dirName(brg)}へ` : l.direction_text ? `${l.direction_text}へ` : '';
  const far = km != null ? `${Math.round(km).toLocaleString('ja-JP')} km${l.range_km.basis === 'provisional' ? '（推定）' : ''}` : '';
  // 方向が分からなければ、落ちた海域を書く
  const to = dir || (area && !/EEZ|排他的経済水域/.test(area) ? `${area.replace(/^いずれも/, '')}へ` : '');
  if (to || far) return from + [to, far].filter(Boolean).join(' ');
  return site ? `${site}から発射` : '発射地は不明';
}

// 新しい順に並んだ回 evs の中で、今の回 cur の 1 つ前（古い方）と 1 つ次（新しい方）。無ければ null
export function neighbors(evs, cur) {
  const i = evs.findIndex((e) => e.event === cur);
  if (i < 0) return { older: null, newer: null };
  return { older: evs[i + 1] ?? null, newer: evs[i - 1] ?? null };
}

// 新しい順の回を月ごとに区切る。n は、その月の回の数（後ろを省いて並べる時も、全部の数を渡す）
export function byMonth(evs, all = evs) {
  const count = {}; for (const e of all) { const k = e.date.slice(0, 7); count[k] = (count[k] || 0) + 1; }
  const out = [];
  for (const e of evs) {
    const k = e.date.slice(0, 7);
    if (out[out.length - 1]?.key !== k) out.push({ key: k, label: `${+k.slice(0, 4)}年${+k.slice(5)}月`, n: count[k], events: [] });
    out[out.length - 1].events.push(e);
  }
  return out;
}

// 2 本の指の前後の位置（中心 mx・my、間 d、傾き a）から、動かす量・拡大の比・回す角
export function twoFinger(o, s) {
  let da = (s.a - o.a) * 180 / Math.PI;
  if (da > 180) da -= 360; if (da < -180) da += 360;
  return { dx: s.mx - o.mx, dy: s.my - o.my, k: s.d / o.d, da };
}
