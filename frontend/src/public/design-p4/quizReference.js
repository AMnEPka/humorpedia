const SEGMENT = /^[\p{L}\p{N}_-]+$/u;

export function quizReference(reference) {
  if (!reference || typeof reference.href !== 'string' || typeof reference.title !== 'string') return null;
  const { href } = reference;
  const title = reference.title.trim();
  if (!title || !href.startsWith('/') || href.startsWith('//') || /[\\\s\u0000-\u001f\u007f?]/u.test(href)) return null;
  try {
    const [path, fragment, extra] = href.split('#');
    const parts = decodeURIComponent(path).slice(1).split('/');
    if (extra !== undefined || parts.some(part => !SEGMENT.test(part))) return null;
    if (fragment !== undefined && !SEGMENT.test(decodeURIComponent(fragment))) return null;
    const [kind] = parts;
    const valid = ['people', 'articles', 'news', 'city'].includes(kind) ? parts.length === 2
      : kind === 'shows' ? parts.length >= 2
        : kind === 'kvn' && (parts[1] === 'teams' ? parts.length === 3 : parts.length >= 2);
    return valid ? { href, title } : null;
  } catch {
    return null;
  }
}
