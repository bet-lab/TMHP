<svelte:options namespace="svg" />
<!-- A motorised three-way valve: from the left, on to the right or down. The origin is where the ways meet. -->
<script>
  let { x, y } = $props();
</script>

<g transform="translate({x} {y})">
  <path class="sd-edge" fill="url(#sd-stem)" d="M-5-19h10v12h-10z" />
  <rect class="sd-edge" fill="url(#sd-iron)" x="-13" y="-35" width="26" height="18" rx="4" />
  <path class="sd-edge" fill="url(#sd-brass)" d="M-20-7.500h40v15h-40z" />
  <path class="sd-edge" fill="url(#sd-stem)" d="M-7.500 0h15v20h-15z" />
  <circle class="sd-edge" fill="url(#sd-brass)" r="12" />
  <path class="sd-way" d="M-7 0H7M0 0v7" />
</g>
