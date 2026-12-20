/** Find pages, Python objects, inputs and result keys in the built Sphinx index. */
(function () {
  "use strict";

  // A URL relative to this script works on directory and nested 404 pages too.
  const root = new URL("../../../", document.currentScript.src);
  let pages;
  let active = 0;

  /** Under file://, a script tag can read the local index where fetch cannot. */
  function localIndex(url) {
    if (typeof Search !== "undefined") return Search._index;
    return new Promise((resolve, reject) => {
      const script = document.createElement("script");
      let payload;
      window.Search = { setIndex: index => { payload = index; } };
      script.src = url;
      script.onload = script.onerror = () => {
        delete window.Search;
        script.remove();
        if (payload) resolve(payload);
        else reject(new Error("Missing local Sphinx index"));
      };
      document.head.appendChild(script);
    });
  }

  /** Keep Shibuya's full-text results page and its Search object untouched. */
  async function loadIndex() {
    const url = new URL("searchindex.js", root);
    if (url.protocol === "file:") return localIndex(url);
    const response = await fetch(url);
    if (!response.ok) throw new Error(response.statusText);
    const text = await response.text();
    const match = /^Search\.setIndex\(([\s\S]+)\);?$/.exec(text.trim());
    if (!match) throw new Error("Unexpected Sphinx index format");
    return JSON.parse(match[1]);
  }

  /** Sphinx compresses anchors equal to the object name or the type-prefixed name. */
  async function loadPages() {
    const { docnames, titles, objects, objnames } = await loadIndex();
    const items = docnames.map((name, i) => ({
      url: new URL(name + ".html", root).href,
      title: titles[i] || name,
      name,
      // A family abbreviation selects its guide ahead of its theory and API pages.
      keyword: name.startsWith("models/") ? name.slice(7) : name,
      page: true,
    }));
    for (const [prefix, entries] of Object.entries(objects)) {
      for (const [i, type, , anchor, name] of entries) {
        const kind = objnames[type][1];
        const full = prefix ? prefix + "." + name : name;
        const url = new URL(items[i].url);
        url.hash = anchor === "-" ? kind + "-" + full : anchor || full;
        const member = ["method", "attribute", "property"].includes(kind);
        const title = member ? prefix.split(".").pop() + "." + name : name;
        let context = docnames[i];
        if (kind === "model-parameter") context = prefix;
        if (kind === "result-key") context = "Result keys";
        items.push({ url: url.href, title, name: context, keyword: name.split(" [")[0], full });
      }
    }
    return items;
  }

  /** Exact symbol or guide names beat partial matches, including related parameters. */
  function find(items, query) {
    if (!query) return items.filter(item => item.page);
    const exact = [], starts = [], contains = [];
    for (const item of items) {
      const keyword = item.keyword.toLowerCase();
      const title = item.title.toLowerCase();
      const full = item.full?.toLowerCase();
      if (query === keyword || query === title || query === full || query === "tmhp." + title) {
        exact.push(item);
      } else if (keyword.startsWith(query) || title.startsWith(query)) {
        starts.push(item);
      } else if (title.includes(query) || full?.includes(query) || (item.page && item.name.includes(query))) {
        contains.push(item);
      }
    }
    // Short prefixes may match thousands of objects. Keep the keyboard list responsive.
    return [...exact, ...starts, ...contains].slice(0, 60);
  }

  const modal = document.createElement("dialog");
  modal.className = "cmdk-modal";
  modal.setAttribute("aria-label", "Find a page, API or result key");
  modal.innerHTML = `
    <div class="cmdk-controls">
      <input class="cmdk-input" placeholder="Find a page, API or result key" autofocus autocomplete="off"
        aria-label="Find a page, API or result key" role="combobox" aria-controls="cmdk-list"
        aria-expanded="true" aria-autocomplete="list">
      <button type="button" class="cmdk-close">Close</button>
    </div>
    <ul class="cmdk-list" id="cmdk-list" role="listbox" aria-label="Search results"></ul>
    <p class="cmdk-empty" role="status"></p>
  `;
  document.body.appendChild(modal);
  const input = modal.querySelector("input");
  const list = modal.querySelector("ul");
  const status = modal.querySelector("p");

  /** Keep the highlighted option, keyboard selection and screen reader in sync. */
  function select(index) {
    active = index;
    Array.from(list.children).forEach((item, i) => {
      item.classList.toggle("active", i === active);
      item.setAttribute("aria-selected", String(i === active));
    });
    const item = list.children[active];
    if (item) {
      input.setAttribute("aria-activedescendant", item.id);
      item.scrollIntoView({ block: "nearest" });
    } else {
      input.removeAttribute("aria-activedescendant");
    }
  }

  /** Filter the page list and initially select its first match for Enter. */
  function render(items) {
    const query = input.value.trim().toLowerCase().replace(/\(\)$/, "");
    const matches = find(items, query);
    list.replaceChildren();
    for (const [i, page] of matches.entries()) {
      const option = document.createElement("li");
      option.className = "cmdk-item";
      option.id = "cmdk-" + i;
      option.setAttribute("role", "option");
      option.textContent = page.title;
      const path = document.createElement("span");
      path.className = "cmdk-doc";
      path.textContent = page.name;
      option.appendChild(path);
      option.addEventListener("pointermove", () => { if (i !== active) select(i); });
      option.addEventListener("click", () => {
        close();
        location.assign(page.url);
      });
      list.appendChild(option);
    }
    status.textContent = matches.length ? "" : "No results for “" + query + "”.";
    select(0);
  }

  /** Share the index request across keystrokes. A failed load retries on reopen. */
  async function search() {
    try {
      pages ??= loadPages();
      render(await pages);
    } catch {
      pages = null;
      status.textContent = "Search index unavailable. ";
      const fallback = document.createElement("a");
      const target = new URL("search.html", root);
      target.searchParams.set("q", input.value);
      fallback.href = target.href;
      fallback.textContent = "Use full-text search";
      status.appendChild(fallback);
    }
  }

  /** Show a fresh list and let the native dialog handle focus restoration and Escape. */
  function open() {
    if (modal.open) return;
    input.value = "";
    status.textContent = "Loading pages…";
    modal.showModal();
    search();
  }

  /** Dismiss the palette without navigating. */
  function close() {
    modal.close();
  }

  input.addEventListener("input", search);
  input.addEventListener("keydown", (event) => {
    const count = list.children.length;
    if (!count) return;
    if (event.key === "Enter") {
      list.children[active].click();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      select((active + (event.key === "ArrowDown" ? 1 : -1) + count) % count);
    }
  });
  modal.querySelector("button").addEventListener("click", close);
  modal.addEventListener("click", (event) => { if (event.target === modal) close(); });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && modal.open) {
      event.preventDefault();
      close();
    } else if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k"
        && !document.querySelector("dialog[open]")) {
      event.preventDefault();
      open();
    }
  });

  const box = document.querySelector(".searchbox");
  const actions = document.querySelector(".sy-head-actions");
  if (box && actions) {
    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "cmdk-trigger";
    trigger.title = "Find a page, API or result key";
    trigger.setAttribute("aria-label", trigger.title);
    trigger.setAttribute("aria-haspopup", "dialog");
    trigger.setAttribute("aria-keyshortcuts", "Control+K Meta+K");
    trigger.addEventListener("click", () => {
      // Some touch browsers do not focus a tapped button before showing a dialog.
      trigger.focus({ preventScroll: true });
      open();
    });

    // Shibuya puts its full-text box inside the collapsed menu on phones.
    // Move the single button across breakpoints so it stays in the header.
    const compact = matchMedia("(max-width: 960px), (hover: none)");
    function positionTrigger() {
      if (compact.matches) {
        trigger.textContent = "Find";
        actions.prepend(trigger);
      } else {
        trigger.textContent = /mac/i.test(navigator.platform) ? "⌘ K" : "Ctrl K";
        box.after(trigger);
      }
    }
    compact.addEventListener("change", positionTrigger);
    positionTrigger();
  }
  window.tmhpCmdK = { open, close };
})();
