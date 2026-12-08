import { sanitizeHTML } from '../utils/sanitize';
import { showHtmlWithTables } from './showProfileContent';

export const EDITORIAL_SLUGS = {
  article: 'otkrytyy-blog-abramov-ili-kazahi',
  news: 'ivan-abramov-pobeditel-vtorogo-sezona-shou-zvezdy',
};

const ARTICLE_SECTIONS = new Map([
  ['Перспективы на сезон', 'prospects'],
  ['Минус от выступлений «Астаны»', 'astana'],
  ['Минус от выступлений «Команды мечты»', 'dream-team'],
  ['Разбираем финал', 'final'],
  ['Вывод', 'conclusion'],
]);

const NEWS_RESULT_HEADING = /^результат(?:ы)? финала[:.]?$/iu;
const NEWS_SCORE = /^(.+?)\s+[–—-]\s+(\d+(?:[.,]\d+)?)(?:\s+балл(?:а|ов)?)?$/iu;
const text = node => node?.textContent.trim().replace(/\s+/g, ' ') || '';
const getModuleHtml = module => module.data?.content ?? module.data?.content_html ?? '';

function templateFor(html) {
  const template = document.createElement('template');
  template.innerHTML = sanitizeHTML(html, {
    ADD_TAGS: ['b', 'i', 'figure', 'figcaption', 'caption', 'tfoot', 'sub', 'sup', 'dl', 'dt', 'dd'],
    ADD_ATTR: ['id', 'name', 'width', 'height', 'colspan', 'rowspan', 'scope', 'loading', 'start', 'value'],
    FORBID_ATTR: ['style'],
  });
  return template;
}

function nodeMarkup(nodes) {
  const output = document.createElement('template');
  output.content.append(...nodes.map(node => node.cloneNode(true)));
  return output.innerHTML.trim();
}

export function buildEditorialModules(material, modules, includeContents) {
  const blocks = modules.length ? modules.map(module => ({ module }))
    : material.content ? [{ html: material.content }] : [];
  const reading = blocks.map(({ module, html }) => {
    if (module && !['text_block', 'html'].includes(module.type)) return { module };
    const markup = html ?? module.data?.content ?? module.data?.content_html ?? '';
    const title = module?.type === 'text_block' ? module.data?.title : '';
    const template = document.createElement('template');
    template.innerHTML = showHtmlWithTables(markup, title || material.title);
    const anchor = title ? module.data?.anchor_id || title.toLowerCase().replace(/\s+/g, '-') : '';
    return { module, template, title, anchor };
  });
  const reserved = new Set(reading.flatMap(({ template, anchor }) => [
    anchor, ...[...(template?.content.querySelectorAll('[id], a[name]') || [])].map(node => node.id || node.getAttribute('name')),
  ]).filter(Boolean));
  const sections = new Map();
  let headingNumber = 0;
  const addHeading = (id, title) => {
    if (id && title && !/\s/u.test(id) && !sections.has(id)) sections.set(id, { id, title });
  };
  const result = reading.map(({ module, template, title, anchor }) => {
    if (!template) return { module };
    if (includeContents) {
      addHeading(anchor, title);
      if (!module?.data?.collapsed) {
        for (const heading of template.content.querySelectorAll('h2, h3')) {
          const headingTitle = text(heading);
          if (!headingTitle || heading.closest('table, details')) continue;
          if (!heading.id) {
            let id;
            do { id = `material-heading-${++headingNumber}`; } while (reserved.has(id));
            heading.id = id;
          }
          heading.setAttribute('data-toc-event', '');
          addHeading(heading.id, headingTitle);
        }
      }
    }
    const html = template.innerHTML;
    return module ? { module: { ...module, data: { ...module.data, content: html } } } : { html };
  });
  return { blocks: result, sections: sections.size > 1 ? [...sections.values()] : [] };
}

function usesEditorialMarkup(module) {
  return module.type === 'text_block' && !module.data?.collapsed &&
    !module.data?.title && !module.title && !module.data?.anchor_id;
}

function originalBlock(module) {
  if (module.type !== 'text_block') return { module };
  return { module: { ...module, data: { ...module.data, content: templateFor(getModuleHtml(module)).innerHTML } } };
}

