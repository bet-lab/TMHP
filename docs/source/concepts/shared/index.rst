================
Shared submodels
================

These submodels are used by more than one heat pump model:

- **Every family.** The compressor and the limit of its discharge temperature.
- **The three boilers.** The thermostat, the tank, and charging it at the
  condensing limit.
- **The air-source models.** Frost and defrost. The fans are those of ASHP, ASHPB
  and GSHP.
- **The ground-source models.** The ground response, bore fields and the flow of
  the loop. The liquid in the loop, and how cold it may become, concerns the
  WSHPB too.
- **The boiler variants.** The solar collector, the PV array and the battery, and
  the UV lamp of the base boilers.

.. toctree::
    :maxdepth: 1

    compressor
    discharge-limit
    thermostat
    tank
    condensing-limit-charging
    frost
    fans
    ground-response
    bore-fields
    ground-flow
    loop-liquid
    subsystems
