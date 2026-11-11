import { showPages } from "./show-data.js";

const query = new URLSearchParams(location.search);
const archiveId = "ubojnaya-liga";
const requested = query.get("show");
const showId = requested === archiveId || Object.hasOwn(showPages, requested) ? requested : "zvezdy-ntv";
const show = showId === archiveId ? (await import("./archive-data.js")).archiveShow : showPages[showId];
const content = document.querySelector("#show-content");
const toc = document.querySelector(".person-toc");
const site = "https://humorpedia.ru";
const seasonPreviews = new Map([
  [site + "/zvezdy-ntv/season2.html", "../p4-season-2026-11-11/?season=zvezdy-2"],
  [site + "/improv-teams/season4.html", "../p4-season-2026-11-11/?season=improv-teams-4"],
]);

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function link(label, href, className) {
  const node = element("a", label, className);
  node.href = href;
  return node;
}

function renderProfile() {
  document.title = `${show.title} · Humorpedia`;
  document.querySelector("#show-title").textContent = show.title;
  const trail = document.querySelector(".breadcrumbs ol");
  for (const [label, href] of [["Главная", "../p4-home-2026-11-11/"], ["Шоу", `${site}/show/`]]) {
    const item = element("li");
    const divider = element("span", "›", "breadcrumb-separator");
    divider.setAttribute("aria-hidden", "true");
    item.append(link(label, href), divider);
    trail.append(item);
  }
  const current = element("li", show.title);
  current.setAttribute("aria-current", "page");
  trail.append(current);

  const cover = document.querySelector(".person-cover");
  const image = element("img");
  Object.assign(image, show.cover);
  if (show.cover.width < show.cover.height * .9) cover.dataset.orientation = "portrait";
  cover.append(image);
  cover.hidden = false;
  image.addEventListener("error", () => { cover.hidden = true; }, { once: true });

  const facts = document.querySelector(".team-facts");
  for (const [label, value] of show.facts) {
    const row = element("div", undefined, "team-fact");
    row.append(element("dt", label), element("dd", value));
    facts.append(row);
  }
  facts.closest("section").hidden = !show.facts.length;

  if (show.website) {
    const website = link("Смотреть шоу", show.website, "text-link show-website");
    facts.closest("section").after(website);
  }

  window.personPreview.renderRatingSummary(document.querySelector(".person-rating-summary"), show.rating);
  window.personPreview.renderRatingChoices(document.querySelector(".person-scores"), document.querySelector(".person-rating-status"));
}

function renderTags() {
  const tags = document.querySelector(".team-tags");
  for (const [index, label] of show.tags.entries()) {
    const item = element("li", undefined, index >= 3 ? "extra-tag" : undefined);
    const tagLink = link(undefined, `${site}/tags/${encodeURIComponent(label)}`, "tag-control");
    tagLink.append(element("span", label));
    item.append(tagLink);
    tags.append(item);
  }
  const extra = show.tags.length - 3;
  if (extra <= 0) return;

  const item = element("li", undefined, "tag-toggle");
  const toggle = element("button", undefined, "tag-control");
  toggle.type = "button";
  const label = element("span");
  toggle.append(label);
  item.append(toggle);
  tags.insertBefore(item, tags.children[3]);
  function setExpanded(expanded) {
    tags.classList.toggle("is-expanded", expanded);
    toggle.setAttribute("aria-expanded", expanded);
    toggle.setAttribute("aria-label", expanded ? "Свернуть список тегов" : `Показать остальные теги (${extra})`);
    label.textContent = expanded ? "Свернуть" : `… +${extra}`;
  }
  setExpanded(false);
  toggle.addEventListener("click", () => setExpanded(toggle.getAttribute("aria-expanded") !== "true"));
}

function scrollableTable(table, label) {
  table.classList.add("team-results", "team-show-table");
  const region = element("div", undefined, "team-games-scroll");
  region.setAttribute("role", "region");
  region.setAttribute("aria-label", label);
  return region;
}

function renderHtml(markup, title) {
  const container = element("div", undefined, "show-prose");
  // The local snapshot was reduced to content markup and safe links before export.
  container.innerHTML = markup;
  for (const anchor of container.querySelectorAll("a[href]")) {
    const preview = seasonPreviews.get(anchor.href);
    if (preview) anchor.href = preview;
  }
  const tables = [...container.querySelectorAll("table")];
  for (const table of tables) {
    let label = title;
    if (tables.length > 1) {
      label = `Выпуск ${table.rows[0].cells[1].textContent.trim()}`;
      table.classList.add("show-episode-table");
    }
    const region = scrollableTable(table, label);
    table.replaceWith(region);
    region.append(table);
  }
  return container;
}

function renderSeasons(seasons) {
  const list = element("ul", undefined, "show-seasons");
  for (const { title, href, winner, note } of seasons) {
    const item = element("li");
    const target = link(undefined, seasonPreviews.get(href) ?? href, "show-season-link");
    target.append(element("span", title, "show-season-title"));
    if (winner) target.append(element("span", `Победители — ${winner}`, "show-season-winner"));
    if (note) target.append(element("span", note, "show-season-winner"));
    item.append(target);
    list.append(item);
  }
  return list;
}

