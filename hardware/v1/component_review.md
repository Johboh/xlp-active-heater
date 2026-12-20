# v1 Component & Electrical Design Review

Complete component rationale, electrical verification math, and JLCPCB Basic/Preferred/Extended breakdown for [`xlp-active-heater.kicad_sch`](xlp-active-heater.kicad_sch) (`0` KiCad 10 ERC violations across all 5 sheets, `0` annotation warnings).

Tracked exports:
- Schematic PDF: [`bom/xlp-active-heater_v1_schematic.pdf`](bom/xlp-active-heater_v1_schematic.pdf)
- Full BOM CSV: [`bom/xlp-active-heater_v1_bom.csv`](bom/xlp-active-heater_v1_bom.csv)

*(Verify stock and Basic/Preferred feeder tier on jlcpcb.com prior to ordering Economic PCBA.)*

---

## 1. Key Electrical Verification Calculations (vs. `Prusa-Firmware-Buddy`)

### Current Sense & Hardware Overcurrent Latch
- **Shunt (`R15`):** `2 mΩ ±1%`, `5 W`, `±50 ppm/°C` (`PEWF2512F2L00Q9`, `C5350674`, custom 4-pad Kelvin `2512` land pattern). At 15 A continuous: $P = 15^2 \times 0.002 = 0.45\text{ W}$ (11× derating).
- **Amplifier (`U4`, `CSA230PASOT235`, `C6807602`):** Fixed Gain $= 100\text{ V/V}$ (±0.1% max), `8 µV` zero-drift offset, `159 dB` CMRR, `90 kHz` BW, common-mode rating $0\text{–}76\text{ V}$ (wide margin over 24 V transients), `2.7–5.5 V` supply (`+3V3`).
  - Nominal scale: $0.002\,\Omega \times 100 = 0.200\text{ V/A}$ (matches `config.hpp`: `shunt_uv_per_a = 198278` within 0.87%).
  - ADC filter (`R21 = 1 kΩ`, `C24 = 470 nF`): $f_c = 339\text{ Hz}$, $\tau = 0.47\text{ ms}$ (~2 ms 98% settle, matching `config.hpp:183` *"~2 ms tail"* and filtering 20 kHz PWM ripple).
- **Hardware Overcurrent Comparator (`U5`, `LM393DR2G`, `C7955` Basic):**
  - Powered from `24V_LOGIC` (`~23.5 V`, rated `36 V`) so its input common-mode ceiling (`Vcc - 2 V = 21.5 V`) clears the `3.025 V` trip point with massive margin across all temperatures; its open-collector output `OUT1` pulls up to `+3V3` via `R25` (`10 kΩ`) for clean 3.3 V logic into `U6`. Unused comparator B is tied off (`IN2+ = GND`, `IN2- = +3V3`, `OUT2 = NC`).
  - Reference divider (`R23 = 3.0 kΩ 1%`, `R24 = 33 kΩ 1%` on `+3V3`):
    $$V_{\text{ref}} = 3.30\text{ V} \times \frac{33}{33 + 3.0} = 3.025\text{ V} \implies I_{\text{trip}} = \frac{3.025\text{ V}}{0.200\text{ V/A}} = 15.13\text{ A}$$
    (or $15.26\text{ A}$ at calibrated `198.278 mV/A`), sitting cleanly between the `15.0 A` firmware trip and `16.6 A` ADC clip.
  - OC filter (`R22 = 1 kΩ`, `C25 = 100 nF`): $f_c = 1.59\text{ kHz}$ (rejects 20 kHz switching spikes, trips in < 200 µs on hard overcurrent).
- **NAND SR Latch & Hardware Rail AND Gate (`U6`, `SN74LVC00APWR`):**
  - Uses all 4 gates: `U6A`/`U6B` form the active-LOW SR latch (`~S = ~OC_TRIP`, `~R = ~D_RS_RESET` on `PA10` with `100 kΩ` pull-up `R20`, output `~D_FAULT` on `PA8`).
  - `U6C`/`U6D` form a hardware AND gate (`RAIL_EN_GATED = D_ENABLE AND ~D_FAULT`), with `100 kΩ` pull-down `R19` on `D_ENABLE` (`PB1`) so the 24 V rail is guaranteed OFF while the MCU is in reset/bootloader or when the OC latch trips.
  - `U6A` output (`FAULT_ACTIVE`, HIGH when latched) directly drives the red fault LED `D6` via `R26` (`1 kΩ`).

