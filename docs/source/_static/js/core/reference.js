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

  document.querySelectorAll(".reason-lookup").forEach(enableReasons);
  labelTables();
})();
