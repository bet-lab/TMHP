<svelte:options namespace="svg" />
<!-- An outdoor unit: the fan in its front panel, and beside it a window onto the coil that spans the back. The tube
     ends lie on the two levels at which the cycle's pipes arrive. `stream` is what the refrigerant does in the coil. -->
<script>
  import { BOTTOM, FLOOR, UPPER } from "../kit/grid.js";
  import Heat from "../kit/Heat.svelte";
  import Fan from "./Fan.svelte";
  import FinnedCoil from "./FinnedCoil.svelte";
  let { stream, heat } = $props();
  const left = 88;
  const right = 300;
  const top = 202;
  const bottom = FLOOR - 9;
  const passes = 10;
  const pitch = (BOTTOM - UPPER) / (passes - 1);
  const pane = { x: 224, y: UPPER - pitch / 2 - 7, width: 67, height: pitch * passes + 14 };
</script>

<g>
  <ellipse class="sd-shadow" cx={(left + right) / 2} cy={FLOOR} rx={(right - left) / 2 + 8} ry="5" />
  <path class="sd-edge" fill="url(#sd-iron)" d="M{left + 20} {bottom - 1}h30v10h-30zM{right - 50} {bottom - 1}h30v10h-30z" />
  <rect class="sd-edge" fill="url(#sd-shell)" x={left} y={top} width={right - left} height={bottom - top} rx="7" />
  <path class="sd-hair" d="M{pane.x - 7} {top + 7}V{bottom}" />
  <rect class="sd-edge" fill="url(#sd-shell)" x={left - 4} y={top - 5} width={right - left + 8} height="12" rx="4" />
  <rect class="sd-recess" {...pane} rx="4" />
  <FinnedCoil x={pane.x + 13} y={UPPER - pitch / 2} width={40} height={pitch * passes} {passes} {stream} />
  <rect class="sd-cut" {...pane} rx="4" />
  <Heat x={pane.x + 33} y={(UPPER + BOTTOM) / 2} to={heat} />
  <Fan x={(left + pane.x - 7) / 2} y={(top + bottom) / 2 + 3} radius={57} />
</g>
