{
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
    const url = new URL(location.href);
    if (url.origin !== "null" && url.searchParams.has("theme")) {
      url.searchParams.set("theme", next);
      history.replaceState(history.state, "", url);
    }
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

  const disclosures = [...document.querySelectorAll(".site-header details")];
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
}
