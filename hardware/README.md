# Active Heater PCB Hardware

Custom 4-layer (`1.6 mm`, `90 × 65 mm`, `3 mm` corner radius, 4× M3 mounting holes on an `81 × 56 mm` pitch) **24 V DC Active Chamber Heater controller PCB** for the Original Prusa XL / XL+, designed in KiCad 10 for single-sided `F.Cu` JLCPCB PCBA to run Prusa's stock `fw-htcontroller.bin` puppy firmware without modification.

## Revisions

- **[`v1/`](v1/):** Routed `90 × 65 mm` 4-layer prototype revision (5 hierarchical sheets, KiCad 10 ERC `0` violations; 148 footprints on `F.Cu` with dual-layer stitched 15 A heater polygons, solid `In1.Cu` `GND` + 4-partition `In2.Cu` power planes, on-board 12.2 V fan buck `U9` + `JP2`/`JP3` 12 V/24 V fan voltage jumpers, Freerouting 2.6.0 routed, KiCad 10 DRC `0` errors / `0` warnings / `0` unconnected / `0` schematic parity issues, Gate 3 regression `0` failures).
  - Schematic PDF: [`v1/bom/xlp-active-heater_v1_schematic.pdf`](v1/bom/xlp-active-heater_v1_schematic.pdf)
  - BOM & STEP: [`v1/bom/xlp-active-heater_v1_bom.csv`](v1/bom/xlp-active-heater_v1_bom.csv), [`v1/bom/xlp-active-heater_v1.step`](v1/bom/xlp-active-heater_v1.step)
  - Component & circuit review: [`v1/component_review.md`](v1/component_review.md)
  - Reproducible scripts: [`v1/generate_schematic.py`](v1/generate_schematic.py), [`v1/place_pcb.py`](v1/place_pcb.py), [`v1/preroute_pcb.py`](v1/preroute_pcb.py), [`v1/postroute_pcb.py`](v1/postroute_pcb.py), [`v1/verify_pcb.py`](v1/verify_pcb.py), [`v1/export_fab.py`](v1/export_fab.py)
  - JLCPCB fab/PCBA export (gitignored in `v1/fab/`): regenerate anytime with `"C:/Program Files/KiCad/10.0/bin/python.exe" hardware/v1/export_fab.py` (produces Gerber ZIP, JLCPCB BOM/CPL with EasyEDA pad-verified rotations/origins, and `README_JLCPCB_ORDER.txt`).

| `v1` Top (`F.Cu`, all parts, routed) | `v1` Bottom (`B.Cu`, bare, silkscreen & 15 A pours) |
| :---: | :---: |
| ![XL+ Active Heater v1 Top](v1/bom/xlp-active-heater_v1_pcb_top.png) | ![XL+ Active Heater v1 Bottom](v1/bom/xlp-active-heater_v1_pcb_bottom.png) |

## Key Specs (`v1`)

