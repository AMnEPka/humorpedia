import { useId, useMemo } from 'react';
import { sanitizeHTML } from '../utils/sanitize';

const plain = node => node.textContent.replace(/\s+/gu, ' ').trim();
// This published legacy table has column labels in ordinary td, without thead/b.
const LEGACY_HEADERS = {
  'problema-otsenok-kvn': ['Команда', 'Приветствие', 'Разминка', 'СТЭМ', 'Муз. номер', 'Итого'],
};
const NUMERIC = /^[+−-]?\d[\d\s\u00a0\u202f.,:/–—-]*(?:%|₽)?$/u;

function markCells(table) {
  const occupied = [];
  const rows = [...table.rows];
  rows.forEach((row, index) => {
    let column = 0;
    for (const cell of row.cells) {
      while (occupied[column] > 0) column += 1;
      if (column === 0 && cell.colSpan === 1) cell.classList.add('hp-article-table-key');
      if (NUMERIC.test(plain(cell))) cell.classList.add('hp-article-table-number');
      for (const property of ['width', 'min-width', 'max-width', 'height', 'word-break', 'overflow-wrap']) {
        cell.style.removeProperty(property);
      }
      cell.removeAttribute('width');
      cell.removeAttribute('height');
      const height = cell.rowSpan === 0 ? rows.length - index : cell.rowSpan;
      for (let offset = 0; offset < cell.colSpan; offset += 1) occupied[column + offset] = height;
      column += cell.colSpan;
    }
    occupied.forEach((value, column) => { occupied[column] = Math.max(0, value - 1); });
  });
}

function simpleHeaders(table, slug) {
  const rows = [...table.rows];
  const first = rows[0];
  if (!first || first.cells.length < 4 || rows.length < 2 || table.tFoot || table.tHead?.rows.length > 1) return null;
  if (table.id || table.querySelector('table, [id], [name], [headers], details, img, video, iframe')) return null;
  const cells = [...first.cells];
  if (cells.some(cell => cell.querySelector('a[href]'))) return null;
  if (rows.some(row => row.cells.length !== cells.length || [...row.cells].some(cell => cell.colSpan !== 1 || cell.rowSpan !== 1))) return null;
  const headers = cells.map(plain);
  if (headers.some(label => !label)) return null;
  const explicit = first.parentElement.tagName === 'THEAD' || cells.every(cell => cell.tagName === 'TH' && cell.scope !== 'row');
  const bold = cells.every(cell => [...cell.querySelectorAll('strong, b')].map(plain).join(' ') === plain(cell));
  const known = LEGACY_HEADERS[slug]?.every((label, index) => label === headers[index]) && LEGACY_HEADERS[slug].length === headers.length;
  return explicit || bold || known ? { headers, rows: rows.slice(1) } : null;
}

export function articleTableHtml(markup, { title = 'Таблица', slug = '', prefix = 'article' } = {}) {
  const template = document.createElement('template');
  template.innerHTML = typeof markup === 'string' ? markup : '';
  const tables = [...template.content.querySelectorAll('table')].filter(table => !table.parentElement?.closest('table'));
  tables.forEach((original, index) => {
    const safe = document.createElement('template');
    safe.innerHTML = sanitizeHTML(original.outerHTML, {
      ADD_TAGS: ['b', 'i', 'caption', 'colgroup', 'col', 'tfoot', 'sub', 'sup', 'dl', 'dt', 'dd', 'mark', 'details', 'summary'],
      ADD_ATTR: ['id', 'name', 'colspan', 'rowspan', 'scope', 'headers', 'role', 'aria-label', 'tabindex', 'open', 'start', 'value'],
    });
    const table = safe.content.querySelector('table');
    if (!table) return;
    original.replaceWith(table);
    const simple = simpleHeaders(table, slug);
    markCells(table);
    for (const property of ['width', 'min-width', 'max-width', 'height', 'table-layout']) table.style.removeProperty(property);
    table.removeAttribute('width');
    table.removeAttribute('height');
    for (const column of table.querySelectorAll('col, colgroup')) {
      column.style.removeProperty('width');
      column.removeAttribute('width');
    }
    const label = plain(table.caption || { textContent: title }) || 'Таблица';
    const wrapper = document.createElement('div');
    wrapper.className = 'hp-article-table';
    const previous = table.parentElement?.classList.contains('hp-show-table-scroll') ? table.parentElement : null;
    if (previous) previous.replaceWith(wrapper);
    else table.before(wrapper);
    const scroll = document.createElement('div');
    scroll.className = 'hp-article-table-scroll';
    scroll.setAttribute('role', 'region');
    scroll.setAttribute('aria-label', `${label}, исходная таблица`);
    scroll.tabIndex = 0;
    scroll.append(table);
    if (simple) {
      wrapper.classList.add('hp-article-table--cards');
      const group = `hp-article-table-${String(prefix).replace(/[^\w-]/gu, '')}-${index}`;
      const controls = document.createElement('div');
      controls.className = 'hp-article-table-controls';
      controls.setAttribute('role', 'radiogroup');
      controls.setAttribute('aria-label', `Вид таблицы: ${label}`);
      for (const [value, text] of [['cards', 'По строкам'], ['table', 'Таблица целиком']]) {
        const choice = document.createElement('label');
        const input = document.createElement('input');
        input.type = 'radio'; input.name = group; input.value = value;
        input.className = `hp-article-table-mode--${value}`;
        if (value === 'cards') input.setAttribute('checked', '');
        choice.append(input, document.createTextNode(text));
        controls.append(choice);
      }
      const cards = document.createElement('ol');
      cards.className = 'hp-article-table-cards';
      cards.setAttribute('aria-label', `${label}, по строкам`);
      for (const row of simple.rows) {
        const card = document.createElement('li');
        const values = document.createElement('dl');
        [...row.cells].forEach((cell, column) => {
          const pair = document.createElement('div');
          const heading = document.createElement('dt');
          const value = document.createElement('dd');
          heading.textContent = simple.headers[column];
          if (column === 0 && /^[-–—]$/u.test(heading.textContent)) {
            heading.hidden = true;
            pair.className = 'hp-article-table-title';
          }
          value.append(...[...cell.childNodes].map(child => child.cloneNode(true)));
          if (cell.classList.contains('hp-article-table-number')) value.className = 'hp-article-table-number';
          value.style.color = cell.style.color;
          value.style.backgroundColor = cell.style.backgroundColor;
          pair.append(heading, value); values.append(pair);
        });
        card.append(values); cards.append(card);
      }
      wrapper.append(controls, cards);
    }
    const hint = document.createElement('p');
    hint.className = 'hp-article-table-hint';
    hint.textContent = 'Таблицу можно прокрутить по горизонтали';
    wrapper.append(hint, scroll);
  });
  return template.innerHTML;
}

export function ArticleTableHtml({ html, options, className }) {
  const prefix = useId();
  const content = useMemo(() => articleTableHtml(html, { ...options, prefix }), [html, options, prefix]);
  return <div className={className} dangerouslySetInnerHTML={{ __html: content }} />;
}
