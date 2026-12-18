# Parametric CAD (`build123d`)

Planned mechanical assemblies for the DIY XL+ Active Heater (built in `build123d` following [`.agents/rules/cad.md`](../.agents/rules/cad.md)):

1. **PTC Heater Duct & Fan Mount:** High-temperature housing (PA-CF / PC-CF / PPS-CF) holding the insulated 24 V corrugated PTC element(s), 4-wire 24 V PWM element fan (`Fan 0`), physical bimetal thermal cutoff, and dedicated clips for the ribs and outlet NTC thermistors.
2. **Controller PCB Enclosure:** Protective mount for the `hardware/v1` PCB inside the rear/electronics bay of the XL / XL+ enclosure with strain relief for the 24 V input (`XT60`), heater output (`XT30`), Dwarf 6 RS-485 harness, NTCs, and fans.
3. **Chamber Air NTC Bracket:** X-carriage-level chamber thermistor mount matching the Z-compensation curve expected by `fw-htcontroller.bin`.
