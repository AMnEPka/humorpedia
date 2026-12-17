import { articleTableHtml } from './ArticleTables';

function content(markup, options) {
  const root = document.createElement('div');
  root.innerHTML = articleTableHtml(markup, options);
  return root;
}

const simple = '<table><caption>Результаты</caption><thead><tr><th>Команда</th><th>Первый</th><th>Второй</th><th>Итого</th></tr></thead><tbody>'
  + '<tr><td><a href="/kvn/teams/team">Команда</a></td><td>6,25</td><td>12 000</td><td>18,25</td></tr></tbody></table>';

test('широкая таблица получает пары заголовок–значение, исходник и отдельную группу переключения', () => {
  const root = content(simple, { title: 'Итоги', prefix: ':one:' });
  expect(root.querySelectorAll('.hp-article-table-cards li')).toHaveLength(1);
  expect([...root.querySelectorAll('.hp-article-table-cards dt')].map(node => node.textContent)).toEqual(['Команда', 'Первый', 'Второй', 'Итого']);
  expect([...root.querySelectorAll('.hp-article-table-cards dd')].map(node => node.textContent)).toEqual(['Команда', '6,25', '12 000', '18,25']);
  expect(root.querySelectorAll('a[href="/kvn/teams/team"]')).toHaveLength(2);
  expect(root.querySelector('table caption').textContent).toBe('Результаты');
  expect(root.querySelector('.hp-article-table-scroll').tabIndex).toBe(0);
  expect(root.querySelector('input[value="cards"]').checked).toBe(true);
  expect(root.querySelector('input[value="table"]').checked).toBe(false);
  expect(root.querySelectorAll('.hp-article-table-scroll .hp-article-table-key')).toHaveLength(2);
  expect(root.querySelectorAll('.hp-article-table-scroll .hp-article-table-number')).toHaveLength(3);
  const second = content(simple, { prefix: ':two:' });
  expect(root.querySelector('input').name).not.toBe(second.querySelector('input').name);
});

test('реальная шапка «Проблемы оценок» распознаётся по точной проверенной сигнатуре', () => {
  const headers = ['Команда', 'Приветствие', 'Разминка', 'СТЭМ', 'Муз. номер', 'Итого'];
  const table = '<table><tr>' + headers.map(value => `<td>${value}</td>`).join('') + '</tr><tr>'
    + ['Первая', '5', '4', '5', '6', '20'].map(value => `<td>${value}</td>`).join('') + '</tr></table>';
  expect(content(table, { slug: 'problema-otsenok-kvn' }).querySelectorAll('.hp-article-table-cards dt')).toHaveLength(6);
  expect(content(table, { slug: 'another-article' }).querySelector('.hp-article-table-cards')).toBeNull();
});

test('шапка из нескольких жирных абзацев сохраняет нормальные горизонтальные подписи', () => {
  const row = '<tr><td><p><strong>Команда</strong></p></td><td><p><strong>Оценки</strong></p>\n<p><strong>конкурс №1</strong></p></td>'
    + '<td><strong>Итого</strong></td><td><strong>Средний балл</strong></td></tr>';
  const root = content(`<table>${row}<tr><td>А</td><td>6 6 5</td><td>17</td><td>5,67</td></tr></table>`);
  expect(root.querySelector('.hp-article-table-cards dt:nth-child(1)')).not.toBeNull();
  expect([...root.querySelectorAll('.hp-article-table-cards dt')].map(node => node.textContent)).toContain('Оценки конкурс №1');
});

test('rowspan и colspan не разворачиваются в недостоверные карточки и сохраняют логический первый столбец', () => {
  const root = content('<table><tr><th rowspan="2">Команда</th><th colspan="3">Оценки</th></tr>'
    + '<tr><th>А</th><th>Б</th><th>В</th></tr><tr><td rowspan="2">Команда 1</td><td>1</td><td>2</td><td>3</td></tr>'
    + '<tr><td>4</td><td>5</td><td>6</td></tr></table>');
  expect(root.querySelector('.hp-article-table-cards')).toBeNull();
  expect(root.querySelector('[rowspan="2"]')).not.toBeNull();
  expect(root.querySelector('[colspan="3"]')).not.toBeNull();
  expect([...root.querySelectorAll('.hp-article-table-key')].map(node => node.textContent)).toEqual(['Команда', 'Команда 1']);
  expect(root.querySelectorAll('table tr')).toHaveLength(4);
});

test('без шапки, с подвалом или внутренними якорями остаётся доступная исходная таблица', () => {
  for (const markup of [
    '<table><tr><td>А</td><td>1</td><td>2</td><td>3</td></tr><tr><td>Б</td><td>4</td><td>5</td><td>6</td></tr></table>',
    simple.replace('</table>', '<tfoot><tr><td colspan="4">Примечание</td></tr></tfoot></table>'),
    simple.replace('>Команда</a>', ' id="source-team">Команда</a>'),
  ]) {
    const root = content(markup);
    expect(root.querySelector('.hp-article-table-cards')).toBeNull();
    expect(root.querySelector('table')).not.toBeNull();
    expect(root.querySelector('[role="region"]').getAttribute('aria-label')).toContain('исходная таблица');
  }
});

test('фиксированные размеры не сжимают цифры, таблица не получает второй scroll-wrapper', () => {
  const root = content('<div class="hp-show-table-scroll">' + simple.replace('<table>', '<table style="width:100px;table-layout:fixed">')
    .replace('<td>6,25</td>', '<td style="width:2px;word-break:break-all">6,25</td>') + '</div>');
  expect(root.querySelector('.hp-show-table-scroll')).toBeNull();
  expect(root.querySelectorAll('.hp-article-table-scroll')).toHaveLength(1);
  expect(root.querySelector('table').style.width).toBe('');
  expect(root.querySelector('.hp-article-table-number').style.wordBreak).toBe('');
});

test('обработчик не переносит опасную разметку в карточки и сохраняет обычные ссылки и пустые значения', () => {
  const root = content(simple.replace('>6,25<', '><script>alert(1)</script><a href="javascript:alert(1)" onclick="alert(1)">6,25</a><')
    .replace('>18,25<', '><'));
  expect(root.innerHTML).not.toMatch(/<script|javascript:|onclick/iu);
  expect(root.querySelector('.hp-article-table-cards dd:last-child')).not.toBeNull();
  expect([...root.querySelectorAll('.hp-article-table-cards dd')].at(-1).textContent).toBe('');
});

test('соседние разделы, видео и якоря не переписываются обработчиком таблиц', () => {
  const root = content('<h2 id="next" data-toc-event="">Раздел</h2><iframe src="https://www.youtube.com/embed/12345678901"></iframe>' + simple);
  expect(root.querySelector('h2').outerHTML).toBe('<h2 id="next" data-toc-event="">Раздел</h2>');
  expect(root.querySelector('iframe')).not.toBeNull();
});
