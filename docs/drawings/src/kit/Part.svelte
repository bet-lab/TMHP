<svelte:options namespace="svg" />
<!-- A part of the machine that a reader can choose, with its name. Key, name and places come from layout.js. -->
<script>
  let { part, children } = $props();
</script>

<g class="sd-part" data-part={part.key}>
  {@render children()}
  {#each part.names as [name, x, y, anchor]}<text class="sd-name" {x} {y} text-anchor={anchor}>{name}</text>{/each}
</g>
