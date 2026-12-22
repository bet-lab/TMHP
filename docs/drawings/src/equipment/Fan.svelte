<svelte:options namespace="svg" />
<!-- An axial fan behind its guard. The origin is the hub. The blades are a group of their own, so that a page can turn
     them. -->
<script>
  import { blade, polar, series } from "../kit/grid.js";
  let { x, y, radius = 66 } = $props();
  const shape = $derived(blade({ hub: 10, tip: radius - 6, sweep: 62, root: 44, width: 74 }));
  const rings = $derived(series(radius * 0.32, radius * 0.135, 5));
  const spokes = $derived(
    series(0, 30, 12)
      .map((angle) => `M${polar(radius * 0.2, angle).join(" ")}L${polar(radius - 1, angle + 14).join(" ")}`)
      .join(""),
  );
</script>

<g transform="translate({x} {y})">
  <circle class="sd-edge" fill="url(#sd-steel)" r={radius + 5} />
  <circle class="sd-fine" fill="url(#sd-well)" r={radius} />
  <g class="sd-rotor">
    {#each [0, 120, 240] as angle}
      <path class="sd-fine" fill="url(#sd-blade)" d={shape} transform="rotate({angle})" />
    {/each}
    <circle class="sd-fine" fill="url(#sd-steel)" r="13" />
    <circle class="sd-fine" fill="url(#sd-shell)" r="7" />
  </g>
  <g class="sd-guard">
    {#each rings as ring}<circle r={ring} />{/each}
    <path d={spokes} />
  </g>
</g>
