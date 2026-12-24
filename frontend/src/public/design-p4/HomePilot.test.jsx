import { attachHomeNewsLayout } from '../pages/homeNewsLayout';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import HomePage from '../pages/HomePage';
import HomeSeasonSlider from '../pages/HomeSeasonSlider';
import publicApi from '../utils/api';
import { DesignPilotFrame, DesignPilotProvider } from './DesignPilot';
import HeaderAdSlot from '../components/HeaderAdSlot';
import { PublicPreviewProvider } from '../utils/previewMode';

jest.mock('../utils/api', () => ({ __esModule: true, default: {
  getHomeData: jest.fn(), getHomePoll: jest.fn(), voteHomePoll: jest.fn(), cancelHomePollVote: jest.fn(),
} }));
let host;
let root;
const seasons = [
  { path: '/kvn/vl-kvn/vl-2026', title: 'Высшая лига КВН · 2026', summary: '20 команд · 11 игр', links: [{ label: 'Участники', path: '/kvn/vl-kvn/vl-2026#p4-season-teams' }] },
  { path: '/shows/zvezdy-ntv/season3', title: 'Звёзды (НТВ) · 3-й сезон', summary: '11 конкурсных команд', links: [{ label: 'Все сезоны', path: '/shows/zvezdy-ntv' }] },
];
function snapshot() {
  return {
    settings: { title: 'Энциклопедия юмора', links: [],
      news: { enabled: true, title: 'Новости', more_label: 'Все новости', mode: 'auto' },
      articles: { enabled: true, title: 'Статьи', more_label: 'Все статьи', mode: 'auto' },
      random_enabled: true, random_title: 'Наугад', cards: ['person', 'team', 'show', 'quiz', 'poll'].map(kind => ({ kind, enabled: true, mode: 'auto' })),
    },
    news: [{ slug: 'news', title: 'Новость', published_at: '2026-12-08T10:00:00Z' }],
    articles: [{ slug: 'article', title: 'Статья', cover_image: '/images/article.jpg', published_at: '2026-12-07T10:00:00Z' }],
    random: ['person', 'team', 'show', 'quiz'].map(kind => [kind, { slug: kind, title: `Случайный ${kind}`, photo: '/images/person.jpg', questions_count: kind === 'quiz' ? 15 : undefined }]),
    poll: null, seasons, recent_updates: [],
  };
}
const renderHome = () => act(async () => root.render(<MemoryRouter><DesignPilotProvider><HomePage /></DesignPilotProvider></MemoryRouter>));
beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
  publicApi.getHomeData.mockResolvedValue({ data: snapshot() });
  publicApi.getHomePoll.mockResolvedValue({ data: null });
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); host.remove(); jest.clearAllMocks(); jest.useRealTimers(); });

test('one public snapshot supplies seasons, random cards, news before articles, covers and dates', async () => {
  await renderHome();
  expect(publicApi.getHomeData).toHaveBeenCalledTimes(1);
  const sections = [...host.querySelectorAll('.hp-p4-home > section, .hp-p4-home-grid > section, .hp-home-editorial-right > section')].map(section => section.getAttribute('aria-labelledby') || section.getAttribute('aria-label'));
  expect(sections).toEqual(['Сезоны проектов', 'p4-home-random', 'p4-home-news', 'p4-home-articles']);
  expect(host.querySelector('.hp-p4-home-random').children).toHaveLength(4);
  expect(host.querySelector('a[href="/people/person"] img').getAttribute('src')).toBe('/images/person.jpg');
  expect(host.querySelector('a[href="/articles/article"] time').textContent).toBe('07.12.2026');
  expect(host.querySelector('.hp-p4-home-card--quiz small').textContent).toBe('Квиз · 15 вопросов');
  expect(host.querySelector('[aria-labelledby="p4-home-updates"]')).toBeNull();
});

