// Один контракт ссылок для редактора и публичного отображения новостей.
export function newsSourceError(source) {
  if (!source || typeof source.title !== 'string' || !source.title.trim()) return 'Укажите название источника.';
  if (source.title.trim().length > 200) return 'Название источника должно быть не длиннее 200 символов.';
  const value = typeof source.url === 'string' ? source.url.trim() : '';
  if (!/^https?:\/\/[^/?#\\]/i.test(value) || value.length > 2048 || /[\s\\\u0000-\u001f\u007f]/.test(value)) return 'Укажите корректную абсолютную HTTP(S)-ссылку.';
  try {
    const url = new URL(value);
    if (!['http:', 'https:'].includes(url.protocol) || !url.hostname || url.username || url.password || /^https?:\/\/[^/?#]*@/i.test(value)) return 'Укажите корректную абсолютную HTTP(S)-ссылку без логина и пароля.';
  } catch { return 'Укажите корректную абсолютную HTTP(S)-ссылку.'; }
  return '';
}

export function publicNewsSources(sources) {
  return (Array.isArray(sources) ? sources : []).filter(source => !newsSourceError(source)).map(source => ({ title: source.title.trim(), url: source.url.trim() }));
}

export function changedNewsFields(original, current, fields) {
  return Object.fromEntries(fields.filter(key => JSON.stringify(original?.[key]) !== JSON.stringify(current[key])).map(key => [key, current[key]]));
}
