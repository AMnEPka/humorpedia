(() => {
  const site = "https://humorpedia.ru";
  const query = new URLSearchParams(location.search);
  const requestedPerson = query.get("person");
  const personId = Object.hasOwn(personPages, requestedPerson) ? requestedPerson : "andrey-averin";
  const person = personPages[personId];
  const toc = document.querySelector(".person-toc");
  const tocList = toc.querySelector("ul");
  const article = document.querySelector(".person-article");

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

  function renderOverview() {
    const overview = document.querySelector(".person-overview");
    if (person.cover) {
      const { src, alt, width, height } = person.cover;
      const ratio = width / height;
      overview.dataset.orientation = ratio > 1.1 ? "landscape" : ratio < .9 ? "portrait" : "square";
      const cover = element("figure", undefined, "person-cover");
      const image = element("img");
      Object.assign(image, { alt, width, height });
      image.addEventListener("error", () => {
        cover.remove();
        delete overview.dataset.orientation;
        overview.hidden = !overview.childElementCount;
      }, { once: true });
      cover.append(image);
      overview.append(cover);
      image.src = src;
    }

    if (person.facts.length) {
      const dossier = element("section", undefined, "person-facts");
      const title = element("h2", "Биографические данные");
      title.id = "person-facts-title";
      dossier.setAttribute("aria-labelledby", title.id);
      const facts = element("dl", undefined, "team-facts");
      for (const [label, value] of person.facts) {
        const fact = element("div", undefined, "team-fact");
        const term = element("dt");
        term.insertAdjacentHTML("afterbegin", factIcon(label));
        term.append(element("span", label));
        fact.append(term, element("dd", value));
        facts.append(fact);
      }
      dossier.append(title, facts);
      overview.append(dossier);
    }
    overview.hidden = !overview.childElementCount;
  }

  function renderParagraphs(paragraphs) {
    return paragraphs.map(paragraph => {
      if (typeof paragraph === "string") return element("p", paragraph);
      const node = element("p");
      for (const part of paragraph) node.append(typeof part === "string" ? part : link(part.label, part.href));
      return node;
    });
  }

  function renderEvents(events) {
    const list = element("ol", undefined, "person-events");
    for (const { year, title, paragraphs = [] } of events) {
      const item = element("li");
      const date = /^\d{4}$/.test(year) ? element("time", year) : element("span", year, "event-year");
      if (date.tagName === "TIME") date.dateTime = year;
      const details = element("div");
      if (title) details.append(element("p", title));
      details.append(...renderParagraphs(paragraphs));
      item.append(date, details);
      list.append(item);
    }
    return list;
  }

  function renderSections() {
    for (const { id, title, icon, paragraphs = [], links = [], events = [] } of person.sections) {
      if (!paragraphs.length && !links.length && !events.length) continue;
      const section = element("section");
      const heading = element("h2", title, id === "biography" ? "visually-hidden" : undefined);
      section.id = id;
      section.tabIndex = -1;
      heading.id = `${id}-title`;
      section.setAttribute("aria-labelledby", heading.id);
      section.append(heading, ...renderParagraphs(paragraphs));
      if (links.length) {
        const list = element("ul", undefined, "person-section-links");
        for (const { label, href } of links) {
          const item = element("li");
          item.append(link(label, href));
          list.append(item);
        }
        section.append(list);
      }
      if (events.length) section.append(renderEvents(events));
      article.append(section);

      const item = element("li");
      const tocLink = link(undefined, `#${id}`);
      const pictogram = window.tocIcons[id === "personal-life" ? "UsersRound" : icon] ?? window.tocIcons.ListTree;
      tocLink.insertAdjacentHTML("afterbegin", pictogram);
      tocLink.append(element("span", title));
      item.append(tocLink);
      tocList.append(item);
    }
    toc.hidden = !tocList.childElementCount;
  }

  function renderSocials() {
    if (!person.socials.length) return;
    const socials = document.querySelector(".person-socials");
    const list = socials.querySelector("ul");
    for (const { label, href, notice } of person.socials) {
      const item = element("li");
      item.append(link(label, href));
      if (notice) item.append(element("span", notice, "person-social-notice"));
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
      button.type = "button";
      button.setAttribute("aria-label", `Оценить на ${score} из 10`);
      button.setAttribute("aria-pressed", "false");
      art.dataset.score = score;
      art.setAttribute("aria-hidden", "true");
      button.append(art);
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
    const root = document.documentElement;
    const header = document.querySelector(".site-header");
    const narrowLayout = matchMedia("(max-width: 900px)");
    const sections = [...article.querySelectorAll(":scope > section")];
    const links = new Map([...tocList.querySelectorAll("a")].map(item => [item.hash.slice(1), item]));
    let activeId;
    let anchorPosition;
    let scrollFrame;

    function centerActiveLink() {
      if (!narrowLayout.matches || !activeId) return;
      const current = links.get(activeId);
      const offset = current.getBoundingClientRect().left - tocList.getBoundingClientRect().left;
      tocList.scrollLeft += offset - (tocList.clientWidth - current.offsetWidth) / 2;
    }

    function setActive(id) {
      if (activeId === id) return;
      links.get(activeId)?.removeAttribute("aria-current");
      links.get(id).setAttribute("aria-current", "location");
      activeId = id;
      centerActiveLink();
    }

    function syncActiveSection() {
      scrollFrame = undefined;
      if (!sections.length) return;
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
      centerActiveLink();
      scheduleSync();
    }

    function goToFragment() {
      const target = sections.find(section => `#${section.id}` === location.hash);
      if (!target) {
        anchorPosition = undefined;
        scheduleSync();
        return;
      }
      target.focus({ preventScroll: true });
      target.scrollIntoView({ block: "start" });
      anchorPosition = window.scrollY;
      setActive(target.id);
      centerActiveLink();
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
    observer.observe(header);
    observer.observe(toc);
    measureNavigation();
    goToFragment();
  }

  document.title = `${person.title} · Humorpedia`;
  document.querySelector("#person-title").textContent = person.title;
  renderBreadcrumbs();
  renderTags();
  renderOverview();
  renderSections();
  renderSocials();
  renderRating();
  renderExamples();
  setupShare();
  setupToc();
})();
