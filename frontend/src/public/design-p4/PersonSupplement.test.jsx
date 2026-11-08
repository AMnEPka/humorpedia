import React, { act, useMemo } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom';
import { DesignPilotFrame, DesignPilotProvider, usePageToc } from './DesignPilot';
import PersonSupplement from './PersonSupplement';
import RatingCard from '../components/RatingCard';
import publicApi from '../utils/api';

jest.mock('../utils/api', () => ({ __esModule: true, default: { getRating: jest.fn(), putRating: jest.fn() } }));

let host;
let root;
let desktop;
let resize;

function PersonFixture({ withToc = true }) {
  const location = useLocation();
  const navigate = useNavigate();
  const items = useMemo(() => withToc && location.pathname.startsWith('/people') ? [{ id: 'biography', label: 'Биография' }] : [], [withToc, location.pathname]);
  usePageToc(items);
  if (!location.pathname.startsWith('/people')) return <p>Новости</p>;
  return <><section aria-label="Биографические данные">Факты</section>
    <PersonSupplement><nav aria-label="Социальные сети"><a href="https://example.org">Сайт</a></nav><RatingCard entityType="person" entityId="person-1" className="hp-p4-rating" /></PersonSupplement>
    <article id="biography">Статья</article><button onClick={() => navigate('/news')}>Новости</button>
  </>;
}

beforeEach(() => {
  desktop = true;
  sessionStorage.clear();
  localStorage.clear();
  publicApi.getRating.mockResolvedValue({ data: { average: 7, my_score: null } });
  publicApi.putRating.mockResolvedValue({ data: { average: 7, my_score: 7 } });
  window.matchMedia = jest.fn(query => ({
    get matches() { return query === '(min-width: 1024px)' ? desktop : false; },
    addEventListener: (_, callback) => { if (query === '(min-width: 1024px)') resize = callback; },
    removeEventListener: jest.fn(),
  }));
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); host.remove(); jest.clearAllMocks(); });

async function mount(withToc = true, strict = false) {
  const content = <MemoryRouter initialEntries={['/people/person-1?design=p4']}><DesignPilotProvider><DesignPilotFrame><PersonFixture withToc={withToc} /></DesignPilotFrame></DesignPilotProvider></MemoryRouter>;
  await act(async () => root.render(strict ? <React.StrictMode>{content}</React.StrictMode> : content));
}

test('a single rating keeps its selection and DOM through desktop/mobile changes, then cleans up on navigation', async () => {
  await mount();
  const button = host.querySelector('[aria-label="Поставить оценку 7 из 10"]');
  expect(host.querySelectorAll('[aria-label="Оценка от 1 до 10"]')).toHaveLength(1);
  expect(host.querySelector('.hp-p4-rail-supplement-slot')?.contains(button)).toBe(true);
  await act(async () => button.click());
  expect(button.getAttribute('aria-pressed')).toBe('true');
  const requests = publicApi.getRating.mock.calls.length;
  expect(requests).toBe(1);
  desktop = false;
  await act(async () => resize({ matches: false }));
  expect(host.querySelector('.hp-p4-person-supplement-anchor').contains(button)).toBe(true);
  expect(button.getAttribute('aria-pressed')).toBe('true');
  desktop = true;
  await act(async () => resize({ matches: true }));
  expect(host.querySelector('.hp-p4-rail-supplement-slot').contains(button)).toBe(true);
  expect(publicApi.getRating).toHaveBeenCalledTimes(requests);
  await act(async () => [...host.querySelectorAll('button')].find(item => item.textContent === 'Новости').click());
  expect(host.querySelector('[aria-label="Оценка от 1 до 10"]')).toBeNull();
  expect(host.querySelector('.hp-p4-person-supplement-host')).toBeNull();
});

test('StrictMode has one visible rating and breakpoint changes add no requests beyond its normal effect replay', async () => {
  await mount(true, true);
  expect(publicApi.getRating).toHaveBeenCalledTimes(2);
  expect(host.querySelectorAll('[aria-label="Оценка от 1 до 10"]')).toHaveLength(1);
  desktop = false;
  await act(async () => resize({ matches: false }));
  desktop = true;
  await act(async () => resize({ matches: true }));
  expect(publicApi.getRating).toHaveBeenCalledTimes(2);
});

test('a person without a TOC keeps visible controls in the main flow after facts and before the article', async () => {
  await mount(false);
  const anchor = host.querySelector('.hp-p4-person-supplement-anchor');
  expect(anchor.querySelector('[aria-label="Социальные сети"]')).not.toBeNull();
  expect(anchor.querySelectorAll('[aria-label^="Поставить оценку"]')).toHaveLength(10);
  expect(anchor.previousElementSibling.getAttribute('aria-label')).toBe('Биографические данные');
  expect(anchor.nextElementSibling.id).toBe('biography');
  expect(host.querySelector('.hp-p4-toc')).toBeNull();
});
