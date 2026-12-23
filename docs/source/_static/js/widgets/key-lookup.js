/** Filter the tables of result keys in place. The page writes the keys, `result_keys.py` which models and parts have them. */
(function () {
  "use strict";

  const page = document.getElementById("result-keys");
  const form = page?.querySelector(".key-lookup");
  const source = document.querySelector(".key-facts");
  if (!form || !source) return;
  const facts = JSON.parse(source.textContent);
  const { key: query, model, method, part } = form.elements;
  const status = form.querySelector("output");
  const fields = [query, model, method, part];

  /** Text to search in, as long as it was. */
  const plain = text => text.toLowerCase().replace(/\s/g, " ");

  /** What the reader looks for. */
  const wanted = () => plain(query.value.trim());

  /** Every key where its table names it, with its models: `{ ASHP: ["sd", "outdoor"] }`, methods first. */
  function read() {
    const models = new Map();
    for (const group of facts.groups) {
      for (const name of group.names) models.set((group.former ? "former " : "") + name, group.models);
    }
    return [...page.querySelectorAll('code[id^="key-"], code[id^="former-key-"]')].map(code => {
      const name = code.textContent.trim();
      const former = code.id.startsWith("former-");
      const row = code.closest("tr");
      const cell = code.closest("td");
      const table = row.closest("table");
      const matrix = table.matches(".state-index, .exergy-index");
      // In a matrix the row and the column say what a key means.
      const words = matrix ? row.cells[0].textContent + " " + table.tHead.rows[0].cells[cell.cellIndex].textContent
        : row.textContent;
      return {
        name: plain(name), code, former, row, matrix, words: plain(words),
        models: models.get((former ? "former " : "") + name) ?? {},
      };
    });
  }

  const keys = read();
  const current = keys.filter(key => !key.former).length;
  const rows = [...new Set(keys.map(key => key.row))];
  const sections = [...page.querySelectorAll("section")];
  const opened = new Set();
  let shown = [];

  /** Whether some model fits the three lists. A key of an earlier release has no part. */
  function fits(key) {
    return Object.entries(key.models).some(([family, [methods, ...parts]]) =>
      (!model.value || family === model.value) &&
      (!method.value || methods.includes(method.value[0])) &&
      (!part.value || parts.includes(part.value)));
  }

  /** A name or a unit is looked up in the names, a plain word in the meanings as well. */
  function finder() {
    const needle = wanted();
    const naming = /[_[]/.test(needle) || keys.some(key => key.name.split(" [")[0] === needle);
    return key => key.name.includes(needle) || (!naming && key.words.includes(needle));
  }

  /** Offer only the parts the chosen model has. */
  function limitParts() {
    const present = new Set(keys.flatMap(key => Object.entries(key.models)
      .filter(([family]) => !model.value || family === model.value)
      .flatMap(([, [, ...parts]]) => parts)));
    for (const option of part.options) option.disabled = Boolean(option.value) && !present.has(option.value);
    if (part.selectedOptions[0]?.disabled) part.value = "";
  }

  /** Links to the keys that a page of its own documents. */
  function elsewhere(needle) {
    const names = needle ? Object.keys(facts.elsewhere).filter(name => plain(name).includes(needle)) : [];
    if (!names.length) return [];
    const links = names.slice(0, 6).flatMap((name, i) => {
      const link = document.createElement("a");
      link.href = facts.elsewhere[name];
      link.append(Object.assign(document.createElement("code"), { textContent: name }));
      return i ? [", ", link] : [link];
    });
    return [document.createElement("br"), "Solar and battery variants: ", ...links, names.length > 6 ? " and more." : "."];
  }

  /** Mark the words that were looked for, where the browser can do so without changing the page. */
  function highlight(needle) {
    if (!window.Highlight || !CSS.highlights) return;
    const ranges = [];
    const visible = needle.length > 1 ? rows.filter(row => !row.hidden) : [];
    for (const cell of visible.flatMap(row => [...row.cells])) {
      // A name is in several pieces where it may break, so the words are looked for in the text of the cell.
      const pieces = [];
      let text = "";
      for (const walk = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT); walk.nextNode();) {
        pieces.push({ node: walk.currentNode, from: text.length });
        text += plain(walk.currentNode.data);
      }
      for (let at = text.indexOf(needle); at >= 0; at = text.indexOf(needle, at + needle.length)) {
        const range = new Range();
        const first = pieces.findLast(piece => piece.from <= at);
        const last = pieces.findLast(piece => piece.from < at + needle.length);
        range.setStart(first.node, at - first.from);
        range.setEnd(last.node, at + needle.length - last.from);
        ranges.push(range);
      }
    }
    CSS.highlights.set("key-lookup", new Highlight(...ranges));
  }

  /** Show the rows that fit, under the headings of their sections. */
  function filter() {
    limitParts();
    shown = fields.map(field => field.value);
    const needle = wanted();
    const filtering = shown.some(Boolean);
    const found = finder();
    const matches = new Set(keys.filter(key => !filtering ||
      (fits(key) && found(key) && !(key.former && (!needle || part.value)))));
    for (const row of rows) row.hidden = true;
    for (const key of keys) {
      if (matches.has(key)) key.row.hidden = false;
      if (key.matrix) key.code.classList.toggle("is-other", !matches.has(key));
    }
    for (const section of sections) section.hidden = filtering && !section.querySelector("tr:not([hidden]) code[id]");
    page.classList.toggle("is-filtered", filtering);

    // A fold is opened for what was found inside it, and closed again afterwards.
    for (const fold of opened) fold.open = false;
    opened.clear();
    for (const { row, name, former } of needle ? matches : []) {
      const folds = former ? [row.closest("details")]
        : [...row.querySelectorAll("details")].filter(fold => !name.includes(needle) && plain(fold.textContent).includes(needle));
      for (const fold of folds.filter(item => item && !item.open)) {
        fold.open = true;
        opened.add(fold);
      }
    }
    highlight(needle);

    const former = [...matches].filter(key => key.former).length;
    const count = matches.size - former;
    const other = elsewhere(needle);
    const text = !filtering ? `${current} keys`
      : !matches.size ? (other.length ? "No key of the five models." : "No key fits. Change the word, the model, the method or the part.")
      : `${count} of ${current} keys` + (former ? ` and ${former} former ${former === 1 ? "name" : "names"}` : "");
    status.replaceChildren(text, ...other);
  }

  /** Follow the address: its filters, and a place that a filter hides. */
  function sync() {
    const parameters = new URLSearchParams(location.search);
    limitParts();
    for (const field of fields) {
      field.value = parameters.get(field.name) ?? "";
      if (field.selectedIndex === -1) field.selectedIndex = 0;
    }
    if (fields.some((field, i) => field.value !== shown[i])) filter();
    const target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (!page.classList.contains("is-filtered") || !page.contains(target) || target.checkVisibility()) return;
    for (const field of fields) field.value = "";
    filter();
    save(location.hash);
    target.scrollIntoView();
  }

  /** Keep the filters in the current entry of the history, beside what else the address says. */
  function save(hash = "") {
    const url = new URL(location.href);
    for (const field of fields) {
      if (field.value) url.searchParams.set(field.name, field.value);
      else url.searchParams.delete(field.name);
    }
    url.hash = hash;
    history.replaceState(history.state, "", url);
  }

  let pending;
  /** Let the browser finish with the form or the jump first; a later call replaces an earlier one. */
  function soon(action) {
    clearTimeout(pending);
    pending = setTimeout(action, 0);
  }

  for (const [name, label] of Object.entries(facts.parts)) part.add(new Option(label, name));
  form.addEventListener("input", () => { filter(); save(); });
  form.addEventListener("reset", () => soon(() => { filter(); save(); }));
  form.addEventListener("submit", event => {
    event.preventDefault();
    const first = rows.find(row => row.checkVisibility());
    if (!first) return;
    first.tabIndex = -1;
    first.focus();
  });
  window.addEventListener("popstate", () => soon(sync));
  window.addEventListener("hashchange", () => soon(sync));
  filter();
  sync();
  form.hidden = false;
})();