test('places the single home banner after catalog quick links and before page content', async () => {
  const data = snapshot();
  data.settings.links = [{ label: 'Люди', path: '/people' }, { label: 'Команды', path: '/teams' }];
  publicApi.getHomeData.mockResolvedValue({ data });
  await act(async () => root.render(<MemoryRouter><DesignPilotProvider>
    <DesignPilotFrame banner={<HeaderAdSlot framed />}><HomePage /></DesignPilotFrame>
  </DesignPilotProvider></MemoryRouter>));
  const links = host.querySelector('nav[aria-label="Каталоги"]');
  const banner = links.nextElementSibling;
  expect(banner.hasAttribute('data-hp-header-ad-host')).toBe(true);
  expect(banner.parentElement.nextElementSibling.querySelector('main .hp-home-seasons')).not.toBeNull();
  expect(host.querySelectorAll('[data-hp-header-ad-host]')).toHaveLength(1);
});

test('local ad layout places the second strip between discovery and news/articles', async () => {
  const original = process.env.REACT_APP_AD_LAYOUT_PREVIEW;
  process.env.REACT_APP_AD_LAYOUT_PREVIEW = 'true';
  try {
    const browser = { location: { hostname: 'localhost', pathname: '/' }, localStorage };
    await act(async () => root.render(<MemoryRouter><PublicPreviewProvider browserWindow={browser}>
      <DesignPilotProvider><HomePage /></DesignPilotProvider>
    </PublicPreviewProvider></MemoryRouter>));
    const strip = host.querySelector('[data-hp-ad-preview="inline"]');
    expect(strip.previousElementSibling.classList.contains('hp-p4-home-discovery')).toBe(true);
    expect(strip.nextElementSibling.classList.contains('hp-p4-home-grid')).toBe(true);
    expect(host.querySelectorAll('[data-hp-ad-preview="inline"]')).toHaveLength(1);
  } finally {
    if (original === undefined) delete process.env.REACT_APP_AD_LAYOUT_PREVIEW;
    else process.env.REACT_APP_AD_LAYOUT_PREVIEW = original;
  }
});

test('server snapshot supplies first React frame without requesting another selection', async () => {
  const fallback = document.createElement('div');
  fallback.id = 'html-pilot-fallback';
  fallback.dataset.path = '/';
  const script = document.createElement('script');
  script.id = 'hp-home-data';
  script.type = 'application/json';
  script.textContent = JSON.stringify(snapshot());
  fallback.appendChild(script);
  document.body.appendChild(fallback);
  try {
    await renderHome();
    expect(host.querySelector('a[href="/news/news"]')).not.toBeNull();
    expect(publicApi.getHomeData).not.toHaveBeenCalled();
  } finally { fallback.remove(); }
});

test('shuffle replaces automatic cards only and retains manual selection, feeds and poll vote', async () => {
  const first = snapshot();
  first.settings.cards.find(card => card.kind === 'team').mode = 'manual';
  const poll = { id: 'poll', status: 'published', question: 'Вопрос?', options: [{ id: 'a', text: 'КВН' }, { id: 'b', text: 'Стендап' }], selected_option_id: 'b', results_visible: true, can_vote: false };
  publicApi.getHomePoll.mockResolvedValue({ data: poll });
  const fresh = snapshot();
  fresh.random = fresh.random.map(([kind, item]) => [kind, { ...item, slug: `new-${kind}`, title: `Новый ${kind}` }]);
  fresh.settings.cards = first.settings.cards;
  fresh.random = fresh.random.map(([kind, item]) => kind === 'team' ? first.random.find(([type]) => type === 'team') : [kind, item]);
  fresh.news = [{ slug: 'unrelated', title: 'Другая новость' }];
  publicApi.getHomeData.mockResolvedValueOnce({ data: first }).mockResolvedValueOnce({ data: fresh });
  await renderHome();
  const pollCard = host.querySelector('[data-poll-id="poll"]');
  const news = host.querySelector('a[href="/news/news"]');
  await act(async () => host.querySelector('.hp-home-shuffle').click());
  expect(publicApi.getHomeData).toHaveBeenLastCalledWith({ exclude: 'person:person,show:show,quiz:quiz' });
  expect(host.querySelector('a[href="/kvn/teams/team"]')).not.toBeNull();
  expect(host.querySelector('a[href="/people/new-person"]')).not.toBeNull();
  expect(host.querySelector('a[href="/news/news"]')).toBe(news);
  expect(host.querySelector('[data-poll-id="poll"]')).toBe(pollCard);
  expect(pollCard.querySelector('[data-selected="true"]').textContent).toContain('Стендап');
  expect(publicApi.getHomePoll).toHaveBeenCalledTimes(1);
});

