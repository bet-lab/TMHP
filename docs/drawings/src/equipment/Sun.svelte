<svelte:options namespace="svg" />
<script>
  import { polar, series } from "../kit/grid.js";
  let { x, y, radius = 13 } = $props();
  const rays = $derived(
    series(0, 30, 12)
      .map((angle, i) => `M${polar(radius + 5, angle).join(" ")}L${polar(radius + (i % 2 ? 9 : 12.5), angle).join(" ")}`)
      .join(""),
  );
</script>

<g transform="translate({x} {y})">
  <circle fill="url(#sd-glow)" r={radius * 2.9} />
  <path class="sd-ray" d={rays} />
  <circle class="sd-sun-disc" fill="url(#sd-sun)" r={radius} />
</g>
