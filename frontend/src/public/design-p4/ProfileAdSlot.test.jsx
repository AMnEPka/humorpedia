import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Route, Routes, useNavigate } from 'react-router-dom';
import ProfileAdSlot from './ProfileAdSlot';
import TeamProfilePage from './TeamProfilePage';
import PersonDetailPage from '../pages/PersonDetailPage';
import { PublicPreviewProvider } from '../utils/previewMode';
import publicApi from '../utils/api';
import RelatedNews from '../components/RelatedNews';

jest.mock('../components/RelatedNews', () => ({ __esModule: true, default: jest.fn() }));
jest.mock('../components/RelatedArticles', () => () => null);
jest.mock('../components/RatingCard', () => () => null);
jest.mock('./TeamProfileToc', () => () => null);
jest.mock('../components/competitions/TeamParticipations', () => ({
  useTeamSeasons: () => [], TeamGames: () => null, TeamSeasonResults: () => null,
}));
jest.mock('../utils/api', () => {
  const api = { getPerson: jest.fn(), getPersonCareer: jest.fn(), getPersonShows: jest.fn() };
  return { __esModule: true, default: api, publicApi: api };
});

const desktopQuery = '(min-width: 1100px)';
const textModule = (id, title, content = title) => ({
  id, type: 'text_block', data: { title, content: `<p>${content}</p>` },
});
const chronology = { id: 'events', type: 'timeline', data: { events: [{ year: '2020', title: 'Дебют' }] } };
const person = modules => ({ _id: 'person', slug: 'komik', title: 'Комик', modules });
let host;
let root;
let navigate;
let media;
let listeners;
let originalMatchMedia;

function Navigation({ children }) {
  navigate = useNavigate();
  return children;
}

async function render(content, path = '/people/komik') {
  await act(async () => root.render(<MemoryRouter initialEntries={[path]}>
    <Navigation>{content}</Navigation>
  </MemoryRouter>));
}

async function renderPerson(modules) {
  publicApi.getPerson.mockResolvedValue({ data: person(modules) });
  await render(<Routes><Route path="/people/:slug" element={<PersonDetailPage />} /></Routes>);
  return host.querySelector('article');
}

beforeEach(() => {
  localStorage.removeItem('admin_token');
  originalMatchMedia = window.matchMedia;
  listeners = new Set();
  media = {
    matches: true,
    addEventListener: jest.fn((_, listener) => listeners.add(listener)),
    removeEventListener: jest.fn((_, listener) => listeners.delete(listener)),
  };
  window.matchMedia = query => query === desktopQuery ? media : {
    matches: false, addEventListener() {}, removeEventListener() {},
  };
  publicApi.getPersonCareer.mockResolvedValue({ data: { teams: [], roles: [] } });
  publicApi.getPersonShows.mockResolvedValue({ data: { items: [] } });
  RelatedNews.mockImplementation(() => null);
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
  window.matchMedia = originalMatchMedia;
  delete window.adfinity;
  localStorage.removeItem('admin_token');
});

test('keeps one vendor node and its injected children across rerenders and query changes', async () => {
  window.adfinity = { launchBlock: jest.fn() };
  function Slot() {
    return <ProfileAdSlot />;
  }
  await render(<Slot />);
  const vendor = host.querySelector('.adfinity_block_20913');
  vendor.appendChild(document.createElement('iframe'));
  await act(async () => navigate('/people/komik?source=catalog'));
  expect(host.querySelectorAll('.adfinity_block_20913')).toHaveLength(1);
  expect(host.querySelector('.adfinity_block_20913')).toBe(vendor);
  expect(vendor.querySelector('iframe')).not.toBeNull();
  expect(window.adfinity.launchBlock).not.toHaveBeenCalled();

  await act(async () => navigate('/people/drugoy'));
  expect(host.querySelector('.adfinity_block_20913')).not.toBe(vendor);
  expect(host.querySelector('.adfinity_block_20913 iframe')).toBeNull();
});

test('does not mount on a narrow screen and follows the 1100px media query', async () => {
  media.matches = false;
  await render(<ProfileAdSlot />);
  expect(host.querySelector('.adfinity_block_20913')).toBeNull();
  await act(async () => {
    media.matches = true;
    listeners.forEach(listener => listener(media));
  });
  expect(host.querySelectorAll('.adfinity_block_20913')).toHaveLength(1);
  await act(async () => {
    media.matches = false;
    listeners.forEach(listener => listener(media));
  });
  expect(host.querySelector('.adfinity_block_20913')).toBeNull();
});

test.each(['/admin/people/komik', '/editor/people/komik'])('does not mount under %s', async path => {
  await render(<ProfileAdSlot />, path);
  expect(host.querySelector('.adfinity_block_20913')).toBeNull();
  expect(media.addEventListener).not.toHaveBeenCalled();
});

test('does not mount inside an inherited editor preview on a public path', async () => {
  await render(<PublicPreviewProvider enabled><PublicPreviewProvider>
    <ProfileAdSlot />
  </PublicPreviewProvider></PublicPreviewProvider>);
  expect(host.querySelector('.adfinity_block_20913')).toBeNull();
  expect(media.addEventListener).not.toHaveBeenCalled();
});

