import { quizReference } from './quizReference';

test.each([
  '/people/person', '/shows/project/season1', '/kvn/teams/team', '/kvn/vl-kvn/vl-2026',
  '/articles/interview', '/news/28-let-telezhurnalu-kalamburu', '/city/tyumen', '/shows/project/season1#section-test',
])('подтверждённая локальная цель принимается без переписывания адреса: %s', href => {
  expect(quizReference({ href, title: '  Название  ' })).toEqual({ href, title: 'Название' });
});

test.each([
  'https://humorpedia.ru/people/person', 'https://evil.example/people/person', '//evil.example/people/person',
  'javascript:alert(1)', 'data:text/html,test', '/\\evil.example/people/person', '/%2F%2Fevil.example',
  '/people/../admin', '/people/%2e%2e/admin', '/people/%255cname', '/people/name%0a', '/people/%broken',
  '/api/content/people', '/admin/homepage', '/news/invalid/url', '/quizzes/quiz', '/', '/people', '/shows',
  '/people/person?redirect=https://evil.example', '/people/person#', '/people/person#x#y',
])('внешняя, опасная или неподходящая цель скрывается: %s', href => {
  expect(quizReference({ href, title: 'Название' })).toBeNull();
});

test('нет ссылки без непустых href и title', () => {
  for (const value of [null, {}, { href: '/people/person' }, { href: '/people/person', title: ' ' },
    { href: '/people/person', title: {} }]) expect(quizReference(value)).toBeNull();
});
