try {
  const theme = window.localStorage.getItem('humorpedia.p4-theme');
  if (theme === 'light' || theme === 'dark') {
    document.documentElement.dataset.hpNativeTheme = theme;
  }
} catch {
  // CSS follows the device theme when local storage is unavailable.
}
