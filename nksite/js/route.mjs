// 画面の切り替え（# の読み方）。画面に依らない純粋な関数
export const VIEWS = ['map', 'trends', 'specs'];

// 返り値：{view, launch?, spec?, redirect?}。redirect があれば # をその値に置き換える
export function parseHash(hash) {
  const h = decodeURIComponent(String(hash || '').replace(/^#/, ''));
  if (h.startsWith('launch=')) return { view: 'map', launch: h.slice(7) };
  if (h.startsWith('specs')) { const k = h.split('=')[1]; return k ? { view: 'specs', spec: k } : { view: 'specs' }; }
  if (h === 'trends' || h === 'map') return { view: h };
  // 照合の画面は無くした。古いリンクは地図へ送る
  if (h === 'check' || h.startsWith('check=')) return { view: 'map', redirect: '#map' };
  return { view: 'map' };
}