test('return sends cached slugs to the server for publication checks', async () => {
  await renderHome();
  await act(async () => root.unmount());
  root = createRoot(host);
  await renderHome();
  expect(publicApi.getHomeData).toHaveBeenLastCalledWith({ prefer: 'person:person,team:team,show:show,quiz:quiz' });
});

test('manual-only cards hide shuffle and manual feed order remains intact', async () => {
  const data = snapshot();
  data.settings.cards.forEach(card => { card.mode = 'manual'; });
  data.settings.news.mode = 'manual';
  data.news = [{ slug: 'older', title: 'Старшая', published_at: '2020-01-01' }, ...data.news];
  publicApi.getHomeData.mockResolvedValue({ data });
  await renderHome();
  expect(host.querySelector('.hp-home-shuffle')).toBeNull();
  expect([...host.querySelectorAll('.hp-p4-news-list strong')].map(node => node.textContent)).toEqual(['Старшая', 'Новость']);
});

test('poll vote remains immediate, server-confirmed and cancellable', async () => {
  const open = { id: 'poll', question: 'Вопрос?', status: 'published', options: [{ id: 'a', text: 'КВН', percent: 60 }, { id: 'b', text: 'Стендап', percent: 40 }], can_vote: true, results_visible: false };
  publicApi.getHomePoll.mockResolvedValue({ data: open });
  publicApi.voteHomePoll.mockResolvedValue({ data: { ...open, can_vote: false, selected_option_id: 'b', results_visible: true } });
  publicApi.cancelHomePollVote.mockResolvedValue({ data: open });
  await renderHome();
  const card = host.querySelector('[data-poll-id="poll"]');
  await act(async () => card.querySelector('button[value="b"]').click());
  expect(publicApi.voteHomePoll).toHaveBeenCalledWith('poll', 'b');
  expect(card.querySelector('[data-selected="true"]').textContent).toContain('Стендап');
  await act(async () => card.querySelector('[aria-label="Отменить голос"]').click());
  expect(publicApi.cancelHomePollVote).toHaveBeenCalledWith('poll');
  expect(card.querySelectorAll('button.hp-home-poll-choice')).toHaveLength(2);
});

test('slider advances at 8 seconds, pauses, and explicitly resumes while its button retains focus', async () => {
  jest.useFakeTimers();
  await act(async () => root.render(<MemoryRouter><HomeSeasonSlider seasons={seasons} /></MemoryRouter>));
  const slides = () => [...host.querySelectorAll('.hp-home-season-slide')];
  expect(slides().map(node => node.hidden)).toEqual([false, true]);
  await act(async () => jest.advanceTimersByTime(8000));
  expect(slides().map(node => node.hidden)).toEqual([true, false]);
  await act(async () => { const pause = host.querySelector('[aria-label="Приостановить смену проектов"]'); pause.focus(); pause.click(); });
  await act(async () => jest.advanceTimersByTime(16000));
  expect(slides()[1].hidden).toBe(false);
  await act(async () => host.querySelector('[aria-label="Продолжить смену проектов"]').click());
  await act(async () => jest.advanceTimersByTime(8000));
  expect(slides()[0].hidden).toBe(false);
});

