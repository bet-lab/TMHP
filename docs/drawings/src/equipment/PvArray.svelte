<svelte:options namespace="svg" />
<!-- Two photovoltaic modules on a stand. The origin is the middle of the lower edge. -->
<script>
  import { series } from "../kit/grid.js";
  let { x, y } = $props();
  const lean = 20;
  const height = 60;
  const at = (across, up) => [across + (lean * up) / height, -up];
  const module = (from) => `M${at(from, 0).join(" ")}L${at(from, height).join(" ")}L${at(from + 58, height).join(" ")}L${at(from + 58, 0).join(" ")}Z`;
  const cells = (from) =>
    series(from + 14.5, 14.5, 3).map((c) => `M${at(c, 2).join(" ")}L${at(c, height - 2).join(" ")}`).join("") +
    series(15, 15, 3).map((up) => `M${at(from + 2, up).join(" ")}L${at(from + 56, up).join(" ")}`).join("");
</script>

<g transform="translate({x} {y})">
  <path class="sd-stand" d="M-44 0v9M44 0v9M66-40L60 9M-52 9h122" />
  {#each [-60, 2] as from}
    <path class="sd-module" fill="url(#sd-screen)" d={module(from)} />
    <path class="sd-cells" d={cells(from)} />
  {/each}
  <path class="sd-glare" d="M-30-60h18L-32 0h-18zM36-60h9L25 0h-9z" />
</g>
