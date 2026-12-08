const SECTION_IDS = [
  [/^(сезоны шоу|телевизионные сезоны)$/i, 'seasons'],
  [/^история$/i, 'history'],
  [/^главный приз(?:\s|$)/i, 'prize'],
  [/^команды проекта$/i, 'teams'],
  [/^правила(?: игры)?$/i, 'rules'],
  [/^закрытие проекта$/i, 'closure'],
  [/^«движ» и «jam»$/i, 'later'],
  [/^нетелевизионные сцены проекта$/i, 'stages'],
  [/^раунды телевизионных сезонов$/i, 'rounds'],
  [/^(?:члены )?жюри$/i, 'jury'],
  [/^призёры телевизионных сезонов$/i, 'results'],
  [/^рекорды телевизионных сезонов$/i, 'records'],
  [/^основной состав шоу$/i, 'participants'],
  [/^деление на сезоны$/i, 'seasons-in-page'],
  [/^псевдонимы участников$/i, 'aliases'],
  [/^интересные факты(?:\s|$)/i, 'facts'],
  [/^личная статистика участников$/i, 'participant-statistics'],
];
const CHILD_SECTIONS = { league: 'stages', teams: 'teams', team: 'teams', rounds: 'rounds' };
const CHILD_LINKS = { stages: 'Все нетелевизионные сцены', teams: 'Все команды', rounds: 'Все раунды' };
const SEASON_ORDINALS = ['Первый', 'Второй', 'Третий', 'Четвёртый', 'Пятый'];
const EPISODE_PREFIX = /^статистика выпусков\s*:\s*/i;

const titleId = title => SECTION_IDS.find(([pattern]) => pattern.test(title))?.[1];
const cleanText = node => node?.textContent.trim().replace(/\s+/g, ' ') || '';
const cleanTitle = title => title.trim().replace(/^[«"]|[»"]$/g, '');
const moduleTitle = module => String(module.data?.title || module.title || '').trim();
const showChildPath = child => `/shows/${child.full_path || child.slug}`;

function htmlTemplate(markup) {
  const template = document.createElement('template');
  template.innerHTML = markup || '';
  return template;
}

function sectionHeading(node) {
  if (node.nodeType !== 1) return null;
  const title = cleanText(node);
  const child = node.children[0];
  const styledTitle = node.matches('p') && node.children.length === 1 &&
    child.matches('strong, b, a') && cleanText(child) === title && titleId(title);
  return title && (node.matches('h2, h3, h4, h5, h6') || styledTitle) ? title : null;
}

function recordSeasonWinners(template, winners) {
  for (const table of template.content.querySelectorAll('table')) {
    const [header, ...rows] = table.rows;
    if (cleanText(header?.cells[0]).toLowerCase() !== 'сезон' ||
      !/^(?:чемпионы?|победител[ьи])/i.test(cleanText(header?.cells[1]))) continue;
    for (const row of rows) {
      const winner = cleanText(row.cells[1]);
      const ordinal = cleanText(row.cells[0]).replaceAll('ё', 'е').toLowerCase();
      const path = row.cells[0]?.querySelector('a[href]')?.getAttribute('href');
      if (winner && /[\p{L}\p{N}]/u.test(winner)) {
        if (path) winners.set(path, winner);
        if (ordinal) winners.set(ordinal, winner);
      }
    }
  }
}

