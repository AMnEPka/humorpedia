/** @jest-environment node */
import { htmlToText } from './htmlText';
import { cleanTeamName } from './team';

test('extracts team labels in an SSR process without a DOM', () => {
  expect(typeof DOMParser).toBe('undefined');
  expect(htmlToText('<b>Союз</b>')).toBe('Союз');
  expect(cleanTeamName('<b>Союз</b> (Тюмень)')).toBe('Союз');
  expect(htmlToText(null)).toBe('');
});

test('keeps requested review and city line boundaries during SSR', () => {
  expect(htmlToText('Москва<br />Тюмень', { lineBreaks: true })).toBe('Москва\nТюмень');
  expect(htmlToText('<p>Первый <b>абзац</b></p><p>Второй</p>', { paragraphBreaks: true }).trim())
    .toBe('Первый абзац\nВторой');
});
