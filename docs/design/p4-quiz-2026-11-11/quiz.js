import { quiz } from "./quiz-data.js";

const stage = document.querySelector("#quiz-stage");
const questionCount = quiz.questions.length;
const plural = new Intl.PluralRules("ru");
const answers = [];
let isExample = false;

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

function button(text, className) {
  const node = element("button", text, className);
  node.type = "button";
  return node;
}

function amount(value, labels) {
  return value + " " + labels[plural.select(value)];
}

function display(panel, heading, focus) {
  stage.replaceChildren(panel);
  if (focus) {
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
    stage.scrollIntoView({ block: "start" });
  }
}

function renderOptionContent(row, text) {
  const icon = element("span", "○", "quiz-option-icon");
  icon.setAttribute("aria-hidden", "true");
  row.append(icon, element("span", text));
}

function markOption(row, outcome, label) {
  row.dataset.outcome = outcome;
  row.firstElementChild.textContent = outcome === "correct" ? "✓" : "×";
  row.append(element("small", label));
}

function renderStart(focus = false) {
  const panel = element("section", undefined, "quiz-start");
  const intro = element("div", undefined, "quiz-intro");
  const title = element("h1", quiz.title);
  const tagline = element("p", quiz.description, "quiz-description");
  const facts = element("p", questionCount + " вопросов · один ответ на вопрос", "quiz-start-facts");
  const tags = element("ul", undefined, "team-tags quiz-tags");
  tags.setAttribute("aria-label", "Теги квиза");
  for (const tag of quiz.tags) {
    const item = element("li");
    const target = link(undefined, "https://humorpedia.ru/tags/" + encodeURIComponent(tag), "tag-control");
    target.append(element("span", tag));
    item.append(target);
    tags.append(item);
  }
  intro.append(tags, title, tagline, facts);

  const figure = element("figure", undefined, "quiz-cover");
  const cover = element("img");
  Object.assign(cover, quiz.cover);
  figure.append(cover);
  const start = button("Начать квиз", "quiz-button quiz-primary");
  const arrow = element("span", "→");
  arrow.setAttribute("aria-hidden", "true");
  start.append(arrow);
  start.addEventListener("click", () => renderQuestion(0, true));
  const actions = element("div", undefined, "quiz-start-actions");
  actions.append(start);
  panel.append(intro, figure, actions);
  display(panel, title, focus);
}

function renderQuestion(index, focus = false) {
  const question = quiz.questions[index];
  const last = index + 1 === questionCount;
  const panel = element("section", undefined, "quiz-panel quiz-question");
  const title = element("h1", quiz.title, "quiz-name");
  const progress = element("progress", undefined, "quiz-progress");
  progress.max = questionCount;
  progress.value = index + 1;
  progress.setAttribute("aria-label", "Вопрос " + (index + 1) + " из " + questionCount);

  const questionTitle = element("h2", question.text, "quiz-question-title");
  questionTitle.id = "question-title";
  const group = element("div", undefined, "quiz-options");
  group.setAttribute("role", "group");
  group.setAttribute("aria-labelledby", questionTitle.id);
  for (const [number, text] of question.options.entries()) {
    const option = button(undefined, "quiz-option quiz-answer");
    option.value = number;
    renderOptionContent(option, text);
    group.append(option);
  }

  const feedback = element("p", undefined, "quiz-explanation");
  feedback.setAttribute("role", "status");
  const next = button(last ? "Показать результат" : "Далее", "quiz-button quiz-primary");
  next.disabled = true;
  const actions = element("div", undefined, "quiz-question-actions");
  actions.append(next);
  group.addEventListener("click", event => {
    const choice = event.target.closest(".quiz-answer");
    if (!choice || answers[index] !== undefined) return;
    const selected = Number(choice.value);
    answers[index] = selected;
    const correct = selected === question.correct;
    markOption(group.children[question.correct], "correct", correct ? "Ваш ответ" : "Правильный ответ");
    if (!correct) markOption(choice, "wrong", "Ваш ответ");
    for (const option of group.children) option.disabled = true;
    feedback.dataset.outcome = correct ? "correct" : "wrong";
    feedback.append(element("strong", correct ? "Верно!" : "Неверно"));
    const explanation = correct ? question.success : question.error;
    if (explanation) feedback.append(element("span", explanation));
    next.disabled = false;
    next.focus({ preventScroll: true });
    next.scrollIntoView({ block: "nearest" });
  });
  next.addEventListener("click", () => {
    if (last) renderResults(true);
    else renderQuestion(index + 1, true);
  });
  const counter = element("p", "Вопрос " + (index + 1) + " из " + questionCount, "quiz-counter");
  counter.setAttribute("aria-hidden", "true");
  panel.append(title, counter, progress, questionTitle, group, feedback, actions);
  display(panel, questionTitle, focus);
}

