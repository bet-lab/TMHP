/**
 * Bars over categories such as the months, side by side or, with `stacked`, on one another.
 *
 * The data file gives `x` ({name, labels, at}), `y` ({name, unit, digits, domain}) and `series` ({name, role, values}).
 */
(() => {
  "use strict";
  const { define, svg, html, number, frame, follow, color, longest, extremes, reading, head, slider } = window.tmhpCharts;

  /** A bar with a rounded end; `foot` is the pixel height of its lower edge. */
  function bar(x, width, top, foot, role) {
    const radius = Math.min(3, width / 2, foot - top);
    return svg("path", {
      class: "tc-bar", style: color(role),
      d: "M" + x + " " + foot + "V" + (top + radius) + "q0 " + -radius + " " + radius + " " + -radius + "h" + (width - 2 * radius) + "q" + radius + " 0 " + radius + " " + radius + "V" + foot + "Z",
    });
  }

  define("bar-chart", (view, data) => {
    const count = data.x.labels.length;
    const totals = data.x.labels.map((_, i) => data.series.map(item => item.values[i] ?? 0));
    const highest = Math.max(...totals.map(values => data.stacked ? values.reduce((sum, value) => sum + value, 0) : Math.max(...values)));
    const now = reading("output", "tc-now");
    now.keep(longest(data.x.labels));
    const write = value => value === null ? "–" : number(value, data.y.digits ?? 0) + (data.y.unit ? " " + data.y.unit : "");
    const top = head(data.y.name, data.series.map(item => ({ ...item, mark: "fill", longest: longest(extremes(item.values).map(write)) })));
    const holder = html("div", { class: "tc-holder" });
    const cursor = slider(data.x.name, i => select(i));
    view.replaceChildren(html("p", { class: "tc-now-line" }, now.node), top.node, holder, cursor.node);
    let selected = data.x.at ?? 0;
    let select = () => {};

    return width => {
      const plot = frame({
        width, height: 240,
        x: { domain: [0, count], ticks: [] },
        y: { domain: data.y.domain ?? [0, highest * 1.06] },
        margin: { bottom: 28 },
      });
      const pitch = (plot.right - plot.left) / count;
      const group = Math.min(pitch * 0.72, data.stacked ? 30 : 26 * data.series.length);
      const shade = svg("rect", { class: "tc-cursor-step", y: plot.top - 4, width: pitch, height: plot.bottom - plot.top + 4 });
      plot.plot.append(shade);
      totals.forEach((values, i) => {
        const start = plot.left + pitch * (i + 0.5) - group / 2;
        let foot = plot.bottom;
        values.forEach((value, j) => {
          if (!value) return;
          const height = plot.bottom - plot.y(value);
          const wide = data.stacked ? group : group / values.length - 2;
          plot.plot.append(bar(data.stacked ? start : start + (group / values.length) * j + 1, wide, foot - height, foot, data.series[j].role));
          if (data.stacked) foot -= height + 2;
        });
        // Every label where they fit, else every second one.
        if (pitch >= 30 || i % 2 === 0) plot.over.append(svg("text", { x: plot.left + pitch * (i + 0.5), y: plot.bottom + 17, "text-anchor": "middle" }, data.x.labels[i]));
      });
      follow(plot.root, x => select(Math.floor((x - plot.left) / pitch)));
      holder.replaceChildren(plot.root);
      cursor.place(plot, totals.map((_, i) => plot.left + pitch * (i + 0.5)));
      select = i => {
        selected = Math.max(0, Math.min(count - 1, i));
        shade.setAttribute("x", plot.left + pitch * selected);
        now.show(data.x.labels[selected]);
        const texts = data.series.map(item => write(item.values[selected]));
        top.show(texts);
        cursor.set(selected, [data.x.labels[selected], ...texts.map((text, j) => data.series[j].name + " " + text)].join(", "));
      };
      select(selected);
    };
  });
})();
