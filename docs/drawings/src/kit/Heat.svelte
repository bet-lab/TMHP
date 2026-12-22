<svelte:options namespace="svg" />
<!-- The way heat crosses an exchanger. The origin is its middle. -->
<script>
  let { x, y, to } = $props();
</script>

<path class="sd-heat" transform="translate({x} {y}){to === 'left' ? ' scale(-1 1)' : ''}" d="M-20-5.500H5V-12L22 0L5 12V5.500H-20Z" />
