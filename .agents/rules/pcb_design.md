# PCB Design, Routing & Validation Rules (KiCad 10 + Freerouting 2.x)

> **Purpose:** Prevent recurring electrical, high-current 24 V thermal, safety-interlock, and manufacturing defects on `xlp-active-heater`. Follow these rules on every schematic, BOM, or PCB change.

---

## 1. Electrical & Firmware Compatibility Invariants (Stock `fw-htcontroller.bin`)
Never alter these pin assignments, polarities, or circuit gains without updating `Prusa-Firmware-Buddy`:
- **MCU & Clock:** `STM32G070RBT6` (LQFP-64, 128 KB Flash, 36 KB RAM), `12 MHz` HSE crystal on `PF0`/`PF1` (`SYSCLK = 64 MHz`).
- **RS-485 (`USART1`):** `PC4` (`TX`), `PC5` (`RX`, with `10 kΩ` pull-up to `+3V3` to avoid idle framing errors), `PA12` (`DE`, active-HIGH, `10 kΩ` pull-down to `GND`). Half-duplex `230,400 baud 8N1`.
- **Dwarf 6 Reset Input:** XLBuddy drives `dwarf6Reset` **HIGH** (10 ms pulse) to reset. Must be inverted via an N-FET (`Q4`) to pull `NRST` **LOW**.
- **Dual Series 24 V Switches & Shunt Placement (CRITICAL for Boot `SelfTest`):**
  - High-side rail enable switch (`PB1` `D_ENABLE`, active HIGH, hardware-ANDed with `~D_FAULT`) **upstream** of the `2 mΩ` shunt (`R_SHUNT`).
  - Bulk capacitor bank (`2× 470 µF 35 V`), both fan power switches, and heater `+` **downstream** of the shunt (`+24V_RAIL`).
  - Low-side 20 kHz PWM MOSFET (`PB3` `D_HEATER_PWM`, `TIM1_CH2`, active HIGH, gate-driven by `UCC27511A`) switches `HEATER_MINUS` to `GND`.
- **Current Sense Chain (`PB0`, `ADC1_IN8`):** `2 mΩ ±1%` Kelvin shunt into `TSC103` (`SEL1=SEL2=+3V3`, Gain `100 V/V` -> `0.200 V/A`), RC-filtered (`1 kΩ + 470 nF`, `tau = 0.47 ms`, `~2 ms` settle) so 20 kHz PWM ripple is averaged out.
- **Hardware Overcurrent Latch:** `LMV331` comparator trips at **`~15.13 A`** (`V_ref ≈ 3.025 V` via `3.0 kΩ / 33 kΩ` from `+3V3`) -> cross-coupled `SN74LVC00A` NAND SR latch -> `~D_FAULT` (`PA8`, active LOW) & `~D_RS_RESET` (`PA10`, active LOW, pulsed 2 ms at boot only; **never** held low).
- **3.3 V Rail Accuracy (`VDDA`):** Must stay strictly inside **`3.15 V – 3.45 V`** (`AP2112K-3.3` ±1.5% LDO) or firmware trips `fault_reference`.
- **NTC Dividers (NTC to GND, pull-up to `+3V3`):**
  - `PA4` (`A_NTC_AMBIENT` / Chamber): **`33 kΩ 0.1%`** pull-up (`100 kΩ B=4267 K` NTC).
  - `PB2` (`A_NTC_CHAMBER` / Outlet): **`33 kΩ 0.1%`** pull-up (`100 kΩ B=3950 K` NTC).
  - `PA5` (`A_NTC_HEATER` / Ribs): **`4.7 kΩ 0.1%`** pull-up (`100 kΩ B=3950 K` NTC).
- **4-Wire 24 V Fans (`Fan 0` required, `Fan 1` optional):**
  - High-side 24 V enable: `PD8` (`Fan 0`), `PD9` (`Fan 1`), active HIGH (`HL2309` P-FET + `2N7002` driver).
  - **Inverting** 25 kHz PWM (`TIM_OCPOLARITY_LOW`): `PC6` (`Fan 0`), `PC7` (`Fan 1`) -> `2N7002` open-drain with `10 kΩ` pull-up to `+5V`.
  - Tachometer (`GPIO_NOPULL` in firmware): `PC2` (`Fan 0`), `PC1` (`Fan 1`) -> **external `10 kΩ` pull-up to `+3V3`**.

---

