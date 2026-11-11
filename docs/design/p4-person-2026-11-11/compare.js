(() => {
  const profileIds = ["karim-kurmangaliev", "ekaterina-morgunova", "dmitry-permyakov"];
  const timelines = new Map(profileIds.map(id => [id, personPages[id].sections.find(section => section.id === "timeline").events]));
  const template = document.querySelector("#compare-profile");
  const profileGrid = document.querySelector(".compare-profiles");
  const timeline = document.querySelector("#timeline");
  const timelinePerson = document.querySelector("#timeline-person");
  const eventList = document.querySelector("#timeline-events");
  const eventLinks = new Map();
  const revealedEvents = new Set();
  const revealObserver = "IntersectionObserver" in window ? new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      revealObserver.unobserve(entry.target);
      revealedEvents.add(entry.target.id);
      entry.target.classList.add("compare-event-entered");
    }
  }, { rootMargin: "0px 0px -20px 0px" }) : null;
  const socialSymbols = { "ВКонтакте": "vk", Telegram: "telegram", Instagram: "instagram", YouTube: "youtube" };
  const svgNamespace = "http://www.w3.org/2000/svg";
  const votes = { one: "голос", few: "голоса", many: "голосов", other: "голоса" };
  const voteRules = new Intl.PluralRules("ru");
  const scoreFormat = new Intl.NumberFormat("ru", { maximumFractionDigits: 2 });
  let personId;

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function link(text, href) {
    const anchor = element("a", text);
    anchor.href = href;
    return anchor;
  }

  function setPressed(button, pressed) {
    button.setAttribute("aria-pressed", String(pressed));
  }

  function setupShare(profile, { title, shortLabel, publicUrl }) {
    const button = profile.querySelector(".compare-share");
    const status = profile.querySelector(".compare-share-status");
    button.setAttribute("aria-label", `Поделиться страницей «${shortLabel}»`);
    button.addEventListener("click", async () => {
      status.textContent = "";
      if (navigator.share) {
        try {
          await navigator.share({ title, url: publicUrl });
          return;
        } catch (error) {
          if (error.name === "AbortError") return;
        }
      }
      try {
        await navigator.clipboard.writeText(publicUrl);
        status.textContent = "Ссылка скопирована";
      } catch {
        window.prompt("Скопируйте ссылку на страницу", publicUrl);
      }
    });
  }

  function renderRating(profile, id, { average, count }) {
    const title = profile.querySelector(".compare-rating h4");
    const summary = profile.querySelector(".compare-rating-summary");
    const group = profile.querySelector(".compare-scores");
    const status = profile.querySelector(".compare-rating-status");
    title.id = `rating-${id}`;
    group.setAttribute("aria-labelledby", title.id);
    if (count) {
      summary.append(element("strong", `${scoreFormat.format(average)} из 10`), ` · ${count} ${votes[voteRules.select(count)]}`);
    } else {
      summary.textContent = "Пока нет оценок";
    }

    for (let score = 1; score <= 10; score++) {
      const button = element("button", undefined, "compare-score");
      const art = element("span", undefined, "score-art");
      button.type = "button";
      button.setAttribute("aria-label", `Оценить на ${score} из 10`);
      setPressed(button, false);
      art.dataset.score = score;
      art.setAttribute("aria-hidden", "true");
      const number = element("span", String(score), "compare-score-number");
      number.setAttribute("aria-hidden", "true");
      button.append(art, number);
      group.append(button);
      button.addEventListener("click", () => {
        const previous = group.querySelector('[aria-pressed="true"]');
        if (previous === button) return;
        if (previous) setPressed(previous, false);
        setPressed(button, true);
        status.textContent = `Выбрано ${score} из 10`;
      });
    }
  }

  function eventId(id, index) {
    return `timeline-${id}-${index + 1}`;
  }

  function socialLink(label, href) {
    const anchor = link(label, href);
    const service = socialSymbols[label];
    if (!service) return anchor;

    const icon = document.createElementNS(svgNamespace, "svg");
    const use = document.createElementNS(svgNamespace, "use");
    icon.setAttribute("viewBox", "0 0 24 24");
    icon.setAttribute("aria-hidden", "true");
    icon.setAttribute("focusable", "false");
    use.setAttribute("href", `#compare-social-${service}`);
    icon.append(use);
    anchor.setAttribute("aria-label", label);
    anchor.title = label;
    anchor.dataset.service = service;
    anchor.replaceChildren(icon);
    return anchor;
  }

  function renderProfile(id) {
    const person = personPages[id];
    const profile = template.content.firstElementChild.cloneNode(true);
    const heading = profile.querySelector("h3");
    heading.id = `profile-${id}`;
    heading.textContent = person.title;
    profile.setAttribute("aria-labelledby", heading.id);
    const photo = profile.querySelector(".compare-photo");
    const { src, alt, width, height } = person.cover;
    Object.assign(photo, { src, alt, width, height });
    if (width < height * .9) photo.dataset.orientation = "portrait";
    setupShare(profile, person);

    const facts = profile.querySelector(".compare-facts");
    for (const [label, value] of person.facts) {
      const row = element("div");
      row.append(element("dt", label), element("dd", value));
      facts.append(row);
    }

    const socials = profile.querySelector(".compare-socials");
    socials.hidden = !person.socials.length;
    const socialList = socials.querySelector("ul");
    for (const { label, href, notice } of person.socials) {
      const item = element("li");
      item.append(socialLink(label, href));
      if (notice) item.append(element("span", notice, "compare-social-notice"));
      socialList.append(item);
    }

    renderRating(profile, id, person.rating);

    const toc = profile.querySelector(".compare-toc");
    const tocTitle = toc.querySelector("h4");
    const tocList = toc.querySelector("ol");
    tocTitle.id = `toc-${id}`;
    toc.setAttribute("aria-labelledby", tocTitle.id);
    for (const [index, { title }] of timelines.get(id).entries()) {
      const item = element("li");
      const fragment = eventId(id, index);
      eventLinks.set(fragment, id);
      item.append(link(title, `#${fragment}`));
      tocList.append(item);
    }

    profileGrid.append(profile);
    return { profile, toc, socials };
  }

  function renderParagraph(paragraph) {
    if (typeof paragraph === "string") return element("p", paragraph);
    const node = element("p");
    for (const part of paragraph) node.append(typeof part === "string" ? part : link(part.label, part.href));
    return node;
  }

  function renderEvent(event, index) {
    const item = element("li", undefined, "compare-event");
    item.id = eventId(personId, index);

    const marker = element("span", undefined, "compare-event-marker");
    marker.setAttribute("aria-hidden", "true");
    const body = element("div", undefined, "compare-event-body");
    const heading = element("h3", event.title, "compare-event-title");
    heading.tabIndex = -1;
    body.append(element("p", event.year, "compare-event-year"), heading);
    body.append(...(event.paragraphs || []).map(renderParagraph));
    item.append(marker, body);
    return item;
  }

  function renderTimeline(id) {
    if (personId === id) return;
    personId = id;
    timelinePerson.textContent = personPages[id].shortLabel;
    revealObserver?.disconnect();
    const events = timelines.get(id).map(renderEvent);
    eventList.replaceChildren(...events);
    for (const event of events) {
      if (!revealedEvents.has(event.id)) revealObserver?.observe(event);
    }
  }

  function openLinkedEvent() {
    const fragment = location.hash.slice(1);
    const id = eventLinks.get(fragment);
    if (!id) return false;
    renderTimeline(id);
    const event = document.getElementById(fragment);
    event.querySelector(".compare-event-title").focus({ preventScroll: true });
    event.scrollIntoView({ block: "start" });
    return true;
  }

  const profiles = profileIds.map(renderProfile);
  const phone = matchMedia("(max-width: 540px)");
  function moveContents() {
    for (const { profile, toc, socials } of profiles) {
      profile.insertBefore(toc, phone.matches ? socials : null);
    }
  }
  moveContents();
  phone.addEventListener("change", moveContents);

  const header = document.querySelector(".site-header");
  function measureHeader() {
    document.documentElement.style.setProperty("--compare-header-height", `${header.offsetHeight}px`);
  }
  measureHeader();
  new ResizeObserver(measureHeader).observe(header);

  if (!openLinkedEvent()) renderTimeline("ekaterina-morgunova");
  window.addEventListener("hashchange", openLinkedEvent);
  profileGrid.addEventListener("click", event => {
    const anchor = event.target.closest(".compare-toc a");
    if (!anchor || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (anchor.hash !== location.hash) history.pushState(history.state, "", anchor.hash);
    openLinkedEvent();
  });
})();
