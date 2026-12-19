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

  let lastWidth;

  /** Intersect a centreline with the box or a parallel boundary just outside it. */
  function port(box, toward, gap = 0) {
    const dx = toward.x - box.x, dy = toward.y - box.y;
    const extent = Math.max(
      Math.abs(dx) / (box.width / 2 + gap),
      Math.abs(dy) / (box.height / 2 + gap),
    );
    return { x: box.x + dx / extent, y: box.y + dy / extent };
  }

  /** Set a line or a single left-to-down elbow with a fixed-size arrowhead in CSS pixels. */
  function draw(edge, start, tip, elbow = false) {
    const angle = Math.atan2(tip.y - start.y, elbow ? 0 : tip.x - start.x);
    const bend = elbow ? `H${tip.x + 8} Q${tip.x} ${start.y} ${tip.x} ${start.y + 8}` : "";
    const x = tip.x - 6 * Math.cos(angle), y = tip.y - 6 * Math.sin(angle);
    edge.querySelector("path").setAttribute("d", `M${start.x} ${start.y} ${bend} L${x} ${y}`);
    const arrow = edge.querySelector("polygon");
    arrow.setAttribute("points", "0,0 -8,-3.5 -8,3.5");
    arrow.setAttribute("transform", `translate(${tip.x} ${tip.y}) rotate(${angle * 180 / Math.PI})`);
  }

  /** Anchor the number at the exact centreline midpoint, with its phase outside the loop. */
  function placeState(state, x, y, centre, wrap) {
    state.setAttribute("transform", `translate(${x} ${y})`);
    const phase = state.querySelector(".cy-phase");
    const left = x < centre.x;
    phase.classList.toggle("cy-left", left);
    const offset = left ? -19 : 19;
    const second = phase.querySelector("tspan");
    phase.setAttribute("x", offset);
    phase.setAttribute("y", (y < centre.y ? -5 : 5) - (wrap && second ? 7 : 0));
    if (wrap && second) {
      second.setAttribute("x", offset);
      second.setAttribute("dy", 14);
    } else if (second) {
      second.removeAttribute("x");
      second.removeAttribute("dy");
    }
  }

  /** Lay out nodes and link annotations in the same unscaled coordinate system. */
  function layout() {
    // Preserve fractional widths introduced by the article's responsive padding.
    const width = viewport.getBoundingClientRect().width;
    if (!width || width === lastWidth) return;
    lastWidth = width;
    const portrait = width < 600;
    const inset = 7;
    const height = 54;
    const hxWidth = portrait ? Math.max(96, Math.min(126, Math.round(width / 3)))
      : Math.round(width * 0.16);
    const endWidth = portrait ? hxWidth : Math.min(136, 104 + Math.round((width - 600) / 3));
    const coreWidth = Math.min(144, Math.round(width * 0.48));
    const mid = width / 2;
    const left = portrait ? Math.max(inset + hxWidth / 2, mid - 184)
      : inset + endWidth + 50 + hxWidth / 2;
    const rise = 120;
    const top = inset + height / 2 + (portrait ? 82 : 0);
    const centre = { x: mid, y: top + rise };
    const bottom = centre.y + rise;
    const heat = portrait ? bottom + 74 : centre.y;
    const side = portrait ? left : inset + endWidth / 2;
    map.style.height = (portrait ? heat : bottom) + height / 2 + inset + "px";

    // Horizontal reflection gives the two heat exchangers and the two boundaries
    // identical spacing. On narrow screens the boundaries move below the loop.
    const boxes = {
      compressor: { x: mid, y: top, width: coreWidth, height },
      condenser: { x: width - left, y: centre.y, width: hxWidth, height },
      valve: { x: mid, y: bottom, width: coreWidth, height },
      evaporator: { x: left, y: centre.y, width: hxWidth, height },
      source: { x: side, y: heat, width: endWidth, height },
      sink: { x: width - side, y: heat, width: endWidth, height },
      solver: { x: portrait ? mid : side, y: inset + height / 2, width: portrait ? 136 : endWidth, height },
    };
    for (const button of nodes) {
      const box = boxes[button.dataset.component];
      Object.assign(button.style, {
        left: box.x - box.width / 2 + "px", top: box.y - box.height / 2 + "px",
        width: box.width + "px", height: box.height + "px",
      });
    }

    const gap = 4;
    const branch = left - hxWidth / 2 + 11;
    for (const edge of edges) {
      const from = boxes[edge.dataset.from], to = boxes[edge.dataset.to];
      const state = edge.querySelector(".cy-state");
      const label = edge.querySelector(".cy-heat");
      if (portrait && from === boxes.solver && to === boxes.evaporator) {
        draw(edge, { x: from.x - from.width / 2, y: from.y },
          { x: branch, y: to.y - to.height / 2 - gap }, true);
        continue;
      }
      const start = port(from, to), tip = port(to, from, gap);
      if (state) {
        placeState(state, (from.x + to.x) / 2, (from.y + to.y) / 2, centre, width < 394);
      }
      if (label && portrait) {
        // Route heat along the outer ports, leaving the phase labels inside them.
        const source = from === boxes.source;
        start.x = tip.x = source ? branch : width - branch;
        label.setAttribute("x", start.x + (source ? 23 : -23));
        label.setAttribute("y", bottom - 2);
      } else if (label) {
        // The two boxes can have different widths, so use the facing edges.
        label.setAttribute("x", (start.x + port(to, from).x) / 2);
        label.setAttribute("y", centre.y - 15);
      }
      draw(edge, start, tip);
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
