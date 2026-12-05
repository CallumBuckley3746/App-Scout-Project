(() => {
  "use strict";
  const statuses = ["up", "down", "degraded", "unknown"];
  const labels = {up: "Up", down: "Down", degraded: "Degraded", unknown: "Unknown"};
  const previous = new Map();
  const elements = new Map();
  document.querySelectorAll("a.card[href]").forEach(card => {
    const match = new URL(card.href).pathname.match(/^\/services\/([^/]+)\/?$/);
    if (match) elements.set(decodeURIComponent(match[1]), card);
  });
  const detail = document.querySelector("article.detail");
  const match = location.pathname.match(/^\/services\/([^/]+)\/?$/);
  if (detail && match) elements.set(decodeURIComponent(match[1]), detail);
  if (!elements.size) return;
  const notice = document.createElement("div");
  notice.id = "monitoring-notice";
  notice.setAttribute("role", "status");
  notice.setAttribute("aria-live", "polite");
  document.body.append(notice);
  const connection = document.createElement("p");
  connection.className = "monitoring-connection";
  connection.setAttribute("role", "status");
  document.querySelector("main").prepend(connection);
  let noticeTimer;
  const groupNames = {problems: "Problems right now", up: "Up", unknown: "Unknown"};
  const groups = new Map();
  let groupAnchor;
  if (location.pathname === "/") {
    document.querySelectorAll("main ul.grid").forEach(grid => {
      const heading = grid.previousElementSibling;
      const name = Object.keys(groupNames).find(key => heading?.textContent === groupNames[key]);
      if (name) {
        if (!groupAnchor) {
          groupAnchor = document.createComment("live status groups");
          heading.before(groupAnchor);
        }
        groups.set(name, {heading, grid});
      }
    });
  }
  function regroup() {
    if (!groupAnchor) return;
    elements.forEach(node => {
      const name = node.classList.contains("up") ? "up"
        : (node.classList.contains("down") || node.classList.contains("degraded"))
          ? "problems" : "unknown";
      if (!groups.has(name)) {
        const heading = document.createElement("h2");
        heading.textContent = groupNames[name];
        const grid = document.createElement("ul");
        grid.className = "grid";
        groups.set(name, {heading, grid});
      }
      const target = groups.get(name).grid;
      if (node.parentElement.parentElement !== target) target.append(node.parentElement);
    });
    let cursor = groupAnchor;
    Object.keys(groupNames).forEach(name => {
      const group = groups.get(name);
      if (!group) return;
      if (group.grid.children.length) {
        if (cursor.nextElementSibling !== group.heading) cursor.after(group.heading);
        cursor = group.heading;
        if (cursor.nextElementSibling !== group.grid) cursor.after(group.grid);
        cursor = group.grid;
      } else { group.heading.remove(); group.grid.remove(); }
    });
  }
  function notify(messages) {
    notice.textContent = messages.join(" · ");
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => { notice.textContent = ""; }, 6000);
  }
  function render(item) {
    const node = elements.get(item.slug);
    if (!node || !statuses.includes(item.status)) return;
    const signature = `${item.status}:${item.simulation}:${item.simulation_token || ""}`;
    const old = previous.get(item.slug);
    previous.set(item.slug, signature);
    node.classList.remove(...statuses);
    node.classList.add(item.status);
    node.querySelector(".pill").textContent = labels[item.status];
    node.title = item.reason;
    const when = node.querySelector(".when");
    if (when) when.textContent = item.last_checked_at
      ? `Last status check: ${new Date(item.last_checked_at).toLocaleString("en-GB")}`
      : "Global status not confirmed";
    if (node === detail) node.querySelectorAll(".facts > div").forEach(fact => {
      const title = fact.querySelector("dt")?.textContent;
      const value = title === "Last check" ? item.last_checked_at
        : title === "Status since" ? item.status_since : undefined;
      if (value !== undefined) fact.querySelector("dd").textContent = value
        ? new Date(value).toLocaleString("en-GB") : "—";
    });
    if (node === detail) {
      let source = node.querySelector(".monitoring-source");
      if (!source) {
        source = document.createElement("p");
        source.className = "monitoring-source";
        node.append(source);
      }
      source.replaceChildren(document.createTextNode(item.reason));
      if (item.source_url) {
        const link = document.createElement("a");
        link.href = item.source_url;
        link.textContent = "Official status source";
        link.rel = "noopener noreferrer";
        source.append(document.createTextNode(" · "), link);
      }
    }
    // Initial real data is a baseline; an active local override is announced immediately.
    if ((old !== undefined && old !== signature) || (old === undefined && item.simulation)) {
      return `${item.name}: ${labels[item.status]}`;
    }
  }
  async function poll() {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 4000);
    try {
      const query = new URLSearchParams();
      [...elements.keys()].slice(0, 200).forEach(slug => query.append("slug", slug));
      const response = await fetch(`/monitoring/snapshot?${query}`, {
        cache: "no-store", signal: controller.signal,
      });
      if (!response.ok) throw new Error("snapshot unavailable");
      const data = await response.json();
      if (!Array.isArray(data.services)) throw new Error("invalid snapshot");
      const messages = data.services.map(render).filter(Boolean);
      regroup();
      if (messages.length) notify(messages);
      connection.textContent = "";
      const counts = Object.fromEntries(statuses.map(status => [status, 0]));
      elements.forEach(node => statuses.forEach(status => {
        if (node.classList.contains(status)) counts[status]++;
      }));
      statuses.forEach(status => {
        const counter = document.querySelector(`.summary .${status} b`);
        if (counter) counter.textContent = counts[status];
      });
    } catch {
      connection.textContent = "Live updates are temporarily unavailable. Reconnecting…";
    } finally {
      clearTimeout(timeout);
      setTimeout(poll, 2000); // no overlapping requests, retries preserve last good snapshot
    }
  }
  poll();
})();
