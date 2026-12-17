/** Page search alongside Shibuya's full-text search. Uses the built Sphinx index. */
(function () {
  "use strict";

  // A URL relative to this script works on directory and nested 404 pages too.
  const root = new URL("../../../", document.currentScript.src);
  let pages;
  let active = 0;

  /** Read Sphinx's JSON payload without replacing Search on the full-text results page. */
  async function loadPages() {
    const response = await fetch(new URL("searchindex.js", root));
    if (!response.ok) throw new Error(response.statusText);
    const text = await response.text();
    const match = /^Search\.setIndex\(([\s\S]+)\);?$/.exec(text.trim());
    if (!match) throw new Error("Unexpected Sphinx index format");
    const { docnames, titles } = JSON.parse(match[1]);
    return docnames.map((name, i) => ({
      url: new URL(name + ".html", root).href,
      title: titles[i] || name,
      name,
    }));
  }

  const modal = document.createElement("dialog");
  modal.className = "cmdk-modal";
  modal.setAttribute("aria-label", "Find a page");
  modal.innerHTML = `
    <div class="cmdk-controls">
      <input class="cmdk-input" placeholder="Find a page" autofocus autocomplete="off"
        aria-label="Find a page" role="combobox" aria-controls="cmdk-list"
        aria-expanded="true" aria-autocomplete="list">
      <button type="button" class="cmdk-close">Close</button>
    </div>
    <ul class="cmdk-list" id="cmdk-list" role="listbox" aria-label="Pages"></ul>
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
    const query = input.value.trim().toLowerCase();
    const matches = items.filter(({ title, name }) =>
      title.toLowerCase().includes(query) || name.toLowerCase().includes(query)
    );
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
      option.addEventListener("click", () => location.assign(page.url));
      list.appendChild(option);
    }
    status.textContent = matches.length ? "" : "No pages match “" + query + "”.";
    select(0);
  }

  /** Share the index request across keystrokes. A failed load retries on reopen. */
  async function search() {
    try {
      pages ??= loadPages();
      render(await pages);
    } catch {
      pages = null;
      status.textContent = "Page list unavailable. ";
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
  if (box) {
    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "cmdk-trigger";
    trigger.textContent = /mac/i.test(navigator.platform) ? "⌘ K" : "Ctrl K";
    trigger.title = "Find a page";
    trigger.setAttribute("aria-label", "Find a page");
    trigger.setAttribute("aria-haspopup", "dialog");
    trigger.addEventListener("click", open);
    box.after(trigger);
  }
  window.tmhpCmdK = { open, close };
})();
