(() => {
  const workspace = document.querySelector('.tables-workspace');
  const compare = document.getElementById('compare');
  const themeToggle = document.getElementById('theme-toggle');
  const params = new URLSearchParams(location.search);
  let variant = ['1','2','3'].includes(params.get('variant')) ? params.get('variant') : '2';
  let theme = ['light','dark'].includes(params.get('theme')) ? params.get('theme') : (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  compare.checked = params.has('view') ? params.get('view') === 'both' : innerWidth > 1000;
  const descriptions = {1:'Тонкие горизонтальные линии, спокойные строки, оранжевый акцент в шапке.',2:'Чередование фона строк, мягкая шапка и выделение строки победителя.',3:'Чёткая сетка ячеек и тёмно-синяя шапка для плотных таблиц.'};
  const updateScrollers = [];
  document.querySelectorAll('.sample').forEach(sample => {
    const prefix = sample.dataset.theme;
    const content = document.getElementById('tables-content').content.cloneNode(true);
    content.querySelectorAll('[id]').forEach(element => { element.id = `${prefix}-${element.id}`; });
    content.querySelectorAll('a[href^="#"]').forEach(link => { link.href = `#${prefix}-${link.getAttribute('href').slice(1)}`; });
    content.querySelectorAll('[data-icon]').forEach(element => { element.innerHTML = window.specimenIcons[element.dataset.icon]; });
    sample.querySelector('.prose').append(content);
    sample.querySelectorAll('table a').forEach(link => link.addEventListener('click', () => { sample.querySelector('[role="status"]').textContent = `Выбрана команда «${link.textContent}». На сайте ссылка откроет её страницу.`; }));
    const scroller = sample.querySelector('.table-scroll');
    const help = sample.querySelector('.scroll-help');
    const left = sample.querySelector('.scroll-left'), right = sample.querySelector('.scroll-right');
    const sync = () => {
      const overflow = scroller.clientWidth > 0 && scroller.scrollWidth > scroller.clientWidth + 1;
      help.hidden = !overflow;
      scroller.tabIndex = overflow ? 0 : -1;
      left.disabled = !overflow || scroller.scrollLeft <= 1;
      right.disabled = !overflow || scroller.scrollLeft >= scroller.scrollWidth - scroller.clientWidth - 1;
    };
    left.addEventListener('click', () => { scroller.scrollBy({left:-Math.max(160,scroller.clientWidth*.75),behavior:'auto'}); sync(); });
    right.addEventListener('click', () => { scroller.scrollBy({left:Math.max(160,scroller.clientWidth*.75),behavior:'auto'}); sync(); });
    scroller.addEventListener('scroll',sync,{passive:true});
    new ResizeObserver(sync).observe(scroller);
    updateScrollers.push(sync);
  });
  function update() {
    workspace.dataset.tableStyle = variant;
    workspace.dataset.view = compare.checked ? 'both' : theme;
    document.querySelectorAll('button[data-table-style]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.tableStyle === variant)));
    document.getElementById('description').textContent = descriptions[variant];
    themeToggle.hidden = compare.checked;
    themeToggle.textContent = theme === 'light' ? 'Показать тёмную' : 'Показать светлую';
    const url = new URL(location.href);
    url.searchParams.set('variant',variant);url.searchParams.set('theme',theme);url.searchParams.set('view',compare.checked?'both':'single');
    history.replaceState(null,'',url);
    updateScrollers.forEach(sync=>sync());
  }
  document.querySelectorAll('button[data-table-style]').forEach(button=>button.addEventListener('click',()=>{variant=button.dataset.tableStyle;update();}));
  compare.addEventListener('change',update);
  themeToggle.addEventListener('click',()=>{theme=theme==='light'?'dark':'light';update();});
  document.fonts.ready.then(()=>updateScrollers.forEach(sync=>sync()));
  update();
})();