| Subsystem | Part(s) | Notes |
|---|---|---|
| **MCU** | `STM32G070RBT6` (`U2`, LQFP-64) | 12 MHz HSE (`Y1`), `BOOT0` (`SW1`) + `RESET` (`SW2`), `1×5` SWD (`J3`), matches `htcontroller.ioc` pin-for-pin |
| **RS-485 & Dwarf 6 Bus** | `SP3485EN` (`U3`, Basic), `H15VNT2B` (`D7`, Preferred), `2N7002` (`Q4`) | `USART1` (`PC4`/`PC5`/`PA12`), `230,400 baud 8N1`, optional `120 Ω` jumper (`JP1`), inverting `dwarf6Reset` -> `NRST` |
| **Logic Power Rails** | `TPS5430DDAR` (`U1`, 5.29 V Basic) + `AMS1117-3.3` (`U8`, 3.3 V ±1% Basic) | `SS34` reverse-blocking (`D2`) & catch (`D15`) diodes; `VDDA` strictly within firmware's `3.15–3.45 V` window |
| **24 V Input & Protection** | `XT60PW-M` (`J1`), Littelfuse `178.6764.0001` MINI Fuse Holder (`F1`), `SMBJ26CA` (`D1`) | Dedicated 24 V PSU input (isolated from XLBuddy logic harness) |
| **Series Rail Enable Switch** | 2× parallel `XRS100P06F` 60 V / 5.5 mΩ P-FETs (`Q1`/`Q11`) + `2N7002` (`Q2`) + `BZT52C12` (`D3`, Preferred) | Controlled by `PB1 (D_ENABLE) AND PA8 (~D_FAULT)`; disconnects 24 V from shunt, heater, and both fans |
| **Current Sense & HW OC Latch** | `2 mΩ` 5 W Kelvin shunt (`R15`, `PEWF2512F2L00Q9`) + `CSA230PASOT235` (`U4`, 76 V ×100) + `LM393` (`U5`, Basic) + `SN74LVC00A` (`U6`) | `0.200 V/A` -> `1 kΩ / 470 nF` RC filter to `PB0`; HW comparator trips at `~15.13 A` -> NAND SR latch (`PA8`/`PA10`) |
| **20 kHz Heater PWM Stage** | `UCC27511ADBV` (`U7`, 4A/8A) + `BSC016N06NS` (`Q3`, 60 V / 1.6 mΩ N-FET) + `SS56C` (`D4`, Preferred) | Driven by `PB3 (TIM1_CH2)` at 20 kHz, 320 W firmware power budget, `XT60PW-F` female 30 A heater output (`J4`, keyed against `J1` male input) |
| **3× NTC Thermistor Inputs** | `J5` (`PA4`), `J6` (`PB2`), `J7` (`PA5`) + `BAT54S` ESD clamps | Pull-ups to `+3V3`: `33 kΩ 0.1%` (chamber & outlet), `4.7 kΩ 0.1%` (ribs); `100 nF` filters |
| **2× 4-Wire 12 V / 24 V PWM Fans** | `U9` (`TPS5430DDAR` 12.21 V Basic buck), `JP2`/`JP3` (`1×3` VSEL), `J8` (Fan 0, required), `J9` (Fan 1, optional), `HL2309` (`Q5`/`Q8`) + `2N7002` (`Q6`/`Q7`/`Q9`/`Q10`) | Independent 12 V/24 V jumper selection per fan (`1–2 = 24 V`, `2–3 = 12 V`), per-fan high-side power switch (`PD8`/`PD9`), inverting 25 kHz 5 V PWM (`PC6`/`PC7`), external `10 kΩ` tach pull-up to `+3V3` (`PC2`/`PC1`) |

## Exact STM32G070RBT6 Pin Mapping (`htcontroller.ioc`)

| STM32 Pin | Signal | Function | Polarity / Hardware Detail |
|---|---|---|---|
| `PF0`, `PF1` | `OSC_IN`, `OSC_OUT` | 12 MHz HSE | PLL `×16 / 3 = 64 MHz` |
| `PC4`, `PC5`, `PA12` | `RS485_TX`, `RS485_RX`, `RS485_DE` | `USART1` AF1 | Hardware DE active-HIGH; `RX` pulled UP, `DE` pulled DOWN |
| `PB0` | `A_HEATER_CURRENT` | `ADC1_IN8` | `CSA230` ×100 across `2 mΩ` Kelvin shunt (`0.200 V/A`), RC filtered |
| `PB1` | `D_ENABLE` | GPIO Output | Active-HIGH; hardware-ANDed with `~D_FAULT` |
| `PB3` | `D_HEATER_PWM` | `TIM1_CH2` AF1 | Active-HIGH, 20 kHz (`ARR=3199`), hardware-locked |
| `PA8` | `D_FAULT` | GPIO Input (`EXTI8`) | Active-LOW (`~D_FAULT`) from NAND SR latch |
| `PA10` | `D_RS_RESET` | GPIO Output | Active-LOW (`~D_RS_RESET`), pulsed 2 ms at boot only |
| `PA4` | `A_NTC_AMBIENT` | `ADC1_IN4` | Chamber NTC (`100 kΩ B=4267 K`), `33 kΩ 0.1%` pull-up |
| `PB2` | `A_NTC_CHAMBER` | `ADC1_IN10` | Heater Outlet NTC (`100 kΩ B=3950 K`), `33 kΩ 0.1%` pull-up |
| `PA5` | `A_NTC_HEATER` | `ADC1_IN5` | Heater Ribs NTC (`100 kΩ B=3950 K`), `4.7 kΩ 0.1%` pull-up |
| `PC6`, `PC7` | `FAN_0_PWM`, `FAN_1_PWM` | `TIM3_CH1`, `CH2` AF1 | Active-LOW (`TIM_OCPOLARITY_LOW`) -> inverting N-FET -> 5 V PWM |
| `PD8`, `PD9` | `FAN_0_ENABLE`, `FAN_1_ENABLE` | GPIO Output | Active-HIGH -> high-side 24 V fan supply switch |
| `PC2`, `PC1` | `FAN_0_TACH`, `FAN_1_TACH` | `TIM15_CH2`, `CH1` AF2 | Falling-edge capture, external `10 kΩ` pull-up to `+3V3` |
| `PA13`, `PA14` | `SWDIO`, `SWCLK/BOOT0` | SWD / Boot | `1×5` SWD header (`J3`) + `BOOT0` tactile button (`SW1`) |

