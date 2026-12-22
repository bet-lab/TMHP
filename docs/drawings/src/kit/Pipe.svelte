<svelte:options namespace="svg" />
<!-- A pipe through `points` and what flows in it: a wall, the medium and a highlight, then an arrowhead at each of
     `arrows`, `[x, y, direction]`. `medium` names the colour: hot and warm on the high-pressure side of the cycle, cool
     and cold on the low-pressure side, water, mains, brine. -->
<script>
  import { run, TURN } from "./grid.js";
  let { points, medium, arrows = [], radius = 12, thin = false } = $props();
  const d = $derived(run(points, radius));
</script>

<g class="sd-pipe sd-{medium}" class:sd-thin={thin}>
  <path class="sd-wall" {d} />
  <path class="sd-medium" {d} />
  <path class="sd-shine" {d} />
  {#each arrows as [x, y, direction]}
    <path class="sd-arrow" d="M-6.5 -8L8 0L-6.5 8L-3.2 0Z" transform="translate({x} {y}) rotate({TURN[direction]})" />
  {/each}
</g>
