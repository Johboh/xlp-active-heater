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
- **Hardware Overcurrent Comparator (`U5`, `LMV331IDBVR`):**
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

### Logic Power Supply
- **Buck (`U1`, `LMR51430XFDDCR`, `L1 = 6.8 µH`):** Feedback `R3 = 75 kΩ 1%` / `R4 = 10 kΩ 1%` ($V_{\text{FB}} = 0.6\text{ V}$) -> $V_{\text{out}} = 5.10\text{ V}$. Protected against reverse polarity by `D2` (`SS34`).
- **LDO (`U8`, `AP2112K-3.3TRG1`):** $3.30\text{ V} \pm 1.5\%$ (`3.25–3.35 V`), strictly inside `config.hpp`'s `vdda_min_mv = 3150` .. `vdda_max_mv = 3450` window.

### Thermistors & Fans
- **NTC Pull-Ups:** `R31 = 33 kΩ 0.1%` (`PA4` Chamber, `104NT-4-R025H42G`), `R32 = 33 kΩ 0.1%` (`PB2` Outlet, 100 kΩ B=3950 K), `R33 = 4.7 kΩ 0.1%` (`PA5` Ribs, 100 kΩ B=3950 K). All protected by `BAT54S` rail clamps + `100 nF` filter caps.
- **4-Wire Fans (`J8` Fan 0, `J9` Fan 1):** High-side 24 V supply switch (`HL2309` 60 V P-FET + `2N7002`) fed from `+24V_RAIL` (downstream of shunt, matching official board), inverting 25 kHz 5 V PWM (`2N7002` + `10 kΩ` to `+5V`, matching `TIM_OCPOLARITY_LOW`), and external `10 kΩ` tach pull-up to `+3V3` + `1 kΩ`/`1 nF` + `BAT54S`.

---

## 2. Notable Extended & THT Parts (100% In-Stock Turnkey JLCPCB PCBA)

| Ref(s) | Part (LCSC) | Tier | Reason |
|---|---|---|---|
| `U2` | `STM32G070RBT6` (`C529340`, LQFP-64) | Extended | Exact MCU required by stock `fw-htcontroller.bin`. |
| `U4` | `CSA230PASOT235` (`C6807602`, SOT-23-5) | Extended | 76 V common-mode, ±0.1% ×100 zero-drift high-side current sense amp. |
| `R15` | `PEWF2512F2L00Q9` (`C5350674`, `2 mΩ 5 W 1%`) | Extended | 5 W electron-beam welded metal-alloy `2512` shunt on 4-pad Kelvin land pattern. |
| `U3` | `THVD1450DR` (`C2671361`, SOIC-8) | Extended | 3.3 V RS-485 transceiver with ±18 V bus fault tolerance & ±16 kV ESD. |
| `U5`, `U6` | `LMV331IDBVR` (`C34731`), `SN74LVC00APWR-TP` (`C55190919`) | Extended | Hardware 15.13 A overcurrent comparator & cross-coupled NAND SR latch + rail enable AND gate. |
| `U1`, `L1`, `U8` | `LMR51430XFDDCR` (`C5219260`), `SWPA4030S6R8MT` (`C62684`), `AP2112K-3.3TRG1` (`C51118`) | Extended | Proven high-efficiency 24 V -> 5.1 V -> 3.3 V (±1.5%) power chain. |
| `U7` | `UCC27511ADBVR` (`C2676982`, SOT-23-6) | Extended | 4 A / 8 A fast gate driver for clean 20 kHz switching of `Q3`. |
| `Q1`, `Q11`, `Q3` | `XRS100P06F` (`C42457124`, 2×), `BSC016N06NS` (`C454269`) | Extended | High-current 60 V ultra-low-$R_{\text{DS(on)}}$ power MOSFETs (TDSON-8). |
| `D4`, `D7`, `SW1`, `SW2` | `SS56-SMC` (`C2848695`), `SM712` (`C521963`), `B3U-1000P` (`C231329`) | Extended | 60 V 5 A SMC flyback Schottky, RS-485 TVS clamp, and 3×2.5 mm `BOOT0`/`RESET` switches. |
| `J1`, `J4`, `F1`, `C1`, `C20`, `C21` | `XT60PW-M` (`C98732`), `XT60PW-F` (`C428722`), Littelfuse `178.6764.0001` (`C142933`), 3× `470 µF 35 V` (`C88732`) | THT | High-current 24 V / 30 A power interface (male input / female output keying prevents swapping PSU and heater), 30 A MINI blade fuse holder & unified bulk storage. |
| `J2`, `J3`, `J5`–`J9` | `B4B-XH-A` (`C144395`), `B2B-XH-A` (`C158012`), `1×5` SWD header (`C492404`) | THT | Locking 2.50 mm headers for Dwarf 6 RS-485, 3× NTCs, 2× 4-wire fans, and SWD. |