## Prusa XL `Dwarf 6` Connector (`FDM-XL-Splitter` ↔ `J2`)

On the Prusa XL, `Dwarf 3`–`Dwarf 6` on `FDM-XL-Splitter` (and `DWARF 1`–`2` on the Sandwich board) use **12-pin (`2×6`, 1.50 mm pitch) Molex CLIK-Mate Dual-Row** headers:
- **Board-side header on `FDM-XL-Splitter` (`Dwarf 3`–`6`, black):** Molex `503154-1291` (vertical SMT, 12-circuit; beige `503154-1290` on Sandwich `DWARF 1`–`2`).
- **Board-side header on `FDM-XL-Dwarf` (`J5`, beige):** Molex `503148-1290` (right-angle SMT, 12-circuit).
- **Mating cable plug (to plug into `Dwarf 6`):** Molex `503149-1200` (beige) / `503149-1201` (black) with `503429-0000` (gold) or `502579-0000` (tin) terminals — or pre-terminated single-end 12-pin CLIK-Mate cable (see [root `README.md`](../README.md#recommended-sources-in-the-eu)).
- **Our PCB (`J2`):** Kept as a standard **4-pin `JST-XH` (`B4B-XH-A`)** carrying only `GND` (Pin 1), `RS485_A` (Pin 2), `RS485_B` (Pin 3), and `DWARF6_RST_IN` (Pin 4) — physically isolating the XL's 24 V / 5 V rails from our external 24 V heater PSU.

### Verified `FDM-XL-Dwarf` `J5` Pinout (Probed on Real Hardware)

Pin numbering looking at the **back solder legs of `J5` on `FDM-XL-Dwarf`**, Pin `1` on the left (closest to `C30` `100 µF 35 V` capacitor) → Pin `12` on the right (closest to `D23` / `HEATER`):

| `J5` Pin | Signal | Status | Notes / Adapter Wiring to `J2` (4-pin JST-XH) |
|---|---|---|---|
| **Pin 1** | *TBD (`DWARF6_RST` / `STEP` / `DIR`)* | Unverified | Probe live on XL `Dwarf 6` to identify which of Pins `1`, `3`, `8` pulses HIGH on reset → wire that one to `J2` Pin 4 (`DWARF6_RST_IN`). |
| **Pin 2** | **`RS485_B` (`D−`)** | **Verified** | Routed via `L15` common-mode choke to RS-485 transceiver Pin 7 (`B`) → wire to **`J2` Pin 3 (`RS485_B`)**. |
| **Pin 3** | *TBD (`DWARF6_RST` / `STEP` / `DIR`)* | Unverified | Probe live on XL `Dwarf 6` (see Pin 1 note). |
| **Pin 4** | **`RS485_A` (`D+`)** | **Verified** | Routed via `L15` common-mode choke to RS-485 transceiver Pin 6 (`A`) → wire to **`J2` Pin 2 (`RS485_A`)**. |
| **Pin 5** | **`+5V`** | **Verified** | Protected by `D22` (`SMBJ5.0A`, marked `HE`) → **Do NOT connect** (leave insulated/depinned). |
| **Pin 6** | **`GND`** | **Verified** | Common ground shared with `C30` `−` and RS-485 transceiver `GND` (non-isolated bus) → wire one GND pin to **`J2` Pin 1 (`GND`)**. |
| **Pin 7** | **`GND`** | **Verified** | Common ground (shared with Pin 6). |
| **Pin 8** | *TBD (`DWARF6_RST` / `STEP` / `DIR`)* | Unverified | Probe live on XL `Dwarf 6` (see Pin 1 note). |
| **Pin 9** | **`GND`** | **Verified** | Common ground (shared with Pin 6). |
| **Pin 10** | **`+24V`** | **Verified** | Fused `2 A` on `FDM-XL-Splitter` → **Do NOT connect** (leave insulated/depinned). |
| **Pin 11** | **`GND`** | **Verified** | Common ground (shared with Pin 6). |
| **Pin 12** | **`+24V`** | **Verified** | Protected by `D23` (`SMBJ26A`, marked `JG`), feeds `C30` `+` & `HEATER` → **Do NOT connect** (leave insulated/depinned). |