test('reduced motion disables automatic changes, manual controls still work', async () => {
  jest.useFakeTimers();
  const previous = window.matchMedia;
  window.matchMedia = () => ({ matches: true });
  try {
    await act(async () => root.render(<MemoryRouter><HomeSeasonSlider seasons={seasons} /></MemoryRouter>));
    await act(async () => jest.advanceTimersByTime(16000));
    expect(host.querySelectorAll('.hp-home-season-slide')[0].hidden).toBe(false);
    await act(async () => host.querySelector('[aria-label="Следующий проект"]').click());
    expect(host.querySelectorAll('.hp-home-season-slide')[1].hidden).toBe(false);
  } finally { window.matchMedia = previous; }
});
test('pilot sends one immediate vote, waits for the server, and restores the same choice after cancellation', async () => {
  const open = {
    id: 'poll', question: 'Что вы смотрите?', status: 'published', options: [
      { id: 'a', text: 'КВН', percent: 80 },
      { id: 'b', text: 'Стендап', percent: 20 },
    ], can_vote: true, archive_mode: false, results_visible: true, selected_option_id: null,
  };
  publicApi.getHomePoll.mockResolvedValue({ data: open });
  let resolveVote;
  publicApi.voteHomePoll.mockImplementationOnce(() => new Promise(resolve => { resolveVote = resolve; }));
  publicApi.cancelHomePollVote
    .mockRejectedValueOnce({ response: { status: 503 } })
    .mockResolvedValueOnce({ data: open });
  await act(async () => root.render(<MemoryRouter initialEntries={['/?design=p4']}><DesignPilotProvider><HomePage /></DesignPilotProvider></MemoryRouter>));
  const card = host.querySelector('[data-poll-id="poll"]');
  const row = card.closest('.hp-p4-home-random');
  const quizCover = row.querySelector('.hp-p4-home-card--quiz img');
  const answers = card.querySelectorAll('button.hp-home-poll-choice');
  const results = () => card.querySelectorAll('.hp-home-poll-result:not([aria-hidden="true"])');
  expect(row.children).toHaveLength(5);
  expect(results()).toHaveLength(0);
  expect(card.querySelector('.hp-home-poll-fill')).toBeNull();
  expect(card.querySelector('[aria-label="Отменить голос"]')).toBeNull();

  await act(async () => {
    answers[1].focus();
    answers[1].click();
    answers[0].click();
  });
  expect(publicApi.voteHomePoll).toHaveBeenCalledTimes(1);
  expect(publicApi.voteHomePoll).toHaveBeenCalledWith('poll', 'b');
  expect(card.getAttribute('aria-busy')).toBe('true');
  expect(results()).toHaveLength(0);

  await act(async () => resolveVote({ data: { ...open, can_vote: false, selected_option_id: 'b' } }));
  const cancel = card.querySelector('[aria-label="Отменить голос"]');
  expect(document.activeElement).toBe(cancel);
  expect([...results()].map(item => item.textContent)).toEqual(['КВН80%', 'Стендап · ваш ответ20%']);
  expect(results()[1].getAttribute('data-selected')).toBe('true');

  await act(async () => cancel.click());
  expect(card.querySelector('[role="alert"]')?.textContent).toBe('Отмена не удалась.');
  expect(document.activeElement).toBe(cancel);
  expect(results()).toHaveLength(2);

  await act(async () => cancel.click());
  expect(publicApi.cancelHomePollVote).toHaveBeenCalledWith('poll');
  expect(results()).toHaveLength(0);
  expect(document.activeElement).toBe(card.querySelector('.hp-home-poll-choice[value="b"]'));
  expect(row.querySelector('.hp-p4-home-card--quiz img')).toBe(quizCover);
});

test('a refreshed anonymous session after unauthorized cancellation does not confirm the old vote was removed', async () => {
  const open = {
    id: 'poll', question: 'Что вы смотрите?', status: 'published',
    options: [{ id: 'a', text: 'КВН', percent: 60 }, { id: 'b', text: 'Стендап', percent: 40 }],
    selected_option_id: null, can_vote: true, results_visible: false,
  };
  publicApi.getHomePoll
    .mockResolvedValueOnce({ data: { ...open, selected_option_id: 'b', can_vote: false, results_visible: true } })
    .mockResolvedValueOnce({ data: open });
  publicApi.cancelHomePollVote.mockRejectedValueOnce({ response: { status: 401 } });
  await act(async () => root.render(<MemoryRouter initialEntries={['/?design=p4']}><DesignPilotProvider><HomePage /></DesignPilotProvider></MemoryRouter>));
  const card = host.querySelector('[data-poll-id="poll"]');
  await act(async () => card.querySelector('[aria-label="Отменить голос"]').click());
  expect(publicApi.getHomePoll).toHaveBeenCalledTimes(2);
  expect(publicApi.cancelHomePollVote).toHaveBeenCalledTimes(1);
  expect(card.querySelector('[role="status"]').textContent).toBe('');
  expect(card.querySelector('[role="alert"]').textContent).toBe('Отмена не удалась.');
  expect(card.querySelectorAll('.hp-home-poll-choice')).toHaveLength(2);
  expect(card.querySelector('.hp-home-poll-result')).toBeNull();
});

