/** Heating-mode flow, laid out in CSS pixels so labels stay legible at narrow widths. */
(() => {
  "use strict";
  const root = document.getElementById("cy-arch");
  if (!root || root.dataset.initialized) return;
  const viewport = root.querySelector("#cy-arch-viewport");
  const map = root.querySelector(".cy-map");
  const nodes = [...map.querySelectorAll("button[data-component]")];
  const edges = [...map.querySelectorAll("g[data-from]")];
  const panels = root.querySelectorAll("#cy-arch-info > [data-panel]");
  root.dataset.initialized = "true";

  function select(name) {
    const neighbours = new Set();
    for (const edge of edges) {
      const { from, to } = edge.dataset;
      const connected = from === name || to === name;
      edge.classList.toggle("cy-connected", connected);
      if (connected) neighbours.add(from === name ? to : from);
    }
    for (const button of nodes) {
      button.setAttribute("aria-pressed", String(button.dataset.component === name));
      button.classList.toggle("cy-connected", neighbours.has(button.dataset.component));
    }
    for (const panel of panels) panel.hidden = panel.dataset.panel !== name;
  }

  // The fixed-size arrowhead also works on the short heat links beside the exchangers.
  function connect(from, to, x1, y1, x2, y2, elbow = false) {
    const edge = edges.find(edge => edge.dataset.from === from && edge.dataset.to === to);
    const angle = Math.atan2(y2 - y1, elbow ? 0 : x2 - x1);
    const bend = elbow ? `H${x2 + 10} Q${x2} ${y1} ${x2} ${y1 + 10}` : "";
    edge.querySelector("path").setAttribute("d",
      `M${x1} ${y1} ${bend} L${x2 - 6 * Math.cos(angle)} ${y2 - 6 * Math.sin(angle)}`);
    const arrow = edge.querySelector("polygon");
    arrow.setAttribute("points", "0,0 -10,-5 -10,5");
    arrow.setAttribute("transform", `translate(${x2} ${y2}) rotate(${angle * 180 / Math.PI})`);
    const state = edge.querySelector(".cy-state");
    if (!state) return;
    const x = (x1 + x2) / 2, y = (y1 + y2) / 2;
    state.setAttribute("transform", `translate(${x} ${y})`);
    const phase = state.querySelector(".cy-phase");
    const left = x < map.clientWidth / 2;
    phase.classList.toggle("cy-left", left);
    const offset = left ? -17 : 17;
    phase.setAttribute("x", offset);
    const second = phase.querySelector("tspan");
    const wrap = second && map.clientWidth < 395;
    phase.setAttribute("y", (y < map.clientHeight / 2 ? -6 : 6) - (wrap ? 7 : 0));
    if (wrap) {
      second.setAttribute("x", offset);
      second.setAttribute("dy", 14);
    } else if (second) {
      second.removeAttribute("x");
      second.removeAttribute("dy");
    }
  }

  let lastWidth;
  function layout() {
    const width = viewport.clientWidth;
    if (!width || width === lastWidth) return;
    lastWidth = width;
    const narrow = width < 570;
    const mid = width / 2;
    const hxWidth = Math.max(96, Math.min(132, width * (narrow ? 0.32 : 0.17)));
    const sideWidth = narrow ? hxWidth : width * 0.18;
    const left = narrow ? hxWidth / 2 + 7 : width * 0.31;
    const right = width - left;
    const side = narrow ? left : sideWidth / 2 + 7;
    const solver = narrow ? mid : width * 0.17;
    const top = narrow ? 121 : 45;
    const centre = top + 106;
    const bottom = centre + 106;
    const heat = narrow ? bottom + 74 : centre;
    const branch = narrow ? 18 : left - hxWidth / 2 + 10;
    map.style.height = (narrow ? heat + 34 : bottom + 44) + "px";

    // Centres and widths of the buttons. In portrait the heat links run vertically
    // outside the diamond, leaving the same clockwise path and tab order.
    const boxes = {
      compressor: [mid, top, 140],
      condenser: [right, centre, hxWidth],
      valve: [mid, bottom, 146],
      evaporator: [left, centre, hxWidth],
      source: [side, heat, sideWidth],
      sink: [width - side, heat, sideWidth],
      solver: [solver, 34, 142],
    };
    for (const button of nodes) {
      const [x, y, w] = boxes[button.dataset.component];
      Object.assign(button.style, {
        left: x - w / 2 + "px", top: y - 27 + "px", width: w + "px", height: "54px",
      });
    }
    connect("evaporator", "compressor", left + 17, centre - 27, mid - 23, top + 29);
    connect("compressor", "condenser", mid + 23, top + 27, right - 17, centre - 29);
    connect("condenser", "valve", right - 17, centre + 27, mid + 23, bottom - 29);
    connect("valve", "evaporator", mid - 23, bottom - 27, left + 17, centre + 29);
    if (narrow) {
      connect("source", "evaporator", branch, heat - 27, branch, centre + 29);
      connect("condenser", "sink", width - branch, centre + 27, width - branch, heat - 29);
      connect("solver", "compressor", mid, 61, mid, top - 29);
      connect("solver", "evaporator", mid - 71, 34, branch, centre - 29, true);
    } else {
      connect("source", "evaporator", side + sideWidth / 2, centre, left - hxWidth / 2 - 2, centre);
      connect("condenser", "sink", right + hxWidth / 2, centre, width - side - sideWidth / 2 - 2, centre);
      connect("solver", "compressor", solver + 71, 34, mid - 72, top);
      connect("solver", "evaporator", solver - 18, 59, branch, centre - 29);
    }
    fit();
  }

  let scale = 1, x = 0, y = 0;
  function transform() {
    // Keep the view within the diagram so a long drag cannot lose the graph.
    x = Math.max(viewport.clientWidth * (1 - scale), Math.min(0, x));
    y = Math.max(viewport.clientHeight * (1 - scale), Math.min(0, y));
    map.style.transform = `translate(${x}px, ${y}px) scale(${scale})`;
    viewport.classList.toggle("cy-zoomed", scale > 1);
    const hint = root.querySelector(".cy-hint");
    hint.textContent = scale > 1 ? "Drag to pan" : lastWidth < 365 ? "Zoom to pan" : "Scroll or use + to zoom";
  }
  function fit() {
    scale = 1;
    transform();
  }
  function zoom(factor, cx = viewport.clientWidth / 2, cy = viewport.clientHeight / 2) {
    const next = Math.max(1, Math.min(2.5, scale * factor));
    if (next === scale) return false;
    x = cx - (cx - x) * next / scale;
    y = cy - (cy - y) * next / scale;
    scale = next;
    transform();
    return true;
  }
  root.querySelector("#cy-arch-fit").addEventListener("click", fit);
  root.querySelector("#cy-arch-zoom-in").addEventListener("click", () => zoom(1.25));
  root.querySelector("#cy-arch-zoom-out").addEventListener("click", () => zoom(0.8));
  viewport.addEventListener("wheel", event => {
    if (event.ctrlKey || event.metaKey || !event.deltaY) return;
    const rect = viewport.getBoundingClientRect();
    if (zoom(event.deltaY < 0 ? 1.12 : 1 / 1.12, event.clientX - rect.left, event.clientY - rect.top)) {
      event.preventDefault();
    }
  }, { passive: false });

  let drag;
  viewport.addEventListener("pointerdown", event => {
    if (scale === 1 || !event.isPrimary || event.button !== 0 || event.target.closest("button")) return;
    drag = { id: event.pointerId, dx: event.clientX - x, dy: event.clientY - y };
    viewport.setPointerCapture(drag.id);
    viewport.classList.add("cy-dragging");
  });
  viewport.addEventListener("pointermove", event => {
    if (event.pointerId !== drag?.id) return;
    x = event.clientX - drag.dx;
    y = event.clientY - drag.dy;
    transform();
  });
  viewport.addEventListener("lostpointercapture", event => {
    if (event.pointerId !== drag?.id) return;
    drag = null;
    viewport.classList.remove("cy-dragging");
  });

  for (const button of nodes) {
    button.addEventListener("click", () => select(button.dataset.component));
    button.addEventListener("focus", () => {
      if (scale > 1 && button.matches(":focus-visible")) fit();
    });
  }
  select("compressor");
  layout();
  new ResizeObserver(() => requestAnimationFrame(layout)).observe(viewport);
})();