function renderRing(score, percent) {
  const ring = element("div", undefined, "quiz-ring");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 120 120");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  for (const name of ["track", "value"]) {
    if (name === "value" && score === 0) continue;
    const circle = document.createElementNS(svg.namespaceURI, "circle");
    circle.setAttribute("class", "quiz-ring-" + name);
    circle.setAttribute("cx", "60");
    circle.setAttribute("cy", "60");
    circle.setAttribute("r", "53");
    if (name === "value") {
      circle.setAttribute("pathLength", "100");
      circle.setAttribute("stroke-dasharray", percent + " 100");
      circle.setAttribute("transform", "rotate(-90 60 60)");
    }
    svg.append(circle);
  }
  const numbers = element("div", undefined, "quiz-ring-numbers");
  numbers.append(element("strong", score), element("span", "из " + questionCount), element("span", Math.round(percent) + "%", "quiz-percent"));
  ring.append(svg, numbers);
  return ring;
}

function renderReview() {
  const review = element("section", undefined, "quiz-review");
  const title = element("h2", "Разбор ответов");
  title.id = "review-title";
  review.setAttribute("aria-labelledby", title.id);
  review.append(title);

  for (const [index, question] of quiz.questions.entries()) {
    const answer = answers[index];
    const correct = answer === question.correct;
    const detail = element("details", undefined, "quiz-review-item");
    detail.open = index === 0;
    const summary = element("summary");
    const text = element("span", undefined, "quiz-review-question");
    text.append(element("span", "Вопрос " + (index + 1), "quiz-review-number"), element("strong", question.text));
    const outcome = element("span", correct ? "✓ Верно" : "× Ошибка", "quiz-outcome");
    outcome.dataset.outcome = correct ? "correct" : "wrong";
    summary.append(text, outcome);

    const body = element("div", undefined, "quiz-review-detail");
    const options = element("ul", undefined, "quiz-options quiz-review-options");
    for (const [number, option] of question.options.entries()) {
      const row = element("li", undefined, "quiz-option");
      renderOptionContent(row, option);
      if (number === question.correct) {
        markOption(row, "correct", correct ? "Ваш ответ · верно" : "Правильный ответ");
      } else if (number === answer) {
        markOption(row, "wrong", "Ваш ответ · неверно");
      }
      options.append(row);
    }
    body.append(options);
    const explanation = correct ? question.success : question.error;
    if (explanation) {
      const note = element("p", explanation, "quiz-explanation");
      note.dataset.outcome = outcome.dataset.outcome;
      body.append(note);
    }
    detail.append(summary, body);
    review.append(detail);
  }
  return review;
}

async function shareResult(score, status) {
  const intro = isExample ? "Пример результата" : "Мой результат";
  const text = intro + " в квизе «" + quiz.title + "» на Humorpedia — " + score + " из " + questionCount + ".";
  status.textContent = "";
  if (navigator.share) {
    try {
      await navigator.share({ title: quiz.title, text, url: quiz.href });
      return;
    } catch (error) {
      if (error.name === "AbortError") return;
    }
  }
  const message = text + "\n" + quiz.href;
  try {
    await navigator.clipboard.writeText(message);
    status.textContent = "Результат и ссылка скопированы";
  } catch {
    window.prompt("Скопируйте результат и ссылку", message);
  }
}

function renderResults(focus = false) {
  const score = quiz.questions.filter((question, index) => question.correct === answers[index]).length;
  const percent = score / questionCount * 100;
  const errors = questionCount - score;
  const result = quiz.results.find(item => score >= item.min && score <= item.max);
  const panel = element("section", undefined, "quiz-panel quiz-results");
  const title = element("h1", "Результат квиза", "quiz-name");
  const caption = element("p", isExample ? quiz.title + " · пример прохождения" : quiz.title, "quiz-result-caption");
  const hero = element("div", undefined, "quiz-result-hero");
  const summary = element("div");
  const correctLabel = amount(score, { one:"верный ответ", few:"верных ответа", many:"верных ответов" });
  const errorLabel = amount(errors, { one:"ошибка", few:"ошибки", many:"ошибок" });
  summary.append(element("h2", result.title), element("p", correctLabel + " · " + errorLabel));
  hero.append(renderRing(score, percent), summary);

  const actions = element("div", undefined, "quiz-result-actions");
  const status = element("p", undefined, "quiz-share-status");
  status.setAttribute("role", "status");
  const share = button("Поделиться", "quiz-button quiz-secondary");
  share.addEventListener("click", () => shareResult(score, status));
  const next = link("Следующий квиз →", quiz.next.href, "quiz-button quiz-primary");
  next.setAttribute("aria-label", "Следующий квиз — " + quiz.next.title);
  const retry = button("Пройти ещё раз", "quiz-retry");
  retry.addEventListener("click", () => {
    answers.length = 0;
    isExample = false;
    const url = new URL(location.href);
    url.searchParams.delete("preview");
    history.replaceState(history.state, "", url);
    renderStart(true);
  });
  actions.append(share, next, retry);
  panel.append(title, caption, hero, actions, status, renderReview());
  display(panel, title, focus);
}

const preview = new URLSearchParams(location.search).get("preview");
if (preview === "result") {
  isExample = true;
  answers.push(...quiz.questions.map((q, i) => [0, 4, 9].includes(i) ? (q.correct + 1) % q.options.length : q.correct));
  renderResults();
} else if (preview === "question") renderQuestion(0);
else renderStart();