test('slider suspends on hover, keyboard focus and hidden tab, and keeps vertical swipes alone', async () => {
  jest.useFakeTimers();
  await act(async () => root.render(<MemoryRouter><HomeSeasonSlider seasons={seasons} /></MemoryRouter>));
  const slider = host.querySelector('.hp-home-seasons');
  const first = () => !host.querySelectorAll('.hp-home-season-slide')[0].hidden;
  await act(async () => slider.dispatchEvent(new MouseEvent('mouseover', { bubbles: true })));
  await act(async () => jest.advanceTimersByTime(8000));
  expect(first()).toBe(true);
  await act(async () => slider.dispatchEvent(new MouseEvent('mouseout', { bubbles: true, relatedTarget: document.body })));
  await act(async () => host.querySelector('[aria-label="Следующий проект"]').focus());
  await act(async () => jest.advanceTimersByTime(8000));
  expect(first()).toBe(true);
  await act(async () => document.activeElement.blur());
  const descriptor = Object.getOwnPropertyDescriptor(document, 'hidden');
  try {
    Object.defineProperty(document, 'hidden', { configurable: true, value: true });
    await act(async () => document.dispatchEvent(new Event('visibilitychange')));
    await act(async () => jest.advanceTimersByTime(8000));
    expect(first()).toBe(true);
    Object.defineProperty(document, 'hidden', { configurable: true, value: false });
    await act(async () => document.dispatchEvent(new Event('visibilitychange')));
    await act(async () => jest.advanceTimersByTime(8000));
    expect(first()).toBe(false);
  } finally {
    if (descriptor) Object.defineProperty(document, 'hidden', descriptor);
    else delete document.hidden;
  }
  const swipe = async (endX, endY) => {
    const start = new Event('touchstart', { bubbles: true });
    Object.defineProperty(start, 'touches', { value: [{ clientX: 100, clientY: 100 }] });
    const end = new Event('touchend', { bubbles: true });
    Object.defineProperty(end, 'changedTouches', { value: [{ clientX: endX, clientY: endY }] });
    await act(async () => { slider.dispatchEvent(start); slider.dispatchEvent(end); });
  };
  await swipe(105, 200);
  expect(first()).toBe(false);
  await swipe(20, 100);
  expect(first()).toBe(true);
});

test('no projects hides the slider and a single project has no rotation controls', async () => {
  await act(async () => root.render(<MemoryRouter><HomeSeasonSlider seasons={[]} /></MemoryRouter>));
  expect(host.querySelector('.hp-home-seasons')).toBeNull();
  await act(async () => root.render(<MemoryRouter><HomeSeasonSlider seasons={seasons.slice(0, 1)} /></MemoryRouter>));
  expect(host.querySelector('.hp-home-season-controls')).toBeNull();
});

test('shuffle removes withdrawn auto and manual cards and adds newly available kinds without changing other blocks', async () => {
  const first = snapshot();
  first.settings.cards.find(card => card.kind === 'team').mode = 'manual';
  first.random = first.random.filter(([kind]) => kind !== 'show');
  const fresh = snapshot();
  fresh.settings.cards = first.settings.cards;
  fresh.random = fresh.random.filter(([kind]) => !['person', 'team'].includes(kind));
  publicApi.getHomeData.mockResolvedValueOnce({ data: first }).mockResolvedValueOnce({ data: fresh });
  await renderHome();
  const article = host.querySelector('a[href="/articles/article"]');
  const slider = host.querySelector('.hp-home-seasons');
  await act(async () => host.querySelector('[aria-label="Следующий проект"]').click());
  await act(async () => host.querySelector('.hp-home-shuffle').click());
  expect(host.querySelector('a[href="/people/person"]')).toBeNull();
  expect(host.querySelector('a[href="/kvn/teams/team"]')).toBeNull();
  expect(host.querySelector('a[href="/shows/show"]')).not.toBeNull();
  expect(host.querySelector('a[href="/articles/article"]')).toBe(article);
  expect(host.querySelector('.hp-home-seasons')).toBe(slider);
  expect(host.querySelectorAll('.hp-home-season-slide')[1].hidden).toBe(false);
});

