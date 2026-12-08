import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, useLocation } from 'react-router-dom';
import PageBuilderPreview from '@/admin/components/page-builder/PageBuilderPreview';
import PersonDetailPage from './PersonDetailPage';
import TeamDetailPage from './TeamDetailPage';
import ShowDetailPage from './ShowDetailPage';
import { DesignPilotProvider } from '../design-p4/DesignPilot';
import publicApi from '../utils/api';

jest.mock('../utils/api', () => {
  const api = Object.fromEntries([
    'getPerson', 'getTeam', 'getTeamByPath', 'getShowByPath', 'getPersonCareer', 'getPersonShows',
    'getTeamMembers', 'getTeamProjects', 'getTeamParticipations', 'getRating', 'putRating',
    'getRecommendations', 'getRelatedNews', 'getPoll', 'votePoll', 'cancelPollVote', 'getEpisodeArchive',
  ].map(name => [name, jest.fn()]));
  return { __esModule: true, default: api, publicApi: api };
});

function CurrentPath() {
  return <output data-editor-path>{useLocation().pathname}</output>;
}

test.each(['person', 'team', 'show'])('%s editor iframe uses P4 and keeps navigation and DOM effects inside the frame', async kind => {
  const host = document.createElement('div');
  const root = createRoot(host);
  document.body.appendChild(host);
  const title = document.title;
  const originalMatchMedia = window.matchMedia;
  const parentMedia = jest.fn();
  window.matchMedia = parentMedia;
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={['/admin/page-builder/draft']}>
      <CurrentPath /><PageBuilderPreview kind={kind} ownerId="draft" page={{
        title: 'Страница в редакторе', slug: 'draft', modules: [
          { id: 'section', type: 'text_block', data: { title: 'Проверяемый раздел', content: '<p>Содержимое черновика</p>' } },
        ],
      }} />
    </MemoryRouter>));
    const frame = host.querySelector('iframe');
    const frameDocument = frame.contentDocument;
    if (!frameDocument.body) frameDocument.documentElement.appendChild(frameDocument.createElement('body'));
    const portal = frameDocument.createElement('div');
    portal.id = 'page-preview-root';
    frameDocument.body.appendChild(portal);
    frame.contentWindow.matchMedia = jest.fn(() => ({ matches: false, addEventListener: jest.fn(), removeEventListener: jest.fn() }));
    frame.contentWindow.requestAnimationFrame = callback => window.requestAnimationFrame(callback);
    frame.contentWindow.cancelAnimationFrame = frameId => window.cancelAnimationFrame(frameId);
    await act(async () => frame.dispatchEvent(new Event('load')));
    expect(frameDocument.querySelector('.hp-p4 .hp-team-profile-page')).not.toBeNull();
    expect(frameDocument.body.textContent).toContain('Содержимое черновика');
    expect(frame.contentWindow.matchMedia).toHaveBeenCalled();
    expect(parentMedia).not.toHaveBeenCalled();
    const home = frameDocument.querySelector('.hp-team-crumbs a[href="/"]');
    await act(async () => home.dispatchEvent(new frame.contentWindow.MouseEvent('click', { bubbles: true, cancelable: true })));
    const content = frameDocument.getElementById('hp-p4-main');
    content.scrollIntoView = jest.fn();
    const decoy = document.createElement('main');
    decoy.id = 'hp-p4-main';
    decoy.scrollIntoView = jest.fn();
    document.body.appendChild(decoy);
    try {
      await act(async () => frameDocument.querySelector('.hp-p4-skip').dispatchEvent(new frame.contentWindow.MouseEvent('click', { bubbles: true, cancelable: true })));
      expect(content.scrollIntoView).toHaveBeenCalled();
      expect(decoy.scrollIntoView).not.toHaveBeenCalled();
    } finally { decoy.remove(); }
    expect(host.querySelector('[data-editor-path]').textContent).toBe('/admin/page-builder/draft');
    expect(document.title).toBe(title);
    Object.values(publicApi).forEach(request => expect(request).not.toHaveBeenCalled());
  } finally {
    await act(async () => root.unmount());
    host.remove();
    window.matchMedia = originalMatchMedia;
    jest.clearAllMocks();
  }
});

test.each([
  ['person', PersonDetailPage, '.hp-person-profile-page'],
  ['team', TeamDetailPage, '.hp-team-profile-page'],
  ['show', ShowDetailPage, '.hp-show-profile-page'],
])('%s preview uses the public design, preserves editable content and performs no public requests or actions', async (kind, Page, selector) => {
  const host = document.createElement('div');
  const root = createRoot(host);
  document.body.appendChild(host);
  const originalTitle = document.title;
  const page = {
    _id: 'private-draft', slug: 'preview', title: 'Черновик страницы', facts: { Город: 'Тюмень' },
    modules: [
      { id: 'facts', type: 'facts_table' },
      { id: 'text', type: 'text_block', data: { title: 'Редактируемый раздел', content: '<p>Новый текст черновика</p>' } },
      { id: 'poll', type: 'poll', data: { poll_id: 'real-poll' } },
    ],
  };
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={['/admin/page-builder/draft']}>
      <DesignPilotProvider><Page preview previewDocument={page} /></DesignPilotProvider>
    </MemoryRouter>));
    expect(host.querySelector(selector)).not.toBeNull();
    expect(host.textContent).toContain('Новый текст черновика');
    expect(host.textContent).toContain('Тюмень');
    const score = host.querySelector('.hp-team-scores button');
    expect(score).not.toBeNull();
    expect(score.disabled).toBe(true);
    expect(host.querySelector('button[aria-label="Поделиться"]').disabled).toBe(true);
    expect(document.title).toBe(originalTitle);
    Object.values(publicApi).forEach(request => expect(request).not.toHaveBeenCalled());
  } finally {
    await act(async () => root.unmount());
    host.remove();
    jest.clearAllMocks();
  }
});
