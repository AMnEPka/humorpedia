(() => {
  const samples = document.querySelector('.samples');
  const compare = document.getElementById('compare');
  const toggle = document.getElementById('theme-toggle');
  const descriptions = {
    1: 'Ровный ритм, умеренные заголовки, минимум украшений. Текст: 18 px, межстрочный интервал: 1,6.',
    2: 'Выразительные заголовки, больше воздуха, оранжевые акценты. Текст: 18 px, межстрочный интервал: 1,7.',
    3: 'Компактные интервалы, сдержанные заголовки и тонкие разделители. Текст: 17 px, межстрочный интервал: 1,5.',
    4: 'Оранжевые акценты из варианта 2, размеры и интервалы из варианта 3. Текст: 17 px, межстрочный интервал: 1,5.',
  };
  const params = new URLSearchParams(location.search);
  let variant = ['1', '2', '3', '4'].includes(params.get('variant')) ? params.get('variant') : '4';
  let theme = ['light', 'dark'].includes(params.get('theme')) ? params.get('theme') : (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  compare.checked = params.has('view') ? params.get('view') === 'both' : innerWidth > 1000;
  document.querySelectorAll('.sample').forEach(sample => {
    const prefix = sample.dataset.theme;
    const content = document.getElementById('text-content').content.cloneNode(true);
    content.querySelectorAll('[id]').forEach(element => { element.id = `${prefix}-${element.id}`; });
    content.querySelectorAll('a[href^="#"]').forEach(link => { link.href = `#${prefix}-${link.getAttribute('href').slice(1)}`; });
    sample.querySelector('.prose').append(content);
  });
  function update() {
    samples.dataset.variant = variant;
    samples.dataset.view = compare.checked ? 'both' : theme;
    document.querySelectorAll('[data-variant]:is(button)').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.variant === variant)));
    document.getElementById('description').textContent = descriptions[variant];
    toggle.hidden = compare.checked;
    toggle.textContent = theme === 'light' ? 'Показать тёмную' : 'Показать светлую';
    const url = new URL(location.href);
    url.searchParams.set('variant', variant);
    url.searchParams.set('view', compare.checked ? 'both' : 'single');
    url.searchParams.set('theme', theme);
    history.replaceState(null, '', url);
  }
  document.querySelectorAll('button[data-variant]').forEach(button => button.addEventListener('click', () => { variant = button.dataset.variant; update(); }));
  compare.addEventListener('change', update);
  toggle.addEventListener('click', () => { theme = theme === 'light' ? 'dark' : 'light'; update(); });
  update();
})();
