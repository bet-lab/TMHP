<svelte:options namespace="svg" />
<!-- A stream of air: three waves and one head. The origin is where the head points; the stream comes from `length`
     behind it, `turn` degrees round. -->
<script>
  let { x, y, length = 40, turn = 0, tone = "air" } = $props();
  const wave = (from, dy) => {
    const span = (length - from - 12) / 2;
    return `M${-length + from} ${dy}q${span / 2}-7 ${span} 0t${span} 0`;
  };
</script>

<g class="sd-air sd-{tone}" transform="translate({x} {y}) rotate({turn})">
  <path d="{wave(8, -10)}{wave(0, 0)}{wave(8, 10)}" />
  <path class="sd-arrow" d="M-13-9L2 0L-13 9L-9.500 0Z" />
</g>
