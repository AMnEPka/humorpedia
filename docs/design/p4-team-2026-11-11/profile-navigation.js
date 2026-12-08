(() => {
  function setupProfileNavigation(content, toc) {
    const siteHeader = document.querySelector(".site-header");
    const tocList = toc.querySelector("ul");
    const viewport = window.matchMedia("(max-width: 900px)");
    const sections = Array.from(content.querySelectorAll("section"));
    const links = Array.from(tocList.querySelectorAll("a"));
    const scrollAreas = content.querySelectorAll(".team-games-scroll");
    const documentRoot = document.documentElement;
    let activeId;
    let anchorPosition;
    let scrollFrame;

    function revealActiveLink() {
      const active = tocList.querySelector('[aria-current="location"]');
      if (!active) return;
      const bounds = active.getBoundingClientRect();
      if (viewport.matches) {
        const delta = bounds.left - tocList.getBoundingClientRect().left;
        tocList.scrollLeft += delta - (tocList.clientWidth - active.offsetWidth) / 2;
      } else {
        const tocBounds = toc.getBoundingClientRect();
        if (bounds.top < tocBounds.top) toc.scrollTop += bounds.top - tocBounds.top;
        if (bounds.bottom > tocBounds.bottom) toc.scrollTop += bounds.bottom - tocBounds.bottom;
      }
    }

    function setActive(id) {
      if (id === activeId) return;
      activeId = id;
      for (const item of links) {
        if (item.hash === `#${id}`) item.setAttribute("aria-current", "location");
        else item.removeAttribute("aria-current");
      }
      revealActiveLink();
    }

    function syncActiveSection() {
      scrollFrame = undefined;
      if (!sections.length || (anchorPosition !== undefined && Math.abs(window.scrollY - anchorPosition) <= 2)) return;
      anchorPosition = undefined;

      const edge = siteHeader.offsetHeight + (viewport.matches ? toc.offsetHeight : 0) + 22;
      let active;
      for (const section of sections) {
        if (section.getBoundingClientRect().top > edge) break;
        active = section;
      }
      if (window.scrollY > 0 && window.scrollY + window.innerHeight >= documentRoot.scrollHeight - 2) {
        active = sections.at(-1);
      }
      setActive(active?.id);
    }

    function scheduleSync() {
      if (scrollFrame === undefined) scrollFrame = requestAnimationFrame(syncActiveSection);
    }

    function measureNavigation() {
      documentRoot.style.setProperty("--site-header-height", `${siteHeader.offsetHeight}px`);
      documentRoot.style.setProperty("--person-toc-height", `${toc.offsetHeight}px`);
      for (const scrollArea of scrollAreas) {
        scrollArea.tabIndex = scrollArea.scrollWidth > scrollArea.clientWidth ? 0 : -1;
      }
      revealActiveLink();
      scheduleSync();
    }

    function goToFragment() {
      const target = document.getElementById(location.hash.slice(1));
      const section = target?.closest("section");
      const isSeasonSummary = target?.matches(".team-season-results > h3");
      if (!target || !content.contains(target) || (!sections.includes(section) && !isSeasonSummary)) {
        anchorPosition = undefined;
        scheduleSync();
        return;
      }
      const heading = target === section ? section.querySelector("h2") : target;
      setActive(section?.id);
      measureNavigation();
      heading.focus({ preventScroll: true });
      target.scrollIntoView({ block: "start" });
      anchorPosition = window.scrollY;
    }

    tocList.addEventListener("click", event => {
      const item = event.target.closest("a");
      if (!item || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      if (item.hash !== location.hash) history.pushState(history.state, "", item.hash);
      goToFragment();
    });
    window.addEventListener("hashchange", goToFragment);
    window.addEventListener("scroll", scheduleSync, { passive: true });
    window.addEventListener("resize", measureNavigation);
    const observer = new ResizeObserver(measureNavigation);
    observer.observe(siteHeader);
    observer.observe(toc);
    for (const scrollArea of scrollAreas) observer.observe(scrollArea.firstElementChild);
    measureNavigation();
    goToFragment();
  }

  window.setupProfileNavigation = setupProfileNavigation;
})();