### Power Switching Stages & Losses (at 15 A)
- **High-Side Rail Enable (`Q1` + `Q11`, 2× parallel `XRS100P06F`, `C42457124`, -60 V / 100 A / 5.5 mΩ P-FETs):**
  - Driven via `Q2` (`2N7002`) + `10 kΩ / 10 kΩ` divider + `BZT52C12` 12 V Zener clamp (`D3`, `C173429`, `Vgs = -12 V`).
  - Conduction loss at 15 A (7.5 A per FET): $7.5^2 \times 0.0055 \approx 0.31\text{ W}$ each (no heatsink needed on dual-layer stitched copper pours).
- **Low-Side 20 kHz Heater PWM (`U7` `UCC27511ADBVR` `C2676982` + `Q3` `BSC016N06NS` `C454269`, 60 V / 1.6 mΩ N-FET):**
  - Split `OUTH` (`10 Ω` `R28`) / `OUTL` (`4.7 Ω` `R29`, `C23164`) from `+5.1 V` (`UCC27511A` UVLO max 4.5 V).
  - Conduction loss at 15 A: $15^2 \times 0.0016 \approx 0.36\text{ W}$; switching loss at 20 kHz: $\approx 0.11\text{ W}$; total $< 0.5\text{ W}$.
  - Flyback Schottky (`D4`, `SS56-SMC`, `C2848695`, 60 V / 5 A `SMC`) absorbs heater lead inductance energy every 20 kHz cycle.

### Logic & 12 V Fan Power Supplies (100% JLCPCB Basic ICs)
- **5.29 V Logic Buck (`U1`, `TPS5430DDAR`, `C9864` Basic, `D15` `SS34` Basic, `L1 = 15 µH` `FNR5040S150MT`):** Feedback `R3 = 10 kΩ 1%` / `R4 = 3.0 kΩ 1%` (both Basic; $V_{\text{ref}} = 1.221\text{ V}$) -> $V_{\text{out}} = 5.29\text{ V}$. Protected against reverse polarity by `D2` (`SS34`).
- **3.30 V LDO (`U8`, `AMS1117-3.3`, `C6186` Basic):** $3.30\text{ V} \pm 1\%$ (`3.27–3.33 V`, 1 A, 1.1 V dropout with 1.99 V headroom from `5.29 V`), strictly inside `config.hpp`'s `vdda_min_mv = 3150` .. `vdda_max_mv = 3450` window.
- **12.21 V Fan Buck (`U9`, `TPS5430DDAR`, `C9864` Basic, `D16` `SS34` Basic, `L2 = 15 µH` `FNR5040S150MT`):** Powered from `+24V_RAIL` (**downstream** of `Q1/Q11` and `R15` shunt so boot self-test, hardware OC latch `~D_FAULT`, and `D_ENABLE` cut 12 V fans cleanly alongside 24 V fans). Feedback `R50 = 27 kΩ 1%` (`C22967` Basic) / `R51 = 3.0 kΩ 1%` (`C22978` Basic) -> $V_{\text{out}} = 1.221 \times (1 + 27/3) = 12.21\text{ V}$ (+1.7%, up to 3 A; dual `10 µF 50 V 1206` output caps `C40`/`C41` avoid DC-bias loss at 12 V).

