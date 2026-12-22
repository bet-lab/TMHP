<svelte:options namespace="svg" />
<!-- A named quantity. The documentation writes the value of the example into the element with `data-value`, and drops
     the label when the example has none. What the reader gives (`given`) stands on a tinted plate that the
     documentation sizes, what the model returns does not. Without a `name` only the value is written, beside its pipe. -->
<script>
  let { x, y, of, key, name = "", anchor = "start", given = false, large = false } = $props();
  const lead = $derived(name ? (large ? 27 : 18) : 0);
</script>

<g class="sd-label" class:sd-given={given} class:sd-large={large} class:sd-state={!name} data-of={of} data-key={key}>
  {#if name}<text class="sd-key" {x} {y} text-anchor={anchor}>{name}</text>{/if}
  <text class="sd-value" {x} y={y + lead} text-anchor={anchor} data-value={key}></text>
</g>
