// The lines every machine shares, so that a part sits in the same place in all of them. One unit is one pixel at the
// width the documentation shows the drawing at.
export const WIDTH = 800;

/** Heights: the electricity line, the discharge run over the compressor, the level at which suction enters it. */
export const POWER = 22;
export const TOP = 52;
export const SUCTION = 138;
/** The two levels at which a stream passes a heat exchanger, and the run with the expansion valve. */
export const UPPER = 230;
export const LOWER = 330;
export const BOTTOM = 372;
/** Where the equipment stands. */
export const FLOOR = 408;

/** Centre lines: source exchanger, the two risers of the cycle with compressor and valve between, demand exchanger. */
export const SOURCE = 258;
export const LEFT = 322;
export const AXIS = 396;
export const RIGHT = 470;
export const DEMAND = 532;

/** The outline of a plate heat exchanger. */
export const EXCHANGER = { width: 64, top: 206, height: 148 };

/** A path through `points`, whose segments are horizontal or vertical, with rounded corners. */
export function run(points, radius = 12) {
  const towards = ([ax, ay], [bx, by]) => {
    const length = Math.abs(ax - bx) + Math.abs(ay - by);
    const step = Math.min(radius, length / 2) / length;
    return [bx + (ax - bx) * step, by + (ay - by) * step];
  };
  const parts = [`M${points[0].join(" ")}`];
  for (let i = 1; i < points.length - 1; i += 1) {
    const start = towards(points[i - 1], points[i]);
    const end = towards(points[i + 1], points[i]);
    parts.push(`L${start.join(" ")}Q${points[i].join(" ")} ${end.join(" ")}`);
  }
  parts.push(`L${points.at(-1).join(" ")}`);
  return parts.join("");
}

export const TURN = { right: 0, down: 90, left: 180, up: 270 };

/** `count` numbers from `from`, `step` apart. */
export const series = (from, step, count) => Array.from({ length: count }, (_, i) => from + i * step);

/** The point at `radius` and `degrees` clockwise from the right. */
export const polar = (radius, degrees) => {
  const angle = (degrees * Math.PI) / 180;
  return [radius * Math.cos(angle), radius * Math.sin(angle)].map((value) => Math.round(value * 10) / 10);
};

/** A fan blade from `hub` to `tip`, swept forward by `sweep` degrees; it is `root` degrees wide at the hub, `width` at
 *  the tip. */
export function blade({ hub, tip, sweep, root, width }) {
  const steps = series(0, 1 / 8, 9);
  const edge = (t, back) => polar(hub + (tip - hub) * t, sweep * t ** 1.5 - back * (root + (width - root) * t));
  const lead = steps.map((t) => edge(t, 0).join(" "));
  const trail = steps.map((t) => edge(1 - t, 1).join(" "));
  return `M${lead.join("L")}A${tip} ${tip} 0 0 0 ${trail.join("L")}Z`;
}
