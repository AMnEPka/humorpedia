(() => {
  const site = "https://humorpedia.ru";
  const query = new URLSearchParams(location.search);
  const requestedTeam = query.get("team");
  const teamId = Object.hasOwn(teamPages, requestedTeam) ? requestedTeam : "region-13";
  const team = teamPages[teamId];
  const { games = [], achievements = [], projects = [], showSections = [] } = team;
  const siteHeader = document.querySelector(".site-header");
  const tagsList = document.querySelector(".team-tags");
  const toc = document.querySelector(".team-toc");
  const tocList = toc.querySelector("ul");
  const content = document.querySelector("#team-content");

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

  function factIcon(label) {
    const icons = window.tocIcons;
    if (/капитан|звёзд/i.test(label)) return icons.UserRound;
    const paths = {
      "Город": '<path d="M20 10c0 5-5.547 10.207-7.41 11.815a1 1 0 0 1-1.18 0C9.547 20.207 4 15 4 10a8 8 0 0 1 16 0"/><circle cx="12" cy="10" r="3"/>',
      "Год основания": '<path d="M8 2v4M16 2v4"/><rect width="18" height="18" x="3" y="4" rx="2"/><path d="M3 10h18M8 14h.01M12 14h.01M16 14h.01M8 18h.01M12 18h.01M16 18h.01"/>',
    }[label];
    if (!paths) return icons.Trophy;
    return `<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${paths}</svg>`;
  }

  function renderProfile() {
    if (team.cover) {
      const { src, alt, width, height } = team.cover;
      const cover = document.querySelector(".person-cover");
      const image = element("img");
      Object.assign(image, { alt, width, height });
      if (width < height * .9) cover.dataset.orientation = "portrait";
      image.addEventListener("error", () => { cover.hidden = true; }, { once: true });
      cover.append(image);
      cover.hidden = false;
      image.src = src;
    }

    if (team.facts.length) {
      const dossier = document.querySelector(".person-facts");
      const facts = dossier.querySelector("dl");
      for (const [label, value] of team.facts) {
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

  function renderProse(paragraphs) {
    const prose = element("div", undefined, "team-prose");
    prose.append(...window.personPreview.renderContent(paragraphs));
    return prose;
  }

  function renderRoster(members = team.roster) {
    const list = element("ul", undefined, "team-roster");
    for (const { name, role, href, photo } of members) {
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

  function createTable(labelledBy, columns, className = "team-results") {
    const table = element("table", undefined, className);
    table.setAttribute("aria-labelledby", labelledBy);
    const header = table.createTHead().insertRow();
    for (const name of columns) {
      const cell = element("th", name);
      cell.scope = "col";
      header.append(cell);
    }
    return table;
  }

  function renderSeasonResults(headingId) {
    const summary = element("div", undefined, "team-season-results");
    const heading = element("h3", "Сезоны и результаты");
    heading.id = headingId;
    heading.tabIndex = -1;
    const table = createTable(heading.id, ["Сезон", "Турнир / шоу", "Результат"]);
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
    summary.append(heading, table);
    return summary;
  }

  function renderGames() {
    const table = createTable("results-title", ["Сезон", "Лига и игра", "Результат"], "team-results team-games");
    const body = table.createTBody();
    for (const { season, competition, game, result, href } of games) {
      const row = body.insertRow();
      row.insertCell().textContent = season;
      const gameCell = element("th");
      gameCell.scope = "row";
      const league = href ? link(competition, href, "team-game-league") : element("span", competition, "team-game-league");
      gameCell.append(game, league);
      row.append(gameCell);
      row.insertCell().textContent = result;
    }
    const gamesContent = document.createDocumentFragment();
    gamesContent.append(scrollableTable(table, "results-title"));
    if (team.results.length) gamesContent.append(renderSeasonResults("season-results"));
    return gamesContent;
  }

  function scrollableTable(table, labelledBy) {
    const scrollArea = element("div", undefined, "team-games-scroll");
    scrollArea.setAttribute("role", "region");
    scrollArea.setAttribute("aria-labelledby", labelledBy);
    scrollArea.append(table);
    return scrollArea;
  }

  function renderShowSection({ id, blocks = [], members = [], table }) {
    const sectionContent = document.createDocumentFragment();
    if (blocks.length) sectionContent.append(renderProse(blocks));
    if (members.length) sectionContent.append(renderRoster(members));
    if (table?.rows.length) {
      const labelledBy = `${id}-title`;
      const grid = createTable(labelledBy, table.headings, "team-results team-show-table");
      const body = grid.createTBody();
      for (const cells of table.rows) {
        const row = body.insertRow();
        for (const cell of cells) {
          row.insertCell().append(typeof cell === "string" ? cell : link(cell.label, cell.href));
        }
      }
      sectionContent.append(scrollableTable(grid, labelledBy));
    }
    return sectionContent;
  }

  function renderAchievements() {
    const achievementContent = document.createDocumentFragment();
    if (projects.length) achievementContent.append(renderProse(projects));
    for (const { title, href, members } of achievements) {
      const group = element("div", undefined, "team-achievement");
      const heading = element("h3");
      heading.append(href ? link(title, href) : title);
      const list = element("ul");
      for (const { name, caption, href: memberHref } of members) {
        const item = element("li");
        item.append(memberHref ? link(name, memberHref) : name);
        if (caption) item.append(` — ${caption}`);
        list.append(item);
      }
      group.append(heading, list);
      achievementContent.append(group);
    }
    return achievementContent;
  }

  function renderTimeline() {
    const list = element("ol", undefined, "person-events");
    list.id = "timeline";
    list.tabIndex = -1;
    for (const { year, title, description } of team.timeline) {
      const item = element("li", undefined, "person-event");
      const marker = element("span", undefined, "person-event-marker");
      marker.setAttribute("aria-hidden", "true");
      const date = element(/^\d{4}$/.test(year) ? "time" : "span", year, "person-event-year");
      if (date.tagName === "TIME") date.dateTime = year;
      const body = element("div", undefined, "person-event-body");
      body.append(date, element("h3", title, "person-event-title"));
      if (description) body.append(element("p", description));
      item.append(marker, body);
      list.append(item);
    }
    return list;
  }

  function renderHistory() {
    const historyContent = document.createDocumentFragment();
    if (team.history.length) historyContent.append(renderProse(team.history));
    if (team.timeline.length) historyContent.append(renderTimeline());
    if (!games.length && team.results.length) historyContent.append(renderSeasonResults("results"));
    return historyContent;
  }

  function renderSections() {
    if (team.lead) {
      const [lead] = window.personPreview.renderContent([team.lead]);
      lead.classList.add("team-lead");
      content.append(lead);
    }
    const hasHistory = team.history.length > 0 || team.timeline.length > 0;
    const definitions = [
      { id: "roster", title: "Состав команды", visible: team.roster.length, render: renderRoster },
      { id: "history", title: "История команды", visible: hasHistory, render: renderHistory },
      { id: "projects", title: "Достижения участников в других шоу", visible: achievements.length || projects.length, render: renderAchievements },
      { id: "results", title: "Список игр команды в ТВ-лигах", visible: games.length, render: renderGames },
      ...showSections.map(section => ({
        id: section.id,
        title: section.title,
        visible: section.blocks?.length || section.members?.length || section.table?.rows.length,
        render: () => renderShowSection(section),
      })),
    ];
    for (const { id, title, visible, render } of definitions) {
      if (!visible) continue;
      const section = element("section");
      section.id = id;
      const heading = element("h2", title);
      heading.id = `${id}-title`;
      heading.tabIndex = -1;
      section.setAttribute("aria-labelledby", heading.id);
      section.append(heading, render());
      content.append(section);
      const item = element("li");
      item.append(link(title, `#${id}`));
      tocList.append(item);
    }
    if (!hasHistory && !games.length && team.results.length) content.append(renderSeasonResults("results"));
    toc.hidden = !tocList.childElementCount;
    window.personPreview.revealTimeline(content.querySelector("#timeline"));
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

  document.title = `${team.title} · ${team.context} · Humorpedia`;
  document.querySelector("#team-title").textContent = team.title;
  renderBreadcrumbs();
  renderTags();
  renderProfile();
  window.personPreview.renderRatingChoices(document.querySelector(".person-scores"), document.querySelector(".person-rating-status"));
  renderSections();
  renderExamples();
  setupShare();
  setupToc();
})();
