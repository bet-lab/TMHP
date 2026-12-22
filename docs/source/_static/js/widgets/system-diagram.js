/** Choose a part of a machine drawing, on the drawing or in the list under it, and switch between its views.
 *  Everything is on the page already: this script only opens, hides and dims. */
(function () {
  "use strict";

  /** Where the panels become a list whose entries open one by one; the stylesheet has the same width. */
  const PHONE = 620;

  /** Keep the drawing, the row of parts and the panels of one view on the same part. */
  function enableView(view) {
    const figure = view.closest(".system-diagram");
    const drawing = view.querySelector(".sd-drawing");
    const inputs = [...view.querySelectorAll(".sd-parts input")];
    const panels = [...view.querySelectorAll(".sd-panel")];
    const pieces = [...drawing.querySelectorAll(".sd-part, .sd-label, .sd-badges > g")];
    if (!panels.length) return;
    let chosen = "machine";
    let list = null;

    /** The part a piece of the drawing belongs to. */
    function partOf(piece) {
      return piece.dataset.part || piece.dataset.of || piece.dataset.badge;
    }

    /** Open the panel of `part`, or none, and let the other parts of the drawing step back. */
    function choose(part) {
      chosen = part;
      for (const panel of panels) panel.open = panel.dataset.part === part;
      for (const input of inputs) input.checked = input.value === part;
      drawing.classList.toggle("is-focused", part !== null && part !== "machine");
      for (const piece of pieces) piece.classList.toggle("is-chosen", partOf(piece) === part);
    }

    /** The part under a pointer: what it hit, else the smallest part whose outline surrounds it. */
    function partAt(event) {
      const piece = event.target.closest(".sd-part, .sd-label, .sd-badges > g");
      if (piece) return partOf(piece);
      const around = pieces
        .filter((candidate) => candidate.matches(".sd-part"))
        .map((candidate) => ({ part: partOf(candidate), box: candidate.getBoundingClientRect() }))
        .filter(({ box }) => event.clientX > box.left && event.clientX < box.right
          && event.clientY > box.top && event.clientY < box.bottom)
        .sort((a, b) => a.box.width * a.box.height - b.box.width * b.box.height);
      return around[0]?.part || "machine";
    }

    drawing.classList.add("is-live");
    drawing.addEventListener("click", (event) => {
      const part = partAt(event);
      choose(part !== chosen ? part : list ? null : "machine");
      // On a phone the panel is an entry of a list that may lie below the screen.
      panels.find((panel) => panel.open)?.scrollIntoView({ block: "nearest" });
    });
    // The list of a phone starts closed, a wide column always shows one panel.
    new ResizeObserver(() => {
      const narrow = figure.clientWidth <= PHONE;
      if (list === narrow) return;
      list = narrow;
      if (list && chosen === "machine") choose(null);
      else if (!list && chosen === null) choose("machine");
      view.querySelector(".sd-panels").classList.add("is-live");
    }).observe(figure);
    for (const input of inputs) input.addEventListener("change", () => choose(input.value));
    // A browser may restore the choice of an earlier visit without an event.
    window.addEventListener("pageshow", () => choose(chosen));
    for (const panel of panels) {
      panel.addEventListener("toggle", () => {
        const { part } = panel.dataset;
        if (panel.open && part !== chosen) choose(part);
        else if (!panel.open && part === chosen) choose(null);
      });
    }
  }

  /** Show the view that has the chosen options; an option that the choice before it rules out disappears. */
  function enableChoices(figure) {
    const rows = [...figure.querySelectorAll(".sd-choice")];
    const views = [...figure.querySelectorAll(".sd-view")];
    if (!rows.length) return;
    const options = views.map((view) => JSON.parse(view.dataset.options));

    /** Read the rows from the first to the last, each among the views the earlier ones left. */
    function update() {
      let left = options;
      rows.forEach((row, i) => {
        const inputs = [...row.querySelectorAll("input")];
        const offered = inputs.filter((input) => left.some((option) => option[i] === input.value));
        for (const input of inputs) input.parentElement.hidden = !offered.includes(input);
        if (!offered.some((input) => input.checked)) offered[0].checked = true;
        const { value } = offered.find((input) => input.checked);
        left = left.filter((option) => option[i] === value);
      });
      views.forEach((view, i) => {
        view.classList.toggle("is-shown", options[i] === left[0]);
        view.classList.toggle("is-hidden", options[i] !== left[0]);
      });
    }
    figure.querySelector(".sd-choices").addEventListener("change", update);
    // A browser may restore the options of an earlier visit without an event.
    window.addEventListener("pageshow", update);
    update();
  }

  for (const figure of document.querySelectorAll(".system-diagram")) {
    enableChoices(figure);
    figure.querySelectorAll(".sd-view").forEach(enableView);
  }
})();
