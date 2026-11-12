import { buildEditorialArticle, buildEditorialNews } from './editorialContent';

const textBlock = (content, fields = {}) => ({ type: 'text_block', data: { content, ...fields } });

function parse(markup) {
  const template = document.createElement('template');
  template.innerHTML = markup;
  return template.content;
}

test('article uses the published lead and signature and preserves media, anchors and safe text', () => {
  const article = buildEditorialArticle({}, [textBlock(`
    <p><em>Вступление</em></p>
    <p id="old-intro">Литерал &lt;img src="/unsafe.jpg"&gt;</p>
    <p id="old-conclusion"><strong>Вывод</strong></p>
    <p><a href="/shows/zvezdy-ntv/season2">Сезон</a><img src="/photo.jpg" width="800" height="400" onerror="unsafe()"></p>
    <p>Телеграм-канал автора: <a href="https://t.me/author">Псевдоним</a></p>
    <p>Фотографии: <a href="https://t.me/photos">Источник</a></p>
    <p><strong>Портал Humorpedia даёт возможность публиковать материалы.</strong></p>
  `)]);

  expect(article.lead).toBe('<em>Вступление</em>');
  expect(article.author).toEqual({ name: 'Псевдоним', href: 'https://t.me/author' });
  const intro = parse(article.intro[0].html);
  expect(intro.querySelector('#old-intro').textContent).toContain('<img src="/unsafe.jpg">');
  expect(intro.querySelector('img')).toBeNull();
  const [conclusion] = article.sections;
  expect(conclusion).toMatchObject({ id: 'conclusion', alias: 'old-conclusion' });
  const body = parse(conclusion.blocks[0].html);
  expect(body.querySelector('a').getAttribute('href')).toBe('/shows/zvezdy-ntv/season2');
  expect(body.querySelector('img').getAttribute('width')).toBe('800');
  expect(body.querySelector('img').hasAttribute('onerror')).toBe(false);
  expect(body.textContent).not.toContain('Псевдоним');
  expect(parse(article.credit).querySelector('a').getAttribute('href')).toBe('https://t.me/photos');
  expect(article.note).toContain('Портал Humorpedia');
});

test('article keeps a lead with an authored anchor in the reading flow and retains module titles', () => {
  const article = buildEditorialArticle({}, [
    textBlock('<p id="lead">Вступление</p>'),
    textBlock('<p>Текст</p>', { title: 'Приложение', anchor_id: 'appendix' }),
  ]);
  expect(article.lead).toBe('');
  expect(parse(article.intro[0].html).querySelector('#lead').textContent).toBe('Вступление');
  expect(article.intro[1].module.data).toMatchObject({ title: 'Приложение', anchor_id: 'appendix' });
});

test('news converts the complete result list to rows, preserving the source and result links', () => {
  const news = buildEditorialNews({}, [textBlock(`
    <p id="details">Подробности.</p>
    <p>Результат финала:</p>
    <ol><li><a href="/shows/example/teams/winner">Победители</a> – 28 баллов</li><li>Участники — 25</li></ol>
    <p>Источник: эфир телеканала</p>
  `)]);
  expect(news.results).toEqual([
    { name: 'Победители', score: '28', href: '/shows/example/teams/winner' },
    { name: 'Участники', score: '25', href: undefined },
  ]);
  expect(news.blocks).toEqual([{ html: '<p id="details">Подробности.</p>' }]);
  expect(news.credit).toBe('Источник: эфир телеканала');
});

test('news retains the original ordered list when a result row has an authored anchor or unexpected text', () => {
  for (const second of ['<li id="rank">Команда — 15</li>', '<li>Команда выбыла</li>']) {
    const news = buildEditorialNews({}, [textBlock(`<p>Результаты финала:</p><ol><li>Лидер – 28</li>${second}</ol>`)]);
    expect(news.results).toEqual([]);
    expect(news.blocks[0].html).toContain(second);
  }
});