export function buildShowProfile(show, modules) {
  const sections = [];
  const intro = [];
  const winners = new Map();
  const usedIds = new Set();
  let current;
  let seasonsTitle = 'Сезоны шоу';
  let seasonDetails = [];

  function startSection(title, id) {
    let uniqueId = id;
    for (let suffix = 2; usedIds.has(uniqueId); suffix++) uniqueId = `${id}-${suffix}`;
    usedIds.add(uniqueId);
    current = { id: uniqueId, title, blocks: [], links: [], aliases: [] };
    sections.push(current);
    return current;
  }

  function appendTextModule(module, index, title) {
    const template = htmlTemplate(module.data?.content ?? module.data?.content_html);
    recordSeasonWinners(template, winners);
    const lead = index === 0 && (!title || cleanTitle(title) === cleanTitle(show.title));
    const baseId = `section-${module.id || index}`;
    const authoredAnchor = module.data?.anchor_id;
    const titleSectionId = titleId(title);
    let segment = [];
    let segmentSection = null;
    let segmentIndex = 0;
    if (titleSectionId === 'seasons') seasonsTitle = title;

    function flush() {
      const output = htmlTemplate();
      output.content.append(...segment.map(node => node.cloneNode(true)));
      const html = output.innerHTML.trim();
      if (html) {
        if (segmentSection) segmentSection.blocks.push({ html });
        else if (lead) intro.push({ html });
        else if (title) {
          const section = startSection(title, authoredAnchor || titleSectionId || baseId);
          section.blocks.push({ html });
        }
        else if (current) current.blocks.push({ html });
        else intro.push({ html });
      }
      segment = [];
    }

    for (const node of template.content.childNodes) {
      const heading = sectionHeading(node);
      if (!heading) {
        if (node.nodeType !== 8) segment.push(node);
        continue;
      }
      flush();
      segmentIndex++;
      segmentSection = startSection(heading, titleId(heading) || node.id || `${baseId}-${segmentIndex}`);
      for (const alias of [node, ...node.querySelectorAll('[id], a[name]')]) {
        const id = alias.id || alias.getAttribute('name');
        if (id && id !== segmentSection.id) segmentSection.aliases.push(id);
      }
      for (const link of node.querySelectorAll('a[href]')) {
        const href = link.getAttribute('href');
        segmentSection.links.push({ href, title: CHILD_LINKS[segmentSection.id] || cleanText(link) || heading });
      }
    }
    flush();
  }

  modules.forEach((module, index) => {
    const { data = {}, type } = module;
    const title = moduleTitle(module);
    const fallbackId = `section-${module.id || index}`;
    if (type === 'text_block' && !data.collapsed) {
      appendTextModule(module, index, title);
      return;
    }
    if (type === 'text_block' && data.collapsed && EPISODE_PREFIX.test(title)) {
      if (current?.id !== 'episodes') startSection('Статистика выпусков', 'episodes');
      current.blocks.push({ module, disclosure: title.replace(EPISODE_PREFIX, '') });
      return;
    }
    if ((type === 'table' && !data.rows?.length) || (type === 'participants' && !data.items?.length)) return;
    if (type === 'table' && data.collapsed && current?.id === 'participant-statistics') {
      current.blocks.push({ module, disclosure: title });
      return;
    }
    const defaultTitle = type === 'participants' || type === 'cast_list' ? 'Участники' : '';
    const sectionTitle = title || defaultTitle;
    const section = sectionTitle ? startSection(sectionTitle, titleId(sectionTitle) || fallbackId) : current;
    const block = { module, disclosure: data.collapsed ? title || 'Подробнее' : undefined };
    if (section) section.blocks.push(block);
    else intro.push(block);
  });

  if (show.description) {
    const description = cleanText(htmlTemplate(show.description).content);
    const introText = intro.map(block => cleanText(htmlTemplate(block.html ?? block.module?.data?.content).content));
    if (description && !introText.some(value => value.includes(description))) intro.unshift({ html: show.description });
  }
  const seasonCards = [];
  const remainingChildren = [];
  for (const child of show.children || []) {
    if (!child.full_path && !child.slug) continue;
    const href = showChildPath(child);
    const number = Number(/^season[-_]?(\d+)$/i.exec(child.slug || href.split('/').at(-1))?.[1]);
    if (number > 0) {
      const ordinal = SEASON_ORDINALS[number - 1];
      const winner = winners.get(href) || winners.get(ordinal?.replaceAll('ё', 'е').toLowerCase());
      seasonCards.push({ href, title: ordinal ? `${ordinal} сезон` : `${number}-й сезон`, winner, number });
    } else {
      const section = sections.find(entry => entry.id === CHILD_SECTIONS[child.slug]);
      if (!section) remainingChildren.push({ href, title: child.title || child.name || child.slug });
      else if (!section.links.some(link => link.href === href) && !section.blocks.some(({ html }) => html?.includes(`href="${href}"`))) {
        section.links.push({ href, title: CHILD_LINKS[section.id] });
      }
    }
  }
  if (seasonCards.length) {
    const existing = sections.findIndex(section => section.id === 'seasons');
    const seasonSection = existing === -1 ? startSection(seasonsTitle, 'seasons') : sections[existing];
    sections.splice(existing === -1 ? sections.length - 1 : existing, 1);
    seasonSection.cards = seasonCards.sort((first, second) => first.number - second.number);
    seasonDetails = seasonSection.blocks;
    seasonSection.blocks = [];
    for (const { html } of seasonDetails) {
      if (!html) continue;
      const copy = cleanText(htmlTemplate(html).content);
      const premiere = /(?:ид[её]т|начался)\s+(\p{L}+)\s+сезон[^.]*?стартовавш\p{L}*\s+(\d{1,2}\s+\p{L}+\s+\d{4}\s+года)/iu.exec(copy);
      if (!premiere) continue;
      const number = SEASON_ORDINALS.findIndex(ordinal => ordinal.toLowerCase() === premiere[1].toLowerCase()) + 1;
      const season = seasonCards.find(card => card.number === number);
      if (season && !season.winner) season.note = `Премьера — ${premiere[2]}`;
    }
    sections.unshift(seasonSection);
  }
  if (remainingChildren.length) startSection('Разделы', 'subpages').links = remainingChildren;

  return { intro, seasonDetails, sections: sections.filter(section => section.blocks.length || section.links.length || section.cards?.length) };
}

export function showHtmlWithTables(markup, title) {
  const template = htmlTemplate(markup);
  const tables = [...template.content.querySelectorAll('table')];
  for (const [index, table] of tables.entries()) {
    if (table.parentElement?.classList.contains('hp-show-table-scroll')) continue;
    const firstRow = table.rows[0];
    const episode = /^выпуск$/i.test(cleanText(firstRow?.cells[0])) ? cleanText(firstRow.cells[1]) : '';
    if (episode) {
      table.classList.add('hp-show-episode-table');
      for (const mark of table.querySelectorAll('mark[style]')) {
        if (mark.style.backgroundColor !== 'rgb(187, 247, 208)') continue;
        mark.style.removeProperty('background-color');
        if (mark.style.color === 'inherit') mark.style.removeProperty('color');
      }
    }
    const region = document.createElement('div');
    region.className = 'hp-show-table-scroll';
    region.setAttribute('role', 'region');
    const label = cleanText(table.caption) || (tables.length > 1 ? `${title}, таблица ${index + 1}` : title);
    region.setAttribute('aria-label', episode ? `Выпуск ${episode}` : label);
    region.tabIndex = 0;
    table.before(region);
    region.append(table);
  }
  return template.innerHTML;
}
