// Behaviour for the generated roadmap pages. render.py inlines this file.
// The page's data is the JSON block with id "data"; nothing is fetched.
(function () {
  "use strict";

  const data = JSON.parse(document.getElementById("data").textContent);
  const rows = data.rows;
  const byId = Object.fromEntries(rows.map((row) => [row.id, row]));
  const ID = /P\d\.M\d\.F\d\d/;

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  // --- colour theme ---------------------------------------------------------------------
  const root = document.documentElement;
  function remembered() {
    try {
      return localStorage.getItem("roadmap-theme");
    } catch {
      return null;
    }
  }
  const saved = remembered();
  if (saved) root.dataset.theme = saved;
  document.getElementById("theme").addEventListener("click", () => {
    const dark = root.dataset.theme
      ? root.dataset.theme === "dark"
      : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
    try {
      localStorage.setItem("roadmap-theme", root.dataset.theme);
    } catch {
      // Storage is unavailable for some local files; the choice then lasts for this visit.
    }
  });

  // --- feature explorer -----------------------------------------------------------------
  const facetNames = [...new Set(rows.flatMap((row) => Object.keys(row.facets)))];
  const chosen = Object.fromEntries(facetNames.map((name) => [name, new Set()]));
  const facetsEl = document.getElementById("facets");
  const rowsEl = document.getElementById("rows");
  const search = document.getElementById("search");
  const shown = document.getElementById("shown");
  const built = {};

  for (const name of facetNames) {
    const box = el("div", "facet");
    box.append(el("b", "", name));
    const values = [...new Set(rows.map((row) => row.facets[name]).filter(Boolean))];
    const order = data.order[name];
    values.sort((a, b) =>
      order ? order.indexOf(a) - order.indexOf(b) : a.localeCompare(b, undefined, { numeric: true }),
    );
    for (const value of values) {
      const button = el("button", "", value);
      button.type = "button";
      button.setAttribute("aria-pressed", "false");
      button.addEventListener("click", () => {
        const set = chosen[name];
        if (set.has(value)) set.delete(value);
        else set.add(value);
        button.setAttribute("aria-pressed", String(set.has(value)));
        draw();
      });
      box.append(button);
    }
    facetsEl.append(box);
  }

  function featureLink(id) {
    const button = el("button", "", id);
    button.type = "button";
    button.addEventListener("click", () => openFeature(id));
    return button;
  }

  function detailValue(label, value) {
    const dd = el("dd");
    if (Array.isArray(value)) {
      const list = el("ul");
      for (const item of value) list.append(el("li", "", item));
      dd.append(list);
    } else if ((label === "Depends on" || label === "Unlocks") && ID.test(value)) {
      for (const part of value.split(", ")) {
        const id = (part.match(ID) || [])[0];
        if (!id) {
          dd.append(document.createTextNode(part));
          continue;
        }
        dd.append(featureLink(id));
        const rest = part.replace(id, "").trim();
        if (rest) dd.append(document.createTextNode(rest + " "));
      }
    } else {
      dd.textContent = value;
    }
    return dd;
  }

  for (const row of rows) {
    const details = el("details", "row " + row.pillar.toLowerCase());
    details.id = "f-" + row.id;
    const summary = el("summary");
    summary.append(el("span", "id", row.id), el("span", "", row.title));
    const tags = el("span", "tags");
    // A finished feature reads "Done" as status, readiness and wave; show it once.
    const texts = [row.facets.Size, row.status];
    for (const text of [row.facets.Readiness, row.facets.Wave]) {
      if (text !== row.facets.Status) texts.push(text);
    }
    for (const text of texts) tags.append(el("span", "tag", text));
    if (row.critical) tags.append(el("span", "tag crit", "longest chain"));
    summary.append(tags);
    const list = el("dl");
    for (const [label, value] of row.details) {
      list.append(el("dt", "", label), detailValue(label, value));
    }
    details.append(summary, list);
    built[row.id] = details;
    rowsEl.append(details);
  }

  function searchable(row) {
    const parts = row.details.map((d) => (Array.isArray(d[1]) ? d[1].join(" ") : d[1]));
    return (row.id + " " + row.title + " " + parts.join(" ")).toLowerCase();
  }

  function draw() {
    const words = search.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    let count = 0;
    for (const row of rows) {
      let visible = facetNames.every(
        (name) => !chosen[name].size || chosen[name].has(row.facets[name]),
      );
      if (visible && words.length) {
        const text = searchable(row);
        visible = words.every((word) => text.includes(word));
      }
      built[row.id].hidden = !visible;
      if (visible) count += 1;
    }
    shown.textContent = count + " of " + rows.length + " features";
  }

  function clearFilters() {
    for (const name of facetNames) chosen[name].clear();
    for (const button of facetsEl.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", "false");
    }
    search.value = "";
  }

  function openFeature(id) {
    if (!byId[id]) return;
    clearFilters();
    draw();
    built[id].open = true;
    built[id].scrollIntoView({ block: "center" });
    focusNode(id);
  }

  document.getElementById("reset").addEventListener("click", () => {
    clearFilters();
    draw();
  });
  search.addEventListener("input", draw);
  for (const target of document.querySelectorAll(".chip[data-id], .lane[data-id]")) {
    target.addEventListener("click", () => openFeature(target.dataset.id));
  }

  // --- dependency graph -----------------------------------------------------------------
  const graph = document.getElementById("graph");
  const edges = [...graph.querySelectorAll(".dep")];
  const up = {};
  const down = {};
  for (const edge of edges) {
    (up[edge.dataset.to] ||= []).push(edge.dataset.from);
    (down[edge.dataset.from] ||= []).push(edge.dataset.to);
  }

  function reachable(id, links, seen) {
    for (const next of links[id] || []) {
      if (!seen.has(next)) {
        seen.add(next);
        reachable(next, links, seen);
      }
    }
    return seen;
  }

  function clearFocus() {
    graph.classList.remove("focus");
    for (const node of graph.querySelectorAll(".on, .sel")) node.classList.remove("on", "sel");
  }

  // Highlight a feature with everything it needs and everything it unblocks.
  function focusNode(id) {
    clearFocus();
    const selected = graph.querySelector('.node[data-id="' + id + '"]');
    if (!selected) return;
    const needs = reachable(id, up, new Set([id]));
    const unblocks = reachable(id, down, new Set([id]));
    graph.classList.add("focus");
    for (const node of graph.querySelectorAll(".node")) {
      node.classList.toggle("on", needs.has(node.dataset.id) || unblocks.has(node.dataset.id));
    }
    selected.classList.add("sel");
    for (const edge of edges) {
      const { from, to } = edge.dataset;
      edge.classList.toggle(
        "on",
        (needs.has(from) && needs.has(to)) || (unblocks.has(from) && unblocks.has(to)),
      );
    }
  }

  for (const node of graph.querySelectorAll(".node")) {
    node.addEventListener("mouseenter", () => focusNode(node.dataset.id));
    node.addEventListener("focus", () => focusNode(node.dataset.id));
    node.addEventListener("click", () => openFeature(node.dataset.id));
    node.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openFeature(node.dataset.id);
      }
    });
  }
  graph.addEventListener("mouseleave", clearFocus);

  const pillarsShown = new Set();
  const pillarButtons = [...document.querySelectorAll("[data-pillar-filter]")];
  for (const button of pillarButtons) {
    button.addEventListener("click", () => {
      const pillar = button.dataset.pillarFilter;
      if (pillarsShown.has(pillar)) pillarsShown.delete(pillar);
      else pillarsShown.add(pillar);
      const filtering = pillarsShown.size > 0;
      for (const other of pillarButtons) {
        other.classList.toggle("off", filtering && !pillarsShown.has(other.dataset.pillarFilter));
      }
      graph.classList.toggle("by-pillar", filtering);
      for (const node of graph.querySelectorAll(".node")) {
        node.classList.toggle("keep", pillarsShown.has(byId[node.dataset.id].pillar));
      }
    });
  }

  draw();
  if (location.hash.startsWith("#f-")) openFeature(location.hash.slice(3));
})();
