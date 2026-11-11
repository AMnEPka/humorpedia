import { seasonPages } from "./season-data.js";

const query = new URLSearchParams(location.search);
const requested = query.get("season");
const seasonId = Object.hasOwn(seasonPages, requested) ? requested : "zvezdy-2";
const season = seasonPages[seasonId];
const content = document.querySelector("#season-content");
const toc = document.querySelector(".person-toc");
const site = "https://humorpedia.ru";
const icons = window.tocIcons;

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
  document.title = season.title + " · Humorpedia";
  document.querySelector("#season-title").textContent = season.title;
  const trail = document.querySelector(".breadcrumbs ol");
  for (const [label, href] of [["Главная", "../p4-home-2026-11-11/"], ...season.parents]) {
    const item = element("li");
    const divider = element("span", "›", "breadcrumb-separator");
    divider.setAttribute("aria-hidden", "true");
    item.append(link(label, href), divider);
    trail.append(item);
  }
  const current = element("li", season.shortTitle);
  current.setAttribute("aria-current", "page");
  trail.append(current);

  if (season.cover) {
    const cover = document.querySelector(".person-cover");
    const image = element("img");
    Object.assign(image, season.cover);
    cover.append(image);
    cover.hidden = false;
    image.addEventListener("error", () => { cover.hidden = true; }, { once: true });
  }

  const facts = document.querySelector(".team-facts");
  for (const [label, value] of season.facts) {
    const row = element("div", undefined, "team-fact");
    row.append(element("dt", label), element("dd", value));
    facts.append(row);
  }
  facts.closest("section").hidden = !season.facts.length;
  window.personPreview.renderRatingSummary(document.querySelector(".person-rating-summary"), season.rating);
  window.personPreview.renderRatingChoices(document.querySelector(".person-scores"), document.querySelector(".person-rating-status"));
}

function renderTags() {
  const tags = document.querySelector(".team-tags");
  for (const [index, label] of season.tags.entries()) {
    const item = element("li", undefined, index >= 3 ? "extra-tag" : undefined);
    if (index >= 7) item.classList.add("season-extra-tag");
    const tagLink = link(undefined, site + "/tags/" + encodeURIComponent(label), "tag-control");
    tagLink.append(element("span", label));
    item.append(tagLink);
    tags.append(item);
  }
  if (season.tags.length <= 3) return;

  const item = element("li", undefined, "tag-toggle");
  const toggle = element("button", undefined, "tag-disclosure");
  toggle.type = "button";
  const label = element("span");
  toggle.append(label);
  item.append(toggle);
  tags.append(item);
  function setExpanded(expanded) {
    tags.classList.toggle("is-expanded", expanded);
    toggle.setAttribute("aria-expanded", expanded);
    label.textContent = expanded ? "Свернуть теги" : "Все теги";
  }
  setExpanded(false);
  toggle.addEventListener("click", () => setExpanded(toggle.getAttribute("aria-expanded") !== "true"));
}

function renderWinner() {
  const { title, names, result } = season.winner;
  const banner = element("div", undefined, "season-winner");
  const icon = element("span", undefined, "season-winner-icon");
  icon.innerHTML = icons.Trophy;
  const heading = element("h2", title, "season-winner-label");
  const champions = element("p", undefined, "season-winner-names");
  for (const [index, [name, href]] of names.entries()) {
    if (index) champions.append(" и ");
    champions.append(link(name, href));
  }
  const details = element("div");
  details.append(heading, champions, element("p", result, "season-winner-score"));
  banner.append(icon, details, link("К финалу ↓", "#final", "text-link season-final-link"));
  return banner;
}

function scrollableTable(table, label) {
  table.classList.add("team-results", "team-show-table");
  const region = element("div", undefined, "team-games-scroll");
  region.setAttribute("role", "region");
  region.setAttribute("aria-label", label);
  return region;
}

function tableHint() {
  const hint = element("p", "Прокрутить таблицу →", "season-table-hint");
  hint.setAttribute("aria-hidden", "true");
  return hint;
}

function renderHtml(markup, label) {
  const container = element("div", undefined, "season-prose");
  // This markup is limited to sanitized content from the checked-in snapshot.
  container.innerHTML = markup;
  for (const table of container.querySelectorAll("table")) {
    const region = scrollableTable(table, "Таблица — " + label);
    table.replaceWith(tableHint(), region);
    region.append(table);
  }
  return container;
}

