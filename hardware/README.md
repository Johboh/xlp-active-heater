# Active Heater PCB Hardware

Custom 4-layer (`1.6 mm`, `90 × 65 mm`, `3 mm` corner radius, 4× M3 mounting holes on an `81 × 56 mm` pitch) **24 V DC Active Chamber Heater controller PCB** for the Original Prusa XL / XL+, designed in KiCad 10 for single-sided `F.Cu` JLCPCB PCBA to run Prusa's stock `fw-htcontroller.bin` puppy firmware without modification.

## Revisions

- **[`v1/`](v1/):** Initial schematic & `90 × 65 mm` component placement (5 hierarchical sheets, KiCad 10 ERC `0` violations; 136 footprints placed on `F.Cu` with `0` courtyard overlaps, `0` DRC errors/warnings, `0` schematic parity issues; **routing pending**).
  - Schematic PDF: [`v1/bom/xlp-active-heater_v1_schematic.pdf`](v1/bom/xlp-active-heater_v1_schematic.pdf)
  - BOM: [`v1/bom/xlp-active-heater_v1_bom.csv`](v1/bom/xlp-active-heater_v1_bom.csv)
  - Component & circuit review: [`v1/component_review.md`](v1/component_review.md)
  - Reproducible generators: [`v1/generate_schematic.py`](v1/generate_schematic.py), [`v1/place_pcb.py`](v1/place_pcb.py)

| `v1` Top (`F.Cu`, all parts, pre-routing) | `v1` Bottom (`B.Cu`, bare, silkscreen & THT pads) |
| :---: | :---: |
| ![XL+ Active Heater v1 Top](v1/bom/xlp-active-heater_v1_pcb_top.png) | ![XL+ Active Heater v1 Bottom](v1/bom/xlp-active-heater_v1_pcb_bottom.png) |

## Key Specs (`v1`)

| Subsystem | Part(s) | Notes |
|---|---|---|
| **MCU** | `STM32G070RBT6` (`U2`, LQFP-64) | 12 MHz HSE (`Y1`), `BOOT0` (`SW1`) + `RESET` (`SW2`), `1×5` SWD (`J3`), matches `htcontroller.ioc` pin-for-pin |
| **RS-485 & Dwarf 6 Bus** | `THVD1450D` (`U3`), `SM712` (`D7`), `2N7002` (`Q4`) | `USART1` (`PC4`/`PC5`/`PA12`), `230,400 baud 8N1`, optional `120 Ω` jumper (`JP1`), inverting `dwarf6Reset` -> `NRST` |
| **Logic Power Rails** | `LMR51430XFDDCR` (`U1`, 5.1 V) + `AP2112K-3.3` (`U8`, 3.3 V ±1.5%) | `SS34` reverse-blocking diode (`D2`) on logic tap; `VDDA` strictly within firmware's `3.15–3.45 V` window |
| **24 V Input & Protection** | `XT60PW-M` (`J1`), 20 A Fuse (`F1`), `SMBJ26CA` (`D1`) | Dedicated 24 V PSU input (isolated from XLBuddy logic harness) |
| **Series Rail Enable Switch** | 2× parallel 60 V P-FETs (`Q1`/`Q11`) + `2N7002` (`Q2`) + `BZT52C12` (`D3`) | Controlled by `PB1 (D_ENABLE) AND PA8 (~D_FAULT)`; disconnects 24 V from shunt, heater, and both fans |
| **Current Sense & HW OC Latch** | `2 mΩ` 3 W Kelvin shunt (`R15`) + `TSC103IYPT` (`U4`, ×100) + `LMV331` (`U5`) + `SN74LVC00A` (`U6`) | `0.200 V/A` -> `1 kΩ / 470 nF` RC filter to `PB0`; HW comparator trips at `~15.13 A` -> NAND SR latch (`PA8`/`PA10`) |
| **20 kHz Heater PWM Stage** | `UCC27511ADBV` (`U7`, 4A/8A) + `BSC028N06LS3` (`Q3`, 60 V N-FET) + `B560C` (`D4`) | Driven by `PB3 (TIM1_CH2)` at 20 kHz, 320 W firmware power budget, `XT60PW-F` female 30 A heater output (`J4`, keyed against `J1` male input) |
| **3× NTC Thermistor Inputs** | `J5` (`PA4`), `J6` (`PB2`), `J7` (`PA5`) + `BAT54S` ESD clamps | Pull-ups to `+3V3`: `33 kΩ 0.1%` (chamber & outlet), `4.7 kΩ 0.1%` (ribs); `100 nF` filters |
| **2× 4-Wire 24 V PWM Fans** | `J8` (Fan 0, required), `J9` (Fan 1, optional), `HL2309` (`Q5`/`Q8`) + `2N7002` (`Q6`/`Q7`/`Q9`/`Q10`) | Per-fan 24 V supply switch (`PD8`/`PD9`), inverting 25 kHz 5 V PWM (`PC6`/`PC7`), external `10 kΩ` tach pull-up to `+3V3` (`PC2`/`PC1`) |

## Exact STM32G070RBT6 Pin Mapping (`htcontroller.ioc`)

| STM32 Pin | Signal | Function | Polarity / Hardware Detail |
|---|---|---|---|
| `PF0`, `PF1` | `OSC_IN`, `OSC_OUT` | 12 MHz HSE | PLL `×16 / 3 = 64 MHz` |
| `PC4`, `PC5`, `PA12` | `RS485_TX`, `RS485_RX`, `RS485_DE` | `USART1` AF1 | Hardware DE active-HIGH; `RX` pulled UP, `DE` pulled DOWN |
| `PB0` | `A_HEATER_CURRENT` | `ADC1_IN8` | `TSC103` ×100 across `2 mΩ` shunt (`0.200 V/A`), RC filtered |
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
