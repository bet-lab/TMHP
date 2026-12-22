<svelte:options namespace="svg" />
<!-- A shower head and its water; the origin is where the arm ends, above the head. -->
<script>
  import { series } from "../kit/grid.js";
  let { x, y } = $props();
  const jets = series(-12, 6, 5);
</script>

<g transform="translate({x} {y})">
  <path class="sd-jet" d={jets.map((at, i) => `M${at * 0.9} ${17 + (i % 2) * 5}L${at * 1.1} ${50 - (i % 2) * 6}`).join("")} />
  <path class="sd-edge" fill="url(#sd-steel)" d="M-3.500-2h7v5h-7z" />
  <path class="sd-edge" fill="url(#sd-steel)" d="M-4 2h8c1 4 11 4 12 10v2h-32v-2c1-6 11-6 12-10z" />
  <path class="sd-hair" d="M-16 11.500h32" />
</g>
