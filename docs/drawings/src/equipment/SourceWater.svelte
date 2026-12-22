<svelte:options namespace="svg" />
<!-- A body of water cut into the ground, with a coil of pipe on its bed. The loop goes down at `back` and comes up at
     `supply`, the lines of the pipes above. -->
<script>
  import { FLOOR, series } from "../kit/grid.js";
  import Pipe from "../kit/Pipe.svelte";
  let { left, right, depth, supply, back } = $props();
  const surface = FLOOR + 12;
  const bed = $derived(depth - 12);
  const [near, far] = $derived([back + 14, right - 34]);
  const levels = [26, 45, 64, 83].map((down) => surface + down);
  const turns = $derived([
    [back, FLOOR], [back, levels[0]], [far, levels[0]], [far, levels[1]], [near, levels[1]],
    [near, levels[2]], [far, levels[2]], [far, levels[3]], [supply, levels[3]], [supply, FLOOR],
  ]);
</script>

<g>
  <path class="sd-soil-2" d="M{left - 14} {FLOOR}C{left + 6} {FLOOR + 40} {left} {bed + 6} {left + 40} {bed + 6}H{right - 40}C{right} {bed + 6} {right - 6} {FLOOR + 40} {right + 14} {FLOOR}Z" />
  <path fill="url(#sd-lake)" d="M{left} {surface}C{left + 12} {surface + 30} {left + 6} {bed} {left + 42} {bed}H{right - 42}C{right - 6} {bed} {right - 12} {surface + 30} {right} {surface}Z" />
  <path class="sd-ripple" d={series(left + 16, 38, Math.floor((right - left - 30) / 38)).map((at, i) => `M${at} ${surface + 6 + (i % 2) * 5}q5-3 10 0t10 0`).join("")} />
  <path class="sd-surface" d="M{left} {surface}H{right}" />
  <Pipe medium="brine" points={turns} radius={9} arrows={[[(near + far) / 2, levels[1], "left"], [(near + far) / 2, levels[3], "left"]]} />
</g>
