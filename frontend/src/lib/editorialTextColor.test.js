import { removeManualTextColor, removeTextColorDeclarations, normalizeEditorialTextColors, prepareEditorialRequest } from './editorialTextColor';

it('удаляет цвет текста, сохраняя ссылки, выделения и оформление таблиц', () => {
  const result = removeManualTextColor('<blockquote><p style="color: red !important; text-align: center"><a href="/people/author" style="color:#fff">Ссылка</a> <strong>важно</strong> <font color="blue" face="Arial">текст</font></p><mark data-color="#fef08a" style="background-color:#fef08a;color:inherit">метка</mark><table class="results"><tbody><tr style="background:#fed7aa"><td style="background-color:#fff; border:1px solid #000; -webkit-text-fill-color:green">Итого</td></tr></tbody></table></blockquote>');
  const template = document.createElement('template');
  template.innerHTML = result;
  expect(template.content.querySelector('a').getAttribute('href')).toBe('/people/author');
  expect(template.content.querySelector('p').style.textAlign).toBe('center');
  expect(template.content.querySelector('font').hasAttribute('color')).toBe(false);
  expect(template.content.querySelector('font').getAttribute('face')).toBe('Arial');
  expect(template.content.querySelector('mark').getAttribute('data-color')).toBe('#fef08a');
  expect(template.content.querySelector('mark').style.backgroundColor).toBeTruthy();
  expect(template.content.querySelector('tr').style.background).toBeTruthy();
  expect(template.content.querySelector('td').style.border).toContain('1px');
  expect(result).not.toMatch(/(?:^|[;"\s])(?:color|-webkit-text-fill-color)\s*:/i);
  expect(template.content.querySelector('strong').textContent).toBe('важно');
});

it('очищает CSS в style, не повреждая фон, data URL и вложенные правила', () => {
  const result = removeManualTextColor('<style>.quote { COLOR: red; background: url("data:image/svg+xml;a:b"); text-align:center } @media (min-width:1px) { .total { -webkit-text-fill-color: red; background-color:gold } }</style><p>Текст</p>');
  expect(result).not.toMatch(/(?:\{|;)\s*(?:color|-webkit-text-fill-color)\s*:/i);
  expect(result).toContain('background: url("data:image/svg+xml;a:b")');
  expect(result).toContain('text-align:center');
  expect(result).toContain('background-color:gold');
  expect(result).toContain('@media');
});

it('учитывает CSS-экранирование названия свойства и не падает на неверном коде', () => {
  expect(removeTextColorDeclarations('c\\6flor:red; background:gold')).toBe(' background:gold');
  expect(removeTextColorDeclarations('\\ffffff:red; background:gold')).toContain('background:gold');
});

it('удаляет только foreground-утилиты, сохраняя выравнивание, размер и семантику', () => {
  const html = '<p class="text-center text-sm results-total hover:text-red-500/80 !text-white text-[#ff00ff] text-[color:var(--brand)] text-[16px] text-[length:var(--size)]">Текст</p>';
  const template = document.createElement('template');
  template.innerHTML = removeManualTextColor(html);
  expect(template.content.querySelector('p').className).toBe('text-center text-sm results-total text-[16px] text-[length:var(--size)]');
});

it('не изменяет HTML без ручного цвета и обычные строки', () => {
  const html = '<p style="text-align: center"><a href="/kvn">КВН</a></p>';
  expect(removeManualTextColor(html)).toBe(html);
  expect(removeManualTextColor('цвет: красный')).toBe('цвет: красный');
});

it('не меняет цвет SVG и MathML, включая их потомков', () => {
  const drawing = '<svg style="color:red" class="text-blue-500"><g style="-webkit-text-fill-color:blue"><text fill="currentColor">Схема</text></g></svg><math style="color:green"><mstyle style="color:purple"><mi>x</mi></mstyle></math>';
  expect(removeManualTextColor(drawing)).toBe(drawing);
  const template = document.createElement('template');
  template.innerHTML = removeManualTextColor(`${drawing}<p style="color:red">Текст</p>`);
  expect(template.content.querySelector('svg').getAttribute('style')).toBe('color:red');
  expect(template.content.querySelector('g').getAttribute('style')).toBe('-webkit-text-fill-color:blue');
  expect(template.content.querySelector('math').getAttribute('style')).toBe('color:green');
  expect(template.content.querySelector('mstyle').getAttribute('style')).toBe('color:purple');
  expect(template.content.querySelector('p').hasAttribute('style')).toBe(false);
});

it('нормализует вложенные HTML-поля, не мутируя вход и фоновые настройки', () => {
  const input = { modules: [{ type: 'timeline', data: { events: [{ description: '<span style="color:red">Текст</span>' }] } }], background_color: '#fff', color: '#111' };
  const output = normalizeEditorialTextColors(input);
  expect(output.modules[0].data.events[0].description).toBe('<span>Текст</span>');
  expect(input.modules[0].data.events[0].description).toContain('color:red');
  expect(output.background_color).toBe('#fff');
  expect(output.color).toBe('#111');
});

it('не трогает исходники, URL, технические данные и аудит даже внутри контентного модуля', () => {
  const html = '<span style="color:red">Оригинал</span>';
  const original = { content: html, url: html, raw_html: html, source_html: html,
    source: { content: html }, metadata: { description: html }, audit: { old_value: html },
    old_value: html, proposed_value: html, final_value: html, editorial_notes: html };
  const input = { source: original, modules: [{ data: { content: html, metadata: original, source: original } }], raw_html: html, source_html: html, url: html };
  const result = normalizeEditorialTextColors(input);
  expect(result.modules[0].data.content).toBe('<span>Оригинал</span>');
  expect(result.source).toBe(original);
  expect(result.modules[0].data.metadata).toBe(original);
  expect(result.modules[0].data.source).toBe(original);
  expect(result.raw_html).toBe(html);
  expect(result.source_html).toBe(html);
  expect(result.url).toBe(html);
  const protectedValues = normalizeEditorialTextColors(original);
  expect(protectedValues).toEqual({ ...original, content: '<span>Оригинал</span>' });
});

it('пакет сезона очищает одинаково для preview/apply, оставляя редакционные заметки и источники', () => {
  const html = '<p style="color:red">Текст</p>';
  const data = { package: { intro_html: html, stages: [{ notes: html }], editorial_notes: html, source: { content: html } }, preview_token: 'checked' };
  for (const url of ['/competitions/seasons/import/preview', '/competitions/seasons/import']) {
    const result = prepareEditorialRequest({ method: 'post', url, data }).data;
    expect(result.package.intro_html).toBe('<p>Текст</p>');
    expect(result.package.stages[0].notes).toBe('<p>Текст</p>');
    expect(result.package.editorial_notes).toBe(html);
    expect(result.package.source.content).toBe(html);
    expect(result.preview_token).toBe('checked');
  }
});

it('карточка редакционного импорта очищает payload.content, сохраняя её source и revision', () => {
  const html = '<p style="color:red">Текст</p>';
  const data = { revision: 7, payload: { content: html, source_html: html, source: { content: html } }, source: { content: html } };
  const result = prepareEditorialRequest({ method: 'patch', url: '/editorial-imports/id', data }).data;
  expect(result.payload.content).toBe('<p>Текст</p>');
  expect(result.payload.source_html).toBe(html);
  expect(result.payload.source).toBe(data.payload.source);
  expect(result.source).toBe(data.source);
  expect(result.revision).toBe(7);
});

it('охватывает сохранение контента и шаблонов, не меняя загрузки файлов и настройки', () => {
  const data = { modules: [{ data: { content: '<font color="red">Текст</font>' } }] };
  for (const url of ['/content/teams/id', '/content/kvn', '/cities/id', '/sections', '/templates/id']) {
    expect(prepareEditorialRequest({ method: 'put', url, data }).data.modules[0].data.content).toBe('<font>Текст</font>');
  }
  expect(prepareEditorialRequest({ method: 'get', url: '/content/teams/id', data }).data).toBe(data);
  expect(prepareEditorialRequest({ method: 'put', url: '/recommendations/settings', data }).data).toBe(data);
  expect(prepareEditorialRequest({ method: 'put', url: '/editorial-imports/settings', data }).data).toBe(data);
  const file = new FormData();
  expect(prepareEditorialRequest({ method: 'post', url: '/media/upload', data: file }).data).toBe(file);
  const serialized = prepareEditorialRequest({ method: 'put', url: '/content/teams/id', data: JSON.stringify(data) }).data;
  expect(JSON.parse(serialized).modules[0].data.content).toBe('<font>Текст</font>');
});
