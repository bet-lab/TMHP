/** Enhance the published reference tables in place. The RST owns names, units and definitions. */
(function () {
  "use strict";

  /** Assign a link target to a source row and return a link back to the full context. */
  function sourceLink(row, id, label) {
    row.id ||= id;
    const link = document.createElement("a");
    link.href = "#" + row.id;
    link.textContent = label;
    return link;
  }

  /** Get one searchable entry per key, including grouped, retired and state-point names. */
  function indexKeys() {
    const entries = [];
    const rows = document.querySelectorAll(
      ".key-index tbody tr, .former-index tbody tr, .state-index tbody tr"
    );
    for (const row of rows) {
      const [first, where, meaning] = row.cells;
      const former = row.closest(".former-index");
      const state = row.closest(".state-index");
      const scope = state ? "all" : (former ? first : where).textContent;
      const models = new Set(scope.match(/\b(?:ASHPB?|GSHPB?|WSHPB|all)\b/g));
      const keys = state ? row.querySelectorAll("td code") : first.querySelectorAll("code");
      keys.forEach((key, i) => {
        const name = key.textContent.trim();
        const unit = name.match(/\[(.+)\]$/)?.[1] || "No unit";
        const details = document.createElement("details");
        const summary = document.createElement("summary");
        summary.appendChild(key.cloneNode(true));
        if (former) summary.append(" (former name)");
        details.appendChild(summary);

        const info = document.createElement("p");
        if (state) {
          const property = row.closest("table").tHead.rows[0].cells[i + 1];
          info.textContent = property.textContent + " · " + first.textContent + " · All models";
        } else if (former) {
          const names = where.querySelectorAll("code");
          const replacement = names[i] || names[0];
          info.textContent = replacement ? "Current key " + replacement.textContent : "Removed";
          // A key may be retired only for steady solves and still appear in dynamic rows.
          info.append(" · " + scope.slice(scope.indexOf("(") + 1, scope.lastIndexOf(")")));
        } else {
          info.textContent = scope === "all" ? "All models" : scope;
        }
        details.append(info);
        if (!state) details.appendChild(meaning.querySelector("p").cloneNode(true));
        // Keep separate anchors for current and retired uses of the same name and unit.
        const prefix = former ? "former-key-" : "key-";
        const id = prefix + name.replace(/[^a-z0-9_]+/gi, "-").replace(/-$/, "");
        details.appendChild(sourceLink(row, id, "View in table"));
        entries.push({ name: name.toLowerCase(), unit, models, details });
      });
    }
    return entries;
  }

  /** Combine substring search with exact family and unit filters. Preserve other URL parameters. */
  function enableKeys(form) {
    const entries = indexKeys();
    const query = form.querySelector("#key-name");
    const family = form.querySelector("#key-family");
    const units = form.querySelector("#key-unit");
    const list = form.querySelector(".key-matches");
    const status = form.querySelector("output");
    for (const unit of [...new Set(entries.map(entry => entry.unit))].sort()) {
      units.add(new Option(unit, unit));
    }
    const fields = [query, family, units];
    let displayed = [];

    /** Restore the URL filters without closing details or scrolling the list on anchor jumps. */
    function restore() {
      const params = new URLSearchParams(location.search);
      for (const field of fields) {
        field.value = params.get(field.name) || "";
        if (field.selectedIndex === -1) field.selectedIndex = 0;
      }
      if (fields.some((field, i) => field.value !== displayed[i])) filter();
    }

    /** Reuse details so the source table and search results share their links and terminology. */
    function filter() {
      displayed = fields.map(field => field.value);
      const needle = query.value.trim().toLowerCase();
      const searching = needle || family.value || units.value;
      const matches = entries.filter(({ name, models, unit }) =>
        name.includes(needle) &&
        (!family.value || models.has("all") || models.has(family.value)) &&
        (!units.value || unit === units.value)
      );
      list.replaceChildren();
      if (!searching) {
        status.textContent = "Search current and former key names across all five models.";
        return;
      }
      status.textContent = matches.length ? matches.length + (matches.length === 1 ? " match" : " matches")
        : "No matching keys. Change the name, model or unit.";
      for (const { name, details } of matches) {
        details.open = matches.length === 1 || name === needle || name.split(" [")[0] === needle;
        list.appendChild(details);
      }
      list.scrollTop = 0;
    }

    /** Save the filters in the current history entry, without adding one entry per keystroke. */
    function update() {
      filter();
      const url = new URL(location.href);
      for (const field of fields) {
        if (field.value) url.searchParams.set(field.name, field.value);
        else url.searchParams.delete(field.name);
      }
      url.hash = "";
      history.replaceState(history.state, "", url);
    }
    form.addEventListener("input", update);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      list.querySelector("summary")?.focus();
    });
    let pending;

    /** Wait for native form changes, letting a quick reset supersede a pending anchor jump. */
    function defer(action) {
      clearTimeout(pending);
      pending = setTimeout(action, 0);
    }
    form.addEventListener("reset", () => defer(update));
    window.addEventListener("popstate", () => defer(restore));
    restore();
    form.hidden = false;
  }

  /** Pair each documented failure with the advice from the operating-limit table, or from its own row. */
  function enableReasons(panel) {
    const selector = panel.querySelector("select");
    const result = panel.querySelector(".reason-result");
    const reasons = new Map();
    const limits = new Map();
    for (const row of document.querySelectorAll(".limit-index tbody tr")) {
      limits.set(row.cells[0].querySelector("code").textContent, row);
    }
    for (const row of document.querySelectorAll(".reason-index tbody tr")) {
      const name = row.cells[0].textContent.trim();
      reasons.set(name, row);
      selector.add(new Option(name, name));
    }
    const prompt = new Option("Choose a value", "");
    prompt.disabled = true;
    prompt.hidden = true;
    let displayed;

    /** Restore the selection without replacing focused links on same-reason anchor jumps. */
    function restore() {
      const requested = new URLSearchParams(location.search).get("reason") ?? "none";
      if (!reasons.has(requested) && !prompt.parentNode) selector.prepend(prompt);
      selector.value = reasons.has(requested) ? requested : "";
      if (selector.value !== displayed) show();
    }

    /** Explain differences between stopped, limited and successfully solved rows. */
    function show() {
      const name = selector.value;
      displayed = name;
      const row = reasons.get(name);
      if (!row) {
        result.textContent = "Unknown failure_reason. Choose a value from the list.";
        return;
      }
      prompt.remove();
      const limit = limits.get(name);
      const details = document.createElement("dl");
      const fields = [
        ["Cause", limit ? limit.cells[1].textContent : row.cells[1].textContent],
        ["Result", row.cells[2]?.textContent || "The ground-coupled solve returns an off row with zero heat and power, NaN COP and converged = False."],
        ["Next step", limit ? limit.cells[2].textContent : row.cells[3]?.textContent ||
          'Check hp_is_on to see whether the unit ran and capacity_clamped == "max" for a reduced duty.'],
      ];
      for (const [title, value] of fields) {
        const term = document.createElement("dt");
        term.textContent = title;
        const description = document.createElement("dd");
        description.textContent = value;
        details.append(term, description);
      }
      const context = sourceLink(row, "reason-" + name, "Full definition");
      result.replaceChildren(details, context);
      if (limit) result.appendChild(sourceLink(limit, "limit-" + name, "Operating limit"));
    }

    selector.addEventListener("change", () => {
      show();
      const url = new URL(location.href);
      url.searchParams.set("reason", selector.value);
      url.hash = "";
      history.replaceState(history.state, "", url);
    });
    // Let the browser finish restoring form values before reading the new history entry.
    window.addEventListener("popstate", () => setTimeout(restore, 0));
    restore();
    panel.hidden = false;
  }

  /** Keep column labels with stacked cells on narrow displays. */
  function labelTables() {
    for (const table of document.querySelectorAll(
      "#result-keys table, #failure-reasons table, .model-theory table, .yue:has(.model-navigation) table, " +
        "table.constructor-parameters, table.stack-narrow"
    )) {
      const headers = table.tHead?.rows;
      if (headers?.length !== 1 || !table.tBodies.length) continue;
      const labels = [...headers[0].cells].map(cell => cell.textContent.trim());
      const rows = [...table.tBodies[0].rows];
      if (!rows.every(row => row.cells.length === labels.length)) continue;
      for (const row of rows) {
        [...row.cells].forEach((cell, i) => { cell.dataset.column = labels[i]; });
      }
      table.classList.add("stackable-table");
    }
  }

  document.querySelectorAll(".key-lookup").forEach(enableKeys);
  document.querySelectorAll(".reason-lookup").forEach(enableReasons);
  labelTables();
})();
