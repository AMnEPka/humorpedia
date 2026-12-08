import { htmlToText } from './htmlText';

test('extracts inline text and decodes editorial entities', () => {
  expect(htmlToText('<strong>ТТ</strong> &amp; друзья&nbsp;— &lt;КВН&gt;')).toBe('ТТ & друзья — <КВН>');
  expect(htmlToText(null)).toBe('');
});

test('keeps city and review line boundaries when requested', () => {
  expect(htmlToText('Москва<br>Тюмень<br />Омск', { lineBreaks: true })).toBe('Москва\nТюмень\nОмск');
  expect(htmlToText('<p>Первый <b>абзац</b></p><p>Второй</p>', { paragraphBreaks: true }).trim())
    .toBe('Первый абзац\nВторой');
});

test('reads ordinary incomplete markup as display text', () => {
  expect(htmlToText('<p>История <em>команды')).toBe('История команды');
  expect(htmlToText('<p>&nbsp;&#160;</p>').trim()).toBe('');
});
