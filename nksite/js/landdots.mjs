// 陸の点の群れの計算（画面に依らない純粋な計算）
import { merc, D2R } from './geo.mjs';

export const SEA = 0, LAND = 1, EDGE = 2;
const CELL = 0.1, LON0 = 104, LAT0 = 17, NX = 620, NY = 440;

// 0.1 度の升目ごとに、海・陸・海岸の近くを分ける。海岸の近くは海岸線の通る升目とその隣
export function landMask(rings) {
  const m = new Uint8Array(NX * NY);
  // 内側：升目の中心の緯度で横に切り、巻き数が 0 でない区間を塗る
  const rows = Array.from({ length: NY }, () => []);
  const edge = new Uint8Array(NX * NY);
  for (const r of rings) {
    const n = r.length / 2;
    for (let i = 0; i < n; i++) {
      const j = (i + 1) % n;
      const x1 = (r[2 * i] - LON0) / CELL, y1 = (r[2 * i + 1] - LAT0) / CELL, x2 = (r[2 * j] - LON0) / CELL, y2 = (r[2 * j + 1] - LAT0) / CELL;
      const ya = Math.min(y1, y2), yb = Math.max(y1, y2);
      for (let k = Math.max(0, Math.ceil(ya - 0.5)); k < NY && k + 0.5 < yb; k++) rows[k].push([x1 + (x2 - x1) * (k + 0.5 - y1) / (y2 - y1), y2 > y1 ? 1 : -1]);
      const steps = Math.max(1, Math.ceil(Math.max(Math.abs(x2 - x1), yb - ya) * 2));
      for (let s = 0; s <= steps; s++) {
        const cx = Math.floor(x1 + (x2 - x1) * s / steps), cy = Math.floor(y1 + (y2 - y1) * s / steps);
        for (let b = Math.max(0, cy - 1); b <= Math.min(NY - 1, cy + 1); b++) for (let a = Math.max(0, cx - 1); a <= Math.min(NX - 1, cx + 1); a++) edge[b * NX + a] = 1;
      }
    }
  }
  for (let k = 0; k < NY; k++) {
    const xs = rows[k].sort((p, q) => p[0] - q[0]);
    let w = 0;
    for (let i = 0; i + 1 < xs.length; i++) {
      w += xs[i][1];
      if (w) for (let a = Math.max(0, Math.ceil(xs[i][0] - 0.5)); a < NX && a + 0.5 < xs[i + 1][0]; a++) m[k * NX + a] = LAND;
    }
  }
  for (let i = 0; i < m.length; i++) if (edge[i]) m[i] = EDGE;
  return m;
}

export function maskAt(mask, lon, lat) {
  const a = Math.floor((lon - LON0) / CELL), b = Math.floor((lat - LAT0) / CELL);
  return a < 0 || b < 0 || a >= NX || b >= NY ? SEA : mask[b * NX + a];
}

// 間隔 stp（度）の格子を少しずつずらした点のうち、海でないものを each(lon, メルカトルの y) に渡す
export function eachLandDot(mask, stp, { la0, la1, lo0, lo1 }, each) {
  // 格子は前から足し算で進める（掛け算にすると、ずらしの端数が食い違う点が出る）
  const lonA = Math.floor(lo0 / stp) * stp;
  for (let lat = Math.floor(la0 / stp) * stp; lat <= la1; lat += stp) {
    const m0 = merc(lat);
    // 行の中のずれ（0.1 度まで）は、メルカトルの y を 2 次までの展開で出す
    const sec = 1 / Math.cos(lat * D2R), k2 = sec * Math.tan(lat * D2R) * D2R / 2;
    for (let lon = lonA; lon <= lo1; lon += stp) {
      const t = lat * 977 + lon * 131, h = t - Math.floor(t), h7 = h * 7;
      const x = lon + h * stp * 0.7, dy = (h7 - Math.floor(h7)) * stp * 0.7;
      if (maskAt(mask, x, lat + dy) !== SEA) each(x, m0 + dy * (sec + dy * k2));
    }
  }
}

// 四角い点（左上 x, y、一辺 size。どれも画素）を、画素の配列に濃さ alpha で重ねる。
// px は 1 画素 1 要素（リトルエンディアンの RGBA）、rgb は 0xBBGGRR
export function stampDot(px, w, h, x, y, size, rgb, alpha) {
  const x1 = x + size, y1 = y + size;
  for (let b = Math.floor(y); b < y1 && b < h; b++) {
    const cy = Math.min(y1, b + 1) - Math.max(y, b);
    for (let a = Math.floor(x); a < x1 && a < w; a++) {
      const k = alpha * cy * (Math.min(x1, a + 1) - Math.max(x, a)), i = b * w + a, old = (px[i] >>> 24) / 255;
      px[i] = (Math.round((old + k - old * k) * 255) << 24) | rgb;
    }
  }
}
