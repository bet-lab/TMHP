/** Progressive enhancements for Sphinx articles. The deferred script runs after parsing. */
(function () {
  "use strict";

  /** Filter the rendered examples, keeping native radio keys and Sphinx's copy buttons. */
  function enablePicker(form) {
    const examples = document.querySelectorAll(".model-example");
    const announcement = form.querySelector("output");

    /** Display the chosen pairing and announce its class, or its availability notice. */
    function update() {
      const selection = new FormData(form);
      const pairing = selection.get("source") + "-" + selection.get("load");
      for (const example of examples) {
        example.hidden = !example.classList.contains(pairing);
        if (!example.hidden) announcement.textContent = example.querySelector("p").textContent;
      }
    }

    form.addEventListener("change", update);
    window.addEventListener("pageshow", update);
    update();
    form.hidden = false;
  }

  /** Show a scalable copy of the article SVG and return focus to its opener on close. */
  function expandFigure(image, opener) {
    const dialog = document.createElement("dialog");
    dialog.className = "figure-viewer";
    dialog.setAttribute("aria-label", "Expanded figure");
    dialog.innerHTML = `
      <div class="figure-controls">
        <button type="button" class="zoom-out">Zoom out</button>
        <output class="figure-scale" aria-label="Zoom level" aria-live="polite">1×</output>
        <button type="button" class="zoom-in">Zoom in</button>
        <button type="button" class="zoom-fit">Fit</button>
        <a download>Download SVG</a>
        <button type="button" class="dismiss" autofocus>Close</button>
      </div>
      <div class="figure-scroll" tabindex="0" role="region" aria-label="Scrollable figure">
        <img alt="">
      </div>
    `;
    const target = dialog.querySelector("img");
    const viewport = dialog.querySelector(".figure-scroll");
    const zoomIn = dialog.querySelector(".zoom-in");
    const zoomOut = dialog.querySelector(".zoom-out");
    const scale = dialog.querySelector(".figure-scale");
    target.src = image.src;
    target.alt = image.alt;
    dialog.querySelector("a").href = image.src;
    document.body.appendChild(dialog);

    let zoom = 1;
    let centerX = 0.5, centerY = 0.5;
    let layout;

    /** Keep the user's focal point even when rotation temporarily clamps a scroll offset. */
    function rememberPan() {
      if (!layout) return;
      const { clientWidth, clientHeight, scrollLeft, scrollTop, scrollWidth, scrollHeight } = viewport;
      // Layout may have changed before ResizeObserver runs. Ignore those scroll events
      // and the ones caused by our own clamped scrollTo below.
      if (clientWidth !== layout.width || clientHeight !== layout.height) return;
      if (scrollLeft !== layout.left) centerX = (scrollLeft + clientWidth / 2) / scrollWidth;
      if (scrollTop !== layout.top) centerY = (scrollTop + clientHeight / 2) / scrollHeight;
      layout.left = scrollLeft;
      layout.top = scrollTop;
    }
    viewport.addEventListener("scroll", rememberPan);

    /** Scale from the full, scrollbar-free viewport and keep the same point in view. */
    function resize() {
      const source = image.naturalWidth ? image : target;
      if (!dialog.open || !source.naturalWidth || !source.naturalHeight) return;
      const { width, height } = viewport.getBoundingClientRect();
      if (!width || !height) return;
      const fit = Math.min(width / source.naturalWidth, height / source.naturalHeight);

      target.style.width = source.naturalWidth * fit * zoom + "px";
      target.style.height = source.naturalHeight * fit * zoom + "px";

      // Read after layout so classic scrollbars count against the visible area.
      const { clientWidth, clientHeight, scrollWidth, scrollHeight } = viewport;
      viewport.scrollTo(centerX * scrollWidth - clientWidth / 2, centerY * scrollHeight - clientHeight / 2);
      layout = { width: clientWidth, height: clientHeight, left: viewport.scrollLeft, top: viewport.scrollTop };
    }

    /** Apply a half-step between 1× and 4×, announcing only user-driven changes. */
    function setZoom(value) {
      rememberPan();
      if (value === 1) centerX = centerY = 0.5;
      zoom = value;
      scale.value = zoom + "×";
      zoomIn.disabled = zoom >= 4;
      zoomOut.disabled = zoom <= 1;
      resize();
    }
    zoomIn.addEventListener("click", () => setZoom(zoom + 0.5));
    zoomOut.addEventListener("click", () => setZoom(zoom - 0.5));
    dialog.querySelector(".zoom-fit").addEventListener("click", () => setZoom(1));
    dialog.querySelector(".dismiss").addEventListener("click", () => dialog.close());
    dialog.addEventListener("click", (event) => { if (event.target === dialog) dialog.close(); });
    // Some WebKit builds leave the dialog open when a zoom control has focus.
    const listener = new AbortController();
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && dialog.open) {
        event.preventDefault();
        dialog.close();
      }
    }, { signal: listener.signal });
    const observer = new ResizeObserver(resize);
    dialog.addEventListener("close", () => {
      observer.disconnect();
      listener.abort();
      dialog.remove();
      opener.focus({ preventScroll: true });
    });
    if (!image.naturalWidth) target.addEventListener("load", resize, { once: true, signal: listener.signal });
    dialog.showModal();
    setZoom(1);
    observer.observe(viewport, { box: "border-box" });
  }

  /** Give each standalone Sphinx figure explicit controls, preserving normal link gestures. */
  function addFigureControls(image) {
    const link = image.closest("a");
    if (link && link.href !== image.src) return;
    const controls = document.createElement("div");
    controls.className = "figure-controls";
    controls.innerHTML = '<button type="button" aria-haspopup="dialog">Expand figure</button><a download>Download SVG</a>';
    controls.querySelector("a").href = image.src;
    const expand = controls.querySelector("button");
    expand.addEventListener("click", () => expandFigure(image, expand));
    (link || image).addEventListener("click", (event) => {
      if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      event.preventDefault();
      expandFigure(image, link || expand);
    });
    (link || image).after(controls);
  }

  /**
   * Finish the menus of the theme, which opens and closes them with their buttons and closes them all on a click on the
   * page. Escape closes them too and gives the button of the last one the focus back. A menu over the page opened with
   * the keyboard takes the focus, and closes when a section is chosen or the window grows to where it has a place
   * beside the page. A menu and a list of the header close when the focus leaves them.
   */
  function finishMenus() {
    const open = () => (document.body.dataset.expanded ?? "").split(" ").filter(Boolean);
    /** The button of a menu is the one outside it; an overlay beside it and a cross inside it close it too. */
    const buttonOf = menu => [...document.querySelectorAll(`button[aria-controls="${menu}"]`)].find(button => !button.closest("#" + menu));
    // The theme leaves aria-hidden on a menu it has closed, also where the menu has a place of its own and is in view.
    const shown = new MutationObserver(changes => {
      for (const { target } of changes) if (target.getAttribute("aria-hidden") === "true") target.removeAttribute("aria-hidden");
    });

    for (const [menu, width] of [["head-nav", 768], ["lside", 1024], ["rside", 1280]]) {
      const panel = document.getElementById(menu);
      if (!panel) continue;
      shown.observe(panel, { attributeFilter: ["aria-hidden"] });
      matchMedia(`(min-width: ${width}px)`).addEventListener("change", () => {
        if (open().includes(menu)) document.body.click();
      });
    }
    for (const menu of ["head-nav", "lside", "rside"]) {
      const panel = document.getElementById(menu), button = buttonOf(menu);
      if (!panel || !button) continue;
      button.addEventListener("click", event => {
        // A click of the keyboard has no count. The theme opens the menu in this same event.
        if (!event.detail) setTimeout(() => open().includes(menu) && (panel.querySelector("a.current") ?? panel.querySelector("a"))?.focus());
      });
      for (const part of [panel, button]) part.addEventListener("focusout", ({ relatedTarget: to }) => {
        // The search opens over the menu and gives the focus back.
        const kept = !to || to === button || panel.contains(to) || to.closest("dialog");
        if (!kept && open().includes(menu)) document.body.click();
      });
    }
    document.querySelector("#rside .rside-close")?.addEventListener("click", () => buttonOf("rside")?.focus({ preventScroll: true }));
    document.querySelector("#rside .localtoc")?.addEventListener("click", event => {
      if (event.target.closest("a") && open().includes("rside")) document.body.click();
    });

    // The lists of the header fold from this width on. In the menu of a phone they are open and their buttons are titles.
    const folds = matchMedia("(min-width: 768px)");
    for (const button of document.querySelectorAll(".sy-head-links button.js-menu")) {
      const list = document.getElementById(button.getAttribute("aria-controls"));
      if (list) shown.observe(list, { attributeFilter: ["aria-hidden"] });
      const tell = () => folds.matches ? button.setAttribute("aria-expanded", "false") : button.removeAttribute("aria-expanded");
      tell();
      folds.addEventListener("change", () => {
        if (open().includes(button.getAttribute("aria-controls"))) document.body.click();
        tell();
      });
      button.addEventListener("click", event => { if (!folds.matches) event.stopImmediatePropagation(); }, true);
      button.parentElement.addEventListener("focusout", event => {
        const kept = !event.relatedTarget || button.parentElement.contains(event.relatedTarget);
        if (!kept && open().includes(button.getAttribute("aria-controls"))) button.click();
      });
    }

    document.addEventListener("keydown", event => {
      const menu = open().at(-1);
      // The search and the enlarged figure close with Escape before the menu under them.
      if (event.key !== "Escape" || !menu || event.defaultPrevented || document.querySelector("dialog[open]")) return;
      document.body.click();
      buttonOf(menu)?.focus({ preventScroll: true });
    });
  }

  /** Print in the light colours: paper has no dark ground, and a browser leaves the ground of the page out. */
  function printInLight() {
    const root = document.documentElement;
    let chosen = null;
    window.addEventListener("beforeprint", () => {
      if (!root.classList.contains("dark")) return;
      chosen = root.dataset.colorMode || "auto";
      window.setColorMode("light");
    });
    window.addEventListener("afterprint", () => {
      if (chosen) window.setColorMode(chosen);
      chosen = null;
    });
  }

  /** The place the address points to, if the page has it. */
  function addressed() {
    try {
      return document.getElementById(decodeURIComponent(location.hash.slice(1)));
    } catch {
      return null; // a "%" that encodes nothing
    }
  }

  /**
   * Keep the place the address points to in view while the charts above it draw and push it down, until the reader
   * moves. A page that is shown again stands where the reader left it instead.
   */
  function holdTarget() {
    const root = document.documentElement;
    let holds = Boolean(addressed()) && performance.getEntriesByType("navigation")[0]?.type === "navigate";
    let height = root.scrollHeight;
    let jumped = false; // a link gave the address, and the reader has not moved since
    /** Whether the target is where an address brings it: under the header, or as near to it as the end of the page lets it. */
    const stands = () => {
      const target = addressed();
      if (!target) return false;
      const margin = parseFloat(getComputedStyle(target).scrollMarginTop) + (parseFloat(getComputedStyle(root).scrollPaddingTop) || 0);
      const short = target.getBoundingClientRect().top - margin;
      return Math.abs(short) < 2 || (short > 0 && window.scrollY + window.innerHeight > root.scrollHeight - 2);
    };
    const watcher = new ResizeObserver(() => {
      addressed()?.scrollIntoView();
      height = root.scrollHeight;
    });
    const hold = () => {
      holds = true;
      height = root.scrollHeight;
      // The browser brings the page to the target itself until it has loaded.
      if (document.readyState !== "complete") return;
      addressed()?.scrollIntoView();
      watcher.observe(document.body);
    };
    const release = () => {
      holds = jumped = false;
      watcher.disconnect();
    };
    for (const move of ["wheel", "touchstart", "pointerdown", "keydown", "click"]) {
      window.addEventListener(move, release, { passive: true });
    }
    // A drag of the scroll bar moves a page of the same height. The browser moves one that has grown or shrunk.
    window.addEventListener("scroll", () => {
      if (!holds) return;
      if (!stands() && root.scrollHeight === height) release();
      height = root.scrollHeight;
    }, { passive: true });
    // A link within the page brings its target into view, a step back in the history the place the reader left. A chart
    // can draw before hashchange and push the target away, so the kind of the navigation tells them apart, not the place.
    window.navigation?.addEventListener("navigate", ({ hashChange, navigationType }) => {
      if (navigationType === "traverse") release();
      else jumped = hashChange;
    });
    // A browser that does not tell the kind has only the place.
    window.addEventListener("hashchange", () => ((jumped ? addressed() : stands()) ? hold : release)());
    window.addEventListener("load", () => holds && hold());
  }

  /**
   * Open the folds around the place an address points to and bring it into view; not every browser does.
   * An entry of the API reference with one fold of its own shows that too.
   */
  function revealTarget() {
    const target = addressed();
    const folds = [];
    for (let fold = target?.closest("details"); fold; fold = fold.parentElement.closest("details")) {
      if (!fold.open) folds.push(fold);
    }
    const own = target?.closest("dt.sig")?.parentElement.querySelectorAll(":scope > dd > .api-fold") ?? [];
    if (own.length === 1 && !own[0].open) folds.push(own[0]);
    if (!folds.length) return;
    folds.forEach(fold => { fold.open = true; });
    target.scrollIntoView();
  }

  /**
   * Write the names that a full-text search looked for in one piece. A name that may break at the end of a line is in
   * several (line_breaks.py), and Sphinx, which marks the words of the search next, finds a word only inside one.
   */
  function joinSoughtNames() {
    const sought = localStorage.getItem("sphinx_highlight_terms") || new URLSearchParams(location.search).get("highlight");
    const words = sought?.toLowerCase().split(/\s+/).filter(Boolean) ?? [];
    if (!words.length) return;
    for (const joint of document.querySelectorAll(".pre > wbr:first-of-type")) {
      const name = joint.parentNode;
      if (words.some(word => name.textContent.toLowerCase().includes(word))) name.textContent = name.textContent;
    }
  }

  if (window.tmhpGlossary) window.tmhpGlossary.attach();
  document.querySelectorAll(".model-picker").forEach(enablePicker);
  document.querySelectorAll('.yue figure img[src$=".svg"]').forEach(addFigureControls);
  finishMenus();
  printInLight();
  window.addEventListener("hashchange", revealTarget);
  holdTarget();
  revealTarget();
  joinSoughtNames();
})();
