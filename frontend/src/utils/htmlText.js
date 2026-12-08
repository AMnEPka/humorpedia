import striptags from 'striptags';

/** Extract display text in an inert document. The result is text, never HTML. */
export function htmlToText(value, { lineBreaks = false, paragraphBreaks = false } = {}) {
  const source = String(value ?? '');
  if (typeof DOMParser === 'undefined') {
    // SSR has no browser document. Keep the established text representation
    // with the existing streaming tag parser; React escapes this text on output.
    let formatted = source;
    if (lineBreaks) formatted = formatted.replace(/<br\s*\/?\s*>/gi, '\n');
    if (paragraphBreaks) formatted = formatted.replace(/<\/p\s*>/gi, '\n');
    return striptags(formatted).replace(/\u00a0/g, ' ');
  }
  const doc = new DOMParser().parseFromString(source, 'text/html');
  doc.querySelectorAll('script, style, template').forEach(node => node.remove());
  if (lineBreaks) doc.querySelectorAll('br').forEach(node => node.replaceWith('\n'));
  if (paragraphBreaks) doc.querySelectorAll('p').forEach(node => node.append('\n'));
  return (doc.body.textContent || '').replace(/\u00a0/g, ' ');
}