function renderParticipants(participants) {
  const list = element("ul", undefined, "show-participants");
  for (const { name, href, photo, facts } of participants) {
    const item = element("li");
    if (photo) {
      const image = element("img");
      Object.assign(image, { src: photo, alt: "", width: 42, height: 42, loading: "lazy" });
      item.append(image);
    }
    const profile = element("div");
    profile.append(href ? link(name, href) : element("span", name));
    const stats = element("dl");
    for (const [label, value] of facts) {
      const row = element("div");
      row.append(element("dt", label), element("dd", value));
      stats.append(row);
    }
    profile.append(stats);
    item.append(profile);
    list.append(item);
  }
  return list;
}

function renderStatistics({ description, headers, rows }, title) {
  const result = document.createDocumentFragment();
  result.append(element("p", description, "show-table-note"));
  const table = element("table");
  const region = scrollableTable(table, title);
  const header = table.createTHead().insertRow();
  const body = table.createTBody();
  const columns = [];
  let sortedColumn = -1;
  let direction = -1;
  const compareText = new Intl.Collator("ru", { numeric: true });
  const numeric = value => /^-?\d+$/.test(value) ? Number(value) : null;
  const rendered = rows.map(values => {
    const row = body.insertRow();
    for (const value of values) {
      const cell = row.insertCell();
      if (value?.html) {
        cell.innerHTML = value.html;
        continue;
      }
      const number = numeric(value);
      cell.textContent = number !== null && Math.abs(number) >= 10000 ? number.toLocaleString("ru-RU") : value;
    }
    return { row, values: values.map(value => value?.label ?? value) };
  });

  for (const [index, label] of headers.entries()) {
    const cell = element("th");
    cell.scope = "col";
    const button = element("button", label, "show-sort");
    button.type = "button";
    button.setAttribute("aria-label", label);
    cell.append(button);
    header.append(cell);
    columns.push(cell);
    button.addEventListener("click", () => {
      direction = sortedColumn === index ? -direction : -1;
      sortedColumn = index;
      for (const column of columns) column.removeAttribute("aria-sort");
      cell.setAttribute("aria-sort", direction > 0 ? "ascending" : "descending");
      const ordered = [...rendered].sort((a, b) => {
        const first = numeric(a.values[index]);
        const second = numeric(b.values[index]);
        const difference = first !== null && second !== null ? first - second : compareText.compare(a.values[index], b.values[index]);
        return difference * direction;
      });
      body.append(...ordered.map(item => item.row));
    });
  }
  region.append(table);
  result.append(region);
  return result;
}

function renderSections() {
  if (show.intro) content.append(renderHtml(show.intro, show.title));
  const sections = [...show.sections];
  if (show.seasons) sections.unshift({ id: "seasons", title: show.seasonsTitle ?? "Сезоны шоу", seasons: show.seasons });
  const tocList = toc.querySelector("ul");
  for (const { id, title, html, seasons, participants, disclosures, link: related } of sections) {
    const section = element("section");
    section.id = id;
    const heading = element("h2", title);
    heading.id = `${id}-title`;
    heading.tabIndex = -1;
    section.setAttribute("aria-labelledby", heading.id);
    section.append(heading);
    if (seasons) section.append(renderSeasons(seasons));
    if (participants) section.append(renderParticipants(participants));
    if (html) section.append(renderHtml(html, title));
    if (related) section.append(link(related.label, related.href, "text-link show-related"));
    for (const group of disclosures ?? []) {
      const details = element("details", undefined, "show-disclosure");
      details.append(element("summary", group.title));
      details.append(group.table ? renderStatistics(group.table, group.title) : renderHtml(group.html, group.title));
      section.append(details);
    }
    content.append(section);
    const item = element("li");
    item.append(link(title, `#${id}`));
    tocList.append(item);
  }
  toc.hidden = !tocList.childElementCount;
  for (const { marker, text } of show.notices ?? []) {
    const notice = element("p", `${marker} — ${text}.`, "show-notice");
    notice.setAttribute("role", "note");
    content.append(notice);
  }
}

function renderExamples() {
  const footer = document.querySelector(".team-examples");
  footer.append(element("span", "Макеты шоу"));
  const examples = Object.entries({ ...showPages, [archiveId]: { title: "Убойная лига" } });
  const targets = [];
  for (const [id, { title }] of examples) {
    const anchor = link(title, `?show=${id}`, "text-link");
    if (id === showId) anchor.setAttribute("aria-current", "page");
    footer.append(anchor);
    targets.push([id, anchor]);
  }
  if (!query.has("theme")) return;
  function syncTheme() {
    const theme = document.documentElement.dataset.theme;
    for (const [id, anchor] of targets) anchor.href = `?show=${id}&theme=${theme}`;
  }
  syncTheme();
  document.querySelector("#theme").addEventListener("click", syncTheme);
}

function setupShare() {
  const button = document.querySelector(".team-share");
  const status = document.querySelector(".share-status");
  button.addEventListener("click", async () => {
    status.textContent = "";
    if (navigator.share) {
      try {
        await navigator.share({ title: show.title, url: show.href });
        return;
      } catch (error) {
        if (error.name === "AbortError") return;
      }
    }
    try {
      await navigator.clipboard.writeText(show.href);
      status.textContent = "Ссылка скопирована";
    } catch {
      window.prompt("Скопируйте ссылку на страницу шоу", show.href);
    }
  });
}

renderProfile();
renderTags();
renderSections();
renderExamples();
setupShare();
window.setupProfileNavigation(content, toc);