function renderResultTable(game) {
  const table = element("table", undefined, "season-kvn-table");
  const head = table.createTHead().insertRow();
  for (const title of ["Место", "Команда", ...game.contests, "Итого"]) {
    const cell = element("th", title);
    cell.scope = "col";
    head.append(cell);
  }
  const body = table.createTBody();
  for (const result of game.results) {
    const row = body.insertRow();
    row.classList.toggle("is-winner", result.winner);
    row.insertCell().textContent = result.place ?? "—";
    const team = element("th");
    team.scope = "row";
    team.append(result.href ? link(result.name, result.href) : result.name);
    if (result.city) team.append(element("span", result.city, "season-team-city"));
    if (result.added) team.append(element("span", "Добор", "season-team-city"));
    row.append(team);
    for (const mark of [...result.marks, result.total]) row.insertCell().textContent = mark;
  }
  const region = scrollableTable(table, "Оценки — " + game.title);
  region.append(table);
  const result = document.createDocumentFragment();
  result.append(tableHint(), region);
  return result;
}

function renderGame(game, isFinal) {
  const disclosure = element("details", undefined, "season-game");
  disclosure.open = isFinal;
  const summary = element("summary");
  const match = element("span", undefined, "season-game-match");
  match.append(element("span", game.title, "season-game-title"));
  if (game.date) match.append(element("span", game.date, "season-game-date"));
  summary.append(match);
  if (game.score) {
    const result = element("span", undefined, "season-game-result");
    if (game.leader) result.append(element("span", game.leader, "season-game-leader"));
    result.append(element("strong", game.score, "season-game-score"));
    summary.append(result);
  }
  disclosure.append(summary);
  const details = element("div", undefined, "season-game-detail");
  if (game.jury) details.append(element("p", "Жюри — " + game.jury));
  if (game.html) details.append(renderHtml(game.html, game.title));
  if (game.results) details.append(renderResultTable(game));
  disclosure.append(details);
  return disclosure;
}

function renderSections() {
  content.append(renderWinner());
  const tocList = toc.querySelector("ul");
  const sectionIcons = {
    overview: icons.ListTree, teams: icons.UsersRound, jury: icons.UserRound,
    premiere: icons.Clapperboard, final: icons.Trophy, records: icons.Trophy,
  };
  for (const { id, title, date, html, games } of season.sections) {
    const section = element("section");
    section.id = id;
    const heading = element("h2", title);
    heading.id = id + "-title";
    heading.tabIndex = -1;
    section.setAttribute("aria-labelledby", heading.id);
    section.append(heading);
    if (date) section.append(element("p", date, "season-section-date"));
    if (html) section.append(renderHtml(html, title));
    for (const game of games ?? []) section.append(renderGame(game, id === "final"));
    content.append(section);

    const item = element("li");
    const anchor = link(undefined, "#" + id);
    anchor.innerHTML = sectionIcons[id] ?? icons.Clapperboard;
    anchor.append(element("span", title));
    item.append(anchor);
    tocList.append(item);
  }
  toc.hidden = false;
}

function renderExamples() {
  const footer = document.querySelector(".team-examples");
  footer.append(element("span", "Макеты сезонов"));
  for (const [id, { label }] of Object.entries(seasonPages)) {
    const anchor = link(label, "?season=" + id, "text-link");
    if (id === seasonId) anchor.setAttribute("aria-current", "page");
    footer.append(anchor);
  }
}

function setupShare() {
  const button = document.querySelector(".team-share");
  const status = document.querySelector(".share-status");
  button.addEventListener("click", async () => {
    status.textContent = "";
    if (navigator.share) {
      try {
        await navigator.share({ title: season.title, url: season.href });
        return;
      } catch (error) {
        if (error.name === "AbortError") return;
      }
    }
    try {
      await navigator.clipboard.writeText(season.href);
      status.textContent = "Ссылка скопирована";
    } catch {
      window.prompt("Скопируйте ссылку на страницу сезона", season.href);
    }
  });
}

renderProfile();
renderTags();
renderSections();
renderExamples();
setupShare();
window.setupProfileNavigation(content, toc);
