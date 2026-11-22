/* Refresh incident history without navigating or reloading the browser tab.
   This works with the existing FastAPI HTML pages; no new routes or DB changes. */
(() => {
  "use strict";

  const isHistory = /^\/services\/[^/]+\/incidents\/?$/.test(location.pathname);
  const isDetail = /^\/services\/[^/]+\/?$/.test(location.pathname)
    && !!document.querySelector("main article.detail");
  if (!isHistory && !isDetail) return;

  const intervalMs = 2000;
  const main = document.querySelector("main");
  if (!main) return;

  function sectionByTitle(root, title) {
    return [...root.querySelectorAll("main section")].find(section =>
      section.querySelector("h2")?.textContent.trim() === title
    );
  }

  function refreshHistoryPage(incoming) {
    const nextMain = incoming.querySelector("main");
    if (!nextMain || !nextMain.querySelector('[aria-label="Filter incidents"]')) return;
    // Replace the history only when something changes (new item, reset, TTL, page).
    // The current filter and pagination are rendered by the same existing route.
    if (main.innerHTML !== nextMain.innerHTML) main.innerHTML = nextMain.innerHTML;
  }

  function refreshServiceDetails(incoming) {
    // Preserve article.detail: monitoring.js updates it independently and keeps
    // references to its DOM elements. Replace only the incident sections.
    for (const title of ["Right now", "Recent incidents"]) {
      const current = sectionByTitle(document, title);
      const updated = sectionByTitle(incoming, title);
      if (current && updated) {
        if (current.innerHTML !== updated.innerHTML) {
          current.innerHTML = updated.innerHTML;
        }
      } else if (current && !updated) {
        current.remove();
      } else if (!current && updated) {
        const anchor = title === "Right now"
          ? sectionByTitle(document, "Recent incidents")
          : main.querySelector("article.detail");
        if (anchor) {
          const newSection = document.importNode(updated, true);
          if (title === "Right now") anchor.before(newSection);
          else anchor.after(newSection);
        }
      }
    }
  }

  async function refresh() {
    // Do not hammer the server for hidden tabs.
    if (document.visibilityState !== "hidden") {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 5000);
      const url = location.href;
      try {
        const response = await fetch(url, {
          method: "GET",
          cache: "no-store",
          credentials: "same-origin",
          signal: controller.signal,
          headers: {Accept: "text/html"},
        });
        if (!response.ok) throw new Error("History temporarily unavailable");
        const next = new DOMParser().parseFromString(await response.text(), "text/html");
        if (url === location.href) {
          if (isHistory) refreshHistoryPage(next);
          else refreshServiceDetails(next);
        }
      } catch (error) {
        // Keep the last successful history visible. The next poll will retry.
        if (error.name !== "AbortError") console.debug("Incident refresh: retrying");
      } finally {
        clearTimeout(timeout);
      }
    }
    // Schedule after completion: overlapping HTTP requests cannot accumulate.
    setTimeout(refresh, intervalMs);
  }

  refresh();
})();
