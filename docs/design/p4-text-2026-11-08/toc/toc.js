(() => {
  const workspace = document.querySelector('.toc-workspace');
  const compare = document.getElementById('compare'), toggle = document.getElementById('theme-toggle');
  const params = new URLSearchParams(location.search), icons = window.tocIcons;
  const sections = [{id:'biography',label:'Биография',icon:'UserRound'},{id:'family',label:'Личная жизнь',icon:'UsersRound'},{id:'shows',label:'Участие в шоу',icon:'Clapperboard'},{id:'timeline',label:'Хронология',icon:'Clock3'}];
  const library = [...sections,{id:'history',label:'История команды',icon:'History'},{id:'roster',label:'Состав',icon:'UsersRound'},{id:'results',label:'Результаты',icon:'Trophy'}];
  const families = {users:'UsersRound',home:'House',heart:'HeartHandshake'};
  let variant = ['1','2','3'].includes(params.get('variant')) ? params.get('variant') : '1';
  let family = Object.hasOwn(families,params.get('family')) ? params.get('family') : 'users';
  let active = 'family';
  let theme = ['light','dark'].includes(params.get('theme')) ? params.get('theme') : (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  compare.checked = params.has('view') ? params.get('view') === 'both' : innerWidth > 1000;
  const descriptions = {1:'Тонкий оранжевый акцент у выбранного пункта и открытые контурные значки.',2:'Мягкая плашка выбранного пункта и значки на небольших подложках.',3:'Круглые значки и соединяющая их линия. Выбранный раздел выделен насыщеннее.'};
  const samples = [...document.querySelectorAll('.sample')];
  const iconFor = section => section.id === 'family' ? families[family] : section.icon;
  const centerActive = () => samples.forEach(sample => {
    const viewport = sample.querySelector('.toc-horizontal'), link = viewport.querySelector('[aria-current]');
    if (!viewport.clientWidth || !link) return;
    const offset = link.getBoundingClientRect().left-viewport.getBoundingClientRect().left+viewport.scrollLeft;
    viewport.scrollTo({left:offset+link.offsetWidth/2-viewport.clientWidth/2,behavior:'auto'});
  });
  samples.forEach(sample => {
    const prefix = sample.dataset.theme, content = document.getElementById('toc-content').content.cloneNode(true);
    content.querySelectorAll('[id]').forEach(e=>{e.id=`${prefix}-${e.id}`;});
    content.querySelectorAll('[data-icon]').forEach(e=>{e.innerHTML=icons[e.dataset.icon];});
    content.querySelectorAll('.toc-list').forEach(list=>sections.forEach(section=>{
      const item=document.createElement('li'),link=document.createElement('a');link.className='toc-link';link.href=`#${prefix}-${section.id}`;link.dataset.section=section.id;
      const token=document.createElement('span');token.className='icon-token';token.innerHTML=icons[iconFor(section)];
      const label=document.createElement('span');label.textContent=section.label;link.append(token,label);item.append(link);list.append(item);
      link.addEventListener('click',event=>{event.preventDefault();active=section.id;updateSelection();});
      link.addEventListener('focus',()=>{if(link.closest('.toc-horizontal')){const viewport=link.closest('.toc-horizontal');const offset=link.getBoundingClientRect().left-viewport.getBoundingClientRect().left+viewport.scrollLeft;viewport.scrollTo({left:offset+link.offsetWidth/2-viewport.clientWidth/2,behavior:'auto'});}});
    }));
    library.forEach(section=>{const item=document.createElement('li');item.dataset.library=section.id;const token=document.createElement('span');token.className='icon-token';token.innerHTML=icons[iconFor(section)];const label=document.createElement('span');label.textContent=section.label;item.append(token,label);content.querySelector('.icon-library').append(item);});
    content.querySelectorAll('[data-family]').forEach(button=>button.addEventListener('click',()=>{family=button.dataset.family;updateFamily();updateUrl();}));
    sample.querySelector('.prose').append(content);
    new ResizeObserver(centerActive).observe(sample.querySelector('.toc-horizontal'));
  });
  function updateUrl(){const url=new URL(location.href);url.searchParams.set('variant',variant);url.searchParams.set('family',family);url.searchParams.set('theme',theme);url.searchParams.set('view',compare.checked?'both':'single');history.replaceState(null,'',url);}
  function updateSelection(){samples.forEach(sample=>{sample.querySelectorAll('[data-section]').forEach(link=>{if(link.dataset.section===active)link.setAttribute('aria-current','location');else link.removeAttribute('aria-current');});sample.querySelector('.selection-feedback').textContent=`Выбран раздел «${sections.find(s=>s.id===active).label}».`;});centerActive();}
  function updateFamily(){samples.forEach(sample=>{sample.querySelectorAll('[data-section="family"] .icon-token,[data-library="family"] .icon-token').forEach(token=>{token.innerHTML=icons[families[family]];});sample.querySelectorAll('[data-family]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.family===family)));});centerActive();}
  function update(){workspace.dataset.tocStyle=variant;workspace.dataset.view=compare.checked?'both':theme;document.querySelectorAll('[data-toc-style]').forEach(button=>{if(button.tagName==='BUTTON')button.setAttribute('aria-pressed',String(button.dataset.tocStyle===variant));});document.getElementById('description').textContent=descriptions[variant];toggle.hidden=compare.checked;toggle.textContent=theme==='light'?'Показать тёмную':'Показать светлую';updateUrl();centerActive();}
  document.querySelectorAll('button[data-toc-style]').forEach(button=>button.addEventListener('click',()=>{variant=button.dataset.tocStyle;update();}));
  compare.addEventListener('change',update);toggle.addEventListener('click',()=>{theme=theme==='light'?'dark':'light';update();});
  updateSelection();updateFamily();update();document.fonts.ready.then(centerActive);
})();
