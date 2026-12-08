// Снимок принадлежит только текущему документу; повторный SPA-переход читает свежие данные.
export function readHomeBootstrap(path) {
  if (typeof document === 'undefined') return null;
  const fallback = document.getElementById('html-pilot-fallback');
  if (fallback?.dataset.path !== path || path.split('?')[0] !== '/') return null;
  try {
    const data = JSON.parse(fallback.querySelector('#hp-home-data')?.textContent || 'null');
    return data?.settings && Array.isArray(data.news) && Array.isArray(data.articles) &&
      Array.isArray(data.random) ? data : null;
  } catch {
    return null;
  }
}