function articleHeading(node) {
  const title = text(node);
  if (!ARTICLE_SECTIONS.has(title) || node.nodeType !== 1) return null;
  if (node.querySelector('a[href], [id], a[name], img')) return null;
  const standaloneStrong = node.matches('p') && node.children.length === 1 &&
    node.firstElementChild.matches('strong, b') && text(node.firstElementChild) === title;
  if (!standaloneStrong && !node.matches('h2, h3, h4, h5, h6')) return null;
  return { id: ARTICLE_SECTIONS.get(title), title, alias: node.id || undefined, blocks: [] };
}

function telegramAuthor(node) {
  if (!/^телеграм-канал автора\s*:/iu.test(text(node))) return null;
  const [link, ...otherLinks] = node.querySelectorAll('a[href]');
  if (!link || otherLinks.length || !text(link)) return null;
  try {
    const url = new URL(link.getAttribute('href'));
    if (url.protocol === 'https:' && ['t.me', 'telegram.me'].includes(url.hostname)) {
      return { name: text(link), href: url.href };
    }
  } catch {
    return null;
  }
  return null;
}

export function buildEditorialArticle(material, modules) {
  const intro = [];
  const sections = [];
  let blocks = intro;
  let lead = '';
  let author = null;
  let credit = '';
  let note = '';

  const source = modules.length || !material.content
    ? modules : [{ type: 'text_block', data: { content: material.content } }];
  source.forEach((module, index) => {
    if (!usesEditorialMarkup(module)) {
      blocks.push(originalBlock(module));
      return;
    }
    const { content } = templateFor(getModuleHtml(module));
    const first = content.firstElementChild;
    if (index === 0 && first?.matches('p') && !first.id && text(first) && !articleHeading(first) &&
      !first.querySelector('img, [id], a[name]')) {
      lead = first.innerHTML;
      first.remove();
    }
    let nodes = [];
    function flush() {
      const html = nodeMarkup(nodes);
      if (html) blocks.push({ html });
      nodes = [];
    }
    for (const node of content.childNodes) {
      const heading = articleHeading(node);
      if (heading && !sections.some(section => section.id === heading.id)) {
        flush();
        sections.push(heading);
        blocks = heading.blocks;
      } else if (node.nodeType === 1 && node.matches('p') && !node.id) {
        const signature = !author && telegramAuthor(node);
        if (signature) author = signature;
        else if (!credit && /^фотографии\s*:/iu.test(text(node))) credit = node.innerHTML;
        else if (!note && /^портал humorpedia да[её]т возможность/iu.test(text(node))) note = node.innerHTML;
        else nodes.push(node);
      } else nodes.push(node);
    }
    flush();
  });
  return { lead, author, credit, note, intro, sections };
}

function listResults(list) {
  if (!list?.matches('ol') || list.start !== 1) return [];
  const items = [...list.children];
  const rows = items.map(item => {
    const parsed = NEWS_SCORE.exec(text(item));
    const links = item.querySelectorAll('a[href]');
    if (!parsed || !item.matches('li') || item.hasAttribute('value') || item.querySelector('img') ||
      links.length > 1 || (links.length && text(links[0]) !== parsed[1])) return null;
    return { name: parsed[1], score: parsed[2], href: links[0]?.getAttribute('href') };
  });
  return rows.length && rows.every(Boolean) ? rows : [];
}

export function buildEditorialNews(material, modules) {
  let results = [];
  let credit = '';
  const source = modules.length || !material.content
    ? modules : [{ type: 'text_block', data: { content: material.content } }];
  const blocks = source.flatMap(module => {
    if (!usesEditorialMarkup(module)) return [originalBlock(module)];
    const template = templateFor(getModuleHtml(module));
    for (const node of [...template.content.children]) {
      if (!results.length && NEWS_RESULT_HEADING.test(text(node))) {
        const list = node.nextElementSibling;
        const rows = listResults(list);
        if (rows.length && !node.id && !list.id && !list.querySelector('[id], a[name]')) {
          results = rows;
          node.remove();
          list.remove();
        }
      } else if (!credit && node.matches('p') && !node.id && /^источник\s*:/iu.test(text(node))) {
        credit = node.innerHTML;
        node.remove();
      }
    }
    const html = template.innerHTML.trim();
    return html ? [{ html }] : [];
  });
  return { results, credit, blocks };
}
