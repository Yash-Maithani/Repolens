/* RepoLens report: optional extras.
 *
 * The report can be read without this script: the tables and the map are
 * plain HTML and SVG. The script only adds three things:
 *   1. sorting a table by clicking (or pressing Enter on) a column header,
 *   2. a side panel with the modules and dependencies of a selected package,
 *   3. a search box that highlights packages and filters the modules table.
 * It makes no network request. All text is set with textContent, never with
 * innerHTML, so text copied from the scanned code can never become markup.
 */
(function () {
  "use strict";

  // The scan data, embedded by RepoLens as JSON (see html_report.py).
  const data = JSON.parse(document.getElementById("report-data").textContent);
  const edges = data.scan.edges;

  // Path of each module, to show next to its id in the panel.
  const pathOf = new Map();
  for (const module of data.scan.modules) {
    pathOf.set(module.language + " " + module.id, module.path);
  }

  // Create an element. children can be text or other elements.
  function el(tag, className, ...children) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    for (const child of children) {
      element.append(child);
    }
    return element;
  }

  function count(number, noun, plural) {
    return number + " " + (number === 1 ? noun : plural || noun + "s");
  }

  // 1. Sortable tables -----------------------------------------------------

  function setupSorting(table) {
    const body = table.tBodies[0];
    // Remember the first order (sorted by id), to break ties the same way every time.
    Array.from(body.rows).forEach((row, index) => { row.dataset.order = index; });
    for (const th of table.querySelectorAll("thead th[data-sort]")) {
      const button = el("button", "sort", th.textContent);
      button.type = "button";
      th.textContent = "";
      th.append(button);
      button.addEventListener("click", () => sortBy(table, th));
    }
  }

  function sortBy(table, th) {
    const column = th.cellIndex;
    const numeric = th.dataset.sort === "number";
    // A column already sorted turns around. A new column starts with the
    // order people look for first: biggest numbers first, text from A to Z.
    const current = th.getAttribute("aria-sort");
    const ascending = current ? current === "descending" : !numeric;
    for (const other of table.querySelectorAll("thead th")) other.removeAttribute("aria-sort");
    th.setAttribute("aria-sort", ascending ? "ascending" : "descending");

    const value = (row) => {
      const text = row.cells[column].textContent;
      return numeric ? Number(text) : text;
    };
    const rows = Array.from(table.tBodies[0].rows);
    rows.sort((a, b) => {
      const x = value(a);
      const y = value(b);
      const order = x < y ? -1 : x > y ? 1 : Number(a.dataset.order) - Number(b.dataset.order);
      return ascending ? order : -order;
    });
    table.tBodies[0].append(...rows); // append moves the rows into the new order
  }

  for (const table of document.querySelectorAll("table.sortable")) setupSorting(table);

  // 2. Map and side panel --------------------------------------------------

  const svg = document.getElementById("map-svg");
  const panel = document.getElementById("panel");
  const nodes = new Map(data.map.nodes.map((node) => [node.id, node]));
  let selected = null;

  function edgeItem(index) {
    const edge = edges[index];
    const kind = edge.kind === "import" ? "" : " [" + edge.kind + "]";
    return el(
      "li",
      "",
      el("code", "", edge.source + " -> " + edge.target + kind),
      el("code", "muted", edge.evidence.file + ":" + edge.evidence.line),
      el("code", "evidence", edge.evidence.text)
    );
  }

  function edgeList(title, indices) {
    const list = el("ul", "");
    for (const index of indices) list.append(edgeItem(index));
    const parts = [el("h4", "", title + " (" + indices.length + ")")];
    parts.push(indices.length ? list : el("p", "muted", "None."));
    return parts;
  }

  function showPanel(node) {
    const body = document.getElementById("panel-body");
    const modules = el("ul", "");
    for (const id of node.members) {
      const path = pathOf.get(node.language + " " + id);
      const where = path ? el("code", "muted", path) : el("span", "muted", "folder without __init__.py");
      modules.append(el("li", "", el("code", "", id), where));
    }
    const language = { python: "Python", java: "Java" }[node.language] || node.language;
    const facts = language + " package" + (node.layer ? ", layer " + node.layer : "") + ".";
    const close = el("button", "", "Clear selection");
    close.type = "button";
    close.addEventListener("click", () => select(null));
    body.replaceChildren(
      el("h3", "", node.label),
      el("p", "", facts + " " + count(node.members.length, "module") + ". "),
      close,
      el("h4", "", "Modules"),
      modules,
      ...edgeList("Uses other packages", node.out),
      ...edgeList("Used by other packages", node.in),
      ...edgeList("Inside this package", node.inside)
    );
  }

  function select(id) {
    selected = id === selected ? null : id; // selecting the same box again clears it
    svg.classList.toggle("has-selection", selected !== null);
    for (const g of svg.querySelectorAll(".node")) {
      const on = g.dataset.node === selected;
      g.classList.toggle("selected", on);
      g.setAttribute("aria-pressed", on ? "true" : "false");
    }
    for (const g of svg.querySelectorAll(".edge")) {
      g.classList.toggle("related", g.dataset.source === selected || g.dataset.target === selected);
    }
    const status = document.getElementById("panel-status");
    if (selected === null) {
      document.getElementById("panel-body").replaceChildren(
        el("p", "muted", "Select a package in the map to see its modules and their dependencies.")
      );
      status.textContent = "Selection cleared.";
    } else {
      showPanel(nodes.get(selected));
      status.textContent = "Showing package " + nodes.get(selected).label + ".";
    }
  }

  if (svg && panel) {
    panel.hidden = false;
    // The panel's column exists only when there is a panel to show in it.
    panel.parentElement.classList.add("with-panel");
    for (const g of svg.querySelectorAll(".node")) {
      const node = nodes.get(g.dataset.node);
      // Boxes become buttons only now: without the script they would do nothing.
      g.setAttribute("tabindex", "0");
      g.setAttribute("role", "button");
      g.setAttribute("aria-pressed", "false");
      g.setAttribute("aria-label", "Package " + node.label + ", " + count(node.members.length, "module"));
      g.addEventListener("click", () => select(node.id));
      g.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault(); // Space would scroll the page
          select(node.id);
        }
      });
    }
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && selected !== null) select(null);
    });
  }

  // 3. Search --------------------------------------------------------------

  const form = document.getElementById("search");
  const input = document.getElementById("search-input");
  const table = document.getElementById("modules-table");
  const rows = table ? Array.from(table.tBodies[0].rows) : [];
  // What a row can be found by: module id and path.
  const rowText = rows.map((row) => (row.cells[0].textContent + " " + row.cells[2].textContent).toLowerCase());

  function search() {
    const query = input.value.trim().toLowerCase();
    let packages = 0;
    if (svg) {
      for (const g of svg.querySelectorAll(".node")) {
        const node = nodes.get(g.dataset.node);
        const hit =
          query !== "" &&
          (node.label.toLowerCase().includes(query) ||
            node.members.some((id) => id.toLowerCase().includes(query)));
        g.classList.toggle("match", hit);
        if (hit) packages += 1;
      }
    }
    let shown = 0;
    rows.forEach((row, index) => {
      row.hidden = query !== "" && !rowText[index].includes(query);
      if (!row.hidden) shown += 1;
    });
    const moduleStatus = document.getElementById("modules-status");
    moduleStatus.textContent = query === "" ? "" : "Showing " + shown + " of " + count(rows.length, "module") + ".";
    const parts = [];
    if (svg) parts.push(count(packages, "package") + " in the map");
    parts.push(count(shown, "module") + " in the modules table");
    document.getElementById("search-status").textContent = query === "" ? "" : parts.join(" and ") + " match.";
  }

  if (form && input) {
    form.hidden = false;
    form.addEventListener("submit", (event) => event.preventDefault());
    input.addEventListener("input", search);
  }
})();
