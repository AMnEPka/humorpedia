(() => {
  const site = "https://humorpedia.ru";
  const query = new URLSearchParams(location.search);
  const requestedTeam = query.get("team");
  const teamId = Object.hasOwn(teamPages, requestedTeam) ? requestedTeam : "region-13";
  const team = teamPages[teamId];
  const siteHeader = document.querySelector(".site-header");
  const tagsList = document.querySelector(".team-tags");
  const toc = document.querySelector(".team-toc");
  const tocList = toc.querySelector("ul");
  const content = document.querySelector(".team-content");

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
    for (const [label, href] of team.breadcrumbs) {
      const item = element("li");
      const divider = element("span", "›", "breadcrumb-separator");
      divider.setAttribute("aria-hidden", "true");
      item.append(link(label, href), divider);
      list.append(item);
    }
    const currentItem = element("li", team.title);
    currentItem.setAttribute("aria-current", "page");
    list.append(currentItem);
  }

  function renderTags() {
    tagsList.hidden = team.tags.length === 0;
    for (const [index, label] of team.tags.entries()) {
      const tagLink = link(undefined, `${site}/tags/${encodeURIComponent(label)}`, "tag-control");
      tagLink.append(element("span", label));
      const item = element("li", undefined, index >= 3 ? "extra-tag" : undefined);
      item.append(tagLink);
      tagsList.append(item);
    }
    const extraCount = team.tags.length - 3;
    if (extraCount <= 0) return;

    const item = element("li", undefined, "tag-toggle");
    const toggle = element("button", undefined, "tag-control");
    toggle.type = "button";
    const label = element("span");
    toggle.append(label);
    item.append(toggle);
    tagsList.insertBefore(item, tagsList.children[3]);

    function setExpanded(expanded) {
      tagsList.classList.toggle("is-expanded", expanded);
      toggle.setAttribute("aria-expanded", expanded);
      toggle.setAttribute("aria-label", expanded ? "Свернуть список тегов" : `Показать остальные теги (${extraCount})`);
      label.textContent = expanded ? "Свернуть" : `… +${extraCount}`;
    }
    setExpanded(false);
    toggle.addEventListener("click", () => setExpanded(toggle.getAttribute("aria-expanded") !== "true"));
  }

  function renderOverview() {
    const overview = document.querySelector(".team-overview");
    if (team.cover) {
      const { src, alt, width, height } = team.cover;
      const ratio = width / height;
      const orientation = ratio > 1.1 ? "landscape" : ratio < .9 ? "portrait" : "square";
      const cover = element("figure", undefined, "team-cover");
      const image = element("img");
      Object.assign(image, { src, alt, width, height });
      image.addEventListener("error", () => {
        cover.remove();
        overview.classList.remove(`cover-${orientation}`);
      }, { once: true });
      cover.append(image);
      overview.append(cover);
      overview.classList.add(`cover-${orientation}`);
    }

    if (team.facts.length) {
      const facts = element("dl", undefined, "team-facts");
      facts.setAttribute("aria-label", "Факты о команде");
      for (const [label, value] of team.facts) {
        const fact = element("div", undefined, "team-fact");
        fact.append(element("dt", label), element("dd", value));
        facts.append(fact);
      }
      overview.append(facts);
    }
  }

  function renderProse(paragraphs) {
    const prose = element("div", undefined, "team-prose");
    prose.append(...paragraphs.map(paragraph => element("p", paragraph)));
    return prose;
  }

  function renderRoster() {
    const list = element("ul", undefined, "team-roster");
    for (const { name, role, href, photo } of team.roster) {
      const member = element("li");
      if (photo) {
        const image = element("img");
        Object.assign(image, { alt: "", width: 36, height: 36, loading: "lazy", src: photo });
        image.addEventListener("error", () => image.remove(), { once: true });
        member.append(image);
      }
      const details = element("div");
      details.append(href ? link(name, href) : element("span", name));
      if (role) details.append(element("span", role, "roster-role"));
      member.append(details);
      list.append(member);
    }
    return list;
  }

  function renderResults() {
    const table = element("table", undefined, "team-results");
    table.setAttribute("aria-labelledby", "results-title");
    const header = table.createTHead().insertRow();
    for (const name of ["Сезон", "Турнир / шоу", "Результат"]) {
      const cell = element("th", name);
      cell.scope = "col";
      header.append(cell);
    }
    const body = table.createTBody();
    for (const { season, competition, result, href, winner } of team.results) {
      const row = body.insertRow();
      if (winner) row.classList.add("is-winner");
      const seasonCell = element("th", season);
      seasonCell.scope = "row";
      row.append(seasonCell);
      const competitionCell = row.insertCell();
      competitionCell.append(href ? link(competition, href) : competition);
      row.insertCell().textContent = result;
    }
    return table;
  }

  function renderTimeline() {
    const list = element("ol", undefined, "team-timeline");
    for (const { year, title } of team.timeline) {
      const item = element("li");
      const date = /^\d{4}$/.test(year) ? element("time", year) : element("span", year, "timeline-year");
      if (date.tagName === "TIME") date.dateTime = year;
      item.append(date, element("span", title));
      list.append(item);
    }
    return list;
  }

  function renderSections() {
    const story = [team.lead, ...team.history].filter(Boolean);
    const definitions = [
      { id: "history", title: "История команды", icon: "History", count: story.length, render: () => renderProse(story) },
      { id: "roster", title: "Состав", icon: "UsersRound", count: team.roster.length, render: renderRoster },
      { id: "results", title: "Сезоны и результаты", icon: "Trophy", count: team.results.length, render: renderResults },
      { id: "projects", title: "Другие проекты", icon: "Clapperboard", count: team.projects?.length, render: () => renderProse(team.projects) },
      { id: "timeline", title: "Хронология", icon: "Clock3", count: team.timeline.length, render: renderTimeline },
    ];
    for (const { id, title, icon, count, render } of definitions) {
      if (!count) continue;
      const section = element("section");
      section.id = id;
      const heading = element("h2", title);
      heading.id = `${id}-title`;
      heading.tabIndex = -1;
      section.setAttribute("aria-labelledby", heading.id);
      section.append(heading, render());
      content.append(section);
      const item = element("li");
      const tocLink = link(undefined, `#${id}`);
      tocLink.insertAdjacentHTML("afterbegin", window.tocIcons[icon]);
      tocLink.append(element("span", title));
      item.append(tocLink);
      tocList.append(item);
    }
    toc.hidden = !tocList.childElementCount;
  }

  function renderRating() {
    if (!team.rating) return;
    const { average, count } = team.rating;
    const score = new Intl.NumberFormat("ru", { maximumFractionDigits: 2 }).format(average);
    const voteLabels = { one: "голос", few: "голоса", many: "голосов", other: "голоса" };
    const voteLabel = voteLabels[new Intl.PluralRules("ru").select(count)];
    const rating = element("p", undefined, "team-rating-summary");
    rating.append("Оценка читателей ", element("strong", `${score} из 10`), ` · ${count} ${voteLabel}`);
    content.append(rating);
  }

  function renderExamples() {
    const examples = document.querySelector(".team-examples");
    examples.append(element("span", "Макеты команд"));
    const choices = [];
    for (const [id, { shortLabel }] of Object.entries(teamPages)) {
      const choice = link(shortLabel, `?team=${id}`, "text-link");
      if (id === teamId) choice.setAttribute("aria-current", "page");
      examples.append(choice);
      choices.push([id, choice]);
    }

    if (!["light", "dark"].includes(query.get("theme"))) return;
    function syncTheme() {
      const theme = document.documentElement.dataset.theme;
      for (const [id, choice] of choices) choice.href = `?team=${id}&theme=${theme}`;
    }
    syncTheme();
    document.querySelector("#theme").addEventListener("click", syncTheme);
  }

  function setupShare() {
    const button = document.querySelector(".team-share");
    const status = document.querySelector(".share-status");
    const url = team.publicUrl;
    if (!url) {
      button.hidden = true;
      return;
    }
    button.addEventListener("click", async () => {
      status.textContent = "";
      if (navigator.share) {
        try {
          await navigator.share({ title: team.title, url });
          return;
        } catch (error) {
          if (error.name === "AbortError") return;
        }
      }
      try {
        await navigator.clipboard.writeText(url);
        status.textContent = "Ссылка скопирована";
      } catch {
        window.prompt("Скопируйте ссылку на страницу команды", url);
      }
    });
  }

  function setupToc() {
    const viewport = window.matchMedia("(max-width: 900px)");
    const sections = Array.from(content.querySelectorAll("section"));
    const links = Array.from(tocList.querySelectorAll("a"));
    const documentRoot = document.documentElement;
    let activeId;
    let anchorPosition;
    let scrollFrame;

    function centerActiveLink() {
      if (!viewport.matches) return;
      const active = tocList.querySelector('[aria-current="location"]');
      if (!active) return;
      const delta = active.getBoundingClientRect().left - tocList.getBoundingClientRect().left;
      tocList.scrollLeft += delta - (tocList.clientWidth - active.offsetWidth) / 2;
    }

    function setActive(id) {
      if (id === activeId) return;
      activeId = id;
      for (const item of links) {
        if (item.hash === `#${id}`) item.setAttribute("aria-current", "location");
        else item.removeAttribute("aria-current");
      }
      centerActiveLink();
    }

    function syncActiveSection() {
      scrollFrame = undefined;
      if (!sections.length) return;
      if (anchorPosition !== undefined && Math.abs(window.scrollY - anchorPosition) <= 2) return;
      anchorPosition = undefined;

      const edge = siteHeader.offsetHeight + (viewport.matches ? toc.offsetHeight : 0) + 22;
      let active = sections[0];
      for (const section of sections) {
        if (section.getBoundingClientRect().top > edge) break;
        active = section;
      }
      if (window.scrollY > 0 && window.scrollY + window.innerHeight >= documentRoot.scrollHeight - 2) {
        active = sections.at(-1);
      }
      setActive(active.id);
    }

    function scheduleSync() {
      if (scrollFrame === undefined) scrollFrame = requestAnimationFrame(syncActiveSection);
    }

    function measureNavigation() {
      documentRoot.style.setProperty("--site-header-height", `${siteHeader.offsetHeight}px`);
      documentRoot.style.setProperty("--team-toc-height", `${toc.offsetHeight}px`);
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
      target.querySelector("h2").focus({ preventScroll: true });
      target.scrollIntoView({ block: "start" });
      anchorPosition = window.scrollY;
      setActive(target.id);
    }

    tocList.addEventListener("click", event => {
      const item = event.target.closest("a");
      if (!item || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      if (item.hash === location.hash) {
        event.preventDefault();
        goToFragment();
      }
    });
    window.addEventListener("hashchange", goToFragment);
    window.addEventListener("scroll", scheduleSync, { passive: true });
    window.addEventListener("resize", measureNavigation);
    const observer = new ResizeObserver(measureNavigation);
    observer.observe(siteHeader);
    observer.observe(toc);
    measureNavigation();
    goToFragment();
  }

  document.title = `${team.title} · ${team.context} · Humorpedia`;
  document.querySelector("#team-title").textContent = team.title;
  renderBreadcrumbs();
  renderTags();
  renderOverview();
  renderSections();
  renderRating();
  renderExamples();
  setupShare();
  setupToc();
})();
