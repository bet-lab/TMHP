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

  /** Open a scalable copy of a local SVG, leaving the original link and caption intact. */
  function expandFigure(image) {
    const dialog = document.createElement("dialog");
    dialog.className = "figure-viewer";
    dialog.setAttribute("aria-label", "Expanded figure");
    dialog.innerHTML = `
      <div class="figure-controls">
        <button type="button" class="zoom-out">Zoom out</button>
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
    target.src = image.src;
    target.alt = image.alt;
    dialog.querySelector("a").href = image.src;
    document.body.appendChild(dialog);

    let zoom = 1;
    /** At fit, constrain both dimensions. Larger settings allow panning on either axis. */
    function resize(value) {
      zoom = value;
      target.style.width = zoom * 100 + "%";
      target.style.maxHeight = zoom === 1 ? "100%" : "none";
      zoomIn.disabled = zoom >= 4;
      zoomOut.disabled = zoom <= 1;
      if (zoom === 1) viewport.scrollTo(0, 0);
    }
    zoomIn.addEventListener("click", () => resize(zoom + 0.5));
    zoomOut.addEventListener("click", () => resize(zoom - 0.5));
    dialog.querySelector(".zoom-fit").addEventListener("click", () => resize(1));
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
    dialog.addEventListener("close", () => {
      listener.abort();
      dialog.remove();
    });
    resize(1);
    dialog.showModal();
  }

  /** Give each standalone Sphinx figure explicit controls, preserving normal link gestures. */
  function addFigureControls(image) {
    const link = image.closest("a");
    if (link && link.href !== image.src) return;
    const controls = document.createElement("div");
    controls.className = "figure-controls";
    controls.innerHTML = '<button type="button" aria-haspopup="dialog">Expand figure</button><a download>Download SVG</a>';
    controls.querySelector("a").href = image.src;
    controls.querySelector("button").addEventListener("click", () => expandFigure(image));
    if (link) {
      link.addEventListener("click", (event) => {
        if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
        event.preventDefault();
        expandFigure(image);
      });
    }
    (link || image).after(controls);
  }

  if (window.tmhpGlossary) window.tmhpGlossary.attach();
  document.querySelectorAll(".model-picker").forEach(enablePicker);
  document.querySelectorAll('.yue figure img[src$=".svg"]').forEach(addFigureControls);
})();
