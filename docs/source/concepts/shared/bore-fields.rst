.. index:: ! borehole, ! bore field

===================================
Bore fields and pipe configurations
===================================

The ground-source models take a rectangular ``N_1 × N_2`` field of equal single U-tube
boreholes (:doc:`/tutorials/borehole-field`). Any other field is set up with
:mod:`tmhp.borefield` and attached to the model: other positions, unequal depths, other pipes,
boreholes in series. The physics is pygfunction's (Cimmino's g-functions and network model).

Attach a field to a model
=========================

.. code-block:: python

   from tmhp import GroundSourceHeatPumpBoiler
   from tmhp.borefield import BoreField, FieldGroundResponse
   from tmhp.borehole import BoreholePipe

   field = BoreField.from_coordinates(
       [(0, 0), (6, 0), (3, 5)], H=[150.0, 200.0, 100.0])    # any positions, any depths
   response = FieldGroundResponse(
       field, BoreholePipe(kind="double_u_parallel", D_s=0.04),
       k_s=2.0, alpha_s=1.25e-6,
       m_flow_total=1.2,                  # kg/s through the whole field
       t_max_s=10 * 8760 * 3600)

   model = GroundSourceHeatPumpBoiler(**response.model_kwargs(), hp_capacity=12000.0)
   response.attach(model)

