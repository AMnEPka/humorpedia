const root = document.documentElement;
const themeButton = document.querySelector("#theme");
const themeQuery = new URLSearchParams(location.search).get("theme");
const systemTheme = matchMedia("(prefers-color-scheme: dark)");

function setTheme(theme) {
  root.dataset.theme = theme;
  const label = theme === "dark" ? "Включить светлую тему" : "Включить тёмную тему";
  themeButton.setAttribute("aria-label", label);
  themeButton.title = label;
}

let savedTheme;
try { savedTheme = localStorage.getItem("humorpedia-home-specimen-theme"); } catch {}
setTheme([themeQuery, savedTheme].find(theme => theme === "light" || theme === "dark") ?? (systemTheme.matches ? "dark" : "light"));

themeButton.addEventListener("click", () => {
  const next = root.dataset.theme === "dark" ? "light" : "dark";
  setTheme(next);
  try { localStorage.setItem("humorpedia-home-specimen-theme", next); } catch {}
});

const searchForm = document.querySelector(".search");
const searchInput = document.querySelector("#query");
const searchExample = document.querySelector(".search-example");
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const exampleGroups = [
  ["Карим Курмангалиев", "Екатерина Моргунова", "Дмитрий Пермяков"],
  ["Регион-13", "ЛУНа", "Городъ Пятигорскъ"],
  ["Открытый микрофон", "Чувство юмора", "Теория"],
];
const exampleDelay = 3600;
let exampleGroup = Math.floor(Math.random() * exampleGroups.length);
let exampleTimer;

function canShowSearchExample() {
  return !document.hidden && !reducedMotion.matches && !searchForm.matches(":focus-within") && !searchInput.value;
}

function rotateSearchExample() {
  if (!canShowSearchExample()) {
    resetSearchExample();
    return;
  }

  const examples = exampleGroups[exampleGroup];
  const example = examples[Math.floor(Math.random() * examples.length)];
  exampleGroup = (exampleGroup + 1) % exampleGroups.length;
  const outgoing = document.createElement("span");
  const incoming = document.createElement("span");
  outgoing.textContent = searchExample.lastElementChild?.textContent ?? searchInput.placeholder;
  incoming.textContent = `Например, ${example}`;
  searchExample.replaceChildren(outgoing, incoming);
  searchExample.hidden = false;
  exampleTimer = setTimeout(rotateSearchExample, exampleDelay);
}

function resetSearchExample() {
  clearTimeout(exampleTimer);
  searchExample.hidden = true;
  searchExample.replaceChildren();
  if (canShowSearchExample()) exampleTimer = setTimeout(rotateSearchExample, exampleDelay);
}

searchForm.addEventListener("focusin", resetSearchExample);
searchForm.addEventListener("focusout", () => queueMicrotask(resetSearchExample));
searchInput.addEventListener("input", resetSearchExample);
document.addEventListener("visibilitychange", resetSearchExample);
reducedMotion.addEventListener("change", resetSearchExample);
resetSearchExample();

const editorial = document.querySelector(".editorial");
const articleGrid = editorial.querySelector(".article-grid");
const newsList = editorial.querySelector(".news-list");
const newsRows = [...newsList.children];
const desktopColumns = matchMedia("(min-width: 681px)");
const minimumNews = 10;
const maximumNews = 12;

function showNews(count) {
  newsRows.forEach((row, index) => { row.hidden = index >= count; });
}

function fitNews() {
  if (!desktopColumns.matches) {
    showNews(minimumNews);
    return;
  }

  editorial.classList.add("is-measuring");
  showNews(maximumNews);
  const listBorders = getComputedStyle(newsList);
  const available = articleGrid.getBoundingClientRect().bottom - newsList.getBoundingClientRect().top
    - parseFloat(listBorders.borderTopWidth) - parseFloat(listBorders.borderBottomWidth);
  let used = 0;
  let count = 0;
  for (const row of newsRows.slice(0, maximumNews)) {
    used += row.getBoundingClientRect().height;
    if (used > available + 0.5) break;
    count += 1;
  }
  showNews(Math.max(minimumNews, count));
  editorial.classList.remove("is-measuring");
}

let fitFrame = 0;
function scheduleNewsFit() {
  if (fitFrame) return;
  fitFrame = requestAnimationFrame(() => {
    fitFrame = 0;
    fitNews();
  });
}

fitNews();
document.fonts.ready.then(scheduleNewsFit);
desktopColumns.addEventListener("change", scheduleNewsFit);
new ResizeObserver(scheduleNewsFit).observe(articleGrid);

const disclosures = [...document.querySelectorAll("details")];
document.addEventListener("click", event => {
  for (const disclosure of disclosures) {
    if (disclosure.open && !disclosure.contains(event.target)) disclosure.open = false;
  }
});
document.addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  for (const disclosure of disclosures) {
    if (!disclosure.open) continue;
    disclosure.open = false;
    disclosure.querySelector("summary").focus();
  }
});

const voteChoices = document.querySelector("#vote");
const voteResult = document.querySelector("#vote-result");
const voteUndo = document.querySelector("#vote-undo");
const sampleVotes = [["КВН", 42], ["Стендап", 24], ["Комедийные шоу", 16], ["Импровизация", 10], ["Юмор в сети", 8]];
const totalWithVote = sampleVotes.reduce((sum, [, votes]) => sum + votes, 1);
let selectedChoice;

voteChoices.addEventListener("click", event => {
  const choice = event.target.closest(".poll-choice");
  if (!choice) return;
  selectedChoice = choice;
  const note = document.createElement("p");
  note.className = "meta";
  note.textContent = "Результаты";
  voteResult.replaceChildren(note);
  for (const [label, votes] of sampleVotes) {
    const chosen = label === choice.value;
    const percent = Math.round((votes + Number(chosen)) / totalWithVote * 100);
    const row = document.createElement("div");
    row.className = chosen ? "result-row chosen" : "result-row";
    const name = document.createElement("span");
    name.textContent = chosen ? label + " · ваш ответ" : label;
    const score = document.createElement("span");
    score.textContent = percent + "%";
    const track = document.createElement("span");
    track.className = "result-track";
    track.setAttribute("aria-hidden", "true");
    const fill = document.createElement("span");
    fill.className = "result-fill";
    fill.style.width = percent + "%";
    track.append(fill);
    row.append(name, score, track);
    voteResult.append(row);
  }
  voteChoices.hidden = true;
  voteResult.hidden = false;
  voteUndo.hidden = false;
  voteUndo.focus();
});

voteUndo.addEventListener("click", () => {
  voteChoices.hidden = false;
  voteResult.hidden = true;
  voteResult.replaceChildren();
  voteUndo.hidden = true;
  selectedChoice?.focus();
  selectedChoice = undefined;
});
