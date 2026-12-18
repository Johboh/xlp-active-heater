# v1 Component & Electrical Design Review

Complete component rationale, electrical verification math, and JLCPCB Basic/Preferred/Extended breakdown for [`xlp-active-heater.kicad_sch`](xlp-active-heater.kicad_sch) (`0` KiCad 10 ERC violations across all 5 sheets, `0` annotation warnings).

Tracked exports:
- Schematic PDF: [`bom/xlp-active-heater_v1_schematic.pdf`](bom/xlp-active-heater_v1_schematic.pdf)
- Full BOM CSV: [`bom/xlp-active-heater_v1_bom.csv`](bom/xlp-active-heater_v1_bom.csv)

*(Verify stock and Basic/Preferred feeder tier on jlcpcb.com prior to ordering Economic PCBA.)*

---

## 1. Key Electrical Verification Calculations (vs. `Prusa-Firmware-Buddy`)

### Current Sense & Hardware Overcurrent Latch
- **Shunt (`R15`):** `2 mΩ ±1%`, 3 W, 4-terminal Kelvin (`WSL25122L000FEA` / `LVK25`). At 15 A continuous: $P = 15^2 \times 0.002 = 0.45\text{ W}$ (6.7× derating).
- **Amplifier (`U4`, `TSC103IYPT`):** `SEL1 = SEL2 = +3V3` -> Gain $= 100\text{ V/V}$, common-mode rating $2.9\text{–}70\text{ V}$ (wide margin over 24 V transients).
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
- **High-Side Rail Enable (`Q1` + `Q11`, 2× parallel `NCE60P50K`, 60 V / ~9 mΩ P-FETs):**
  - Driven via `Q2` (`2N7002`) + `10 kΩ / 10 kΩ` divider + `BZT52C12` 12 V Zener clamp (`Vgs = -12 V`).
  - Conduction loss at 15 A (7.5 A per FET): $7.5^2 \times 0.009 \approx 0.51\text{ W}$ each (no heatsink needed on 2 oz copper pours).
- **Low-Side 20 kHz Heater PWM (`U7` `UCC27511ADBV` + `Q3` `BSC028N06LS3`, 60 V / ~2.8 mΩ logic-level N-FET):**
  - Split `OUTH` (`10 Ω` `R28`) / `OUTL` (`4.7 Ω` `R29`) from `+5.1 V` (`UCC27511A` UVLO max 4.5 V).
  - Conduction loss at 15 A: $15^2 \times 0.0028 \approx 0.63\text{ W}$; switching loss at 20 kHz: $\approx 0.11\text{ W}$; total $< 0.8\text{ W}$.
  - Flyback Schottky (`D4`, `B560C`, 60 V / 5 A) absorbs heater lead inductance energy every 20 kHz cycle.

### Logic Power Supply
- **Buck (`U1`, `LMR51430XFDDCR`, `L1 = 6.8 µH`):** Feedback `R3 = 75 kΩ 1%` / `R4 = 10 kΩ 1%` ($V_{\text{FB}} = 0.6\text{ V}$) -> $V_{\text{out}} = 5.10\text{ V}$. Protected against reverse polarity by `D2` (`SS34`).
- **LDO (`U8`, `AP2112K-3.3TRG1`):** $3.30\text{ V} \pm 1.5\%$ (`3.25–3.35 V`), strictly inside `config.hpp`'s `vdda_min_mv = 3150` .. `vdda_max_mv = 3450` window.

### Thermistors & Fans
- **NTC Pull-Ups:** `R31 = 33 kΩ 0.1%` (`PA4` Chamber, `104NT-4-R025H42G`), `R32 = 33 kΩ 0.1%` (`PB2` Outlet, 100 kΩ B=3950 K), `R33 = 4.7 kΩ 0.1%` (`PA5` Ribs, 100 kΩ B=3950 K). All protected by `BAT54S` rail clamps + `100 nF` filter caps.
- **4-Wire Fans (`J8` Fan 0, `J9` Fan 1):** High-side 24 V supply switch (`HL2309` 60 V P-FET + `2N7002`) fed from `+24V_RAIL` (downstream of shunt, matching official board), inverting 25 kHz 5 V PWM (`2N7002` + `10 kΩ` to `+5V`, matching `TIM_OCPOLARITY_LOW`), and external `10 kΩ` tach pull-up to `+3V3` + `1 kΩ`/`1 nF` + `BAT54S`.

---

## 2. Notable Extended Parts (Justified)

| Ref(s) | Part | Reason |
|---|---|---|
| `U2` | `STM32G070RBT6` (LQFP-64) | Exact MCU required by stock `fw-htcontroller.bin`. |
| `U4` | `TSC103IYPT` (TSSOP-8) | Exact 70 V common-mode ×100 high-side current sense amp. |
| `U3` | `THVD1450DR` (SOIC-8) | 3.3 V RS-485 transceiver with ±18 V bus fault tolerance & ±16 kV ESD. |
| `U1`, `L1`, `U8` | `LMR51430XFDDCR`, `SWPA4030S6R8MT`, `AP2112K-3.3TRG1` | Proven high-efficiency 24 V -> 5.1 V -> 3.3 V (±1.5%) power chain. |
| `U7` | `UCC27511ADBVR` (SOT-23-6) | 4 A / 8 A fast gate driver for clean 20 kHz switching of `Q3`. |
| `Q1`, `Q11`, `Q3` | `NCE60P50K` (2×), `BSC028N06LS3` | High-current 60 V low-Rds(on) power MOSFETs (TDSON-8). |
| `R15` | `WSL25122L000FEA` (`2 mΩ 3 W 1%`) | 4-terminal Kelvin current shunt. |
| `J1`, `J4`, `F1`, `C1`, `C20`, `C21` | `XT60PW-M` (`C98732`), `XT60PW-F` (`C428722`), Mini-blade fuse holder, 35 V bulk electrolytics | High-current 24 V / 30 A THT power interface (male input / female output keying prevents swapping PSU and heater) & bulk storage. |
| `J2`, `J3`, `J5`–`J9` | JST-XH (`2/4-pin`), `1×5` SWD header | Locking 2.50 mm headers for Dwarf 6 RS-485, 3× NTCs, and 2× 4-wire fans. |
