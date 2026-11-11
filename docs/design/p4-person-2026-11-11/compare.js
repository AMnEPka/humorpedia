(() => {
  const profileIds = ["karim-kurmangaliev", "ekaterina-morgunova", "dmitry-permyakov"];
  const timelines = new Map(profileIds.map(id => [id, personPages[id].sections.find(section => section.id === "timeline").events]));
  const template = document.querySelector("#compare-profile");
  const profileGrid = document.querySelector(".compare-profiles");
  const timeline = document.querySelector("#timeline");
  const timelinePerson = document.querySelector("#timeline-person");
  const allMarkers = document.querySelector("#timeline-all");
  const activeMarker = document.querySelector("#timeline-active");
  const eventLinks = new Map();
  const votes = { one: "голос", few: "голоса", many: "голосов", other: "голоса" };
  const voteRules = new Intl.PluralRules("ru");
  const scoreFormat = new Intl.NumberFormat("ru", { maximumFractionDigits: 2 });
  let personId = "ekaterina-morgunova";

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
      button.append(art);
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
      item.append(link(label, href));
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
      const anchor = link(title, `#${fragment}`);
      eventLinks.set(fragment, { id, index, anchor });
      item.append(anchor);
      tocList.append(item);
    }

    profileGrid.append(profile);
    return { profile, toc, socials };
  }

  function firstParagraph(paragraphs) {
    const paragraph = paragraphs?.[0];
    if (!paragraph) return null;
    if (typeof paragraph === "string") return element("p", paragraph);
    const node = element("p");
    for (const part of paragraph) node.append(typeof part === "string" ? part : link(part.label, part.href));
    return node;
  }

  function renderEvent(event, index, withFragment) {
    const item = element("li", undefined, "compare-event");
    item.dataset.eventIndex = String(index);
    if (withFragment) item.id = eventId(personId, index);

    const marker = element("span", undefined, "compare-event-marker");
    marker.setAttribute("aria-hidden", "true");
    const body = element("div", undefined, "compare-event-body");
    const button = element("button", undefined, "compare-event-button");
    button.type = "button";
    button.append(element("span", event.year, "compare-event-year"), element("span", event.title));
    button.addEventListener("click", () => {
      activateEvent(index);
      const fragment = `#${eventId(personId, index)}`;
      if (location.hash !== fragment) history.replaceState(history.state, "", fragment);
    });
    body.append(button);

    const paragraph = firstParagraph(event.paragraphs);
    if (paragraph) body.append(paragraph);
    item.append(marker, body);
    return item;
  }

  function activateEvent(index) {
    for (const item of timeline.querySelectorAll(".compare-event")) {
      const active = Number(item.dataset.eventIndex) === index;
      item.classList.toggle("is-active", active);
      setPressed(item.querySelector(".compare-event-button"), active);
    }
    for (const { anchor } of eventLinks.values()) anchor.removeAttribute("aria-current");
    eventLinks.get(eventId(personId, index)).anchor.setAttribute("aria-current", "location");
  }

  function renderTimeline(id, activeIndex) {
    personId = id;
    timelinePerson.textContent = personPages[id].shortLabel;
    const events = timelines.get(id);
    const start = Math.max(0, Math.min(activeIndex - 1, events.length - 3));
    const visibleEvents = events.slice(start, start + 3);
    allMarkers.replaceChildren(...visibleEvents.map((event, offset) => renderEvent(event, start + offset, true)));
    activeMarker.replaceChildren(...visibleEvents.map((event, offset) => renderEvent(event, start + offset, false)));
    activateEvent(activeIndex);
  }

  function openLinkedEvent() {
    const selected = eventLinks.get(location.hash.slice(1));
    if (!selected) return false;
    renderTimeline(selected.id, selected.index);
    timeline.focus({ preventScroll: true });
    timeline.scrollIntoView({ block: "start" });
    const button = document.getElementById(eventId(selected.id, selected.index)).querySelector(".compare-event-button");
    const { top, bottom } = button.getBoundingClientRect();
    if (bottom > window.innerHeight || top < header.getBoundingClientRect().bottom) {
      button.focus({ preventScroll: true });
      button.scrollIntoView({ block: "start" });
    }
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

  if (!openLinkedEvent()) renderTimeline(personId, 1);
  window.addEventListener("hashchange", openLinkedEvent);
  profileGrid.addEventListener("click", event => {
    const anchor = event.target.closest(".compare-toc a");
    if (!anchor || anchor.hash !== location.hash || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    openLinkedEvent();
  });
})();
