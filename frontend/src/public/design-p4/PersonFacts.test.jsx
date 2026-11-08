/** @jest-environment node */
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import PersonFacts, { personFactEntries } from './PersonFacts';

beforeEach(() => { jest.useFakeTimers().setSystemTime(new Date('2026-11-08T12:00:00Z')); });
afterEach(() => jest.useRealTimers());

const person = {
  facts_order: ['Полное имя', 'Дата рождения', 'Место рождения'],
  bio: { birth_date: '2002-10-11' },
  facts: {
    'Место рождения': '<a href="/city/uralsk">Уральск</a>',
    'Дата рождения': '11 октября 2002 года (18 лет)',
    'Полное имя': 'Карим Курмангалиев',
    'Есть награда': false, 'Количество': 0, 'Да': true,
    'Пропуск': null, 'Объект': { hidden: true },
  },
};

test('dossier preserves ordered scalar facts, computed age and live HTML links', () => {
  const html = renderToStaticMarkup(<PersonFacts person={person} pilot />);
  expect(html).toContain('<dl');
  expect(html).not.toContain('<table');
  expect(html.indexOf('Полное имя')).toBeLessThan(html.indexOf('Дата рождения'));
  expect(html.indexOf('Дата рождения')).toBeLessThan(html.indexOf('Место рождения'));
  expect(html).toContain('11 октября 2002 года (24 года)');
  expect(html).toContain('href="/city/uralsk"');
  expect(personFactEntries(person).map(row => row.value)).toEqual([
    'Карим Курмангалиев', '11 октября 2002 года (24 года)', '<a href="/city/uralsk">Уральск</a>', 'Нет', '0', 'Да',
  ]);
  expect(html).toContain('lucide-user-round');
  expect(html).toContain('lucide-calendar-days');
  expect(html).toContain('lucide-map-pin');
  expect(html).not.toContain('Пропуск');
  expect(html).not.toContain('Объект');
});

test('classic keeps its table and deceased people keep age at death rather than a current age', () => {
  const deceased = { bio: { birth_date: '1970-01-01', death_date: '2020-01-01' }, facts: { 'Дата рождения': '1 января 1970 года', 'Дата смерти': '1 января 2020 года' } };
  const html = renderToStaticMarkup(<PersonFacts person={deceased} />);
  expect(html).toContain('<table');
  expect(html).toContain('Информация');
  expect(html).not.toContain('<dl');
  expect(personFactEntries(deceased).map(row => row.value)).toEqual(['1 января 1970 года', '1 января 2020 года (50 лет)']);
});

test('all long labels and values remain present and unknown fields use a neutral information icon', () => {
  const label = 'Длинное поле '.repeat(12).trim();
  const value = 'Полное значение '.repeat(30).trim();
  const html = renderToStaticMarkup(<PersonFacts pilot person={{ facts: { [label]: value } }} />);
  expect(html).toContain(label);
  expect(html).toContain(value);
  expect(html).toContain('lucide-info');
});