test('does not mount a slot for an authenticated editor visiting a public profile', async () => {
  localStorage.setItem('admin_token', 'test-editor-session');
  await render(<ProfileAdSlot />);
  expect(host.querySelector('.hp-profile-ad-slot')).toBeNull();
  expect(host.querySelector('.adfinity_block_20913')).toBeNull();
  expect(media.addEventListener).not.toHaveBeenCalled();
});

test('keeps text module order and places the slot before the first compact person section', async () => {
  const article = await renderPerson([
    textModule('intro', '', 'Вступление'), textModule('team', 'Команда КВН'),
    textModule('family', 'Личная жизнь'), textModule('projects', 'Участие в других проектах'), chronology,
  ]);
  expect([...article.children].map(child => child.classList.contains('hp-profile-ad-slot') ? 'ad' : child.id))
    .toEqual(['biography', 'ad', 'section-1', 'personal-life', 'section-3', 'timeline']);
  expect(article.querySelectorAll('[data-profile-ad-side]')).toHaveLength(3);
  expect(article.querySelectorAll('.adfinity_block_20913')).toHaveLength(1);
});

test.each([
  { name: 'chronology', modules: [textModule('intro', '', 'Вступление'), chronology] },
  { name: 'introduction only', modules: [textModule('intro', '', 'Вступление')] },
  { name: 'empty content', modules: [] },
])('retains a person slot without personal life: $name', async ({ modules }) => {
  const article = await renderPerson(modules);
  expect(article.querySelectorAll('.adfinity_block_20913')).toHaveLength(1);
  expect(article.querySelector('#personal-life')).toBeNull();
  const lead = article.querySelector('#biography');
  if (lead) expect(lead.nextElementSibling.className).toBe('hp-profile-ad-slot');
});

test('preserves the person vendor node when structured career and project relations arrive', async () => {
  let resolveCareer;
  publicApi.getPersonCareer.mockReturnValue(new Promise(resolve => { resolveCareer = resolve; }));
  publicApi.getPersonShows.mockResolvedValue({ data: { items: [{
    id: 'appearance', achievement: 'participant', show_title: 'Шоу', show_url: '/shows/show',
  }] } });
  const article = await renderPerson([textModule('intro', '', 'Вступление'), chronology]);
  const vendor = article.querySelector('.adfinity_block_20913');
  await act(async () => resolveCareer({ data: { roles: [{
    _id: 'role', role: 'editor', tournament_id: 'league', tournament: { title: 'Лига' },
    season_year: 2020, season_path: 'kvn/league/2020',
  }], teams: [{
    team: { slug: 'team', name: 'Команда' }, membership: { _id: 'membership', roles: [] },
  }] } }));
  expect(article.querySelector('.adfinity_block_20913')).toBe(vendor);
  expect(article.querySelector('.hp-profile-ad-slot').nextElementSibling.id).toBe('section-career-teams');
  expect(article.querySelector('#section-career-teams').nextElementSibling.id).toBe('section-career-roles');
  expect(article.querySelector('#section-career-roles').nextElementSibling.id).toBe('section-shows');
  expect(article.querySelector('#section-shows').nextElementSibling.id).toBe('timeline');
});

test('retains intermediate news between compact person sections in the original order', async () => {
  RelatedNews.mockImplementation(() => <section aria-labelledby="related-news-person-person">Новости</section>);
  const article = await renderPerson([
    textModule('team', 'Команда КВН'), textModule('family', 'Личная жизнь'), chronology,
  ]);
  const news = article.querySelector('[aria-labelledby="related-news-person-person"]');
  expect(article.firstElementChild.className).toBe('hp-profile-ad-slot');
  expect(article.querySelector('#section-0').nextElementSibling).toBe(news);
  expect(news.nextElementSibling.id).toBe('personal-life');
  expect(article.querySelector('#personal-life').nextElementSibling.id).toBe('timeline');
});

test.each([true, false])('keeps a team slot with chronology=%s and preserves subsequent sections', async hasChronology => {
  const modules = [textModule('intro', '', 'Вступление'), ...(hasChronology ? [chronology] : []),
    textModule('roster', 'Состав команды'), textModule('history', 'История команды')];
  await render(<TeamProfilePage team={{ _id: 'team', slug: 'team', title: 'Команда' }}
    modules={modules} members={{}} factEntries={[]} crumbs={[]} teamProjects={[]}
    ModuleRenderer={() => null} />, '/kvn/teams/team');
  const article = host.querySelector('article');
  const ad = article.querySelector('.hp-profile-ad-slot');
  expect(article.querySelectorAll('.adfinity_block_20913')).toHaveLength(1);
  expect(article.querySelector('.hp-team-lead').nextElementSibling).toBe(ad);
  expect(ad.nextElementSibling.id).toBe(hasChronology ? 'timeline' : 'roster');
  expect(article.querySelector('#roster').nextElementSibling.id).toBe('history');
});

test('keeps a team slot when both introduction and chronology are missing', async () => {
  await render(<TeamProfilePage team={{ _id: 'team', slug: 'team', title: 'Команда' }}
    modules={[]} members={{}} factEntries={[]} crumbs={[]} teamProjects={[]}
    ModuleRenderer={() => null} />, '/kvn/teams/team');
  expect(host.querySelector('article').firstElementChild.className).toBe('hp-profile-ad-slot');
  expect(host.querySelectorAll('.adfinity_block_20913')).toHaveLength(1);
});
