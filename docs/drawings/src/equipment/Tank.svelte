<svelte:options namespace="svg" />
<!-- A hot-water tank, cut open: the shell, the insulation, the vessel and its water. The water has one colour because
     the default tank model is fully mixed. `x` is its middle. -->
<script>
  import { FLOOR } from "../kit/grid.js";
  let { x, top, width = 104 } = $props();
  const bottom = FLOOR - 7;
  const inset = (by) => ({ x: x - width / 2 + by, y: top + by, width: width - 2 * by, height: bottom - top - 2 * by });
</script>

<g>
  <ellipse class="sd-shadow" cx={x} cy={FLOOR} rx={width / 2 + 8} ry="5" />
  <path class="sd-edge" fill="url(#sd-iron)" d="M{x - 38} {bottom - 4}h14v11h-14zM{x + 24} {bottom - 4}h14v11h-14z" />
  <rect class="sd-edge" fill="url(#sd-side)" {...inset(0)} rx="24" />
  <rect class="sd-fine" fill="url(#sd-foam)" {...inset(7)} rx="18" />
  <rect class="sd-vessel" fill="url(#sd-bath)" {...inset(15)} rx="11" />
  <path class="sd-gloss" d="M{x - width / 2 + 22} {top + 34}V{bottom - 40}" />
</g>
