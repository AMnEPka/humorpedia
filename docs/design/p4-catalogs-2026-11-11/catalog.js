import { data } from "./catalog-data.js";

const params = new URLSearchParams(location.search);
const requested = params.get("catalog");
const key = Object.hasOwn(data.catalogs, requested) ? requested : "people";
const labels = {
  people: { title: "Люди", search: "Поиск по имени", emptyPhoto: "Без фото" },
  teams: { title: "Команды", search: "Поиск по названию команды", emptyPhoto: "Без фото" },
  shows: { title: "Шоу", search: "Поиск по названию шоу", emptyPhoto: "Без постера" },
};
const catalog = data.catalogs[key];
const labelsForCatalog = labels[key];
const page = document.querySelector(".catalog-page");
const grid = document.querySelector(".catalog-grid");
const search = document.querySelector("#catalog-search");
const projects = document.querySelector(".catalog-projects");
const projectButtons = projects.querySelectorAll("button[data-project]");
const retroSelect = document.querySelector("#catalog-project");
const retroProjects = ["liga-gorodov", "igra", "improv-teams"];
const empty = document.querySelector(".catalog-empty");
const count = document.querySelector("#catalog-count");
let activeProject = key === "teams" ? "kvn" : "";

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function fallbackImage() {
  return element("span", labelsForCatalog.emptyPhoto, "catalog-no-photo");
}

function renderCard({ title, href, subtitle, src, width, height }, index) {
  const item = element("li");
  const card = element("a", undefined, "catalog-card");
  card.href = href;
  const media = element("div", undefined, "catalog-media");
  if (src) {
    const image = element("img", undefined, "catalog-photo");
    Object.assign(image, { src, width, height, alt: "", decoding: "async", loading: index < 6 ? "eager" : "lazy" });
    image.addEventListener("error", () => image.replaceWith(fallbackImage()), { once: true });
    media.append(image);
  } else media.append(fallbackImage());
  const caption = element("div", undefined, "catalog-caption");
  caption.append(element("h2", title));
  if (subtitle) caption.append(element("p", subtitle));
  card.append(media, caption);
  item.append(card);
  return item;
}

function searchable(text) {
  return text.toLocaleLowerCase("ru").replaceAll("ё", "е");
}

function filterCards() {
  const words = searchable(search.value.trim()).split(/\s+/).filter(Boolean);
  let matches = 0;
  for (const [index, record] of catalog.entries()) {
    const names = searchable([record.title, record.subtitle].filter(Boolean).join(" "));
    const visible = (!activeProject || record.project === activeProject) && words.every(word => names.includes(word));
    grid.children[index].hidden = !visible;
    if (visible) matches++;
  }
  empty.hidden = matches !== 0;
  count.textContent = "Найдено: " + matches;
}

function selectProject(slug) {
  activeProject = slug;
  for (const button of projectButtons) {
    button.setAttribute("aria-pressed", button.dataset.project === slug);
  }
  const isRetro = retroProjects.includes(slug);
  retroSelect.value = isRetro ? slug : "";
  retroSelect.toggleAttribute("data-active", isRetro);
  filterCards();
}

page.dataset.catalog = key;
document.title = labelsForCatalog.title + " · Humorpedia";
document.querySelector("#catalog-title").textContent = labelsForCatalog.title;
document.querySelector("#catalog-crumb").textContent = labelsForCatalog.title;
search.placeholder = labelsForCatalog.search;
document.querySelector("#catalog-search-label").textContent = labelsForCatalog.search;
for (const anchor of document.querySelectorAll('.site-header a[href="?catalog=' + key + '"]')) {
  anchor.setAttribute("aria-current", "page");
}
if (key === "teams") {
  for (const value of retroProjects) {
    const option = element("option", data.projects[value]);
    option.value = value;
    retroSelect.append(option);
  }
  projects.hidden = false;
  for (const button of projectButtons) {
    button.addEventListener("click", () => selectProject(button.dataset.project));
  }
  retroSelect.addEventListener("change", () => selectProject(retroSelect.value));
}
grid.append(...catalog.map(renderCard));
filterCards();
search.addEventListener("input", filterCards);
empty.querySelector("button").addEventListener("click", () => {
  search.value = "";
  if (key === "teams") selectProject("kvn");
  else filterCards();
  search.focus();
});
