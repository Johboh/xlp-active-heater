# XL+ Active Heater (`xlp-active-heater`)

Open-source custom **24 V DC Active Chamber Heater controller PCB** (plus planned duct/enclosure CAD and bootloader build guide) for the **Original Prusa XL / XL+**, designed to be 100% firmware-compatible with Prusa's official `htcontroller` puppy firmware (`Prusa-Firmware-Buddy`).

Plug the board into the XL/XL+ **Dwarf 6** RS-485 bus slot, connect a dedicated 24 V PSU, a 24 V PTC heating element, three NTC thermistors, and a 4-wire 24 V PWM fan — stock XL/XL+ firmware automatically discovers the board, flashes `/system/res/puppies/fw-htcontroller.bin`, enables native PrusaSlicer / LCD chamber temperature control (`M141` / `M191`, up to 60 °C), and passes the built-in Active Heater selftest.

> **Status:** Architecture, protocol reverse-engineering, **PCB v1 schematic** (`hardware/v1/`, 5 hierarchical sheets, KiCad 10 ERC `0` violations), **PCB v1 `90 × 65 mm` 4-layer layout** (136 footprints, dual-layer stitched 15 A heater polygons, solid `In1.Cu` `GND` & 4-partition `In2.Cu` power planes, Freerouting 2.6.0 routed, KiCad 10 DRC `0` errors / `0` warnings / `0` unconnected / `0` schematic parity issues, Gate 3 regression `0` failures), and **JLCPCB fab/PCBA export** (`hardware/v1/export_fab.py`, LCSC-audited BOM & EasyEDA pad-verified CPL) are complete. Next milestones: prototype order & bring-up, `Prusa-Bootloader-Puppy` (`hw_type=47`, `0x10`) build verification, and `build123d` heater duct / enclosure CAD.

## Visual overview

### PCB (`hardware/v1`)

| Top (`F.Cu`, all parts, `90 × 65 mm`) | Bottom (`B.Cu`, bare, silkscreen & 15 A pours) |
| :---: | :---: |
| ![XL+ Active Heater v1 Top](hardware/v1/bom/xlp-active-heater_v1_pcb_top.png) | ![XL+ Active Heater v1 Bottom](hardware/v1/bom/xlp-active-heater_v1_pcb_bottom.png) |

---

## Architecture: Path A (Stock Prusa Firmware Clone, 24 V DC)

Instead of running mains AC inside the printer enclosure or writing custom controller firmware, this board implements the exact hardware topology expected by Prusa's open-source `src/puppy/htcontroller` firmware:

- **Physical Bus:** Connects to the unused **Dwarf 6** (`Dock::HTCONTROLLER = 6`) slot on the XL/XL+ half-duplex **RS-485 bus** (`230,400 baud, 8N1`) and `dwarf6Reset` (active-HIGH reset pulse from XLBuddy PCA9557 `P0`, inverted on-board to STM32 `NRST`).
- **Two-Stage Protocol:**
  1. **Puppy Bootloader (`0x10`, fixed address, non-dynamic):** Reports protocol `0x0302`, `hw_type = 47`, `bl_version >= 294`. XLBuddy verifies a salted SHA-256 digest against its embedded `fw-htcontroller.bin`, auto-flashes if needed, and starts the app.
  2. **Modbus RTU (`0x20`):** XLBuddy polls 15 Input Registers (`Status` at `0x8000`, FC `0x04`) and writes 8 Holding Registers (`Control` at `0x9000`, FC `0x10`) every 250 ms with an incrementing `activity` dead-man counter.
- **On-Board Safety Architecture (Hardware + Firmware):**
  - **Dual series 24 V power switches:** High-side 24 V rail enable (`PB1`, `D_ENABLE`, gated in hardware by `~D_FAULT`) + low-side 20 kHz PWM MOSFET (`PB3`, `TIM1_CH2` with `BDTR` Lock Level 3 + `SYSCFG` lockup/ECC break).
  - **High-side Kelvin current sense (`2 mΩ` 5 W shunt + `CSA230` 76 V ×100 = `0.2 V/A`):** Placed *between* the rail switch and heater/fan loads so the firmware runs a 4-state power-switch self-test at every boot, dynamically power-limits PTC cold inrush to **320 W**, and trips overcurrent in firmware at **15.0 A**.
  - **Independent hardware overcurrent latch:** `LM393` comparator (~15.13 A, powered from 24 V logic rail for wide common-mode margin, open-collector output pulled up to `+3V3`) -> cross-coupled `SN74LVC00A` NAND SR latch (`~D_FAULT` on `PA8`, pulsed reset `~D_RS_RESET` on `PA10`) physically cuts the 24 V rail independently of the MCU.
  - **Three NTC thermistors:** Chamber air (`PA4`, 33 kΩ 0.1%, 100 kΩ B=4267 K `104NT-4-R025H42G`), heater outlet air (`PB2`, 33 kΩ 0.1%, 100 kΩ B=3950 K), and heater ribs (`PA5`, 4.7 kΩ 0.1%, 100 kΩ B=3950 K).
  - **Monitored 4-wire 24 V element fan (`Fan 0`):** Per-fan high-side 24 V power switch (`PD8`), inverting 25 kHz PWM driver (`PC6`), and open-collector tachometer (`PC2`, must read `>= 300 RPM` while heating and `1000–10000 RPM` at 100% during selftest). Plus optional `Fan 1` (`PD9`/`PC7`/`PC1`).

