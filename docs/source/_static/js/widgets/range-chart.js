/**
 * A range for each of several things, on one axis: how far each refrigerant or each loop liquid goes.
 *
 * The data file gives `x` ({name, unit, domain, ticks}), `keys` for the legend and `rows` ({name, text, segments,
 * marks}). A segment is {from, to, role, label}, a mark {at, kind, label} with the kind tick, dot or open. The `text` of a row
 * stands at its right end; `right` gives it room, as `left` does for the names. `bands` shade a stretch of the axis
 * and `marks` ({at}) rule a dashed line at one place on it, such as zero.
 */
(() => {
  "use strict";
  const { define, svg, html, frame, color, annotate, legend } = window.tmhpCharts;

  define("range-chart", (view, data) => width => {
    // Beside the bars where there is room for the names, above them on a phone.
    const beside = width >= 560;
    const left = beside ? data.left ?? 140 : 8;
    const right = beside ? data.right ?? 12 : 12;
    const pitch = beside ? 32 : 48;
    const top = data.bands?.length ? 26 : 8;
    const plot = frame({
      width,
      height: top + data.rows.length * pitch + 48,
      x: { ...data.x, name: data.x.name + (data.x.unit ? " [" + data.x.unit + "]" : "") },
      y: { domain: [data.rows.length, 0], ticks: [] },
      margin: { left, right, top },
    });
    annotate(plot, { bands: (data.bands ?? []).map(band => ({ ...band, label: null })), marks: data.marks });
    for (const band of data.bands ?? []) {
      const middle = (plot.x(band.from) + plot.x(band.to)) / 2;
      plot.over.append(svg("text", { class: "tc-note", x: middle, y: 14, "text-anchor": "middle" }, band.label));
    }
    data.rows.forEach((row, i) => {
      const y = plot.y(i) + (beside ? pitch / 2 : 32);
      plot.over.append(svg("text", { class: "tc-row", x: beside ? 0 : left, y: beside ? y + 4.5 : y - 14 }, row.name));
      if (row.text) plot.over.append(svg("text", { class: "tc-note", x: width - (beside ? 0 : right), y: beside ? y + 4.5 : y - 14, "text-anchor": "end" }, row.text));
      plot.plot.append(svg("line", { class: "tc-rail", x1: plot.left, x2: plot.right, y1: y, y2: y }));
      for (const part of row.segments ?? []) {
        const [from, to] = [part.from, part.to].map(plot.x);
        plot.plot.append(svg("rect", { class: "tc-bar", x: from, y: y - 7, width: Math.max(1, to - from), height: 14, rx: 3, style: color(part.role) }));
        // A label needs about 7 px for each character; one that does not fit is in the table.
        if (part.label && to - from > part.label.length * 7 + 10) {
          plot.over.append(svg("text", { class: "tc-in-bar", x: (from + to) / 2, y: y + 4.5, "text-anchor": "middle" }, part.label));
        }
      }
      for (const mark of row.marks ?? []) {
        const x = plot.x(mark.at);
        plot.over.append(mark.kind === "tick" ? svg("line", { class: "tc-tick-mark", x1: x, x2: x, y1: y - 10, y2: y + 10 })
          : svg("circle", { class: mark.kind === "open" ? "tc-open" : "tc-dot", cx: x, cy: y, r: 4.5, style: color(mark.role ?? "ink") }));
        if (mark.label) plot.over.append(svg("text", { class: "tc-note tc-note-back", x: x + 8, y: y + 4.5 }, mark.label));
      }
    });
    view.replaceChildren(...[data.keys && legend(data.keys), html("div", {}, plot.root)].filter(Boolean));
  });
})();
