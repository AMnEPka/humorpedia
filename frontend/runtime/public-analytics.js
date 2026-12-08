/* Публичная аналитика. Этот источник встраивается в config.js при сборке и выпуске gateway. */
(function (window, document) {
  'use strict';
  var origin = 'https://humorpedia.ru';
  var counter = 70497451;
  var measurement = 'G-VCSFT4KGPQ';
  if (window.location.origin !== origin || window.__HUMORPEDIA_PUBLIC_ANALYTICS__) return;
  window.__HUMORPEDIA_PUBLIC_ANALYTICS__ = true;

  var route = null;
  var sent = false;
  var started = false;
  var previousUrl = '';
  var previousContent = null;
  var spaTransition = false;
  var sawLoading = false;
  var frameRoute = null;
  var domReady = document.readyState !== 'loading';
  var excluded = /^(?:admin|preview|manager|connectors|api|assets|static|media|uploads|images|health|healthz|_internal|__html_pilot__|config\.js|robots\.txt|sitemap\.xml)(?:\/|$)/i;

  function publicPath(pathname) {
    try {
      var decoded = decodeURIComponent(pathname);
      if (decoded.charAt(0) !== '/' || /[\\\u0000-\u001f]/.test(decoded) || excluded.test(decoded.replace(/^\/+/, ''))) return false;
      return !/\.(?:js|css|json|xml|txt|map|png|jpe?g|gif|svg|webp|ico|woff2?|ttf|php)(?:\/|$)/i.test(decoded);
    } catch (_) { return false; }
  }
  function safeReferrer(value) {
    try {
      if (!value) return '';
      var parsed = new URL(value);
      if (!/^https?:$/.test(parsed.protocol) || parsed.username || parsed.password) return '';
      if (parsed.origin === origin && !publicPath(parsed.pathname)) return '';
      return parsed.origin + parsed.pathname;
    } catch (_) { return ''; }
  }
  function sensitiveQuery(search) {
    var parameters = new URLSearchParams(search);
    var sensitive = false;
    parameters.forEach(function (value, key) {
      if (/(?:^|[_-])(?:token|secret|password|passwd|authorization|auth|session|jwt|api[_-]?key|e?mail|phone|tel)(?:$|[_-])/i.test(key)
        || /[^\s@]+@[^\s@]+\.[^\s@]+/.test(value)
        || /\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\./.test(value)) sensitive = true;
    });
    return sensitive;
  }
  function title() {
    // Поисковый запрос может содержать почту или другое частное значение.
    return window.location.pathname.replace(/\/$/, '') === '/search' ? 'Поиск | humorpedia.ru' : document.title;
  }
  function loadScript(id, src) {
    if (document.getElementById(id)) return;
    var script = document.createElement('script');
    script.id = id;
    script.async = true;
    script.referrerPolicy = 'no-referrer';
    script.src = src;
    document.head.appendChild(script);
  }
  function start(referrer) {
    if (started) return;
    started = true;
    window.ym = window.ym || function () { (window.ym.a = window.ym.a || []).push(arguments); };
    window.ym.l = +new Date();
    window.ym(counter, 'init', {
      defer: true, clickmap: false, trackLinks: false, accurateTrackBounce: false,
      webvisor: false, trackHash: false, ecommerce: false, disableYtm: true
    });
    loadScript('humorpedia-yandex-metrica', 'https://mc.yandex.ru/metrika/tag.js');

    window.dataLayer = window.dataLayer || [];
    window.gtag = window.gtag || function () { window.dataLayer.push(arguments); };
    window.gtag('js', new Date());
    // У этого потока включена штатная Enhanced Measurement history. Единственный
    // GA page_view на входе отправляет config; дальнейшую историю ведёт сам SDK.
    // Не закрепляем page_location/page_title: это сломало бы следующие страницы.
    window.gtag('config', measurement, {
      send_page_view: true, page_referrer: referrer,
      allow_google_signals: false, allow_ad_personalization_signals: false
    });
    loadScript('humorpedia-google-analytics', 'https://www.googletagmanager.com/gtag/js?id=' + measurement);
  }
  function acceptedDocument(key) {
    var root = document.getElementById('root');
    var fallback = document.getElementById('html-pilot-fallback');
    var nativeReady = root && root.getAttribute('data-html-pilot-ready') === key;
    var visibleFallback = domReady && fallback && !fallback.hidden && fallback.getAttribute('aria-hidden') !== 'true' && fallback.getAttribute('data-path') === key;
    if (!nativeReady && !visibleFallback) return false;
    // У ошибок и служебных ответов нет canonical. Старый адрес сначала должен разрешиться.
    var canonical = document.querySelector('link[rel="canonical"]');
    try {
      var parsed = new URL(canonical.href);
      return parsed.origin === origin && decodeURIComponent(parsed.pathname).replace(/\/$/, '') === decodeURIComponent(window.location.pathname).replace(/\/$/, '');
    } catch (_) { return false; }
  }
  function visibleContent() {
    var root = document.getElementById('root');
    var main = root && root.querySelector('#hp-p4-main.public-content');
    var heading = main && main.querySelector('h1');
    if (!main || !heading || root.hidden || root.getAttribute('aria-hidden') === 'true' || !main.getClientRects().length) return null;
    var text = heading.textContent.replace(/\s+/g, ' ').trim();
    if (!text || main.querySelector('[role="alert"]') || document.getElementById('html-pilot-status')
      || /^(?:404\b|500\b|не удалось|ошибка загрузки|(?:страница|раздел|человек|команда|статья|новость|шоу|квиз|город)\s.*(?:не найд[её]н|недоступ)|page not found|not found)/i.test(text)) return null;
    return {heading: heading, text: text, page: main.firstElementChild};
  }
  function recordPage(pageTitle) {
    sent = true;
    var url = origin + window.location.pathname;
    var referrer = previousUrl || safeReferrer(document.referrer);
    start(referrer);
    window.ym(counter, 'hit', url, {title: pageTitle, referer: referrer});
    previousUrl = url;
    previousContent = visibleContent();
  }
  function observePage(paintedKey) {
    if (!window.location) return;
    var key = window.location.pathname + window.location.search;
    if (route !== key) { route = key; sent = false; spaTransition = started; sawLoading = false; }
    var allowed = publicPath(window.location.pathname) && !sensitiveQuery(window.location.search);
    window['ga-disable-' + measurement] = !allowed;
    if (!allowed) return;
    if (sent) {
      if (!previousContent || !previousContent.heading.isConnected) previousContent = visibleContent() || previousContent;
      return;
    }
    if (acceptedDocument(key)) { recordPage(title()); return; }
    // В SPA контент уже показан до отдельного SEO-запроса. Его отмена при уходе
    // не должна терять просмотр. Первую загрузку по-прежнему подтверждает native HTML.
    if (!spaTransition) return;
    var main = document.querySelector('#root #hp-p4-main.public-content');
    if (main && (!main.querySelector('h1') || main.querySelector('.hp-public-loading, svg.animate-spin'))) {
      sawLoading = true;
      return;
    }
    var content = visibleContent();
    if (!content || (previousContent && content.heading === previousContent.heading && content.text === previousContent.text
      && content.page === previousContent.page && !sawLoading)) return;
    if (paintedKey !== key) {
      if (frameRoute !== key && window.requestAnimationFrame) {
        frameRoute = key;
        // Второй frame проверяет DOM после React commit и первого paint.
        window.requestAnimationFrame(function () { window.requestAnimationFrame(function () {
          if (frameRoute !== key) return;
          frameRoute = null;
          observePage(key);
        }); });
      }
      return;
    }
    var pageTitle = window.location.pathname.replace(/\/$/, '') === '/search' ? 'Поиск | humorpedia.ru' : content.text;
    if (!/\| humorpedia\.ru$/i.test(pageTitle)) pageTitle += ' | humorpedia.ru';
    recordPage(pageTitle);
  }
  // Закрытые ссылки покидают публичный документ до React Link и history SDK.
  // Новый документ проверит путь/query до загрузки любых счётчиков.
  document.addEventListener('click', function (event) {
    if (!started || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    var anchor = event.target.closest && event.target.closest('a[href]');
    if (!anchor || anchor.hasAttribute('download') || (anchor.target && anchor.target !== '_self')) return;
    try {
      var target = new URL(anchor.href, window.location.href);
      if (target.origin !== origin || (publicPath(target.pathname) && !sensitiveQuery(target.search))) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      window.location.assign(target.href);
    } catch (_) { /* Невалидные ссылки остаются в ведении браузера. */ }
  }, true);
  var observer = new MutationObserver(observePage);
  observer.observe(document.documentElement, {subtree: true, childList: true, attributes: true, attributeFilter: ['data-html-pilot-ready']});
  document.addEventListener('DOMContentLoaded', function () { domReady = true; observePage(); }, {once: true});
  window.addEventListener('pageshow', observePage);
  window.addEventListener('popstate', observePage);
  observePage();
})(window, document);