---

## 24 V PTC Heating Element & PSU Sourcing (Sweden / EU)

### What the Stock Firmware Requires from the Heater Element
Because `fw-htcontroller.bin` runs a strict startup switch self-test and closed-loop 320 W power limiter:
- **Voltage:** **24 V DC** (dedicated external PSU — do **not** pull 13–15 A from the XLBuddy Dwarf 6 harness).
- **Startup Self-Test Window (at 25% duty):** Must draw **0.5 A – 10.0 A** average (`~0.6 Ω – 12 Ω` cold resistance) and `< 15.0 A` peak.
- **Power Rating:** **200 W – 350 W @ 24 V** (a 300–350 W PTC element — or **2× 150–200 W elements in parallel** — lets the firmware's `HeaterLimiter` smoothly regulate right up to its full **320 W** budget; a 200 W element also passes every check cleanly, just heats slightly slower).
- **Element Style:** **Insulated corrugated-fin aluminum PTC air heater** (ceramic PTC stones electrically insulated from the aluminum fins via polyimide/ceramic film so the fins are safe against chassis ground).
- **Element Fan (`Fan 0`):** Most cheap PTC heater assemblies ship with a 2-wire fan. You **must** use a **4-wire 24 V PWM + Tachometer fan** (2 pulses/rev, `1000–10000 RPM` at full speed, rated ≥ 70 °C ambient, e.g. 60×25 mm or 80×25 mm Sunon MagLev / Delta / GDSTIME 24 V 4-pin).

### Recommended Sources Shipping to Sweden (No Surprise Customs)

| Component | Recommended Option | Approx. Price (SEK) | Where to Buy (Sweden / EU) | Notes |
|---|---|---|---|---|
| **24 V 200 W PTC Heater Module (w/ 60×60 Housing)** | [**HTA3D 24 V 200 W PTC Ceramic Chamber Heater**](https://www.hta3d.com/en/ptc-ceramic-chamber-heater-24-v-200-w-with-24-v-dc-fan) (60×60 mm PA66 housing, grille, gasket, separate heater & fan leads) | ~200–300 kr | [**HTA3D**](https://www.hta3d.com/en/ptc-ceramic-chamber-heater-24-v-200-w-with-24-v-dc-fan) (Spain, EU VAT incl., ships to SE) | Ready-made 60×60 mm 24 V 200 W PTC module (cold inrush ~400 W, smoothly PWM-limited to 320 W by `fw-htcontroller.bin`). **Important:** Its included 60×60 mm 24 V fan is **2-wire** (no tachometer/PWM) — stock Prusa firmware requires a tach signal (`>= 300 RPM`, `1000–10000 RPM` in selftest), so **bolt a 60×60 mm 4-wire 24 V PWM+Tach fan** onto this housing instead (and optionally use 2× modules in parallel for the full 320 W budget). |
| **24 V 300 W / 350 W Corrugated PTC Element** | Insulated aluminum corrugated PTC air heater (`24V 300W`, ~120×50×26 mm or 140×32×26 mm) | ~110–200 kr | **AliExpress (Choice / IOSS VAT included)** | Widely stocked off-the-shelf; verify listing states **24 V DC** and **insulated surface** (*"insulated"* / *"surface not charged"*). |
| **24 V 350 W Dedicated PSU** | **Mean Well LRS-350-24** (24 V, 14.6 A) or **UHP-350-24** (fanless) | ~350–550 kr | **Electrokit**, **TME.eu**, **Elfa Distrelec**, **Mouser SE**, **Amazon.se** | Keep 24 V heater rail isolated from the printer's logic PSU; wire with 14 AWG / 2.5 mm² silicone wire. |
| **Element Fan (`Fan 0`, 60×60×25 mm 24 V)** | **3-wire (+Tach):** Sunon `MF60252V1-1000U-G99` (`MF60252V1-G99-A`, 24 V + GND + Tach, no PWM)<br>**4-wire (PWM+Tach):** Sunon `MF60252V1-1000U-Q99` or Noctua `NF-A6x25 24V PWM` | ~100–250 kr | [**TME.eu (`MF60252V1-G99-A`)**](https://www.tme.eu/se/en/details/mf60252v1-g99-a/dc24v-fans/sunon/mf60252v1-1000u-g99/), [**RGB Elektronika SE (`MF60252V1-1000U-G99`)**](https://rgbelektronika.se/product-swe-51191-mf60252v1-1000u-g99-sunon-mf60252v1-g99-a-60x60x25mm-24vdc-1-25w-flakt.html), **Elfa Distrelec**, **Mouser SE**, **Inet / Komplett** | Must have an open-collector **Tachometer** (2 PPR, `1000–10000 RPM` at 100%) and 24 V rating. Note: Sunon `-G99` is **3-wire** (no PWM pin — works fine for auto heating & selftest since `Q5` switches 24 V ON/OFF, always running 100% when enabled; leave `J8` pin 4 unconnected). Use a **4-wire** (`-Q99` or Noctua `NF-A6x25 24V PWM`) if you also want variable PWM speed control. |
| **NTC Thermistors (3×)** | Chamber: Semitec `104NT-4-R025H42G` (100 kΩ B=4267 K)<br>Outlet & Ribs (2×): 100 kΩ B=3950 K (≥ 150 °C glass/ring/cartridge) | ~30–80 kr each | **3DJake.se**, **3DPrima.com**, **Electrokit**, **Mouser SE** | Must match `config.hpp` Beta values (`4267 K` chamber, `3950 K` outlet & ribs) for accurate temperature reporting. |
| **Physical Thermal Safety Backstop** | 85 °C or 95 °C normally-closed bimetal thermostat (Klixon `KSD9700` / `KSD301`, 16 A) or 110 °C thermal fuse | ~25–50 kr | **Electrokit**, **TME.eu**, **Elfa Distrelec** | Wire directly in series with the PTC element on the aluminum frame as an ultimate non-electronic thermal cutoff. |
| **XL `Dwarf 6` Bus Cable (12-pin CLIK-Mate)** | 12-pin (`2×6`, 1.50 mm pitch) Molex CLIK-Mate Dual-Row cable (`503149-1200`/`1201`), single end — **or** official Prusa XL `Cable splitter-dwarf` (cut off the Dwarf end and terminate 4 wires into `J2` 4-pin JST-XH) | ~30–60 kr (AliExpress) / OEM spare (Prusa) | [**AliExpress (12P CLIK-Mate, single end)**](https://www.aliexpress.com/item/1005008362013256.html) or [**Prusa3D (`Cable splitter-dwarf`)**](https://www.prusa3d.com/product/cable-splitter-dwarf/) | Mates with `Dwarf 6` (`503154-1291`) on `FDM-XL-Splitter`. Populate/wire only `GND`, `RS485_A`, `RS485_B`, and `DWARF6_RST` into `J2` — leave `+24V`, `+5V`, and unused wires insulated/unconnected! See [`hardware/README.md`](hardware/README.md#prusa-xl-dwarf-6-connector-fdm-xl-splitter--j2). |

> **Tip on Nordic/Swedish distributors (Electrokit, Elfa Distrelec, TME, Farnell SE):** Industrial distributors stock 24 V PSUs, 4-wire fans, thermistors, and thermal fuses locally, but off-the-shelf high-wattage **24 V** PTC air elements (300–350 W) are rare in industrial catalogs (which mostly stock 230 V AC STEGO/DBK heaters). Sourcing the raw insulated 24 V PTC element from **HTA3D (EU)** or **AliExpress (IOSS)** and all safety/power/fan components from Swedish/EU distributors is the most cost-effective and reliable combination.

---

## What's in this Repository

| Directory | Contents |
|---|---|
| [`hardware/`](hardware/README.md) | KiCad 10 project ([`v1/`](hardware/v1/)): 5-sheet hierarchical schematic (`STM32G070RBT6`, `SP3485EN`, `CSA230`, `LM393`, `SN74LVC00A`, `UCC27511A`, `TPS5430`, `AMS1117-3.3`), routed `90 × 65 mm` 4-layer PCB (`place_pcb.py` + `preroute_pcb.py` + Freerouting 2.6.0 + `postroute_pcb.py` + `verify_pcb.py` + `export_fab.py`), custom footprints/3D models, [`component_review.md`](hardware/v1/component_review.md), PDF, BOM, STEP & renders. |
| [`firmware/`](firmware/README.md) | Build & SWD flashing guide for `Prusa-Bootloader-Puppy` (`hw_type = 47`, fixed address `0x10`) and verification against stock `Prusa-Firmware-Buddy`. |
| [`cad/`](cad/README.md) | Planned `build123d` parametric CAD for the PTC heater housing, 4-wire fan duct, NTC mounting, and PCB enclosure. |
| [`.agents/rules/`](.agents/rules/) | Engineering & verification rules for PCB design ([`pcb_design.md`](.agents/rules/pcb_design.md)) and CAD ([`cad.md`](.agents/rules/cad.md)). |

---

## License & Attribution

This project is licensed under the **GNU General Public License v3.0 (GPL-3.0)** — see [`LICENSE`](LICENSE) — matching the license of Prusa Research's [`Prusa-Firmware-Buddy`](https://github.com/prusa3d/Prusa-Firmware-Buddy) and [`Prusa-Bootloader-Puppy`](https://github.com/prusa3d/Prusa-Bootloader-Puppy).

- Hardware pinouts, protocol definitions, and safety parameters are derived from the GPLv3-licensed `src/puppy/htcontroller` firmware and host driver in `Prusa-Firmware-Buddy`.
- *Original Prusa XL®* and *Prusa XL+* are trademarks of Prusa Research a.s. This is an independent community DIY project and is not affiliated with or endorsed by Prusa Research.