## 2. Locked Mechanical Outline & Placement (`v1`)
Never alter the board outline, mounting hole coordinates, or edge-connector positions without updating CAD (`cad/`):
- **Board Outline (`Edge.Cuts`):** `90.0 × 65.0 mm` rectangle (`x = 100.0..190.0 mm`, `y = 100.0..165.0 mm`), `3.0 mm` corner radius (`4`-layer `1.6 mm` FR4).
- **Mounting Holes (`H1`–`H4`, M3 `Ø 3.2 mm` NPTH, `Ø 6.1 mm` copper keepouts on `F.Cu`/`B.Cu`):**
  - `H1`: `(104.5, 104.5)`, `H2`: `(185.5, 104.5)`, `H3`: `(104.5, 160.5)`, `H4`: `(185.5, 160.5)` (`81.0 × 56.0 mm` pitch, `4.5 mm` inset from edges).
- **Connector Edges:**
  - **Top edge (`y = 100`):** `J1` (`XT60PW-M`, 24 V IN), `F1` (`20 A` blade fuse), `J4` (`XT60PW-F`, 24 V HEATER OUT).
  - **Left edge (`x = 100`):** `J2` (`JST-XH 4-pin`, Dwarf 6 RS-485 + `dwarf6Reset`).
  - **Bottom edge (`y = 165`):** `J3` (`1×5` SWD), `J5` (`NTC_CH`), `J6` (`NTC_OUT`), `J7` (`NTC_RIB`), `J8` (`FAN0`, required).
  - **Right edge (`x = 190`):** `J9` (`FAN1`, optional).

---

## 3. Stackup & JLCPCB 4-Layer Manufacturing Rules (15 A High-Current 24 V)
- **Stackup:** 4-layer `1.6 mm` FR4 — `F.Cu` (`2 oz` recommended, or `1 oz` with dual-layer copper pours), `In1.Cu` (`0.5 oz`/`1 oz`), `In2.Cu` (`0.5 oz`/`1 oz`), `B.Cu` (`2 oz` / `1 oz`).
  - `In1.Cu`: Solid, uninterrupted `GND` plane.
  - `In2.Cu`: Partitioned power pours (`+24V_UNSW`, `+24V_RAIL`, `+5V`, `+3V3`) **only — zero signal routing**.
  - **Both inner layers MUST have layer type `power`** (`LT_POWER`) before DSN export so Freerouting never routes signals through planes.
- **High-Current 24 V Copper Sizing (15 A continuous / 16 A trip):**
  - Use **wide copper polygons (`≥ 6 mm` wide on `2 oz`, or `≥ 6 mm` mirrored on both `F.Cu` and `B.Cu` stitched with `≥ 12× 0.4 mm` vias on `1 oz`)** for `+24V_IN`, `+24V_UNSW`, `+24V_SHUNT_IN`, `+24V_RAIL`, `HEATER_MINUS`, and the `Q3` Source-to-`GND` return path.
  - **Kelvin Sensing on `R_SHUNT` (`2 mΩ`):** Route `SHUNT_P` and `SHUNT_M` as a tight differential pair directly from the **inner sides of the shunt pads** to `TSC103` pins 8 and 1 (`0` shared high-current copper!).
  - **Bulk Cap Placement:** Place `C20`/`C21` (`2× 470 µF 35 V`), `D4` (`B560C`), `Q3`, and `J4` (`HEATER_OUT`) in a tight, low-inductance high-current loop to minimize 20 kHz switching EMI.
- **Design Rule Floors (`.kicad_pro`):**
  - Copper-to-copper clearance: `≥ 0.15 mm` (`≥ 0.30 mm` on 24 V high-current nets).
  - Minimum signal track width: `≥ 0.15 mm` (6 mil).
  - Minimum via: `0.50 mm` pad / `0.30 mm` drill (`0.10 mm` annular ring — JLCPCB free `0.3 mm` tier); `0.80 / 0.40 mm` stitching vias on 24 V / GND high-current paths.
  - Hole-to-copper (different net): `≥ 0.22 mm`; copper-to-`Edge.Cuts`: `≥ 0.30 mm`.
- **Single-Sided Economic PCBA:** Keep all SMD components on `F.Cu`; only high-current THT connectors (`J1` `XT60PW-M`, `J4` `XT60PW-F`, `C1`/`C20`/`C21` bulk caps, `F1` blade fuse holder, JST-XH headers) use THT pads.
- **Assembly / BOM Hygiene:** Prefer JLCPCB Basic/Preferred parts; avoid `0402` passives on power/thermal nets (use `0603` / `0805` with symmetric thermal-relief traces to prevent tombstoning); verify TVS clamp voltage against downstream IC `Abs Max`.

