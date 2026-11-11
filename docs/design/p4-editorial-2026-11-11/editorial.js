import { editorial } from "./editorial-data.js";

const params = new URLSearchParams(location.search);
const kind = params.get("page") === "news" ? "news" : "article";
const material = editorial[kind];
const isArticle = kind === "article";
const sectionTitle = isArticle ? "Статьи" : "Новости";
const sectionUrl = isArticle ? "https://humorpedia.ru/articles" : "https://humorpedia.ru/news";
const main = document.querySelector(".editorial-page");
const content = document.querySelector("#material-content");
const end = document.querySelector(".editorial-end");
const dateFormat = new Intl.DateTimeFormat("ru", { day: "numeric", month: "long", year: "numeric", timeZone: "Europe/Moscow" });

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function link(text, href, className) {
  const node = element("a", text, className);
  node.href = href;
  return node;
}

function dateTime(value) {
  const node = element("time", dateFormat.format(new Date(value)).replace(/\sг\.$/u, ""));
  node.dateTime = value;
  return node;
}

function renderNavigation() {
  const list = document.querySelector(".breadcrumbs ol");
  for (const [label, href] of [["Главная", "../p4-home-2026-11-11/"], [sectionTitle, sectionUrl]]) {
    const item = element("li");
    const divider = element("span", "›", "breadcrumb-separator");
    divider.setAttribute("aria-hidden", "true");
    item.append(link(label, href), divider);
    list.append(item);
  }
  const current = element("li", material.title);
  current.setAttribute("aria-current", "page");
  list.append(current);
  for (const item of document.querySelectorAll(".main-menu a, .header-menu a")) {
    if (item.href === sectionUrl) item.setAttribute("aria-current", "location");
  }
  document.querySelector('.team-examples a[href="?page=' + kind + '"]').setAttribute("aria-current", "page");
}

function renderTags() {
  const tags = document.querySelector(".team-tags");
  tags.hidden = material.tags.length === 0;
  for (const [index, label] of material.tags.entries()) {
    const item = element("li", undefined, index >= 3 ? "extra-tag" : undefined);
    if (index >= 7) item.classList.add("editorial-extra-tag");
    const anchor = link(undefined, "https://humorpedia.ru/tags/" + encodeURIComponent(label), "tag-control");
    anchor.append(element("span", label));
    item.append(anchor);
    tags.append(item);
  }
  if (material.tags.length <= 3) return;

  const item = element("li", undefined, "tag-toggle");
  const toggle = element("button", undefined, "tag-disclosure");
  toggle.type = "button";
  toggle.setAttribute("aria-expanded", "false");
  const label = element("span", "Все теги");
  toggle.append(label);
  item.append(toggle);
  tags.append(item);
  toggle.addEventListener("click", () => {
    const expanded = tags.classList.toggle("is-expanded");
    toggle.setAttribute("aria-expanded", expanded);
    label.textContent = expanded ? "Свернуть теги" : "Все теги";
  });
}

function renderMasthead() {
  document.title = material.title + " · Humorpedia";
  document.querySelector("#material-title").textContent = material.title;
  const meta = document.querySelector(".editorial-meta");
  meta.append(dateTime(material.date));
  if (material.author) meta.append(link(material.author.name, "#material-author"));

  const lead = document.querySelector(".editorial-lead");
  // Article lead was exported from the first source paragraph.
  if (isArticle) lead.innerHTML = material.lead;
  else lead.textContent = material.lead;

  if (!material.cover) return;
  const figure = document.querySelector(".editorial-cover");
  const cover = element("img");
  Object.assign(cover, material.cover);
  cover.fetchPriority = "high";
  figure.append(cover);
  figure.hidden = false;
  cover.addEventListener("error", () => { figure.hidden = true; }, { once: true });
}

