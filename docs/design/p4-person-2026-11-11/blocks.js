(() => {
  // Shapes reused from the public PersonSocialLinks component.
  const socialIcons = new Map([
    ["ВКонтакте", ["vk", "M12.785 16.241s.288-.032.436-.194c.136-.148.132-.427.132-.427s-.02-1.304.587-1.496c.596-.19 1.365 1.26 2.18 1.817.616.422 1.084.33 1.084.33l2.177-.03s1.137-.07.598-.964c-.044-.073-.314-.661-1.618-1.869-1.366-1.264-1.183-1.06.462-3.246.998-1.328 1.398-2.139 1.273-2.485-.12-.33-.856-.243-.856-.243l-2.453.015s-.182-.025-.317.056c-.132.078-.217.26-.217.26s-.39 1.04-.91 1.924c-1.097 1.867-1.536 1.966-1.716 1.85-.42-.271-.315-1.087-.315-1.666 0-1.812.275-2.568-.533-2.764-.27-.065-.467-.108-1.154-.115-.882-.009-1.628.003-2.05.209-.28.138-.497.443-.365.46.163.022.532.099.728.365.253.343.244 1.114.244 1.114s.145 2.132-.34 2.397c-.333.181-.788-.189-1.767-1.884-.502-.867-.88-1.826-.88-1.826s-.073-.179-.203-.275c-.158-.118-.378-.155-.378-.155l-2.334.015s-.35.01-.478.162c-.115.136-.009.417-.009.417s1.838 4.302 3.92 6.47c1.907 1.987 4.073 1.857 4.073 1.857l.988-.001z"]],
    ["Telegram", ["telegram", "M11.944 0A12 12 0 0 0 0 12a12 12 0 0 0 12 12 12 12 0 0 0 12-12A12 12 0 0 0 12 0a12 12 0 0 0-.056 0zm4.962 7.224c.1-.002.321.023.465.14a.506.506 0 0 1 .171.325c.016.093.036.306.02.472-.18 1.898-.962 6.502-1.36 8.627-.168.9-.499 1.201-.82 1.23-.696.065-1.225-.46-1.9-.902-1.056-.693-1.653-1.124-2.678-1.8-1.185-.78-.417-1.21.258-1.91.177-.184 3.247-2.977 3.307-3.23.007-.032.014-.15-.056-.212s-.174-.041-.249-.024c-.106.024-1.793 1.14-5.061 3.345-.48.33-.913.49-1.302.48-.428-.008-1.252-.241-1.865-.44-.752-.245-1.349-.374-1.297-.789.027-.216.325-.437.893-.663 3.498-1.524 5.83-2.529 6.998-3.014 3.332-1.386 4.025-1.627 4.476-1.635z"]],
    ["Instagram", ["instagram", "M12 2.163c3.204 0 3.584.012 4.85.07 3.252.148 4.771 1.691 4.919 4.919.058 1.265.069 1.645.069 4.849 0 3.205-.012 3.584-.069 4.849-.149 3.225-1.664 4.771-4.919 4.919-1.266.058-1.644.07-4.85.07-3.204 0-3.584-.012-4.849-.07-3.26-.149-4.771-1.699-4.919-4.92-.058-1.265-.07-1.644-.07-4.849 0-3.204.013-3.583.07-4.849.149-3.227 1.664-4.771 4.919-4.919 1.266-.057 1.645-.069 4.849-.069zm0-2.163c-3.259 0-3.667.014-4.947.072-4.358.2-6.78 2.618-6.98 6.98-.059 1.281-.073 1.689-.073 4.948 0 3.259.014 3.668.072 4.948.2 4.358 2.618 6.78 6.98 6.98 1.281.058 1.689.072 4.948.072 3.259 0 3.668-.014 4.948-.072 4.354-.2 6.782-2.618 6.979-6.98.059-1.28.073-1.689.073-4.948 0-3.259-.014-3.667-.072-4.947-.196-4.354-2.617-6.78-6.979-6.98-1.281-.059-1.69-.073-4.949-.073zm0 5.838c-3.403 0-6.162 2.759-6.162 6.162s2.759 6.163 6.162 6.163 6.162-2.759 6.162-6.163c0-3.403-2.759-6.162-6.162-6.162zm0 10.162c-2.209 0-4-1.79-4-4 0-2.209 1.791-4 4-4s4 1.791 4 4c0 2.21-1.791 4-4 4zm6.406-11.845c-.796 0-1.441.645-1.441 1.44s.645 1.44 1.441 1.44c.795 0 1.439-.645 1.439-1.44s-.644-1.44-1.439-1.44z"]],
    ["YouTube", ["youtube", "M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z"]],
  ]);
  const svgNamespace = "http://www.w3.org/2000/svg";

  function createLink(label, href) {
    const link = document.createElement("a");
    link.href = href;
    link.textContent = label;
    return link;
  }

  function createSocialLink(label, href) {
    const link = createLink(label, href);
    const iconData = socialIcons.get(label);
    if (!iconData) return link;

    const [service, shape] = iconData;
    const icon = document.createElementNS(svgNamespace, "svg");
    const path = document.createElementNS(svgNamespace, "path");
    icon.setAttribute("viewBox", "0 0 24 24");
    icon.setAttribute("aria-hidden", "true");
    icon.setAttribute("focusable", "false");
    path.setAttribute("d", shape);
    icon.append(path);
    link.className = "profile-social-link";
    link.setAttribute("aria-label", label);
    link.title = label;
    link.dataset.service = service;
    link.replaceChildren(icon);
    return link;
  }

  function appendInline(element, content) {
    const parts = Array.isArray(content) ? content : [content];
    for (const part of parts) {
      element.append(typeof part === "string" ? part : createLink(part.label, part.href));
    }
    return element;
  }

  function renderContent(blocks) {
    return blocks.map(block => {
      if (block.type === "image") {
        const image = document.createElement("img");
        image.className = "profile-rich-image";
        Object.assign(image, {
          loading: "lazy", decoding: "async", alt: block.alt,
          width: block.width, height: block.height, src: block.src,
        });
        return image;
      }
      if (block.type === "list") {
        const list = document.createElement(block.ordered ? "ol" : "ul");
        list.className = "profile-rich-list";
        for (const item of block.items) list.append(appendInline(document.createElement("li"), item));
        return list;
      }
      return appendInline(document.createElement("p"), block);
    });
  }

  function revealTimeline(section) {
    if (!section || !("IntersectionObserver" in window)) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      observer.disconnect();
      section.classList.add("profile-timeline-entered");
    }, { rootMargin: "0px 0px -24px 0px" });
    observer.observe(section);
  }

  function renderRatingSummary(summary, rating) {
    const { average, count = 0 } = rating ?? {};
    if (count > 0 && Number.isFinite(average)) {
      const score = new Intl.NumberFormat("ru", { maximumFractionDigits: 2 }).format(average);
      const voteLabels = { one: "голос", few: "голоса", many: "голосов", other: "голоса" };
      const voteLabel = voteLabels[new Intl.PluralRules("ru").select(count)];
      const value = document.createElement("strong");
      value.textContent = `${score} из 10`;
      summary.replaceChildren(value, ` · ${count} ${voteLabel}`);
    } else {
      summary.textContent = "Пока нет оценок";
    }
    summary.hidden = false;
  }

  function renderRatingChoices(scores, status) {
    for (let score = 1; score <= 10; score++) {
      const button = document.createElement("button");
      const art = document.createElement("span");
      const number = document.createElement("span");
      button.className = "person-score";
      button.type = "button";
      button.setAttribute("aria-label", `Оценить на ${score} из 10`);
      button.setAttribute("aria-pressed", "false");
      art.className = "score-art";
      art.dataset.score = score;
      art.setAttribute("aria-hidden", "true");
      number.className = "profile-score-number";
      number.textContent = score;
      number.setAttribute("aria-hidden", "true");
      button.append(art, number);
      scores.append(button);
    }
    scores.addEventListener("click", event => {
      const choice = event.target.closest(".person-score");
      if (!choice) return;
      const previous = scores.querySelector('[aria-pressed="true"]');
      if (choice === previous) return;
      previous?.setAttribute("aria-pressed", "false");
      choice.setAttribute("aria-pressed", "true");
      status.textContent = previous ? "Оценка изменена в макете" : "Оценка сохранена в макете";
    });
  }

  window.personPreview = { createSocialLink, renderContent, revealTimeline, renderRatingChoices, renderRatingSummary };
})();
