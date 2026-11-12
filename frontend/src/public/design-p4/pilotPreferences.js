// Opt-in is scoped to this tab; only the deliberate theme choice survives it.
export const DESIGN_SESSION_KEY = 'humorpedia.public-design';
export const THEME_STORAGE_KEY = 'humorpedia.p4-theme';

export function browserStorage(name) {
  try { return window[name]; } catch { return null; }
}

export function readStorage(storage, key) {
  try { return storage?.getItem(key); } catch { return null; }
}

export function writeStorage(storage, key, value) {
  try {
    if (value === null) storage?.removeItem(key);
    else storage?.setItem(key, value);
  } catch { /* The pilot also works when browser storage is unavailable. */ }
}

export function designChoice(search, stored, defaultEnabled = false) {
  const requested = new URLSearchParams(search).get('design');
  if (requested === 'p4') return true;
  if (requested === 'off' || requested === 'classic') return false;
  if (stored === 'p4') return true;
  if (stored === 'classic') return false;
  return defaultEnabled;
}

export function validTheme(value) {
  return ['light', 'dark', 'system'].includes(value) ? value : 'system';
}