function renderArticle() {
  const toc = document.querySelector(".editorial-toc");
  const tocList = toc.querySelector("ul");
  for (const { id, title, html } of material.sections) {
    const section = element(id ? "section" : "div");
    const prose = element("div", undefined, "editorial-copy");
    // The static snapshot export allows only prose, media and safe link markup.
    prose.innerHTML = html;
    if (id) {
      section.id = id;
      const heading = element("h2", title);
      heading.id = id + "-title";
      heading.tabIndex = -1;
      section.setAttribute("aria-labelledby", heading.id);
      section.append(heading);
      const item = element("li");
      item.append(link(title, "#" + id));
      tocList.append(item);
    }
    section.append(prose);
    content.append(section);
  }
  toc.hidden = tocList.childElementCount < 2;

  if (material.author) {
    const author = element("div", undefined, "editorial-author");
    author.id = "material-author";
    const name = element("div");
    name.append(element("span", "Автор", "editorial-author-role"), element("strong", material.author.name));
    author.append(name, link("Канал автора в Telegram", material.author.href, "text-link"));
    end.append(author);
  }
  const credit = element("p", undefined, "editorial-credit");
  credit.innerHTML = material.credit;
  end.append(credit);
  const note = element("p", undefined, "editorial-note");
  note.innerHTML = material.editorialNote;
  end.append(note);

  const rating = element("section", undefined, "person-actions editorial-rating");
  const title = element("h2", "Оценить статью");
  title.id = "material-rating-title";
  rating.setAttribute("aria-labelledby", title.id);
  const summary = element("p", undefined, "person-rating-summary");
  const scores = element("div", undefined, "person-scores");
  scores.setAttribute("role", "group");
  scores.setAttribute("aria-labelledby", title.id);
  const status = element("p", undefined, "person-rating-status");
  status.setAttribute("role", "status");
  rating.append(title, summary, scores, status);
  end.append(rating);
  window.personPreview.renderRatingSummary(summary, material.rating);
  window.personPreview.renderRatingChoices(scores, status);
  if (!toc.hidden) window.setupProfileNavigation(content, toc);
}

function renderNews() {
  const copy = element("div", undefined, "editorial-copy");
  copy.innerHTML = material.html;

  const results = element("section", undefined, "editorial-results");
  const title = element("h2", "Результаты финала");
  title.id = "results-title";
  results.setAttribute("aria-labelledby", title.id);
  const table = element("table", undefined, "team-results editorial-results-table");
  table.setAttribute("aria-labelledby", title.id);
  const header = table.createTHead().insertRow();
  for (const label of ["Место", "Команда", "Баллы"]) {
    const cell = element("th", label);
    cell.scope = "col";
    header.append(cell);
  }
  const body = table.createTBody();
  for (const [index, [name, score]] of material.results.entries()) {
    const row = body.insertRow();
    row.classList.toggle("is-winner", index === 0);
    row.insertCell().textContent = index + 1;
    const team = element("th", name);
    team.scope = "row";
    row.append(team);
    row.insertCell().textContent = score;
  }
  results.append(title, table);
  content.append(results, copy);
  end.append(element("p", "Источник — " + material.source, "editorial-credit"));

  const aside = document.querySelector(".editorial-news");
  const list = aside.querySelector("ul");
  for (const { title, date, href } of editorial.recent) {
    const item = element("li");
    const target = link(undefined, href);
    target.append(dateTime(date), element("span", title));
    item.append(target);
    list.append(item);
  }
  aside.hidden = false;
}

function renderRelated() {
  const list = document.querySelector(".editorial-related ul");
  const otherKind = isArticle ? "news" : "article";
  const entries = [
    { label: isArticle ? "Новость" : "Статья", title: editorial[otherKind].title, href: "?page=" + otherKind },
    { label: "Сезон", ...editorial.season },
  ];
  for (const { label, title, href } of entries) {
    const item = element("li");
    const target = link(undefined, href);
    const arrow = element("span", "→", "editorial-card-arrow");
    arrow.setAttribute("aria-hidden", "true");
    target.append(element("span", label, "editorial-card-label"), element("span", title, "editorial-card-title"), arrow);
    item.append(target);
    list.append(item);
  }
}

function setupShare() {
  const button = document.querySelector(".team-share");
  const status = document.querySelector(".share-status");
  button.addEventListener("click", async () => {
    status.textContent = "";
    if (navigator.share) {
      try {
        await navigator.share({ title: material.title, url: material.href });
        return;
      } catch (error) {
        if (error.name === "AbortError") return;
      }
    }
    try {
      await navigator.clipboard.writeText(material.href);
      status.textContent = "Ссылка скопирована";
    } catch {
      window.prompt("Скопируйте ссылку на материал", material.href);
    }
  });
}

main.dataset.kind = kind;
renderNavigation();
renderTags();
renderMasthead();
if (isArticle) renderArticle();
else renderNews();
renderRelated();
setupShare();
