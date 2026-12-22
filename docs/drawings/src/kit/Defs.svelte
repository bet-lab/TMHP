<svelte:options namespace="svg" />
<!-- The materials. Every stop is a class, so that a theme changes the metal and not the drawing. The build leaves out
     what a drawing does not use, and the documentation gives the ids a prefix of their own on a page with several. -->
<script>
  import { EXCHANGER } from "./grid.js";
  const across = { x1: 0, y1: 0, x2: 1, y2: 0 };
  const down = { x1: 0, y1: 0, x2: 0, y2: 1 };
  const slant = { x1: 0, y1: 0, x2: 1, y2: 1 };
  // Name, direction, and stops as [offset, tone].
  const materials = [
    ["shell", down, [[0, "shell-hi"], [1, "shell-lo"]]],
    ["side", across, [[0, "shell-lo"], [0.16, "shell-hi"], [0.7, "shell-hi"], [1, "shell-lo"]]],
    ["steel", across, [[0, "steel-lo"], [0.28, "steel-hi"], [0.6, "steel"], [1, "steel-lo"]]],
    ["bar", down, [[0, "steel-lo"], [0.3, "steel-hi"], [0.65, "steel"], [1, "steel-lo"]]],
    ["iron", across, [[0, "iron-lo"], [0.24, "iron-hi"], [0.58, "iron"], [1, "iron-lo"]]],
    ["brass", down, [[0, "brass-lo"], [0.3, "brass-hi"], [0.65, "brass"], [1, "brass-lo"]]],
    ["stem", across, [[0, "brass-lo"], [0.3, "brass-hi"], [0.65, "brass"], [1, "brass-lo"]]],
    ["copper", down, [[0, "copper-hi"], [0.5, "copper"], [1, "copper-lo"]]],
    ["foam", across, [[0, "foam-lo"], [0.35, "foam-hi"], [1, "foam-lo"]]],
    ["bath", across, [[0, "bath-lo"], [0.28, "bath-hi"], [0.62, "bath"], [1, "bath-lo"]]],
    ["blade", slant, [[0, "steel-hi"], [1, "steel-lo"]]],
    ["glass", slant, [[0, "glass-hi"], [0.5, "glass"], [1, "glass-lo"]]],
    ["lake", down, [[0, "lake-hi"], [1, "lake-lo"]]],
    ["pockets", across, [[0, "cool"], [0.28, "cool"], [0.44, "warm"], [0.5, "hot"], [0.56, "warm"], [0.72, "cool"], [1, "cool"]]],
    ["screen", slant, [[0, "screen-hi"], [1, "screen-lo"]]],
  ];
  // What flows through an exchanger changes along it; the levels are the same in every drawing.
  const streams = [
    ["hot-run", [[0, "hot"], [0.35, "warm"], [1, "warm-lo"]]],
    ["cold-run", [[0, "cool"], [0.6, "cold"], [1, "cold-lo"]]],
    ["water-run", [[0, "water"], [1, "water-hi"]]],
    ["brine-run", [[0, "brine"], [1, "brine-lo"]]],
  ];
  const y1 = EXCHANGER.top;
  const y2 = EXCHANGER.top + EXCHANGER.height;
</script>

<defs>
  {#each materials as [name, ends, stops]}
    <linearGradient id="sd-{name}" {...ends}>
      {#each stops as [offset, tone]}<stop {offset} class="sd-tone-{tone}" />{/each}
    </linearGradient>
  {/each}
  {#each streams as [name, stops]}
    <linearGradient id="sd-{name}" gradientUnits="userSpaceOnUse" x1="0" x2="0" {y1} {y2}>
      {#each stops as [offset, tone]}<stop {offset} class="sd-tone-{tone}" />{/each}
    </linearGradient>
  {/each}
  <radialGradient id="sd-well"><stop offset="0" class="sd-tone-well-hi" /><stop offset="1" class="sd-tone-well-lo" /></radialGradient>
  <radialGradient id="sd-sun"><stop offset="0" class="sd-tone-sun-hi" /><stop offset="1" class="sd-tone-sun" /></radialGradient>
  <radialGradient id="sd-glow">
    <stop offset="0.2" class="sd-tone-sun" stop-opacity="0.34" /><stop offset="1" class="sd-tone-sun" stop-opacity="0" />
  </radialGradient>
  <pattern id="sd-fins" width="3.5" height="8" patternUnits="userSpaceOnUse">
    <rect class="sd-fin-back" width="3.5" height="8" /><path class="sd-fin" d="M1.2 0V8" />
  </pattern>
  <pattern id="sd-herring" width="5" height="7" patternUnits="userSpaceOnUse">
    <path class="sd-crest" d="M0 5L2.5 2L5 5" />
  </pattern>
  <pattern id="sd-grit" width="22" height="22" patternUnits="userSpaceOnUse">
    <path class="sd-grit" d="M3 4h.01M12 2h.01M18 8h.01M7 12h.01M15 15h.01M2 19h.01M20 19h.01M10 20h.01" />
  </pattern>
</defs>
