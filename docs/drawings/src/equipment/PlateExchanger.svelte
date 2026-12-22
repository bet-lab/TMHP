<svelte:options namespace="svg" />
<!-- A brazed plate heat exchanger in section: channels of refrigerant (`inner`) between channels of the other stream
     (`outer`), which run in opposite directions. `x` is its middle; its height and its ports are the grid's, so that it
     fits the pipes of every machine. -->
<script>
  import { EXCHANGER, LOWER, series, UPPER } from "../kit/grid.js";
  import Heat from "../kit/Heat.svelte";
  let { x, inner, outer, innerDown, heat } = $props();
  const { top, height, width } = EXCHANGER;
  const pitch = 5;
  const channels = 10;
  const left = $derived(x - (channels * pitch) / 2);
  const lanes = $derived(series(left, pitch, channels));
  // Arrowheads stand in alternate rows, so that neighbouring channels can be told apart.
  const marks = [top + 40, top + 64, top + 88, top + 112];
  const head = (at, y, down) => `M${at + 0.6} ${y}h3.8l-1.9 ${down ? 4.6 : -4.6}z`;
</script>

<g>
  <path class="sd-edge" fill="url(#sd-bar)" d="M{x - width / 2 - 6} {UPPER - 8}h8v16h-8zM{x - width / 2 - 6} {LOWER - 8}h8v16h-8zM{x + width / 2 - 2} {UPPER - 8}h8v16h-8zM{x + width / 2 - 2} {LOWER - 8}h8v16h-8z" />
  <rect class="sd-edge" fill="url(#sd-steel)" x={x - width / 2} y={top} {width} {height} rx="5" />
  <rect class="sd-recess" x={left - 0.5} y={top + 7} width={channels * pitch + 1} height={height - 14} rx="2.5" />
  {#each lanes as lane, i}
    <rect fill="url(#sd-{i % 2 ? outer : inner})" x={lane + 0.35} y={top + 8} width={pitch - 0.7} height={height - 16} rx="1.6" />
  {/each}
  <g transform="translate({left} {top + 8})">
    <rect fill="url(#sd-herring)" width={channels * pitch} height={height - 16} />
  </g>
  <path class="sd-lane" d={lanes.flatMap((lane, i) => marks.map((y) => head(lane, y + (i % 2 ? 12 : 0), i % 2 ? !innerDown : innerDown))).join("")} />
  <rect class="sd-cut" x={left - 0.5} y={top + 7} width={channels * pitch + 1} height={height - 14} rx="2.5" />
  <Heat {x} y={(UPPER + LOWER) / 2} to={heat} />
</g>
