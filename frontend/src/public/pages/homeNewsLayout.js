// Подбирает только целые строки. Правая колонка измеряется независимо от высоты новостей.
export function attachHomeNewsLayout(grid) {
  const section = grid?.querySelector('[aria-labelledby="p4-home-news"]');
  const list = section?.querySelector('.hp-p4-news-list');
  if (!list) return undefined;
  const right = grid.querySelector('.hp-home-editorial-right');
  const rows = [...list.children];
  const automatic = list.dataset.mode !== 'manual';
  const maximum = automatic ? Math.min(10, rows.length) : rows.length;
  const mobile = window.matchMedia?.('(max-width: 680px)');
  let active = true;
  let frame = null;
  let width = null;
  function show(count) {
    const focused = rows.findIndex(row => row.contains(document.activeElement));
    if (focused >= count) section.querySelector('.hp-p4-editorial-link')?.focus({ preventScroll: true });
    rows.forEach((row, index) => { row.hidden = index >= count; });
  }
  function fit() {
    if (!active) return;
    if (mobile ? mobile.matches : window.innerWidth <= 680) { show(Math.min(5, rows.length)); return; }
    if (!automatic || !right?.querySelector('.hp-p4-home-card, .hp-p4-home-updates li')) { show(maximum); return; }
    if (grid.getBoundingClientRect().width <= 0 || right.getBoundingClientRect().height <= 0) { show(maximum); return; }
    section.classList.add('hp-home-news--measuring');
    try {
      show(maximum);
      const box = right.getBoundingClientRect();
      const border = window.getComputedStyle(list);
      const available = box.bottom - list.getBoundingClientRect().top
        - (parseFloat(border.borderTopWidth) || 0) - (parseFloat(border.borderBottomWidth) || 0);
      let used = 0;
      let count = 0;
      for (const row of rows.slice(0, maximum)) {
        const height = row.getBoundingClientRect().height;
        if (height <= 0) return;
        if (used + height > available + 0.25) break;
        used += height;
        count += 1;
      }
      // Один длинный заголовок остаётся доступным и при необычно низкой правой колонке.
      show(Math.max(1, count));
    } finally { section.classList.remove('hp-home-news--measuring'); }
  }
  function schedule() {
    if (!active || frame !== null) return;
    frame = window.requestAnimationFrame(() => { frame = null; fit(); });
  }
  fit();
  const observer = typeof ResizeObserver === 'function' ? new ResizeObserver(entries => {
    if (entries.some(entry => entry.target === right || entry.contentRect.width !== width)) schedule();
    const entry = entries.find(entry => entry.target === grid);
    if (entry) width = entry.contentRect.width;
  }) : null;
  observer?.observe(grid);
  if (right) observer?.observe(right);
  const root = grid.closest('#root');
  const visibility = root && typeof MutationObserver === 'function' ? new MutationObserver(schedule) : null;
  visibility?.observe(root, { attributes: true, attributeFilter: ['hidden', 'style'] });
  window.addEventListener('resize', schedule);
  mobile?.addEventListener?.('change', schedule);
  grid.addEventListener('load', schedule, true);
  document.fonts?.addEventListener?.('loadingdone', schedule);
  document.fonts?.ready?.then(schedule);
  return () => {
    active = false;
    if (frame !== null) window.cancelAnimationFrame(frame);
    observer?.disconnect(); visibility?.disconnect();
    window.removeEventListener('resize', schedule);
    mobile?.removeEventListener?.('change', schedule);
    grid.removeEventListener('load', schedule, true);
    document.fonts?.removeEventListener?.('loadingdone', schedule);
  };
}
