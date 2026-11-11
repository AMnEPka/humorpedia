(() => {
  const site = "https://humorpedia.ru";
  const query = new URLSearchParams(location.search);
  const requestedPerson = query.get("person");
  const personId = Object.hasOwn(personPages, requestedPerson) ? requestedPerson : "andrey-averin";
  const person = personPages[personId];
  const { createSocialLink, renderContent, revealTimeline } = window.personPreview;
  const toc = document.querySelector(".person-toc");
  const tocList = toc.querySelector("ul");
  const article = document.querySelector(".person-article");
  const targets = new Map();

  function element(tagName, text, className) {
    const node = document.createElement(tagName);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function link(label, href, className) {
    const node = element("a", label, className);
    node.href = href;
    return node;
  }

  function renderBreadcrumbs() {
    const list = document.querySelector(".breadcrumbs ol");
    for (const [label, href] of [["Главная", "../p4-home-2026-11-11/"], ["Люди", `${site}/people/`]]) {
      const item = element("li");
      const divider = element("span", "›", "breadcrumb-separator");
      divider.setAttribute("aria-hidden", "true");
      item.append(link(label, href), divider);
      list.append(item);
    }
    const current = element("li", person.title);
    current.setAttribute("aria-current", "page");
    list.append(current);
  }

  function renderTags() {
    const list = document.querySelector(".team-tags");
    list.hidden = !person.tags.length;
    for (const [index, { label, href }] of person.tags.entries()) {
      const item = element("li", undefined, index >= 3 ? "extra-tag" : undefined);
      const tagLink = link(undefined, href, "tag-control");
      tagLink.append(element("span", label));
      item.append(tagLink);
      list.append(item);
    }
    const extraCount = person.tags.length - 3;
    if (extraCount <= 0) return;

    const item = element("li", undefined, "tag-toggle");
    const toggle = element("button", undefined, "tag-control");
    const label = element("span");
    toggle.type = "button";
    toggle.append(label);
    item.append(toggle);
    list.insertBefore(item, list.children[3]);

    function setExpanded(expanded) {
      list.classList.toggle("is-expanded", expanded);
      toggle.setAttribute("aria-expanded", expanded);
      toggle.setAttribute("aria-label", expanded ? "Свернуть список тегов" : `Показать остальные теги (${extraCount})`);
      label.textContent = expanded ? "Свернуть" : `… +${extraCount}`;
    }

    setExpanded(false);
    toggle.addEventListener("click", () => setExpanded(!list.classList.contains("is-expanded")));
  }

  function factIcon(label) {
    const icons = {
      mapPin: '<path d="M20 10c0 5-5.547 10.207-7.41 11.815a1 1 0 0 1-1.18 0C9.547 20.207 4 15 4 10a8 8 0 0 1 16 0"/><circle cx="12" cy="10" r="3"/>',
      calendarDays: '<path d="M8 2v4M16 2v4"/><rect width="18" height="18" x="3" y="4" rx="2"/><path d="M3 10h18M8 14h.01M12 14h.01M16 14h.01M8 18h.01M12 18h.01M16 18h.01"/>',
      info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
    };
    if (/имя|фамили|отчеств|псевдоним/i.test(label)) return window.tocIcons.UserRound;
    const paths = /место|город|страна|родина|гражданств/i.test(label) ? icons.mapPin
      : /дата|родил|умер|смерт/i.test(label) ? icons.calendarDays : icons.info;
    return `<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${paths}</svg>`;
  }

  function renderProfile() {
    if (person.cover) {
      const { src, alt, width, height } = person.cover;
      const cover = document.querySelector(".person-cover");
      const image = element("img");
      Object.assign(image, { alt, width, height });
      if (width < height * .9) cover.dataset.orientation = "portrait";
      image.addEventListener("error", () => { cover.hidden = true; }, { once: true });
      cover.append(image);
      cover.hidden = false;
      image.src = src;
    }

    if (person.facts.length) {
      const dossier = document.querySelector(".person-facts");
      const facts = dossier.querySelector("dl");
      for (const [label, value] of person.facts) {
        const fact = element("div", undefined, "team-fact");
        const term = element("dt");
        term.insertAdjacentHTML("afterbegin", factIcon(label));
        term.append(element("span", label));
        fact.append(term, element("dd", value));
        facts.append(fact);
      }
      dossier.hidden = false;
    }
  }

  function addTocItem({ target, focusTarget = target, title, icon }) {
    const item = element("li", undefined, icon ? undefined : "person-toc-event");
    const tocLink = link(undefined, `#${target.id}`);
    if (icon) tocLink.insertAdjacentHTML("afterbegin", icon);
    tocLink.append(element("span", title));
    item.append(tocLink);
    tocList.append(item);
    focusTarget.tabIndex = -1;
    targets.set(target.id, { target, focusTarget, tocLink });
  }

  function renderEvents(sectionId, events) {
    const list = element("ol", undefined, "person-events");
    for (const [index, { year, title, paragraphs = [] }] of events.entries()) {
      const item = element("li", undefined, "person-event");
      item.id = `${sectionId}-${personId}-${index + 1}`;

      const marker = element("span", undefined, "person-event-marker");
      marker.setAttribute("aria-hidden", "true");
      const date = element(/^\d{4}$/.test(year) ? "time" : "span", year, "person-event-year");
      if (date.tagName === "TIME") date.dateTime = year;
      const body = element("div", undefined, "person-event-body");
      const heading = element("h3", title || year, "person-event-title");
      body.append(date, heading, ...renderContent(paragraphs));
      item.append(marker, body);
      list.append(item);
      addTocItem({ target: item, focusTarget: heading, title: heading.textContent });
    }
    return list;
  }

  function renderSections() {
    for (const { id, title, icon, paragraphs = [], links = [], events = [] } of person.sections) {
      if (!paragraphs.length && !links.length && !events.length) continue;
      const section = element("section");
      const heading = element("h2", title, id === "biography" ? "visually-hidden" : undefined);
      section.id = id;
      heading.id = `${id}-title`;
      section.setAttribute("aria-labelledby", heading.id);
      section.append(heading, ...renderContent(paragraphs));
      if (links.length) {
        const list = element("ul", undefined, "person-section-links");
        for (const { label, href } of links) {
          const item = element("li");
          item.append(link(label, href));
          list.append(item);
        }
        section.append(list);
      }
      const pictogram = window.tocIcons[id === "personal-life" ? "UsersRound" : icon] ?? window.tocIcons.ListTree;
      addTocItem({ target: section, title, icon: pictogram });
      if (events.length) section.append(renderEvents(id, events));
      article.append(section);
      if (events.length) revealTimeline(section);
    }
    toc.hidden = !targets.size;
  }

  function renderSocials() {
    if (!person.socials.length) return;
    const socials = document.querySelector(".person-socials");
    const list = socials.querySelector("ul");
    for (const { label, href, notice } of person.socials) {
      const item = element("li");
      const socialLink = createSocialLink(label, href);
      item.append(socialLink);
      if (notice) {
        const description = element("span", notice, "person-social-notice");
        description.id = `social-notice-${list.childElementCount + 1}`;
        socialLink.setAttribute("aria-describedby", description.id);
        item.append(description);
      }
      list.append(item);
    }
    socials.hidden = false;
  }

  function renderRating() {
    const { average, count = 0 } = person.rating ?? {};
    const summary = document.querySelector(".person-rating-summary");
    if (count > 0 && Number.isFinite(average)) {
      const score = new Intl.NumberFormat("ru", { maximumFractionDigits: 2 }).format(average);
      const voteLabels = { one: "голос", few: "голоса", many: "голосов", other: "голоса" };
      const voteLabel = voteLabels[new Intl.PluralRules("ru").select(count)];
      summary.append(element("strong", `${score} из 10`), ` · ${count} ${voteLabel}`);
    } else {
      summary.textContent = "Пока нет оценок";
    }
    summary.hidden = false;

    const scores = document.querySelector(".person-scores");
    const status = document.querySelector(".person-rating-status");
    for (let score = 1; score <= 10; score++) {
      const button = element("button", undefined, "person-score");
      const art = element("span", undefined, "score-art");
      const number = element("span", String(score), "profile-score-number");
      button.type = "button";
      button.setAttribute("aria-label", `Оценить на ${score} из 10`);
      button.setAttribute("aria-pressed", "false");
      art.dataset.score = score;
      art.setAttribute("aria-hidden", "true");
      number.setAttribute("aria-hidden", "true");
      button.append(art, number);
      scores.append(button);
    }
    scores.addEventListener("click", event => {
      const choice = event.target.closest(".person-score");
      if (!choice) return;
      const previous = scores.querySelector('[aria-pressed="true"]');
      if (choice === previous) return;
      previous?.setAttribute("aria-pressed", "false");
      choice.setAttribute("aria-pressed", "true");
      status.textContent = previous ? "Оценка изменена в макете" : "Оценка сохранена в макете";
    });
  }

  function renderRelated() {
    if (!person.related?.length) return;
    const section = element("section", undefined, "person-related");
    const heading = element("h2", "Читайте также");
    heading.id = "person-related-title";
    section.setAttribute("aria-labelledby", heading.id);
    const list = element("ul");
    for (const { label, href, image } of person.related) {
      const item = element("li");
      const card = link(undefined, href);
      if (image) {
        const thumbnail = element("img");
        Object.assign(thumbnail, image, { alt: "", loading: "lazy" });
        card.append(thumbnail);
      }
      card.append(element("h3", label));
      item.append(card);
      list.append(item);
    }
    section.append(heading, list);
    article.append(section);
  }

  function renderExamples() {
    const examples = document.querySelector(".person-examples");
    examples.append(element("span", "Макеты страниц людей"));
    const choices = [];
    for (const [id, { shortLabel }] of Object.entries(personPages)) {
      const choice = link(shortLabel, `?person=${id}`, "text-link");
      if (id === personId) choice.setAttribute("aria-current", "page");
      examples.append(choice);
      choices.push([id, choice]);
    }
    if (!["light", "dark"].includes(query.get("theme"))) return;

    function syncTheme() {
      const theme = document.documentElement.dataset.theme;
      for (const [id, choice] of choices) choice.href = `?person=${id}&theme=${theme}`;
    }
    syncTheme();
    document.querySelector("#theme").addEventListener("click", syncTheme);
  }

  function setupShare() {
    const button = document.querySelector(".person-share");
    const status = document.querySelector(".share-status");
    const url = person.publicUrl;
    button.hidden = !url;
    if (!url) return;

    button.addEventListener("click", async () => {
      status.textContent = "";
      if (navigator.share) {
        try {
          await navigator.share({ title: person.title, url });
          return;
        } catch (error) {
          if (error.name === "AbortError") return;
        }
      }
      try {
        await navigator.clipboard.writeText(url);
        status.textContent = "Ссылка скопирована";
      } catch {
        window.prompt("Скопируйте ссылку на страницу", url);
      }
    });
  }

  function setupToc() {
    if (!targets.size) return;
    const root = document.documentElement;
    const header = document.querySelector(".site-header");
    const actions = document.querySelector(".person-actions");
    const narrowLayout = matchMedia("(max-width: 900px)");
    const sections = [...targets.values()].map(({ target }) => target);
    let activeId;
    let anchorPosition;
    let scrollFrame;

    function revealActiveLink() {
      if (!activeId) return;
      const current = targets.get(activeId).tocLink;
      const item = current.getBoundingClientRect();
      if (narrowLayout.matches) {
        const viewport = tocList.getBoundingClientRect();
        tocList.scrollLeft += item.left - viewport.left - (viewport.width - item.width) / 2;
      } else {
        const viewport = toc.getBoundingClientRect();
        if (item.top < viewport.top) toc.scrollTop += item.top - viewport.top;
        if (item.bottom > viewport.bottom) toc.scrollTop += item.bottom - viewport.bottom;
      }
    }

    function setActive(id) {
      if (activeId === id) return;
      targets.get(activeId)?.tocLink.removeAttribute("aria-current");
      targets.get(id).tocLink.setAttribute("aria-current", "location");
      activeId = id;
      revealActiveLink();
    }

    function syncActiveSection() {
      scrollFrame = undefined;
      if (anchorPosition !== undefined && Math.abs(window.scrollY - anchorPosition) <= 2) return;
      anchorPosition = undefined;
      const edge = header.offsetHeight + (narrowLayout.matches ? toc.offsetHeight : 0) + 22;
      let active = sections[0];
      for (const section of sections) {
        if (section.getBoundingClientRect().top > edge) break;
        active = section;
      }
      if (window.scrollY > 0 && window.scrollY + window.innerHeight >= root.scrollHeight - 2) {
        active = sections.at(-1);
      }
      setActive(active.id);
    }

    function scheduleSync() {
      if (scrollFrame === undefined) scrollFrame = requestAnimationFrame(syncActiveSection);
    }

    function measureNavigation() {
      root.style.setProperty("--site-header-height", `${header.offsetHeight}px`);
      root.style.setProperty("--person-toc-height", `${toc.offsetHeight}px`);
      revealActiveLink();
      scheduleSync();
    }

    function positionActions() {
      const focusedAction = actions.contains(document.activeElement) ? document.activeElement : null;
      toc.parentElement.insertBefore(actions, narrowLayout.matches ? toc.nextSibling : toc);
      focusedAction?.focus({ preventScroll: true });
      measureNavigation();
    }

    function goToFragment() {
      const entry = targets.get(location.hash.slice(1));
      if (!entry) {
        anchorPosition = undefined;
        scheduleSync();
        return;
      }
      const { target, focusTarget } = entry;
      focusTarget.focus({ preventScroll: true });
      target.scrollIntoView({ block: "start" });
      anchorPosition = window.scrollY;
      setActive(target.id);
      revealActiveLink();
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
    narrowLayout.addEventListener("change", positionActions);
    const observer = new ResizeObserver(measureNavigation);
    observer.observe(header);
    observer.observe(toc);
    positionActions();
    goToFragment();
  }

  document.title = `${person.title} · Humorpedia`;
  document.querySelector("#person-title").textContent = person.title;
  renderBreadcrumbs();
  renderTags();
  renderProfile();
  renderSections();
  renderSocials();
  renderRating();
  renderRelated();
  renderExamples();
  setupShare();
  setupToc();
})();
