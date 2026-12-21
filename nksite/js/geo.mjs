// 地球の上の計算と、斜めに倒した地図の投影（画面に依らない純粋な計算）
export const D2R = Math.PI / 180;
export const R_EARTH = 6371;

export const merc = (lat) => Math.log(Math.tan(Math.PI / 4 + Math.max(-85, Math.min(85, lat)) * D2R / 2)) / D2R;
export const unmerc = (y) => (2 * Math.atan(Math.exp(y * D2R)) - Math.PI / 2) / D2R;

// 地点から方位 brg（度）に d km 進んだ点 [lat, lon]
export function dest(lat, lon, brg, d) {
  const g = d / R_EARTH, a = lat * D2R, o = lon * D2R, t = brg * D2R;
  const a2 = Math.asin(Math.sin(a) * Math.cos(g) + Math.cos(a) * Math.sin(g) * Math.cos(t));
  const o2 = o + Math.atan2(Math.sin(t) * Math.sin(g) * Math.cos(a), Math.cos(g) - Math.sin(a) * Math.sin(a2));
  return [a2 / D2R, o2 / D2R];
}

// 2 点の大円距離（km）
export function km(lat1, lon1, lat2, lon2) {
  const x = Math.sin(lat1 * D2R) * Math.sin(lat2 * D2R) + Math.cos(lat1 * D2R) * Math.cos(lat2 * D2R) * Math.cos((lon2 - lon1) * D2R);
  return R_EARTH * Math.acos(Math.max(-1, Math.min(1, x)));
}

// 2 点の方位（度、真北から時計回り、0 以上 360 未満）
export function bearing(lat1, lon1, lat2, lon2) {
  const a = lat1 * D2R, b = lat2 * D2R, dl = (lon2 - lon1) * D2R;
  const y = Math.sin(dl) * Math.cos(b), x = Math.cos(a) * Math.sin(b) - Math.sin(a) * Math.cos(b) * Math.cos(dl);
  return ((Math.atan2(y, x) / D2R) % 360 + 360) % 360;
}

// 弧の高さ（km）。最高高度を対数で縮めて描く：4*160*ln(1+apogee/25)*u*(1-u)
export const ARC_SCALE_KM = 160;
export function arcHeight(apogeeKm, u) {
  return 4 * ARC_SCALE_KM * Math.log(1 + Math.max(0, apogeeKm) / 25) * u * (1 - u);
}

// 発射地点から落下点までの大円の上の点の並び [{lat, lon, h, u}]
export function arcPoints(g, n = 40) {
  const d = km(g.lat0, g.lon0, g.lat1, g.lon1), brg = bearing(g.lat0, g.lon0, g.lat1, g.lon1);
  const out = [];
  for (let i = 0; i <= n; i++) {
    const u = i / n, [lat, lon] = dest(g.lat0, g.lon0, brg, d * u);
    out.push({ lat, lon, h: arcHeight(g.apogee, u), u });
  }
  return out;
}

// 高さ（km）を、その緯度の地図の上の度に
export const heightDeg = (hkm, lat) => hkm / (111.32 * Math.cos(lat * D2R));

// 斜めに倒した平面の地図。view = {lon, lat, tilt（度、0 で真上から）, rot（度、時計回り）, zoom}
export function makeProjection(view, W, H) {
  const sc = Math.min(W, H * 1.6) / 20 * view.zoom, cx = W * 0.5, cy = H * 0.6, Dd = 22;
  const sP = Math.sin(view.tilt * D2R), cP = Math.cos(view.tilt * D2R);
  const cr = Math.cos(view.rot * D2R), sr = Math.sin(view.rot * D2R);
  const my = merc(view.lat);
  // 緯度をメルカトルの y（m = merc(lat)）、高さを度（dz）で先に計算してある点。動かない点を毎回描くときに使う
  function ptm(lon, m, dz = 0) {
    const x0 = lon - view.lon, y0 = m - my;
    const x = x0 * cr + y0 * sr, y = -x0 * sr + y0 * cr;
    const depth = Dd + y * sP - dz * cP;
    if (depth < 2) return null;
    const f = sc * Dd / depth;
    return [cx + f * x, cy - f * (y * cP + dz * sP)];
  }
  const pt = (lon, lat, hkm = 0) => ptm(lon, merc(lat), hkm ? heightDeg(hkm, lat) : 0);
  // 画面の点から地面（高さ 0）の経緯度へ。地平の向こうなら null
  function unproject(X, Y) {
    const k = cy - Y, den = sc * Dd * cP - k * sP;
    if (den <= 1e-9) return null;
    const y = k * Dd / den, depth = Dd + y * sP;
    if (depth < 2) return null;
    const f = sc * Dd / depth, x = (X - cx) / f;
    const x0 = x * cr - y * sr, y0 = x * sr + y * cr;
    return [view.lon + x0, unmerc(y0 + my)];
  }
  return { pt, ptm, unproject, W, H, scale: sc };
}

// 方位を 16 方位の日本語に
const DIRS = ['北', '北北東', '北東', '東北東', '東', '東南東', '南東', '南南東', '南', '南南西', '南西', '西南西', '西', '西北西', '北西', '北北西'];
export const dirName = (deg) => DIRS[Math.round((((deg % 360) + 360) % 360) / 22.5) % 16];
