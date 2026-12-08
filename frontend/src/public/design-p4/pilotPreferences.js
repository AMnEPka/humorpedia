// Only the deliberate theme choice is persisted.
export const THEME_STORAGE_KEY = 'humorpedia.p4-theme';

export function browserStorage(name, browserWindow = globalThis.window) {
  try { return browserWindow[name]; } catch { return null; }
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

export function validTheme(value) {
  return ['light', 'dark', 'system'].includes(value) ? value : 'system';
}
