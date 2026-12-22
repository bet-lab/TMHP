<svelte:options namespace="svg" />
<!-- A finned-tube coil: one tube that passes the fins `passes` times (an even number, so that both ends are on the same
     side), between two end sheets. `x`, `y`, `width` and `height` are the fin pack; `ends` are the levels at which the
     tube leaves on the right (`side="right"`) or on the left. -->
<script>
  import { series } from "../kit/grid.js";
  let { x, y, width, height, passes = 8, stream, side = "right" } = $props();
  const pitch = $derived(height / passes);
  const rows = $derived(series(y + pitch / 2, pitch, passes));
  const near = $derived(side === "right" ? x + width : x);
  const far = $derived(side === "right" ? x : x + width);
  const out = $derived(side === "right" ? 1 : -1);
  // Down the coil: over to the far side, round a bend, back, round the next.
  const tube = $derived(
    rows.reduce((path, row, i) => {
      const [end, turn] = i % 2 ? [near, out] : [far, -out];
      const bend = i < passes - 1 ? `A${pitch / 2} ${pitch / 2} 0 0 ${turn > 0 ? 1 : 0} ${end} ${row + pitch}` : "";
      return `${path}H${end}${bend}`;
    }, `M${near + out * 6} ${rows[0]}`) + `H${near + out * 6}`,
  );
</script>

<g>
  <g class="sd-tube">
    <path class="sd-wall" d={tube} />
    <path class="sd-medium" stroke="url(#sd-{stream})" d={tube} />
    <path class="sd-shine" d={tube} />
  </g>
  <g transform="translate({x} {y})">
    <rect fill="url(#sd-fins)" {width} {height} />
    <path class="sd-tube-shadow" d={rows.map((row) => `M0 ${row - y}h${width}`).join("")} />
  </g>
  <path class="sd-fine" fill="url(#sd-steel)" d="M{x - 2.500} {y - 2}h4v{height + 4}h-4zM{x + width - 1.500} {y - 2}h4v{height + 4}h-4z" />
</g>