test('recent changes share the feed grid after news and articles in document order', async () => {
  const data = snapshot();
  data.recent_updates = [{ title: 'Подтверждённая правка', kind: 'Человек', path: '/people/edit', at: '2026-09-28T10:00:00Z', reason: 'Уточнён год рождения' }];
  publicApi.getHomeData.mockResolvedValue({ data });
  await renderHome();
  const grid = host.querySelector('.hp-p4-home-grid');
  expect([...grid.querySelectorAll(':scope > section, .hp-home-editorial-right > section')].map(node => node.getAttribute('aria-labelledby'))).toEqual(['p4-home-news', 'p4-home-articles', 'p4-home-updates']);
  expect(grid.querySelector('[aria-labelledby="p4-home-updates"] time').textContent).toBe('28.09.2026');
  expect(grid.querySelector('.hp-home-update-text p').textContent).toBe('Уточнён год рождения');
});

test('inactive long-titled slides remain inert and hidden to assistive technology', async () => {
  const long = seasons.map(season => ({ ...season, title: `${season.title} с длинным названием проекта` }));
  await act(async () => root.render(<MemoryRouter><HomeSeasonSlider seasons={long} /></MemoryRouter>));
  const second = host.querySelectorAll('.hp-home-season-slide')[1];
  expect(second.hasAttribute('inert')).toBe(true);
  expect(second.getAttribute('aria-hidden')).toBe('true');
  await act(async () => host.querySelector('[aria-label="Следующий проект"]').click());
  expect(second.hasAttribute('inert')).toBe(false);
  expect(second.getAttribute('aria-hidden')).toBe('false');
});

function layoutFixture({ heights = Array(12).fill(40), available = 400, mode = 'auto', mobile = false, updates = 0 } = {}) {
  const grid = document.createElement('div');
  grid.innerHTML = `<section aria-labelledby="p4-home-news"><div><a class="hp-p4-editorial-link" href="/news">Все новости</a></div><ul class="hp-p4-news-list" data-mode="${mode}">${heights.map((height, index) => `<li><a href="/news/n${index}">Новость ${index}</a></li>`).join('')}</ul></section><div class="hp-home-editorial-right"><a class="hp-p4-home-card" href="/articles/a">Статья</a><section class="hp-p4-home-updates"><ul>${Array.from({ length: updates }, (_, index) => `<li>Правка ${index}</li>`).join('')}</ul></section></div>`;
  document.body.appendChild(grid);
  const rows = [...grid.querySelectorAll('.hp-p4-news-list > li')];
  const list = grid.querySelector('ul');
  const right = grid.querySelector('.hp-home-editorial-right');
  const media = { matches: mobile, addEventListener: jest.fn(), removeEventListener: jest.fn() };
  const oldMedia = window.matchMedia;
  window.matchMedia = () => media;
  const queue = [];
  const raf = jest.spyOn(window, 'requestAnimationFrame').mockImplementation(callback => { queue.push(callback); return queue.length; });
  const cancel = jest.spyOn(window, 'cancelAnimationFrame').mockImplementation(() => {});
  let space = available;
  let width = 1000;
  grid.getBoundingClientRect = () => ({ width });
  right.getBoundingClientRect = () => ({ top: 100, bottom: 150 + space, height: 50 + space });
  list.getBoundingClientRect = () => ({ top: 150 });
  rows.forEach((row, index) => { row.getBoundingClientRect = () => ({ height: heights[index] }); });
  let stop;
  return {
    grid, rows, right, media,
    visible: () => rows.filter(row => !row.hidden),
    attach: () => { stop = attachHomeNewsLayout(grid); },
    resize: value => { space = value; window.dispatchEvent(new Event('resize')); while (queue.length) queue.shift()(); },
    flush: () => { while (queue.length) queue.shift()(); },
    width: value => { width = value; },
    close: () => { stop?.(); raf.mockRestore(); cancel.mockRestore(); window.matchMedia = oldMedia; grid.remove(); },
  };
}

