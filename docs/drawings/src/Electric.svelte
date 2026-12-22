<svelte:options namespace="svg" />
<!-- The electrical side of a machine with its own array: array, charge controller, battery and inverter, which joins
     the supply line of the machine beside the grid. -->
<script>
  import Battery from "./equipment/Battery.svelte";
  import PowerBox from "./equipment/PowerBox.svelte";
  import PvArray from "./equipment/PvArray.svelte";
  import Sun from "./equipment/Sun.svelte";
  import { POWER } from "./kit/grid.js";
  import Part from "./kit/Part.svelte";
  import Wire from "./kit/Wire.svelte";
  let { parts } = $props();
  const level = -108;
  const [controller, node, inverter] = [290, 420, 560];
  const joint = 352;
</script>

<Part part={parts.array}>
  <Wire points={[[160, level], [controller, level]]} arrows={[[212, level, "right"]]} />
  <Wire points={[[controller, level], [controller, -68]]} arrows={[[controller, -66, "down"]]} />
  <Wire points={[[controller, level], [node, level]]} arrows={[[366, level, "right"]]} joints={[[node, level]]} />
  <PvArray x={92} y={-70} />
  <Sun x={26} y={-142} />
  <PowerBox x={controller} y={level} kind="controller" />
</Part>
<Part part={parts.battery}>
  <Wire points={[[node, level], [node, -84]]} />
  <Battery x={node} y={-82} />
</Part>
<Part part={parts.inverter}>
  <Wire points={[[node, level], [inverter, level]]} arrows={[[476, level, "right"]]} />
  <Wire points={[[inverter, level], [inverter, POWER], [joint, POWER]]} arrows={[[inverter, -22, "down"], [456, POWER, "left"]]} joints={[[joint, POWER]]} />
  <PowerBox x={inverter} y={level} kind="inverter" />
</Part>