---

## 4. Analog & Noise Isolation
- Keep `Y1` (12 MHz crystal), `U4` (`TSC103`), `U5` (`LMV331`), and the three NTC dividers spatially separated from the `LMR51430` buck `SW` node and `Q3` 20 kHz heater switching node.
- Keep `BAT54S` ESD clamps and `100 nF` NTC filter caps close to the MCU/connectors; keep `SM712` TVS adjacent to `J2` RS-485 pins.

---

## 5. KiCad 10 + Freerouting 2.x Workflow
1. **Netclasses First:** Define `Default` (`0.15/0.15`), `Power_3V3`/`Ground` (`0.25/0.15`), `Power_5V` (`0.60/0.15`), `Diff_RS485` (`0.25/0.15`), `Kelvin_Sense` (`0.20/0.15`), `Power_24V_Fan` (`0.80/0.25`), and `Power_24V_Heater` (`polygon / ≥ 6.0 mm`, `0.30` clearance).
2. **Pre-Route & Lock:** High-current 24 V polygons, Kelvin sense pair (`SHUNT_P`/`SHUNT_M`), buck `SW` polygon, 12 MHz HSE crystal, `RS485_A`/`RS485_B` differential pair, and `Q3` gate-drive loop (`UCC27511A` -> `Q3`).
3. **Freerouting CLI:** Run with `--router.automatic_neckdown=false --router.autorouter.via_touching_pad=false` on signal nets only.
4. **Silkscreen:** Label all connectors (`24V IN`, `HEATER OUT`, `DWARF 6 RS485`, `CHAMBER NTC`, `OUTLET NTC`, `RIBS NTC`, `FAN 0`, `FAN 1`, `SWD`), pin 1 markers, polarity (`+`/`-`), `${REVISION}`, and `${ISSUE_DATE}`.

---

## 6. Mandatory Verification Gates (Run Before Finishing)
Never report a schematic or routed PCB "done" until the applicable gates pass with `0` errors:

### Gate 1 — Schematic ERC
```bash
kicad-cli sch erc --severity-all --exit-code-violations hardware/v1/xlp-active-heater.kicad_sch
```
- **Pass:** `0` errors, `0` warnings.

### Gate 2 — KiCad 10 DRC (once PCB is laid out)
```bash
kicad-cli pcb drc --schematic-parity --severity-error --severity-warning --exit-code-violations hardware/v1/xlp-active-heater.kicad_pcb
```
- **Pass:** `0` errors, `0` warnings, `0` unconnected airwires, `0` schematic parity mismatches.

### Gate 3 — Automated Regression Check (once PCB is laid out)
Assert zero overlapping courtyards/bodies, intact `In1.Cu`/`In2.Cu` planes, zero via-in-pad, Kelvin sense integrity, and `≥ 6 mm` effective copper width on all 15 A heater paths.

### Gate 4 — 3D Models (`easyeda2kicad.exe`), Fab & Visual Sanity
- **Missing 3D Models & LCSC Footprint/Pinout Verification (`easyeda2kicad.exe`):**
  - Use `easyeda2kicad.exe` (installed via `pip install easyeda2kicad`) to download missing `.step` 3D models and verify LCSC part numbers, pinouts, and pad frames directly from EasyEDA/LCSC:
    ```bash
    easyeda2kicad.exe --symbol --footprint --3d --lcsc_id=C98732 --output=/tmp/part
    ```
  - Store downloaded project 3D models in `hardware/v1/3dmodels/` and reference them via `${KIPRJMOD}/3dmodels/<Model>.step` inside project-local footprints in `hardware/v1/xlp-active-heater.pretty/` (registered in `fp-lib-table`) so `lib_footprint_mismatch` stays `0`.
  - **STEP Origin & Polarity Check:** EasyEDA `.step` files can have a different native origin from the `.wrl` / KiCad footprint — always verify `(offset ...)` and `(rotate ...)` against pad coordinates and inspect both Top and angled perspective 3D renders to confirm pins/pegs drop cleanly into pads and `+`/`-` keying matches the schematic!
- **Board STEP, Fab & 3D Renders:**
  - Export `bom/xlp-active-heater_v1_schematic.pdf`, `bom/xlp-active-heater_v1_bom.csv`, STEP (`kicad-cli pcb export step --subst-models --no-dnp`), and high-quality top/bottom 3D PNG renders (`bom/xlp-active-heater_v1_pcb_top.png` and `_bottom.png`); inspect both renders visually.
