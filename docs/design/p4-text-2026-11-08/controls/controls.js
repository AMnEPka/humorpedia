(() => {
  const workspace = document.querySelector('.controls-workspace');
  const compare = document.getElementById('compare');
  const themeToggle = document.getElementById('theme-toggle');
  const params = new URLSearchParams(location.search);
  let direction = ['1','2','3'].includes(params.get('variant')) ? params.get('variant') : '1';
  let theme = ['light','dark'].includes(params.get('theme')) ? params.get('theme') : (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  compare.checked = params.has('view') ? params.get('view') === 'both' : innerWidth > 1000;
  const descriptions = {
    1: 'Оранжевое главное действие и теги с тонкой оранжевой рамкой.',
    2: 'Тёмно-синее главное действие и теги с мягкой оранжевой заливкой.',
    3: 'Контурное главное действие и лёгкие теги с оранжевым подчёркиванием.',
  };
  document.querySelectorAll('.sample').forEach(sample => {
    const content = document.getElementById('controls-content').content.cloneNode(true);
    const prefix = sample.dataset.theme;
    content.querySelectorAll('[id]').forEach(element => { element.id = `${prefix}-${element.id}`; });
    content.querySelectorAll('a[href^="#"]').forEach(link => { link.href = `#${prefix}-${link.getAttribute('href').slice(1)}`; });
    content.querySelectorAll('[data-icon]').forEach(element => { element.innerHTML = window.specimenIcons[element.dataset.icon]; });
    sample.querySelector('.prose').append(content);
    sample.querySelectorAll('[data-action]').forEach(button => button.addEventListener('click', () => {
      const names = {start:'Начать квиз',share:'Поделиться',random:'Случайная страница',continue:'Продолжить'};
      sample.querySelector('.feedback').textContent = `Нажата кнопка «${names[button.dataset.action]}». Это демонстрация оформления.`;
    }));
    sample.querySelectorAll('a.tag').forEach(link => link.addEventListener('click', () => { sample.querySelector('.tag-feedback').textContent = `Выбран тег «${link.textContent.trim()}».`; }));
    sample.querySelectorAll('.filters button').forEach(button => button.addEventListener('click', () => {
      button.setAttribute('aria-pressed', String(button.getAttribute('aria-pressed') !== 'true'));
      const selected = [...sample.querySelectorAll('.filters [aria-pressed="true"]')].map(element => element.textContent.trim());
      sample.querySelector('.filter-feedback').textContent = selected.length ? `Выбрано: ${selected.join(', ')}.` : 'Теги не выбраны.';
    }));
  });
  function update() {
    workspace.dataset.direction = direction;
    workspace.dataset.view = compare.checked ? 'both' : theme;
    document.querySelectorAll('button[data-direction]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.direction === direction)));
    document.getElementById('description').textContent = descriptions[direction];
    themeToggle.hidden = compare.checked;
    themeToggle.textContent = theme === 'light' ? 'Показать тёмную' : 'Показать светлую';
    const url = new URL(location.href);
    url.searchParams.set('variant', direction); url.searchParams.set('view', compare.checked ? 'both' : 'single'); url.searchParams.set('theme', theme);
    history.replaceState(null, '', url);
  }
  document.querySelectorAll('button[data-direction]').forEach(button => button.addEventListener('click', () => { direction = button.dataset.direction; update(); }));
  compare.addEventListener('change', update);
  themeToggle.addEventListener('click', () => { theme = theme === 'light' ? 'dark' : 'light'; update(); });
  update();
})();
