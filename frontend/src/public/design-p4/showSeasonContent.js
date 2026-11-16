import { orderedFacts } from '@/utils/media';
import { showHtmlWithTables } from './showProfileContent';

const SEASON_SECTIONS = [
  [/^команды(?:\s|$)|^участники$/iu, 'teams', 'Участники'],
  [/^(?:члены )?жюри$/iu, 'jury', 'Жюри'],
  [/^премьера(?:\s|$)/iu, 'premiere', 'Премьера и жеребьёвка'],
  [/^1\/8\s+финала$/iu, 'eighth'],
  [/^1\/4\s+финала$/iu, 'quarterfinals'],
  [/^1\/2\s+финала$/iu, 'semifinals'],
  [/^матч за (?:3-е|третье) место$/iu, 'third-place'],
  [/^финал$/iu, 'final'],
  [/^рекорды сезона$/iu, 'records'],
];
const GAME_SECTIONS = new Set(['eighth', 'quarterfinals', 'semifinals', 'third-place', 'final']);
const SECTION_ORDER = ['overview', 'teams', 'jury', 'premiere', 'battles', 'eighth', 'quarterfinals', 'semifinals', 'third-place', 'final', 'records'];
const FACT_ORDER = ['Год', 'Ведущий', 'Рефери', 'Платформа', 'Производство', 'Количество команд', 'Количество игр', 'Количество эфиров', 'Главный приз'];
const MATCH_HEADING = /^«([^»]+)»(?:\s*\([^)]+\))?\s*(\d+)?\s*:\s*(\d+)?\s*«([^»]+)»(?:\s*\([^)]+\))?$/u;
const SCORE = /^\d+(?:[.,]\d+)?$/;
const text = node => node?.textContent.trim().replace(/\s+/g, ' ') || '';
const nameKey = value => value.toLowerCase().replace(/[«»„“"]/g, '').replaceAll('ё', 'е').trim();

function hasMatchTitle(title, html) {
  return /\s+vs\s+/iu.test(title) && [...markupTemplate(html).content.querySelectorAll('li')]
    .some(item => /^эфир баттла:/iu.test(text(item)));
}

export function hasShowSeasonRounds(path, modules) {
  if (!path.includes('/') || !showSeasonNumber(path)) return false;
  return modules.some(module => {
    if (module.type !== 'text_block' || module.data?.collapsed) return false;
    const title = (module.data?.title || module.title || '').trim();
    return /^1\/[248]\s+финала$/iu.test(title) ||
      hasMatchTitle(title, module.data?.content ?? module.data?.content_html);
  });
}

function markupTemplate(html = '') {
  const template = document.createElement('template');
  template.innerHTML = html;
  return template;
}

function rangeHtml(fragment, after, before) {
  const range = document.createRange();
  range.selectNodeContents(fragment);
  if (after) range.setStartAfter(after);
  if (before) range.setEndBefore(before);
  const output = markupTemplate();
  output.content.append(range.cloneContents());
  return output.innerHTML.trim();
}

function tableScores(table) {
  const [header, ...rows] = table.rows;
  if (!header) return [];
  const labels = [...header.cells].map(cell => text(cell).toLowerCase());
  const teamColumn = labels.indexOf('команда');
  const scoreColumn = labels.findIndex(label => /^(итого|сумма)$/.test(label));
  if (teamColumn < 0 || scoreColumn < 0) return [];
  return rows.flatMap(row => {
    const name = text(row.cells[teamColumn]);
    const score = text(row.cells[scoreColumn]);
    return name && SCORE.test(score) ? [{ name, score, value: Number(score.replace(',', '.')), row, teamColumn, scoreColumn }] : [];
  });
}

function leadingTeam(results) {
  const sorted = [...results].sort((first, second) => second.value - first.value);
  return sorted[0]?.value > (sorted[1]?.value ?? -Infinity) ? sorted[0] : null;
}

function extractGames(template) {
  const fragment = template.content;
  const headings = [...fragment.querySelectorAll('strong, b')]
    .filter(node => !node.closest('table') && MATCH_HEADING.test(text(node)));
  if (!headings.length) return null;
  const games = headings.map((heading, index) => {
    const [, home, homeScore, awayScore, away] = MATCH_HEADING.exec(text(heading));
    const html = rangeHtml(fragment, heading, headings[index + 1]);
    const details = markupTemplate(html);
    const table = details.content.querySelector('table');
    const results = table ? tableScores(table) : [];
    const scores = [home, away].map((name, index) =>
      results.find(result => nameKey(result.name) === nameKey(name))?.score || [homeScore, awayScore][index]);
    return {
      title: `${home} — ${away}`,
      score: scores.every(Boolean) ? scores.join(' : ') : '',
      html,
    };
  });
  return { games, intro: rangeHtml(fragment, null, headings[0]) };
}

function editorialFacts(show, sections) {
  const facts = Object.fromEntries(orderedFacts(show.facts, show.facts_order));
  const overview = markupTemplate(sections.get('overview')?.html);
  const overviewText = text(overview.content);
  const premiereText = text(markupTemplate(sections.get('premiere')?.html).content);
  const year = /\b(?:19|20)\d{2}\b/.exec(premiereText || overviewText)?.[0];
  const refereePrefix = /^рефери всех игр сезона\s*[—–-]\s*/iu;
  const refereeLine = [...overview.content.querySelectorAll('p, div')].map(text).find(line => refereePrefix.test(line));
  const referee = refereeLine?.replace(refereePrefix, '').replace(/[.!?]$/u, '');
  const prize = /главный приз\s*[—–-]\s*([\d\s]+\s*₽)/iu.exec(overviewText)?.[1];
  const teams = markupTemplate(sections.get('teams')?.html).content.querySelectorAll('li').length;
  const games = [...sections.values()].filter(section => GAME_SECTIONS.has(section.id))
    .reduce((total, section) => total + section.games.length, 0);
  const derived = {
    Год: year,
    Рефери: referee,
    'Количество команд': teams || undefined,
    'Количество игр': games || undefined,
    'Главный приз': prize,
  };
  const derivedLabels = new Set();
  for (const [label, value] of Object.entries(derived)) {
    if (facts[label] || !value) continue;
    facts[label] = value;
    derivedLabels.add(label);
  }
  return orderedFacts(facts, FACT_ORDER)
    .filter(([, value]) => ['string', 'number', 'boolean'].includes(typeof value) && String(value).trim())
    .map(([label, value]) => ({ label, value, richText: !derivedLabels.has(label) && typeof value === 'string' }));
}

function seasonWinner(show, sections) {
  const final = sections.get('final');
  if (!final) return null;
  const finalHtml = final.games[0]?.html || final.html;
  const table = markupTemplate(finalHtml).content.querySelector('table');
  const results = table ? tableScores(table) : [];
  const leader = leadingTeam(results);
  const names = typeof show.facts?.Победители === 'string'
    ? text(markupTemplate(show.facts.Победители).content).split(/\s+и\s+/u)
    : [leader?.name].filter(Boolean);
  if (!names.length) return null;
  const rosterLinks = [...markupTemplate(sections.get('teams')?.html).content.querySelectorAll('a[href]')];
  const winners = names.map(name => ({
    name: name.trim(),
    href: rosterLinks.find(link => nameKey(text(link)) === nameKey(name))?.getAttribute('href'),
  }));
  const opposing = results.find(result => result !== leader);
  const result = leader && (final.games.length && opposing
    ? `${leader.score} : ${opposing.score} в финале против команды «${opposing.name}»`
    : `${leader.score} баллов в финале`);
  return { winners, result };
}

export function buildShowSeason(show, modules) {
  const sections = new Map();
  const extraModules = [];
  let previousSeasons = '';
  let current;
  let battle;

  function section(id, title) {
    if (!sections.has(id)) sections.set(id, { id, title, html: '', games: [] });
    return sections.get(id);
  }

  function overview(template) {
    const { content } = template;
    const headings = [...content.children].filter(node => node.matches('h2, h3, h4'));
    const teams = headings.find(node => /^команды$/iu.test(text(node)));
    const previous = headings.find(node => /^предыдущие сезоны$/iu.test(text(node)));
    if (teams) {
      section('teams', 'Участники').html += rangeHtml(content, teams,
        previous && (teams.compareDocumentPosition(previous) & Node.DOCUMENT_POSITION_FOLLOWING) ? previous : null);
      if (teams.id && teams.id !== 'teams') section('teams', 'Участники').alias = teams.id;
    }
    if (previous) {
      previousSeasons = rangeHtml(content, previous,
        teams && (previous.compareDocumentPosition(teams) & Node.DOCUMENT_POSITION_FOLLOWING) ? teams : null);
      if (previous.id) section('overview', 'О сезоне').alias = previous.id;
    }
    for (const heading of headings) {
      if (/^(?:первый|второй|третий|четв[её]ртый|пятый) сезон$/iu.test(text(heading)) && !heading.id) heading.remove();
    }
    const firstSection = headings.find(heading => heading === previous || heading === teams);
    section('overview', 'О сезоне').html += rangeHtml(content, null, firstSection);
  }

  modules.forEach((module, index) => {
    if (module.type !== 'text_block' || module.data?.collapsed) {
      extraModules.push(module);
      return;
    }
    const title = (module.data?.title || module.title || '').trim();
    const html = module.data?.content ?? module.data?.content_html ?? '';
    const template = markupTemplate(html);
    if (index === 0 && !title) {
      current = section('overview', 'О сезоне');
      overview(template);
      return;
    }
    if (hasMatchTitle(title, html)) {
      current = section('battles', 'Баттлы');
      const items = [...template.content.querySelectorAll('li')].map(text);
      const date = items.find(item => /^эфир баттла:/iu.test(item))?.split(':').slice(1).join(':').trim();
      const score = /^результат:\s*(\d+)\s*:\s*(\d+)/iu.exec(items.find(item => /^результат:/iu.test(item)) || '');
      battle = { title: title.replace(/\s+vs\s+/i, ' — '), date, score: score ? `${score[1]} : ${score[2]}` : '', html };
      current.games.push(battle);
      return;
    }
    if (!title) {
      if (battle) battle.html += html;
      else if (current) current.html += html;
      else section('overview', 'О сезоне').html += html;
      return;
    }
    battle = null;
    const [, id = `section-${module.id || index}`, label = title] = SEASON_SECTIONS.find(([pattern]) => pattern.test(title)) || [];
    current = section(id, label);
    const matches = GAME_SECTIONS.has(id) ? extractGames(template) : null;
    if (matches) {
      current.html += matches.intro;
      current.games.push(...matches.games);
    } else {
      current.html += html;
      if (id === 'final') {
        const date = /^эфир финала:\s*(.+)/iu.exec(text(template.content.querySelector('li')))?.[1];
        if (date) current.date = date;
      }
    }
  });
  const description = text(markupTemplate(show.description).content);
  if (description) {
    const overviewSection = section('overview', 'О сезоне');
    if (!text(markupTemplate(overviewSection.html).content).includes(description)) {
      overviewSection.html = show.description + overviewSection.html;
    }
  }

  const winner = seasonWinner(show, sections);
  const facts = editorialFacts(show, sections).filter(({ label }) => !winner || label !== 'Победители');
  const orderedSections = [...SECTION_ORDER.map(id => sections.get(id)), ...[...sections.values()].filter(value => !SECTION_ORDER.includes(value.id))]
    .filter(value => value?.html || value?.games.length);
  return { sections: orderedSections, facts, winner, previousSeasons, extraModules };
}

export function showSeasonMarkup(html, label) {
  const template = markupTemplate(html);
  for (const table of template.content.querySelectorAll('table')) {
    const rows = tableScores(table);
    const winner = leadingTeam(rows);
    if (winner) winner.row.setAttribute('data-winner', '');
    if (rows.length) table.classList.add('hp-show-season-points-table');
    for (const { row, teamColumn, scoreColumn } of rows) {
      for (const cell of [...row.cells].slice(teamColumn + 1, scoreColumn + 1)) {
        if (SCORE.test(text(cell))) cell.setAttribute('data-season-points', '');
      }
    }
    const header = table.rows[0];
    const headers = [...(header?.cells || [])].map(cell => text(cell).toLowerCase());
    const roster = headers.length === 2 && headers.includes('звезда') && headers.includes('команда');
    const jury = headers.length > 2 && headers[0] === 'конкурс';
    if (!table.tHead && header && (rows.length || roster || jury)) {
      for (const cell of [...header.cells]) {
        if (cell.tagName === 'TH') continue;
        const heading = document.createElement('th');
        for (const { name, value } of cell.attributes) heading.setAttribute(name, value);
        heading.scope = 'col';
        heading.append(...cell.childNodes);
        cell.replaceWith(heading);
      }
      table.createTHead().append(header);
    }
  }
  const output = markupTemplate(showHtmlWithTables(template.innerHTML, `Таблица — ${label}`));
  for (const region of output.content.querySelectorAll('.hp-show-table-scroll')) {
    const hint = document.createElement('p');
    hint.className = 'hp-season-scroll-hint';
    hint.setAttribute('aria-hidden', 'true');
    hint.textContent = 'Прокрутить таблицу →';
    region.before(hint);
  }
  return output.innerHTML;
}

export function showSeasonNumber(path) {
  return Number(/(?:^|\/)season[-_]?(\d+)$/i.exec(path || '')?.[1]) || null;
}

export function showSeasonNeighbors(children, path) {
  const current = showSeasonNumber(path);
  if (!current) return {};
  const parent = path.slice(0, path.lastIndexOf('/'));
  const siblings = (children || []).flatMap(child => {
    const fullPath = child.full_path;
    const number = showSeasonNumber(fullPath);
    return number && fullPath.slice(0, fullPath.lastIndexOf('/')) === parent
      ? [{ number, to: `/shows/${fullPath}` }] : [];
  }).sort((first, second) => first.number - second.number);
  return {
    previous: siblings.filter(season => season.number < current).at(-1),
    next: siblings.find(season => season.number > current),
  };
}
