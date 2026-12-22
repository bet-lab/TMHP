<svelte:options namespace="svg" />
<!-- The ground in section: turf, topsoil and three layers below, across the drawing. -->
<script>
  import { FLOOR } from "../kit/grid.js";
  let { left, right, depth } = $props();
  const wave = (y, rise) => {
    const span = (right - left) / 4;
    return `M${left} ${y}` + [1, -1, 1, -1].map((sign) => `q${span / 2} ${sign * rise} ${span} 0`).join("");
  };
  const layer = (y, rise) => `${wave(y, rise)}V${depth}H${left}Z`;
  const blades = "q4 3 8 0".repeat(Math.ceil((right - left) / 8));
</script>

<g>
  <rect class="sd-soil-1" x={left} y={FLOOR} width={right - left} height={depth - FLOOR} />
  <path class="sd-soil-2" d={layer(FLOOR + 30, 7)} />
  <path class="sd-soil-3" d={layer(FLOOR + 62, -8)} />
  <path class="sd-soil-4" d={layer(FLOOR + 96, 8)} />
  <rect fill="url(#sd-grit)" x={left} y={FLOOR + 8} width={right - left} height={depth - FLOOR - 8} />
  <path class="sd-turf" d="M{left} {FLOOR}v4{blades}v-4z" />
</g>
