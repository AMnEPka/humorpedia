try {
  const theme = window.localStorage.getItem('humorpedia.p4-theme');
  if (theme === 'light' || theme === 'dark') {
    document.documentElement.dataset.hpNativeTheme = theme;
  }
} catch {
  // CSS follows the device theme when local storage is unavailable.
}

document.addEventListener('click', event => {
  if (!event.target.closest('.hp-native-home-theme')) return;
  const root = document.documentElement;
  const current = root.dataset.hpNativeTheme || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  const theme = current === 'dark' ? 'light' : 'dark';
  root.dataset.hpNativeTheme = theme;
  try { window.localStorage.setItem('humorpedia.p4-theme', theme); } catch { /* Тема работает и без хранилища. */ }
});
