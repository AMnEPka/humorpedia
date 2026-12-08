const foregroundProperties = new Set(['color', '-webkit-text-fill-color']);
const palette = 'slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose';
const foregroundUtility = new RegExp(`^(?:inherit|current|transparent|black|white|(?:${palette})-\\d{2,3})(?:/.*)?$`);

const decodeProperty = value => value.replace(/\/\*[\s\S]*?\*\//g, '').trim()
  .replace(/\\([\da-f]{1,6})\s?|\\([^\n\r\f])/gi, (_, hex, character) => {
    if (!hex) return character;
    const point = parseInt(hex, 16);
    return point > 0 && point <= 0x10ffff ? String.fromCodePoint(point) : '\ufffd';
  })
  .toLowerCase();

// Split CSS only at declaration/rule boundaries, preserving strings, comments and URLs.
export function removeTextColorDeclarations(css) {
  let result = '';
  let part = '';
  let quote = '';
  let comment = false;
  let depth = 0;
  const keep = value => !foregroundProperties.has(decodeProperty(value.split(':', 1)[0]));
  for (let index = 0; index < css.length; index += 1) {
    const character = css[index];
    if (comment) {
      part += character;
      if (character === '*' && css[index + 1] === '/') {
        part += css[++index];
        comment = false;
      }
    } else if (quote) {
      part += character;
      if (character === '\\' && index + 1 < css.length) part += css[++index];
      else if (character === quote) quote = '';
    } else if (character === '/' && css[index + 1] === '*') {
      part += character + css[++index];
      comment = true;
    } else if (character === '"' || character === "'") {
      part += character;
      quote = character;
    } else if (character === '(') {
      depth += 1;
      part += character;
    } else if (character === ')') {
      depth = Math.max(0, depth - 1);
      part += character;
    } else if (!depth && (character === ';' || character === '{' || character === '}')) {
      if (character === '{' || keep(part)) result += part + character;
      else if (character === '}') result += character;
      part = '';
    } else {
      part += character;
    }
  }
  return result + (keep(part) ? part : '');
}

function isForegroundUtility(className) {
  // The colon in an arbitrary value belongs to the value, not a variant prefix.
  const utility = className.split(/:(?![^\[]*\])/).pop().replace(/^!|!$/g, '');
  if (!utility.startsWith('text-')) return false;
  const value = utility.slice(5);
  if (foregroundUtility.test(value)) return true;
  if (!value.startsWith('[')) return false;
  const arbitrary = value.slice(1, value.lastIndexOf(']'));
  // Tailwind supports arbitrary font sizes too; those remain available.
  return !/^(?:length:|size:|(?:calc|min|max|clamp)\(|[\d.]+(?:px|r?em|%|[dls]?v[wh]|ch|ex|pt|pc|cm|mm|in)(?:_|$))/i.test(arbitrary);
}

/** Remove editorial foreground choices without sanitizing away other HTML. */
export function removeManualTextColor(html) {
  if (typeof html !== 'string' || !/<[a-z!]/i.test(html)) return html;
  const template = document.createElement('template');
  template.innerHTML = html;
  let changed = false;
  for (const element of template.content.querySelectorAll('*')) {
    // currentColor can be part of a drawing or formula rather than editorial text.
    if (element.closest('svg, math')) continue;
    if (element.tagName === 'FONT' && element.hasAttribute('color')) {
      element.removeAttribute('color');
      changed = true;
    }
    if (element.hasAttribute('style')) {
      const before = element.getAttribute('style');
      const after = removeTextColorDeclarations(before);
      if (after !== before) {
        if (after.trim()) element.setAttribute('style', after);
        else element.removeAttribute('style');
        changed = true;
      }
    }
    if (element.tagName === 'STYLE') {
      const after = removeTextColorDeclarations(element.textContent);
      if (after !== element.textContent) {
        element.textContent = after;
        changed = true;
      }
    }
    if (element.hasAttribute('class')) {
      const classes = element.getAttribute('class').split(/\s+/);
      const retained = classes.filter(value => !isForegroundUtility(value));
      if (retained.length !== classes.length) {
        if (retained.some(Boolean)) element.setAttribute('class', retained.join(' '));
        else element.removeAttribute('class');
        changed = true;
      }
    }
  }
  return changed ? template.innerHTML : html;
}

const publicationHtmlFields = new Set([
  'content', 'content_html', 'description', 'history', 'html', 'intro_html', 'notes',
  'facts', 'rows', 'explanation', 'success_explanation', 'error_explanation',
  'text_success', 'text_error',
]);
const protectedField = key => /(?:^|_)(?:sources?|raw|audit|original|snapshot|metadata|provenance|technical)(?:_|$)/i.test(key)
  || /(?:^|_)(?:urls?|href|src|path|slug|id)(?:_|$)/i.test(key)
  || ['editorial_notes', 'old_value', 'proposed_value', 'final_value', 'before', 'after'].includes(key);

export function normalizeEditorialTextColors(value, htmlField = false) {
  if (typeof value === 'string') return htmlField ? removeManualTextColor(value) : value;
  if (Array.isArray(value)) return value.map(item => normalizeEditorialTextColors(item, htmlField));
  if (value && Object.getPrototypeOf(value) === Object.prototype) {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, protectedField(key)
      ? item : normalizeEditorialTextColors(item, htmlField || publicationHtmlFields.has(key))]));
  }
  return value;
}

// Also cover HTML fields and untouched legacy modules sent by ordinary edit forms.
export function prepareEditorialRequest(config) {
  if (['post', 'put', 'patch'].includes(config.method?.toLowerCase())
      && (/^\/(?:content|cities|sections|templates)(?:\/|\?|$)/.test(config.url || '')
        || /^\/competitions\/seasons(?:\/|\?|$)/.test(config.url || '')
        || (config.method?.toLowerCase() === 'patch'
          && /^\/editorial-imports\/[^/?]+(?:\?|$)/.test(config.url || '')))) {
    if (typeof config.data === 'string') {
      // Axios retries already contain serialized JSON; preserve that wire format.
      try {
        config.data = JSON.stringify(normalizeEditorialTextColors(JSON.parse(config.data)));
      } catch {
        // Non-JSON bodies are not content form payloads.
      }
    } else {
      config.data = normalizeEditorialTextColors(config.data);
    }
  }
  return config;
}
