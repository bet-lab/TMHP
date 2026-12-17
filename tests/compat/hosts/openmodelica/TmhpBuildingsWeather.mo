model TmhpBuildingsWeather
  "Chicago TMY3 outdoor air in the units of the TMHP FMU, and the electric energy the FMU reports"
  Buildings.BoundaryConditions.WeatherData.ReaderTMY3 weaDat(
    filNam=Modelica.Utilities.Files.loadResource(
      "modelica://Buildings/Resources/weatherdata/USA_IL_Chicago-OHare.Intl.AP.725300_TMY3.mos"))
    "Weather data reader";
  Buildings.BoundaryConditions.WeatherData.Bus weaBus "Weather data bus";
  Modelica.Blocks.Interfaces.RealInput E_tot(unit="W") "Electric power of the heat pump boiler";
  Modelica.Blocks.Interfaces.RealOutput T0(unit="degC") "Outdoor dry-bulb temperature";
  Modelica.Blocks.Interfaces.RealOutput RH_out(unit="1") "Outdoor relative humidity";
  Modelica.Blocks.Interfaces.RealOutput E_el(unit="J", start=0, fixed=true)
    "Electric energy of the heat pump boiler since the start";
equation
  connect(weaDat.weaBus, weaBus);
  T0 = Modelica.Units.Conversions.to_degC(weaBus.TDryBul);
  RH_out = weaBus.relHum;
  der(E_el) = E_tot;
end TmhpBuildingsWeather;
