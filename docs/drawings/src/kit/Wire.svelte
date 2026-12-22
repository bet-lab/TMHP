<svelte:options namespace="svg" />
<!-- An electric cable through `points`, whose segments are horizontal or vertical. A dot marks each of `joints`, an
     arrowhead each of `arrows`, `[x, y, direction]`. -->
<script>
  import { run, TURN } from "./grid.js";
  let { points, joints = [], arrows = [] } = $props();
</script>

<g class="sd-wire">
  <path d={run(points, 8)} />
  {#each joints as [x, y]}<circle cx={x} cy={y} r="3.500" />{/each}
  {#each arrows as [x, y, direction]}
    <path class="sd-arrow" d="M-5-5.500L6 0L-5 5.500Z" transform="translate({x} {y}) rotate({TURN[direction]})" />
  {/each}
</g>