``model_kwargs()`` gives the model the borehole count, the mean depth (so that its total length is
the field's), the field resistance and the flow. ``attach`` replaces the model's rectangular
g-function and checks that the two describe the same field. The borehole stays dynamic
(:doc:`/concepts/shared/ground-response`), with the heat capacity and transit of this field's
pipes and circuits; ``attach(model, borehole_dynamics=False)`` gives the steady borehole.

Four things to know:

- **Flow is per field.** ``m_flow_total`` is shared by the circuits, and the resistance depends on
  it strongly: four boreholes sharing the 24 L/min of one run laminar and have a resistance of
  0.306 instead of 0.164 m·K/W at 96 L/min. The rectangular arguments of the models behave the
  same way.
- **One flow.** The field resistance and the g-function of coupled boreholes hold for the flow they
  were built with, so ``attach`` requires constant ground flow.
- **Water.** The field is computed with water at 20 °C. ``attach`` accepts no other density and
  heat capacity; ``mu_f`` and ``k_f`` give the resistance the viscosity and conductivity of the
  loop liquid. A model with the default 25 % ethylene glycol differs from its own rectangle by
  about 0.1 K in the loop temperatures.
- **pygfunction's solver.** The default ``'equivalent'`` solver groups similar boreholes, and the
  load shares are per group; ``method='similarities'`` resolves every borehole. ``tmhp`` passes the
  boreholes sorted by depth, because the default solver assigns interleaved depths to the wrong
  groups.


What the layout changes
=======================

.. chart:: xy-chart
   :data: ground-fields
   :name: ground-fields-chart
   :alt: Drop of the borehole wall per W/m of constant load over 30 years for one borehole and for fields of 2, 4, 9 and 25 boreholes. All fields follow one curve for the first month. After 30 years the drop is 0.49 K for one borehole and 2.19 K for 5 × 5.

   The g-function of rectangular fields: 200 m boreholes 6 m apart, ground with 2.0 W/(m·K) and
   1.6 MJ/(m³·K). Multiply by the net load per metre of borehole: what is extracted over a
   year minus what is rejected, as a mean rate.

For about a month the boreholes do not feel each other, and the size of the field does not matter.
After that a constant load per metre cools a large field much further than a single borehole: after 30 years 4.5 times as far in a 5 × 5 field.

.. drawing:: field-load-shares
   :name: field-load-shares
   :alt: Plans of three fields with the share of the load each borehole carries after 30 years. In a 3 × 3 field a corner borehole carries 13.2 %, an edge one 10.1 % and the centre one 6.8 %. Of three boreholes 150, 200 and 100 m deep they carry 32.7, 45.3 and 22.0 %. Of two in series the first carries 55.9 % and the second 44.1 %.

   Share of the field load each borehole carries after 30 years, in per cent. The area of a disc is
   the load per metre. The two boreholes in series have 24 L/min.

The boreholes of a field do not work equally. Those at the edge reach undisturbed ground and carry
more, a deep one carries more than its share of the length, and in a series circuit the first one
meets the coldest fluid. ``response.borehole_load_shares(t)`` returns these shares. The models still
see one field temperature; the shares say how unevenly the ground is used.


.. _bore-field-boundary:

What you can describe
=====================

:class:`~tmhp.borefield.BoreField`
    Positions, depth and buried depth of each borehole: ``from_coordinates``, ``rectangle``, and
    pygfunction's ``l_shape``, ``u_shape``, ``box``, ``circle``.

:class:`~tmhp.borehole.BoreholePipe`
    The pipe, the same in every borehole (table below).

``connectivity``
    Which boreholes are in series, in pygfunction's convention: ``-1`` is fed from the header, ``j``
    by the outlet of borehole ``j``. Every circuit receives an equal share of the flow.

``boundary_condition``
    ``'auto'`` keeps one wall temperature for the whole field (``UBWT``) when all boreholes are in
    parallel and equally deep, as the models' own rectangle does. Otherwise the boreholes share one
    inlet temperature and are coupled through the fluid (``MIFT``, Cimmino 2015). The g-function of
    that case is defined with the effective wall temperature :math:`T_b^*` that makes
    :math:`(T_{in} + T_{out})/2 = T_b^* - q' R_{field}` hold with the field resistance, which is the
    relation the models use. For the 2 × 2 field the two differ by 1 % after 30 years.

.. list-table:: Borehole resistance by pipe: 24 L/min of water per borehole, 200 m deep, 160 mm wide [m·K/W]
    :name: borehole-resistance-by-pipe
    :header-rows: 1
    :widths: 14 40 23 23

    * - Section
      - Pipe
      - Local :math:`R_b`
      - Effective :math:`R_b^*`
    * -
        .. drawing:: pipe-single-u
           :alt: Two pipes side by side in the grout.
      - ``single_u`` (default): one U-tube DN32, legs 25 mm off the axis
      - 0.153
      - 0.164
    * -
        .. drawing:: pipe-double-u
           :alt: Four pipes around the axis of the borehole.
      - ``double_u_parallel``: two U-tubes DN32 in parallel, legs 40 mm off the axis
      - 0.083
      - 0.101
    * -
        .. drawing:: pipe-double-u
           :alt: Four pipes around the axis of the borehole.
      - ``double_u_series``: the same two in series
      - 0.082
      - 0.104
    * -
        .. drawing:: pipe-coaxial
           :alt: A pipe inside a wider pipe on the axis of the borehole.
      - ``coaxial``: 110 mm outer pipe, flow down the annulus
      - 0.102
      - 0.164

The effective resistance includes the heat the channels exchange along the depth. The coaxial pipe
loses its low local resistance over 200 m because its inner pipe is not insulated from the annulus.


Groundwater and other backends
==============================

Groundwater flow, and responses pygfunction does not compute, come from the optional ``geolink``
package, which ``tmhp`` does not depend on. :func:`tmhp.integrations.geolink.geolink_gfunction`
returns a g-function for the same chain, and :mod:`tmhp.integrations.geolink` says when to use
which route. Keep the total borehole length the same on both sides.

.. dropdown:: Geolink's own backend as the ground coupler

   ``geolink.coupling.NetworkGroundCoupler`` can be given to the boiler as ``ground_coupler`` when
   it follows the contract of :mod:`tmhp.ground_coupling`: it takes the load per metre of total
   borehole length (``q_unit = Q / (N H)``) and returns the mean rise over the step, and it has the
   ``preview_wall_temperature_rise`` method the coupled ground-flow mode needs
   (:doc:`/concepts/shared/ground-flow`). A geolink version that divides the load by the number of
   boreholes again and evaluates the response at the start of the step returns ``1/N`` of the rise
   of an ``N``-borehole field and no rise for the first loaded step.


References
==========

Cimmino, M. (2015). The effects of borehole thermal resistances and fluid flow rate on the
g-functions of geothermal bore fields. *International Journal of Heat and Mass Transfer*, 91,
1119-1127.


API
===

The classes and functions of :mod:`tmhp.borefield` and :mod:`tmhp.borehole` are documented on
:doc:`/api/support/heat-transfer`.
