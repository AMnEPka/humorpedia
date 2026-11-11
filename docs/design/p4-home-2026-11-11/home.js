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

const voteForm = document.querySelector("#vote");
const voteResult = document.querySelector("#vote-result");
const pollDialog = document.querySelector("#poll-dialog");
document.querySelector("#open-poll").addEventListener("click", () => pollDialog.showModal());
const sampleVotes = [["КВН", 54], ["Стендап", 28], ["Комедийные шоу", 18]];
voteForm.addEventListener("submit", event => {
  event.preventDefault();
  const answer = new FormData(voteForm).get("answer");
  if (!answer) return;
  const note = document.createElement("p");
  note.className = "meta";
  note.textContent = "Пример результата после голосования";
  voteResult.append(note);
  for (const [label, percent] of sampleVotes) {
    const row = document.createElement("div");
    row.className = label === answer ? "result-row chosen" : "result-row";
    const name = document.createElement("span");
    name.textContent = label === answer ? label + " · ваш ответ" : label;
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
  voteForm.hidden = true;
  voteResult.hidden = false;
  voteResult.tabIndex = -1;
  voteResult.focus();
});

const archive = document.querySelector("#poll-archive");
document.querySelector(".poll-index").addEventListener("click", event => {
  event.preventDefault();
  archive.showModal();
});
