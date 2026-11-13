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
  for (const [label, votes] of sampleVotes) {
    const chosen = label === choice.value;
    const percent = Math.round((votes + Number(chosen)) / totalWithVote * 100);
    const row = document.createElement("div");
    row.className = chosen ? "result-row chosen" : "result-row";
    const name = document.createElement("span");
    name.textContent = label;
    if (chosen) {
      const personal = document.createElement("span");
      personal.className = "visually-hidden";
      personal.textContent = " · ваш ответ";
      name.append(personal);
    }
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
  voteUndo.focus({ preventScroll: true });
});

voteUndo.addEventListener("click", () => {
  voteChoices.hidden = false;
  voteResult.hidden = true;
  voteResult.replaceChildren();
  voteUndo.hidden = true;
  selectedChoice?.focus({ preventScroll: true });
  selectedChoice = undefined;
});