### Thermistors & 12 V / 24 V Fans
- **NTC Pull-Ups:** `R31 = 33 kΩ 0.1%` (`PA4` Chamber, `104NT-4-R025H42G`), `R32 = 33 kΩ 0.1%` (`PB2` Outlet, 100 kΩ B=3950 K), `R33 = 4.7 kΩ 0.1%` (`PA5` Ribs, 100 kΩ B=3950 K). All protected by `BAT54S` rail clamps + `100 nF` filter caps.
- **4-Wire 12 V / 24 V Fans (`J8` Fan 0 + `JP2`, `J9` Fan 1 + `JP3`):** Independent 3-pin 2.54 mm voltage-selection jumpers (`JP2` for Fan 0, `JP3` for Fan 1: **Pin 1–2 = 24 V**, **Pin 2–3 = 12 V**) feed the high-side `HL2309` P-FET switches (`Vgs = -12 V` at 24 V, `-6 V` at 12 V — fully ON at both voltages). Inverting 25 kHz 5 V PWM (`2N7002` + `10 kΩ` to `+5V`) and external `10 kΩ` tach pull-up to `+3V3` + `1 kΩ`/`1 nF` + `BAT54S` work identically for both 12 V (e.g. Noctua `NF-A6x25 PWM`) and 24 V (e.g. Sunon `MF60252V1-1000U-G99`) fans.

---

## 2. Cost-Optimized Basic / Preferred / Extended Breakdown (`31` Basic + `5` Preferred + `8` Extended + `8` THT)

All logic/power/bus ICs that have JLCPCB Basic or Preferred equivalents were moved to `€0` feeder-fee tiers (`U1`/`U9` `TPS5430DDAR`, `U3` `SP3485EN-L/TR`, `U5` `LM393DR2G`, `U8` `AMS1117-3.3`, `SW1`/`SW2` `TS-1187A-B-A-B`, `D3` `BZT52C12`, `D4` `SS56C`, `D7` `H15VNT2B`). The only remaining SMD Extended + THT parts are specialized power/MCU/connector parts:

| Ref(s) | Part (LCSC) | Tier | Reason |
|---|---|---|---|
| `U2` | `STM32G070RBT6` (`C529340`, LQFP-64) | Extended | Exact MCU required by stock `fw-htcontroller.bin`. |
| `U4` | `CSA230PASOT235` (`C6807602`, SOT-23-5) | Extended | 76 V common-mode, ±0.1% ×100 zero-drift high-side current sense amp. |
| `R15` | `PEWF2512F2L00Q9` (`C5350674`, `2 mΩ 5 W 1%`) | Extended | 5 W electron-beam welded metal-alloy `2512` shunt on 4-pad Kelvin land pattern. |
| `U6` | `SN74LVC00APWR-TP` (`C55190919`, TSSOP-14) | Extended | Hardware NAND SR overcurrent latch + rail enable AND gate. |
| `U7` | `UCC27511ADBVR` (`C2676982`, SOT-23-6) | Extended | 4 A / 8 A fast gate driver for clean 20 kHz switching of `Q3`. |
| `L1`, `L2` | `FNR5040S150MT` (`C167969`, `15 µH 2.05 A`) | Extended | Shared shielded power inductor for both `TPS5430DDAR` bucks (5.29 V & 12.21 V; 1 Extended line). |
| `Q1`, `Q11`, `Q3` | `XRS100P06F` (`C42457124`, 2×), `BSC016N06NS` (`C454269`) | Extended | High-current 60 V ultra-low-$R_{\text{DS(on)}}$ power MOSFETs (TDSON-8). |
| `J1`, `J4`, `F1`, `C1`, `C20`, `C21` | `XT60PW-M` (`C98732`), `XT60PW-F` (`C428722`), Littelfuse `178.6764.0001` (`C142933`), 3× `470 µF 35 V` (`C88732`) | THT | High-current 24 V / 30 A power interface (male input / female output keying prevents swapping PSU and heater), 30 A MINI blade fuse holder & unified bulk storage. |
| `J2`, `J3`, `J5`–`J9`, `JP2`–`JP3` | `B4B-XH-A` (`C144395`), `B2B-XH-A` (`C158012`), `1×5` SWD (`C492404`), `1×3` Fan VSEL (`C2937625`) | THT | Locking 2.50 mm headers for Dwarf 6 RS-485, 3× NTCs, 2× 4-wire fans, SWD, and independent 12 V/24 V fan voltage jumpers. |
