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
const project = document.querySelector("#catalog-project");
const empty = document.querySelector(".catalog-empty");
const count = document.querySelector("#catalog-count");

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
  if (src) {
    const image = element("img", undefined, "catalog-photo");
    Object.assign(image, { src, width, height, alt: "", decoding: "async", loading: index < 6 ? "eager" : "lazy" });
    image.addEventListener("error", () => image.replaceWith(fallbackImage()), { once: true });
    card.append(image);
  } else card.append(fallbackImage());
  const caption = element("div", undefined, "catalog-caption");
  caption.append(element("h2", title));
  if (subtitle) caption.append(element("p", subtitle));
  card.append(caption);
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
    const visible = (!project.value || record.project === project.value) && words.every(word => names.includes(word));
    grid.children[index].hidden = !visible;
    if (visible) matches++;
  }
  empty.hidden = matches !== 0;
  count.textContent = "Найдено: " + matches;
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
  for (const [value, name] of Object.entries(data.projects)) {
    const option = element("option", name);
    option.value = value;
    project.append(option);
  }
  project.hidden = false;
  document.querySelector("#catalog-project-label").hidden = false;
}
grid.append(...catalog.map(renderCard));
search.addEventListener("input", filterCards);
project.addEventListener("change", filterCards);
empty.querySelector("button").addEventListener("click", () => {
  search.value = "";
  project.value = "";
  filterCards();
  search.focus();
});
