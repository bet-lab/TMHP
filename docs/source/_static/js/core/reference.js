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

  /** Answer with the entry of the chosen reason: its cause, the next step and a link to it. */
  function enableReasons(panel) {
    const selector = panel.querySelector("select");
    const result = panel.querySelector(".reason-result");
    const reasons = new Map();
    for (const entry of document.querySelectorAll(".failure-reason")) {
      const name = entry.querySelector("code").textContent.trim();
      reasons.set(name, entry);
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

    function show() {
      const name = selector.value;
      displayed = name;
      const entry = reasons.get(name);
      if (!entry) {
        result.textContent = "Unknown failure_reason. Choose a value from the list.";
        return;
      }
      prompt.remove();
      const details = document.createElement("dl");
      for (const [title, source] of [["Cause", ".reason-meaning"], ["Next step", ".reason-next"]]) {
        const term = document.createElement("dt");
        term.textContent = title;
        const description = document.createElement("dd");
        description.append(...entry.querySelector(source).cloneNode(true).childNodes);
        details.append(term, description);
      }
      result.replaceChildren(details, sourceLink(entry, "reason-" + name, "Full entry"));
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
      // The table under a chart scrolls in its own frame.
      if (headers?.length !== 1 || !table.tBodies.length || table.closest(".tc-scroll")) continue;
      const labels = [...headers[0].cells].map(cell => cell.textContent.trim());
      const rows = [...table.tBodies[0].rows];
      if (!rows.every(row => row.cells.length === labels.length)) continue;
      for (const row of rows) {
        [...row.cells].forEach((cell, i) => { cell.dataset.column = labels[i]; });
      }
      table.classList.add("stackable-table");
    }
  }

  /** Give a page of the API reference one button for all its folds, to read it through or to search it. */
  function openAllFolds() {
    const folds = [...document.querySelectorAll(".api-fold")];
    const first = document.querySelector(".yue section > section");
    if (folds.length < 4 || !first) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "open-folds";
    /** The button opens the folds as long as one of them is closed. */
    const label = () => { button.textContent = folds.every(fold => fold.open) ? "Close all details" : "Open all details"; };
    button.addEventListener("click", () => {
      const open = !folds.every(fold => fold.open);
      folds.forEach(fold => { fold.open = open; });
    });
    folds.forEach(fold => fold.addEventListener("toggle", label));
    label();
    first.before(button);
  }

  document.querySelectorAll(".reason-lookup").forEach(enableReasons);
  labelTables();
  openAllFolds();
})();
