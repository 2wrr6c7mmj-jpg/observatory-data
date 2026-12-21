// 日の出と日没（NOAA の簡易式。画面に依らない純粋な計算）
const RAD = Math.PI / 180;
// 日の出・日没とする太陽の天頂角（大気差と太陽の半径を含む）
const ZENITH = 90.833;
const JST = 540;

// 1 月 1 日を 1 とする年の日
function dayOfYear(date) {
  const y = +date.slice(0, 4);
  return (Date.UTC(y, +date.slice(5, 7) - 1, +date.slice(8, 10)) - Date.UTC(y, 0, 1)) / 86400000 + 1;
}

// その日・その地点の日の出と日没。日本時間の 0 時からの分（小数）。lon は東経を正に取る
// 太陽が出ない日・沈まない日は null
export function sunTimesJst(date, lat, lon) {
  const g = 2 * Math.PI * (dayOfYear(date) - 1) / 365;
  // 均時差（分）と赤緯（ラジアン）
  const eq = 229.18 * (0.000075 + 0.001868 * Math.cos(g) - 0.032077 * Math.sin(g) - 0.014615 * Math.cos(2 * g) - 0.040849 * Math.sin(2 * g));
  const dec = 0.006918 - 0.399912 * Math.cos(g) + 0.070257 * Math.sin(g) - 0.006758 * Math.cos(2 * g) + 0.000907 * Math.sin(2 * g)
    - 0.002697 * Math.cos(3 * g) + 0.00148 * Math.sin(3 * g);
  const c = Math.cos(ZENITH * RAD) / (Math.cos(lat * RAD) * Math.cos(dec)) - Math.tan(lat * RAD) * Math.tan(dec);
  if (c > 1 || c < -1) return null;
  const H = Math.acos(c) / RAD;
  return { rise: 720 - 4 * (lon + H) - eq + JST, set: 720 - 4 * (lon - H) - eq + JST };
}

// 0 時からの分を、四捨五入して 'HH:MM' に
export function hhmm(min) {
  const m = Math.round(min);
  return `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
}
