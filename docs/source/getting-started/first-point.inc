.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler

   model = AirSourceHeatPumpBoiler(
       ref="R32"
   )
   result = model.analyze_steady(
       T0=5, T_tank_w=55, Q_ref_tank=8_000
   )
   suction = result["T_ref_cmp_in [°C]"]
   discharge = result["T_ref_cmp_out [°C]"]
   cop = result["cop_sys [-]"]
   heat = result["Q_ref_tank [W]"] / 1_000
   print(f"Suction {suction:.2f} °C")
   print(f"Discharge {discharge:.2f} °C")
   print(f"System COP {cop:.2f}")
   print(f"Heat to tank {heat:.2f} kW")