test.each([[0, 180, 4], [1, 260, 6], [2, 260, 6], [4, 420, 10]])('fits complete news rows beside %i approved update cards', (_updates, available, expected) => {
  const fixture = layoutFixture({ available, updates: _updates });
  try {
    fixture.attach();
    expect(fixture.visible()).toHaveLength(expected);
    expect(fixture.rows.slice(expected).every(row => row.hidden)).toBe(true);
    expect(fixture.grid.querySelector('.hp-home-news--measuring')).toBeNull();
  } finally { fixture.close(); }
});

test('long news headings reduce the count and a resize can restore rows up to the maximum ten', () => {
  const fixture = layoutFixture({ heights: [90, 60, 100, 50, 80, 40, 40, 40, 40, 40, 40], available: 260 });
  try {
    fixture.attach();
    expect(fixture.visible()).toHaveLength(3);
    fixture.resize(1000);
    expect(fixture.visible()).toHaveLength(10);
    fixture.resize(160);
    expect(fixture.visible()).toHaveLength(2);
  } finally { fixture.close(); }
});

test('hiding a focused news row moves focus to the complete feed instead of leaving an unreachable link', () => {
  const fixture = layoutFixture({ available: 420 });
  try {
    fixture.attach();
    fixture.rows[8].querySelector('a').focus();
    fixture.resize(120);
    expect(fixture.visible()).toHaveLength(3);
    expect(document.activeElement).toBe(fixture.grid.querySelector('.hp-p4-editorial-link'));
    expect(fixture.rows[8].hidden).toBe(true);
  } finally { fixture.close(); }
});

test('mobile shows five news while a manual desktop selection keeps its complete order', () => {
  const fixture = layoutFixture({ mode: 'manual', mobile: true });
  try {
    fixture.attach();
    expect(fixture.visible()).toHaveLength(5);
    fixture.media.matches = false;
    fixture.resize(120);
    expect(fixture.visible()).toHaveLength(12);
    expect(fixture.rows.map(row => row.textContent)).toEqual(Array.from({ length: 12 }, (_, index) => `Новость ${index}`));
  } finally { fixture.close(); }
});

test('a hidden React root does not turn zero measurements into an empty selection', () => {
  const fixture = layoutFixture({ available: 200 });
  try {
    fixture.width(0);
    fixture.attach();
    expect(fixture.visible()).toHaveLength(10);
    fixture.width(1000);
    fixture.resize(200);
    expect(fixture.visible()).toHaveLength(5);
  } finally { fixture.close(); }
});

test('a late font load recalculates complete rows without leaving the measurement class behind', () => {
  const descriptor = Object.getOwnPropertyDescriptor(document, 'fonts');
  const fonts = new EventTarget();
  Object.defineProperty(document, 'fonts', { configurable: true, value: fonts });
  const heights = Array(10).fill(40);
  const fixture = layoutFixture({ heights, available: 200 });
  try {
    fixture.attach();
    expect(fixture.visible()).toHaveLength(5);
    heights[0] = 90;
    fonts.dispatchEvent(new Event('loadingdone'));
    fixture.flush();
    expect(fixture.visible()).toHaveLength(3);
    expect(fixture.grid.querySelector('.hp-home-news--measuring')).toBeNull();
  } finally {
    fixture.close();
    if (descriptor) Object.defineProperty(document, 'fonts', descriptor);
    else delete document.fonts;
  }
});

test('important news starts with an accessible mark attached to the first word', async () => {
  const data = snapshot();
  data.news = [{ slug: 'important', title: '«Негоден» — чемпионы Высшей лиги КВН 2025!', important: true }];
  publicApi.getHomeData.mockResolvedValue({ data });
  await renderHome();
  const title = host.querySelector('a[href="/news/important"] strong');
  expect(title.textContent).toBe('🔥\u00a0' + data.news[0].title);
  expect(title.firstElementChild.getAttribute('aria-label')).toBe('Важная новость');
});
