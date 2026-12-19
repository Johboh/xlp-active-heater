"""Create and populate xlp-active-heater.kicad_pcb (90 x 65 mm, 4-layer, placement only — no routing).

Run with KiCad 10 Python:
    "C:/Program Files/KiCad/10.0/bin/python.exe" -X utf8 hardware/v1/place_pcb.py

Reads the authoritative netlist exported from xlp-active-heater.kicad_sch, loads all 136
footprints from KiCad 10 standard libraries onto F.Cu (bare B.Cu), assigns every pad's net
for 100% schematic parity, checks for zero courtyard overlaps and board-edge clearance, and
saves hardware/v1/xlp-active-heater.kicad_pcb.
"""

from __future__ import annotations

import math
import pathlib
import re
import subprocess
import sys

import pcbnew

HERE = pathlib.Path(__file__).resolve().parent
SCH = HERE / "xlp-active-heater.kicad_sch"
PCB = HERE / "xlp-active-heater.kicad_pcb"
NET_TMP = HERE / "bom" / "_place_tmp.net"
KICAD_CLI = pathlib.Path("C:/Program Files/KiCad/10.0/bin/kicad-cli.exe")
FP_DIR = pathlib.Path("C:/Program Files/KiCad/10.0/share/kicad/footprints")

# Board geometry: 90 x 65 mm rectangle with 3 mm rounded corners
BX0, BY0 = 100.0, 100.0
BW, BH = 90.0, 65.0
BX1, BY1 = BX0 + BW, BY0 + BH
CORNER_R = 3.0


def mm(v: float) -> int:
    return pcbnew.FromMM(v)


def pt(x: float, y: float) -> pcbnew.VECTOR2I:
    return pcbnew.VECTOR2I(mm(x), mm(y))


# ---------------------------------------------------------------------------
# 1. Export & Parse Authoritative KiCad Netlist from Schematic
# ---------------------------------------------------------------------------

def export_and_parse_netlist():
    NET_TMP.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        [str(KICAD_CLI), "sch", "export", "netlist", "--format", "kicadsexpr", "-o", str(NET_TMP), str(SCH)],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"Netlist export failed:\n{r.stdout}\n{r.stderr}")

    txt = NET_TMP.read_text(encoding="utf-8")
    NET_TMP.unlink(missing_ok=True)

    # Parse components
    comps_section = txt[txt.find("(components") : txt.find("(libparts")]
    comps: dict[str, dict] = {}
    for blk in re.split(r'\(comp\s+\(ref\s+', comps_section)[1:]:
        ref = re.match(r'"([^"]+)"', blk).group(1)
        val = (re.search(r'\(value\s+"([^"]*)"', blk) or re.match(r"()", "")).group(1)
        fp = (re.search(r'\(footprint\s+"([^"]*)"', blk) or re.match(r"()", "")).group(1)
        ts = (re.search(r'\(tstamps\s+"([^"]*)"', blk) or re.match(r"()", "")).group(1)
        sfile = (re.search(r'\(property\s+\(name\s+"Sheetfile"\)\s+\(value\s+"([^"]*)"\)', blk) or re.match(r"()", "")).group(1)
        sname = (re.search(r'\(property\s+\(name\s+"Sheetname"\)\s+\(value\s+"([^"]*)"\)', blk) or re.match(r"()", "")).group(1)
        lcsc = (re.search(r'\(property\s+\(name\s+"LCSC"\)\s+\(value\s+"([^"]*)"\)', blk) or re.match(r"()", "")).group(1)
        mpn = (re.search(r'\(property\s+\(name\s+"MPN"\)\s+\(value\s+"([^"]*)"\)', blk) or re.match(r"()", "")).group(1)
        jlc_type = (re.search(r'\(property\s+\(name\s+"JLCPCB_Type"\)\s+\(value\s+"([^"]*)"\)', blk) or re.match(r"()", "")).group(1)
        # Sheet path from (sheetpath (names ...) (tstamps "/root/sheet/"))
        sp_ts = (re.search(r'\(sheetpath\s+\(names\s+"[^"]*"\)\s+\(tstamps\s+"([^"]*)"\)', blk) or re.match(r"()", "")).group(1)
        # KiCad 10 footprint path is "/root_uuid/sheet_uuid/symbol_uuid"
        # Note: multi-unit parts (U6) have space-separated tstamps; KiCad uses the first unit's path
        first_ts = ts.split()[0] if ts else ""
        full_path = f"{sp_ts}{first_ts}" if sp_ts.endswith("/") else f"{sp_ts}/{first_ts}"
        comps[ref] = dict(
            ref=ref, value=val, footprint=fp, path=full_path,
            sheetfile=sfile, sheetname=sname, lcsc=lcsc, mpn=mpn, jlc_type=jlc_type,
        )

    # Parse nets -> {net_name: [(ref, pin), ...]}
    nets_section = txt[txt.find("(nets") :]
    nets: dict[str, list[tuple[str, str]]] = {}
    for blk in re.split(r'\(net\s+\(code\s+', nets_section)[1:]:
        nm = re.search(r'\(name\s+"([^"]+)"\)', blk)
        if not nm:
            continue
        nodes = re.findall(r'\(node\s+\(ref\s+"([^"]+)"\)\s+\(pin\s+"([^"]+)"\)', blk)
        nets[nm.group(1)] = nodes

    return comps, nets


# ---------------------------------------------------------------------------
# 2. Functional Floorplan Placement Table: ref -> (x_mm, y_mm, rot_deg)
#    Board: x in [100..190], y in [100..165] (90 x 65 mm)
#    All parts on F.Cu (single-sided assembly, B.Cu bare)
# ---------------------------------------------------------------------------

PLACEMENT: dict[str, tuple[float, float, float]] = {
    # === 4x M3 Mounting Holes (81.0 x 56.0 mm grid, 4.5 mm corner inset) ===
    "H1": (104.5, 104.5, 0),
    "H2": (185.5, 104.5, 0),
    "H3": (104.5, 160.5, 0),
    "H4": (185.5, 160.5, 0),

    # === TOP HIGH-CURRENT 24V CORRIDOR (y = 100..128) ===
    # J1 XT60PW-M: mouth flush with top edge y=100 (crtyd x=[-4.7,11.9], y=[-16.9,2.6] -> x=[108.8,125.4], y=[100.3,119.8])
    "J1":  (113.5, 117.2, 0),
    # F1 Mini Blade Fuse Holder: right next to J1 at top edge (crtyd x=[-3.3,13.3], y=[-2.0,5.4] -> x=[127.7,144.3], y=[101.5,108.9])
    "F1":  (131.0, 103.5, 0),
    # D1 SMBJ26CA TVS + C1 220uF 35V + C2 10uF + C3 100nF (input protection & bulk decoupling)
    "D1":  (132.0, 113.0, 0),
    "C2":  (139.5, 112.0, 0),
    "C3":  (139.5, 115.2, 0),
    "C1":  (149.0, 106.5, 0),     # crtyd x=[146.2,156.8], y=[101.2,111.8]
    # Parallel High-Side 60V P-FETs (Q1, Q11) + Gate Drive (Q2, D3, R16, R17, R18)
    "Q1":  (147.0, 117.5, 0),     # TDSON-8 (7.3 x 5.8) -> x=[143.4,150.6], y=[114.6,120.4]
    "Q11": (155.5, 117.5, 0),     # TDSON-8 -> x=[151.9,159.1], y=[114.6,120.4]
    "D3":  (141.5, 122.5, 0),     # BZT52C12 SOD-123
    "R16": (147.0, 122.5, 0),
    "R17": (151.0, 122.5, 0),
    "Q2":  (156.0, 123.5, 0),     # 2N7002 SOT-23
    "R18": (160.5, 123.5, 0),
    # R15 2mOhm 3W Kelvin Shunt (LVK25, 5.6 x 8.2) right after Q1/Q11
    "R15": (162.5, 114.5, 0),     # x=[159.7,165.3], y=[110.4,118.6]
    # Bulk Cap Bank downstream of shunt (+24V_RAIL): C20, C21 (470uF 35V), C22 (10uF 50V)
    "C20": (160.5, 105.8, 0),     # x=[157.7,168.3], y=[100.5,111.1] -> wait check overlap with R15! Let's place C20/C21 cleanly in y=118..129 or shift!
    "C21": (172.0, 122.5, 0),     # adjusted below
    "C22": (162.5, 120.8, 0),
    # J4 XT30PW-M Heater Out: mouth flush with top edge y=100 (crtyd x=[-9.7,4.7], y=[-13.6,2.3] -> x=[168.3,182.7], y=[100.4,116.3])
    "J4":  (178.0, 114.0, 0),
    # D4 B560C Flyback + Q3 BSC028N06LS3 20kHz PWM N-FET + U7 UCC27511A Gate Driver (tight switching loop under J4!)
    "D4":  (183.5, 122.0, 90),    # SMC (6.8 x 9.9 when rot=90) -> x=[180.1,186.9], y=[117.1,126.9]
    "Q3":  (175.0, 121.0, 0),     # TDSON-8 (7.3 x 5.8) -> x=[171.4,178.6], y=[118.1,123.9]
    "U7":  (175.0, 127.5, 0),     # UCC27511A SOT-23-6 right next to Q3 gate
    "R28": (170.0, 126.0, 0),     # 10R gate ON
    "R29": (170.0, 128.2, 0),     # 4.7R gate OFF
    "R30": (170.0, 130.4, 0),     # 10k gate PD
    "R27": (180.5, 129.0, 0),     # 100k PWM PD
    "C29": (175.0, 131.5, 0),     # 1uF U7 VDD
    "C30": (179.0, 131.5, 0),     # 100nF U7 VDD

    # === MIDDLE-LEFT: 24V -> 5.1V BUCK (LMR51430) & 3.3V LDO (AP2112K-3.3) ===
    "D2":  (105.0, 123.5, 0),     # SS34 SMA (7.1 x 3.6) -> x=[101.5,108.5], y=[121.7,125.3]
    "C4":  (112.0, 123.5, 0),     # 10uF 50V 1206
    "C5":  (116.5, 123.5, 0),     # 100nF 50V
    "U1":  (122.0, 126.0, 0),     # TPS5430DDAR SOIC-8-EP
    "C6":  (126.5, 124.5, 0),     # 100nF CB boot cap
    "L1":  (129.0, 129.5, 0),     # 6.8uH SWPA4030S (4.7 x 4.6)
    "C7":  (123.0, 131.5, 0),     # 22uF 0805
    "C8":  (118.5, 131.5, 0),     # 22uF 0805
    "C9":  (114.5, 131.5, 0),     # 100nF
    "R3":  (110.5, 131.5, 0),     # 75k FB
    "R4":  (106.5, 131.5, 0),     # 10k FB
    # AP2112K-3.3 LDO (+5V -> +3V3 +/-1.5%)
    "C12": (105.5, 135.5, 0),     # 1uF LDO IN
    "U8":  (110.5, 136.0, 0),     # AP2112K-3.3 SOT-23-5
    "C13": (115.5, 135.5, 0),     # 4.7uF LDO OUT
    "C14": (119.5, 135.5, 0),     # 100nF LDO OUT

    # === MIDDLE-CENTER: TSC103 CURRENT SENSE, LMV331 15.13A COMP & SN74LVC00A SR LATCH ===
    "U4":  (155.0, 129.5, 0),     # TSC103IYPT TSSOP-8 (7.8 x 3.6) close to R15 shunt
    "C23": (149.0, 128.5, 0),     # 100nF U4 VCC
    "R21": (149.0, 131.0, 0),     # 1k ADC filter
    "C24": (145.0, 131.0, 0),     # 470nF ADC filter
    "R22": (155.0, 133.5, 0),     # 1k OC filter
    "C25": (159.0, 133.5, 0),     # 100nF OC filter
    "U5":  (164.0, 133.5, 0),     # LMV331 SOT-23-5
    "C27": (164.0, 129.5, 0),     # 100nF U5 VCC
    "R23": (160.0, 129.5, 0),     # 3.0k Vref
    "R24": (160.0, 127.3, 0),     # 33k Vref
    "C26": (164.0, 127.3, 0),     # 100nF Vref
    "R25": (164.0, 137.0, 0),     # 10k ~OC_TRIP PU
    "U6":  (156.0, 139.5, 0),     # SN74LVC00APWR TSSOP-14 (7.8 x 5.6)
    "C28": (162.0, 139.5, 0),     # 100nF U6 VCC
    "R19": (162.0, 142.0, 0),     # 100k D_ENABLE PD
    "R20": (150.0, 139.5, 0),     # 100k ~D_RS_RESET PU
    "R26": (150.0, 142.0, 0),     # 1k Fault LED
    "D6":  (146.0, 142.0, 0),     # Red OC Fault LED

    # === LOWER-LEFT: DWARF 6 RS-485 BUS & RESET INVERTER ===
    # J2 4-pin JST-XH along left edge (rot=270 -> pins vertical along left, crtyd x=[-3.9,2.9], y=[-3.0,10.5])
    "J2":  (105.0, 142.5, 270),   # x=[101.1,107.9], y=[139.5,153.0]
    "D7":  (111.5, 141.5, 0),     # SM712 ESD right beside J2
    "R5":  (111.5, 145.5, 0),     # 120R term
    "JP1": (111.5, 148.5, 0),     # 120R open jumper
    "U3":  (119.0, 143.0, 0),     # THVD1450DR SOIC-8 (7.5 x 5.5)
    "C15": (119.0, 138.5, 0),     # 100nF U3 VCC
    "R6":  (124.5, 140.5, 0),     # 10k RX PU
    "R7":  (124.5, 143.0, 0),     # 10k DE PD
    "R8":  (111.5, 152.0, 0),     # 10k RST IN
    "R9":  (115.5, 152.0, 0),     # 100k RST PD
    "Q4":  (120.5, 151.0, 0),     # 2N7002 Reset Inverter

    # === LOWER-CENTER: STM32G070RBT6 MCU, 12MHz HSE & DEBUG ===
    "U2":  (135.5, 145.5, 0),     # LQFP-64 (13.5 x 13.5) -> x=[128.8,142.2], y=[138.8,152.2]
    "Y1":  (134.0, 135.0, 0),     # 12MHz HSE 3225 (4.3 x 3.6) right above PF0/PF1
    "C10": (129.0, 135.0, 0),     # 18pF HSE
    "C11": (139.0, 135.0, 0),     # 18pF HSE
    "C17": (144.0, 135.5, 0),     # 4.7uF VDD bulk
    "C18": (125.0, 146.0, 0),     # 100nF VDD
    "C19": (145.0, 146.0, 0),     # 100nF VDD
    "C35": (145.0, 148.5, 0),     # 1uF VREF+
    "R10": (125.0, 149.0, 0),     # 10k NRST PU
    "C16": (125.0, 151.5, 0),     # 100nF NRST
    "R11": (125.0, 154.0, 0),     # 1k BOOT0
    "R12": (129.0, 154.5, 0),     # 10k BOOT0 PD
    "R13": (145.0, 151.5, 0),     # 2k +3V3 LED
    "D5":  (149.0, 151.5, 0),     # Green +3V3 LED

    # === BOTTOM-LEFT: SWD & BUTTONS ===
    # J3 1x5 2.54mm vertical header rotated 90 deg -> horizontal along bottom edge (crtyd x=[-12.0,1.8], y=[-1.8,1.8])
    "J3":  (110.5, 161.5, 90),    # x=[108.7,122.5], y=[159.7,163.3] (cleanly between H3 and J5)
    "SW1": (111.9, 155.8, 0),     # BOOT0 button (TS-1187A 5.1x5.1 Basic)
    "SW2": (119.6, 155.8, 0),     # RESET button (TS-1187A 5.1x5.1 Basic)

    # === BOTTOM-CENTER: 3x NTC CONNECTORS (J5, J6, J7) + DIVIDERS + BAT54S ===
    # J5, J6, J7 JST-XH 2-pin (crtyd x=[-3.0,5.5], y=[-2.9,3.9])
    "J5":  (130.5, 160.2, 0),     # Chamber NTC -> x=[127.5,136.0], y=[157.3,164.1]
    "R31": (133.5, 154.8, 0),     # 33k 0.1%
    "C31": (137.0, 154.8, 0),     # 100nF
    "D8":  (138.0, 159.0, 90),    # BAT54S

    "J6":  (143.5, 160.2, 0),     # Outlet NTC -> x=[140.5,149.0], y=[157.3,164.1]
    "R32": (144.0, 154.8, 0),     # 33k 0.1%
    "C32": (147.5, 154.8, 0),     # 100nF
    "D9":  (151.0, 159.0, 90),    # BAT54S

    "J7":  (156.5, 160.2, 0),     # Ribs NTC -> x=[153.5,162.0], y=[157.3,164.1]
    "R33": (155.0, 154.8, 0),     # 4.7k 0.1%
    "C33": (158.5, 154.8, 0),     # 100nF
    "D10": (153.5, 151.0, 0),     # BAT54S

    # === RIGHT & BOTTOM-RIGHT: FAN 0 & FAN 1 DRIVERS + 4-PIN HEADERS (J8, J9) ===
    # Fan 0 driver block (above J8, x=165..176, y=135..154)
    "Q5":  (167.0, 146.0, 0),     # HL2309 P-FET
    "R34": (167.0, 142.5, 0),     # 10k G-S
    "R35": (171.5, 142.5, 0),     # 10k drop
    "Q7":  (171.5, 146.5, 0),     # 2N7002 EN
    "R36": (171.5, 150.0, 0),     # 100k EN PD
    "D11": (166.5, 152.5, 0),     # SS14 SMA (7.1 x 3.6) -> x=[163.0,170.0], y=[150.7,154.3]
    "Q6":  (176.5, 146.5, 0),     # 2N7002 PWM inv
    "R37": (176.5, 142.5, 0),     # 1k PWM G
    "R38": (176.5, 150.0, 0),     # 100k PWM PD
    "R39": (176.5, 152.2, 0),     # 10k PWM 5V PU
    "R40": (171.5, 152.5, 0),     # 10k Tach PU
    "R41": (171.5, 154.7, 0),     # 1k Tach ser
    "C34": (176.5, 154.7, 0),     # 1nF Tach
    "D12": (167.0, 138.0, 0),     # BAT54S Tach ESD

    # Fan 1 driver block (right side, x=180..188, y=134..155)
    "Q8":  (183.5, 136.0, 0),     # HL2309 P-FET
    "R42": (183.5, 139.5, 0),     # 10k G-S
    "R43": (187.0, 139.5, 90),    # 10k drop
    "Q10": (183.5, 143.5, 0),     # 2N7002 EN
    "R44": (187.0, 144.0, 90),    # 100k EN PD
    "D13": (185.0, 151.0, 90),    # SS14 SMA rot=90 (3.6 x 7.1)
    "Q9":  (181.0, 149.5, 0),     # 2N7002 PWM inv
    "R45": (181.0, 153.5, 0),     # 1k PWM G
    "R46": (181.0, 155.7, 0),     # 100k PWM PD
    "R47": (187.0, 148.5, 90),    # 10k PWM 5V PU
    "R48": (187.0, 152.5, 90),    # 10k Tach PU
    "R49": (187.0, 156.0, 90),    # 1k Tach ser
    "C36": (183.5, 156.0, 90),    # 1nF Tach
    "D14": (172.0, 136.5, 0),     # BAT54S Tach ESD

    # J8 Fan 0 & J9 Fan 1 4-pin JST-XH (13.5 x 6.8) -> place cleanly on bottom-right & right edge!
    "J8":  (167.0, 160.2, 0),     # x=[164.0,177.5], y=[157.3,164.1]
    "J9":  (185.5, 142.0, 90),    # adjusted below in clean pass!
}

# Refine positions of C20, C21, J8, J9 & Fan 1 so there is ZERO courtyard overlap anywhere!
# Let's place J8 (Fan 0) at bottom (167.0, 160.2) and J9 (Fan 1) along right edge (185.0, 146.0 rot=90),
# and place C1, C20, C21 cleanly in the top corridor with generous margins!
PLACEMENT.update({
    # Clean Top 24V Corridor (y = 100..130) — ZERO overlaps!
    "J1":  (113.5, 117.2, 0),     # XT60PW-M: x=[108.8,125.4], y=[100.3,119.8]
    "F1":  (134.0, 104.2, 0),     # Littelfuse 178.6764.0001: x=[126.65,141.35], y=[101.7,108.25]
    "D1":  (130.5, 113.0, 0),     # x=[126.8,134.2], y=[110.7,115.3]
    "C2":  (138.0, 111.8, 0),     # x=[135.7,140.3], y=[110.6,113.0]
    "C3":  (138.0, 114.6, 0),     # x=[136.5,139.5], y=[113.8,115.4]
    "C1":  (145.3, 106.5, 0),     # x=[142.5,153.1], y=[101.2,111.8]
    "C20": (156.2, 106.5, 0),     # x=[153.4,164.0], y=[101.2,111.8]
    "J4":  (177.2, 116.2, 0),     # XT60PW-F: x=[165.3,181.9], y=[100.3,118.8]

    # Second row of 24V power corridor (y = 113..129): Q1, Q11, R15, C21, Q3, D4
    "Q1":  (133.5, 120.5, 0),     # x=[129.9,137.1], y=[117.6,123.4]
    "Q11": (142.0, 120.5, 0),     # x=[138.4,145.6], y=[117.6,123.4]
    "R15": (149.7, 117.0, 0),     # PEWF2512 4-pad Kelvin x=[145.9,153.5], y=[115.0,119.0]
    "C21": (156.5, 118.0, 0),     # x=[153.7,164.3], y=[112.7,123.3]
    "C22": (167.2, 122.0, 90),    # 1206 rot=90 x=[166.0,168.4], y=[119.7,124.3]
    "Q3":  (174.0, 123.2, 0),     # TDSON-8 x=[170.4,177.6], y=[120.3,126.1]
    "D4":  (185.0, 124.2, 90),    # SMC rot=90 x=[181.6,188.4], y=[119.3,129.1]

    # Gate drive for Q1/Q11 (right under Q1/Q11)
    "D3":  (132.5, 125.5, 0),     # SOD-123 x=[130.1,134.9], y=[124.3,126.7]
    "R16": (137.0, 125.5, 0),
    "R17": (140.5, 125.5, 0),
    "Q2":  (145.0, 126.0, 0),     # SOT-23 x=[143.0,147.0], y=[124.3,127.7]
    "R18": (149.0, 125.0, 0),

    # Gate drive for Q3 (right under Q3)
    "U7":  (174.5, 129.4, 0),     # SOT-23-6 x=[172.4,176.6], y=[127.6,131.2]
    "R28": (169.5, 127.2, 0),
    "R29": (169.5, 129.4, 0),
    "R30": (169.5, 131.6, 0),
    "R27": (179.0, 128.4, 0),
    "C29": (179.0, 130.6, 0),
    "C30": (184.5, 131.0, 0),

    # Middle-Left: Buck (TPS5430DDAR SOIC-8-EP Basic + D15 SS34 Basic) & LDO (AMS1117-3.3 SOT-223 Basic)
    "D2":  (105.0, 123.0, 0),     # SMA x=[101.5,108.5], y=[121.2,124.8]
    "C4":  (112.0, 123.0, 0),     # 1206 x=[109.7,114.3], y=[121.8,124.2]
    "C5":  (116.0, 123.0, 0),     # 0603 x=[114.5,117.5], y=[122.2,123.8]
    "U1":  (121.6, 124.7, 0),     # TPS5430DDAR SOIC-8-EP x=[117.9,125.3], y=[121.95,127.45]
    "C6":  (121.6, 120.8, 0),     # 100nF BOOT cap right above U1 (Pin 1 BOOT <-> Pin 8 PH)
    "D15": (119.5, 130.2, 180),   # SS34 SMA catch diode right under U1 (K on right facing L1.1!)
    "L1":  (128.4, 130.3, 0),     # FNR5040S 15uH (x=[125.6,131.2], y=[127.5,133.1])
    "C7":  (113.5, 129.8, 0),     # 0805 x=[111.8,115.2], y=[128.8,130.8]
    "C8":  (109.5, 129.8, 0),     # 0805
    "C9":  (105.5, 129.8, 0),     # 0603
    "R3":  (113.5, 126.5, 0),     # 10k FB
    "R4":  (109.5, 126.5, 0),     # 3.0k FB
    "U8":  (106.5, 134.8, 0),     # AMS1117-3.3 SOT-223 x=[102.1,110.9], y=[131.2,138.4]
    "C12": (113.5, 133.5, 0),     # 1uF LDO IN
    "C13": (113.5, 136.0, 0),     # 22uF 0805 LDO OUT
    "C14": (117.5, 135.5, 0),     # 100nF LDO OUT

    # Middle-Center: CSA230 + LM393 + SN74LVC00A
    "U4":  (152.5, 128.0, 90),    # CSA230PASOT235 SOT-23-5 rot=90 (pins 5=RS+, 4=RS- face UP toward R15!)
    "C23": (147.5, 129.5, 0),
    "R21": (147.5, 131.8, 0),
    "C24": (143.5, 131.8, 0),
    "R22": (154.0, 132.5, 0),
    "C25": (158.0, 132.5, 0),
    "U5":  (164.0, 132.5, 0),     # LM393DR2G SOIC-8 x=[160.25,167.75], y=[129.75,135.25]
    "C27": (163.5, 128.2, 0),
    "R23": (159.5, 128.2, 0),
    "R24": (159.5, 126.0, 0),
    "C26": (163.5, 126.0, 0),
    "R25": (163.5, 136.3, 0),
    "U6":  (152.0, 137.4, 0),     # TSSOP-14 x=[148.1,155.9], y=[134.6,140.2]
    "C28": (158.5, 137.2, 0),
    "R19": (158.5, 139.4, 0),
    "R20": (146.2, 137.4, 0),
    "R26": (146.2, 139.8, 0),
    "D6":  (146.2, 142.2, 0),

    # Lower-Center MCU & Crystal
    "U2":  (135.5, 145.5, 0),     # LQFP-64 x=[128.8,142.2], y=[138.8,152.2]
    "Y1":  (135.5, 134.5, 0),     # 3225 x=[133.4,137.6], y=[132.7,136.3]
    "C10": (131.0, 134.5, 0),
    "C11": (140.0, 134.5, 0),
    "C17": (143.5, 135.0, 0),
    "C18": (125.0, 145.5, 0),
    "C19": (144.8, 146.0, 0),
    "C35": (144.8, 148.5, 0),
    "R10": (125.0, 148.0, 0),
    "C16": (125.0, 150.5, 0),
    "R11": (125.0, 153.0, 0),
    "R12": (125.0, 155.2, 0),
    "R13": (148.0, 145.8, 0),
    "D5":  (148.0, 148.2, 0),

    # 12V Fan Buck (TPS5430DDAR Basic + FNR5040S 15uH + SS34 + 1206 50V caps)
    "U9":  (157.8, 145.2, 0),     # TPS5430DDAR SOIC-8-EP x=[154.1,161.5], y=[142.45,147.95]
    "C39": (158.8, 141.4, 0),     # 100nF BOOT cap right above U9 (Pin 1 BOOT <-> Pin 8 PH)
    "C37": (164.0, 139.2, 0),     # 10uF 50V 1206 IN cap (+24V_RAIL) x=[161.7,166.3], y=[138.0,140.4]
    "C38": (168.5, 139.2, 0),     # 100nF 50V IN cap
    "L2":  (165.4, 145.1, 0),     # FNR5040S 15uH x=[162.6,168.2], y=[142.3,147.9]
    "D16": (157.8, 150.2, 180),   # SS34 SMA catch diode right under U9 (K on right facing L2.1!) x=[154.3,161.3], y=[148.4,152.0]
    "C40": (170.2, 145.1, 90),    # 10uF 50V 1206 OUT cap (+12V_FAN) x=[169.0,171.4], y=[142.8,147.4]
    "C41": (173.0, 145.1, 90),    # 10uF 50V 1206 OUT cap (+12V_FAN) x=[171.8,174.2], y=[142.8,147.4]
    "C42": (171.6, 148.35, 0),    # 100nF 50V OUT cap
    "R50": (152.0, 144.2, 0),     # 27k 1% FB top (next to U9.4 VSENSE)
    "R51": (152.0, 146.4, 0),     # 3.0k 1% FB bot

    # Fan Voltage Select Jumpers (1x3 2.54mm THT, rot=90 -> Pin1=24V left, Pin2=COM mid, Pin3=12V right)
    "JP3": (181.5, 152.0, 90),    # Fan 1 VSEL: x=[179.7,188.4], y=[150.2,153.8] (right below J9!)
    "JP2": (172.0, 154.6, 90),    # Fan 0 VSEL: x=[170.2,178.9], y=[152.8,156.4] (right above J8, clear of H4!)

    # Locked Fan headers: J9 along right edge, J8 along bottom edge
    "J9":  (185.5, 147.0, 90),    # x=[181.6,188.4], y=[136.5,150.0]
    "J8":  (168.5, 160.2, 0),     # x=[165.5,179.0], y=[157.3,164.1]

    # Fan 0 circuitry (around J8 & JP2)
    "Q5":  (177.2, 150.4, 0),     # HL2309 P-FET (right next to JP2 & D11!)
    "R34": (171.6, 150.1, 0),
    "R35": (171.6, 151.85, 0),
    "Q7":  (167.8, 154.6, 0),     # 2N7002 enable driver x=[165.8,169.8], y=[152.9,156.3]
    "R36": (159.5, 153.0, 0),
    "D11": (166.0, 150.2, 0),     # SS14 SMA x=[162.5,169.5], y=[148.4,152.0]
    "Q6":  (163.2, 154.6, 0),     # 2N7002 PWM driver x=[161.2,165.2], y=[152.9,156.3]
    "R37": (152.0, 148.6, 0),
    "R38": (152.0, 150.6, 0),
    "R39": (155.8, 153.0, 0),
    "R40": (152.0, 152.4, 0),
    "R41": (143.9, 150.6, 0),
    "C34": (143.9, 152.8, 0),
    "D12": (147.8, 152.0, 0),     # BAT54S Fan 0 Tach ESD x=[145.8,149.8], y=[150.3,153.7]

    # Fan 1 circuitry (adjacent to J9 & JP3)
    "Q8":  (178.5, 135.4, 0),     # HL2309 P-FET
    "R42": (182.8, 133.6, 0),
    "R43": (186.6, 133.6, 0),
    "Q10": (178.5, 139.2, 0),     # 2N7002 enable driver
    "R44": (178.5, 132.4, 0),
    "D13": (178.4, 145.0, 90),    # SS14 SMA rot=90 x=[176.6,180.2], y=[141.5,148.5]
    "Q9":  (173.8, 138.8, 0),     # 2N7002 PWM driver
    "R45": (173.8, 136.0, 0),
    "R46": (170.0, 136.8, 0),
    "R47": (174.2, 141.6, 0),
    "R48": (170.0, 141.2, 0),
    "R49": (169.8, 134.4, 0),
    "C36": (166.8, 136.8, 0),     # Fan 1 Tach 1nF cap
    "D14": (173.8, 133.0, 0),     # BAT54S Fan 1 Tach ESD (clear of R29/R30!)

    # Adjust J5/J6/J7 passives cleanly above headers
    "J5":  (130.5, 160.2, 0),     # x=[127.5,136.0], y=[157.3,164.1]
    "R31": (130.5, 155.0, 0),
    "C31": (134.5, 155.0, 0),
    "D8":  (138.2, 159.5, 90),    # x=[136.5,139.9], y=[157.5,161.5]

    "J6":  (143.5, 160.2, 0),     # x=[140.5,149.0], y=[157.3,164.1]
    "R32": (143.5, 155.0, 0),
    "C32": (147.5, 155.0, 0),
    "D9":  (151.2, 159.5, 90),    # x=[149.5,152.9], y=[157.5,161.5]

    "J7":  (156.5, 160.2, 0),     # x=[153.5,162.0], y=[157.3,164.1]
    "R33": (155.5, 155.2, 0),
    "C33": (159.5, 155.2, 0),
    "D10": (151.8, 155.2, 0),
})


# ---------------------------------------------------------------------------
# 3. Board Construction Helpers
# ---------------------------------------------------------------------------

def add_rounded_outline(board: pcbnew.BOARD) -> None:
    x0, y0, x1, y1, r = BX0, BY0, BX1, BY1, CORNER_R
    segs = [
        ((x0 + r, y0), (x1 - r, y0)),
        ((x1, y0 + r), (x1, y1 - r)),
        ((x1 - r, y1), (x0 + r, y1)),
        ((x0, y1 - r), (x0, y0 + r)),
    ]
    for p1, p2 in segs:
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetWidth(mm(0.1))
        s.SetStart(pt(*p1))
        s.SetEnd(pt(*p2))
        board.Add(s)

    # 4 corner arcs (start, mid, end)
    k = r * (1.0 - math.sqrt(2.0) / 2.0)
    arcs = [
        ((x1 - r, y0), (x1 - k, y0 + k), (x1, y0 + r)),      # TR
        ((x1, y1 - r), (x1 - k, y1 - k), (x1 - r, y1)),      # BR
        ((x0 + r, y1), (x0 + k, y1 - k), (x0, y1 - r)),      # BL
        ((x0, y0 + r), (x0 + k, y0 + k), (x0 + r, y0)),      # TL
    ]
    for p1, pm, p2 in arcs:
        a = pcbnew.PCB_SHAPE(board)
        a.SetShape(pcbnew.SHAPE_T_ARC)
        a.SetLayer(pcbnew.Edge_Cuts)
        a.SetWidth(mm(0.1))
        a.SetArcGeometry(pt(*p1), pt(*pm), pt(*p2))
        board.Add(a)


def add_silk_text(board: pcbnew.BOARD, text: str, x: float, y: float, layer: int, size: float = 1.0, bold: bool = False, rot: float = 0.0) -> None:
    t = pcbnew.PCB_TEXT(board)
    t.SetText(text)
    t.SetPosition(pt(x, y))
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    t.SetTextThickness(mm(0.15 if size < 1.2 else 0.2))
    t.SetBold(bold)
    if rot:
        t.SetTextAngleDegrees(rot)
    if layer == pcbnew.B_SilkS:
        t.SetMirrored(True)
    board.Add(t)


def add_mounting_keepout(board: pcbnew.BOARD, cx: float, cy: float, radius: float = 3.05) -> None:
    z = pcbnew.ZONE(board)
    z.SetIsRuleArea(True)
    z.SetDoNotAllowZoneFills(True)
    z.SetDoNotAllowTracks(True)
    z.SetDoNotAllowVias(True)
    z.SetDoNotAllowPads(False)
    z.SetDoNotAllowFootprints(False)
    lset = pcbnew.LSET()
    lset.AddLayer(pcbnew.F_Cu)
    lset.AddLayer(pcbnew.B_Cu)
    z.SetLayerSet(lset)
    ol = z.Outline()
    ol.NewOutline()
    for i in range(24):
        ang = 2.0 * math.pi * i / 24.0
        ol.Append(mm(cx + radius * math.cos(ang)), mm(cy + radius * math.sin(ang)))
    board.Add(z)


def main() -> None:
    comps, nets = export_and_parse_netlist()
    missing = set(comps) - set(PLACEMENT)
    extra = set(PLACEMENT) - set(comps)
    if missing or extra:
        raise RuntimeError(f"Placement mismatch! missing={sorted(missing)}, extra={sorted(extra)}")

    board = pcbnew.NewBoard(str(PCB))
    board.SetCopperLayerCount(4)
    board.SetLayerType(pcbnew.F_Cu, pcbnew.LT_SIGNAL)
    board.SetLayerType(pcbnew.In1_Cu, pcbnew.LT_POWER)
    board.SetLayerType(pcbnew.In2_Cu, pcbnew.LT_POWER)
    board.SetLayerType(pcbnew.B_Cu, pcbnew.LT_SIGNAL)

    # Set title block
    tb = board.GetTitleBlock()
    tb.SetTitle("XL+ Active Heater (htcontroller) — v1")
    tb.SetDate("2026-12-18")
    tb.SetRevision("v1")
    tb.SetCompany("github.com/johboh/xlp-active-heater | GPL-3.0")

    # Add rounded 90 x 65 mm board outline
    add_rounded_outline(board)

    # Add nets
    net_objs: dict[str, pcbnew.NETINFO_ITEM] = {}
    for nname in sorted(nets):
        ni = pcbnew.NETINFO_ITEM(board, nname)
        board.Add(ni)
        net_objs[nname] = ni

    # Build (ref, pin) -> net_name map
    pin_to_net: dict[tuple[str, str], str] = {}
    for nname, nodes in nets.items():
        for ref, pin in nodes:
            pin_to_net[(ref, pin)] = nname

    # Load and place all 136 footprints
    placed_fps: dict[str, pcbnew.FOOTPRINT] = {}
    for ref, info in sorted(comps.items()):
        fp_id = info["footprint"]
        lib, name = fp_id.split(":", 1)
        lib_dir = (HERE / f"{lib}.pretty") if lib == "xlp-active-heater" else (FP_DIR / f"{lib}.pretty")
        fp = pcbnew.FootprintLoad(str(lib_dir), name)
        if fp is None:
            raise RuntimeError(f"Failed to load footprint {fp_id} for {ref}")

        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(ref)
        fp.SetValue(info["value"])
        fp.SetPath(pcbnew.KIID_PATH(info["path"]))
        fp.SetField("Sheetfile", info["sheetfile"])
        fp.SetField("Sheetname", info["sheetname"])
        if info["lcsc"]:
            fp.SetField("LCSC", info["lcsc"])
        if info["mpn"]:
            fp.SetField("MPN", info["mpn"])
        if info["jlc_type"]:
            fp.SetField("JLCPCB_Type", info["jlc_type"])

        x, y, rot = PLACEMENT[ref]
        fp.SetPosition(pt(x, y))
        fp.SetOrientationDegrees(rot)

        # Hide ALL non-Reference fields (Value, Sheetfile, Sheetname, LCSC, MPN, JLCPCB_Type, etc.)
        # so custom metadata never leaks onto F.SilkS!
        for fld in fp.GetFields():
            if fld.GetName() != "Reference":
                fld.SetVisible(False)
        for item in list(fp.GraphicalItems()):
            if isinstance(item, pcbnew.PCB_TEXT) and item.GetLayer() == pcbnew.F_Fab:
                item.SetVisible(False)
        # Keep ref visible on F.SilkS only on key ICs/power parts (connectors, F1, SW1/SW2 get descriptive labels below)
        is_major = ref[0] in ("U", "L", "Y") or ref in ("Q1", "Q2", "Q3", "Q4", "Q11", "R15", "JP1", "D1", "D2", "D4", "D5", "D6", "D7")
        fp.Reference().SetVisible(is_major)
        if is_major:
            fp.Reference().SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
            fp.Reference().SetTextThickness(mm(0.15))
            # Custom clean ref positions so ZERO silkscreen overlaps pads or neighbor silk!
            ref_pos_overrides = {
                "U1":  (116.5, 125.5),       # left of TPS5430DDAR, clear of EP pad 9 and C5
                "U2":  (x, y),               # center of LQFP-64 body (no center pad)
                "U3":  (x, y),               # center of SOIC-8 body
                "U4":  (x + 3.0, y),         # right of SOT-23-5, clear of pads and Kelvin pair
                "U5":  (x, y),               # center of SOIC-8 body
                "U6":  (x, y),               # center of TSSOP-14 body
                "U8":  (x, y),               # center of SOT-223 body
                "U9":  (153.6, 141.8),       # top-left of TPS5430DDAR, clear of EP pad 9 and R50
                "Q2":  (x, y + 2.3),         # below SOT-23, clear of Q11
                "Q3":  (x + 5.2, y),         # right of TDSON-8, cleanly between Q3 and D4
                "D5":  (x, y + 1.6),         # below LED, clear of R13
                "D6":  (x, y + 1.6),         # below LED, clear of R26
            }
            if ref in ref_pos_overrides:
                fp.Reference().SetPosition(pt(*ref_pos_overrides[ref]))

        # Bind every pad to its exact schematic net
        for pad in fp.Pads():
            pnum = pad.GetNumber()
            if (ref, pnum) in pin_to_net:
                pad.SetNet(net_objs[pin_to_net[(ref, pnum)]])

        board.Add(fp)
        placed_fps[ref] = fp

    # Mounting hole Ø 6.1 mm copper keepout rule areas
    for href in ("H1", "H2", "H3", "H4"):
        hx, hy, _ = PLACEMENT[href]
        add_mounting_keepout(board, hx, hy, radius=3.05)

    # Board-level silkscreen labels (F.SilkS + B.SilkS) — >= 0.8 mm height, 0 silk warnings
    add_silk_text(board, "J1 24V IN", 114.6, 120.75, pcbnew.F_SilkS, 0.8, True)
    add_silk_text(board, "F1 20A", 138.0, 109.7, pcbnew.F_SilkS, 0.8, True)
    add_silk_text(board, "J4 HEATER", 174.0, 119.5, pcbnew.F_SilkS, 0.85, True)
    add_silk_text(board, "J2 DWARF6", 104.5, 154.2, pcbnew.F_SilkS, 0.8, True)
    add_silk_text(board, "BOOT", 111.9, 159.2, pcbnew.F_SilkS, 0.8, True)
    add_silk_text(board, "RST", 119.6, 159.2, pcbnew.F_SilkS, 0.8, True)
    add_silk_text(board, "J3 SWD", 115.5, 163.9, pcbnew.F_SilkS, 0.8, True)
    add_silk_text(board, "J5 NTC_CH", 131.5, 156.6, pcbnew.F_SilkS, 0.8, True)
    add_silk_text(board, "J6 NTC_OUT", 144.5, 156.6, pcbnew.F_SilkS, 0.8, True)
    add_silk_text(board, "J7 NTC_RIB", 157.5, 156.6, pcbnew.F_SilkS, 0.8, True)
    add_silk_text(board, "J8 FAN0", 163.8, 160.2, pcbnew.F_SilkS, 0.8, True, rot=90.0)
    add_silk_text(board, "J9 FAN1", 184.5, 135.5, pcbnew.F_SilkS, 0.8, True)
    add_silk_text(board, "F1:24V 12V", 184.2, 154.6, pcbnew.F_SilkS, 0.8, True)
    add_silk_text(board, "F0:24V 12V", 174.5, 156.72, pcbnew.F_SilkS, 0.8, True)

    add_silk_text(board, "XL+ ACTIVE HEATER CONTROLLER", 145.0, 126.0, pcbnew.B_SilkS, 2.0, True)
    add_silk_text(board, "v1 (Path A - Stock Prusa fw-htcontroller.bin)", 145.0, 131.0, pcbnew.B_SilkS, 1.2, False)
    add_silk_text(board, "90 x 65 mm | 4L 1.6mm | 24V DC 320W | Dock 6 RS-485", 145.0, 135.5, pcbnew.B_SilkS, 1.0, False)
    add_silk_text(board, "github.com/johboh/xlp-active-heater | GPL-3.0", 145.0, 140.0, pcbnew.B_SilkS, 1.0, False)

    # Automated courtyard overlap & board-edge check!
    boxes: list[tuple[str, float, float, float, float]] = []
    edge_issues: list[str] = []
    for ref, fp in sorted(placed_fps.items()):
        cy = fp.GetCourtyard(pcbnew.F_CrtYd)
        bb = cy.BBox() if cy.OutlineCount() > 0 else fp.GetBoundingBox(False, False)
        x0, y0 = bb.GetLeft() / 1e6, bb.GetTop() / 1e6
        x1, y1 = bb.GetRight() / 1e6, bb.GetBottom() / 1e6
        boxes.append((ref, x0, y0, x1, y1))
        if x0 < BX0 or y0 < BY0 or x1 > BX1 or y1 > BY1:
            edge_issues.append(f"  OUT OF BOUNDS {ref}: x=[{x0:.2f},{x1:.2f}] y=[{y0:.2f},{y1:.2f}]")

    overlaps: list[str] = []
    for i in range(len(boxes)):
        r1, ax0, ay0, ax1, ay1 = boxes[i]
        for j in range(i + 1, len(boxes)):
            r2, bx0, by0, bx1, by1 = boxes[j]
            ox = min(ax1, bx1) - max(ax0, bx0)
            oy = min(ay1, by1) - max(ay0, by0)
            if ox > 0.01 and oy > 0.01:
                overlaps.append(f"  OVERLAP {r1} <-> {r2}: dx={ox:.2f}mm dy={oy:.2f}mm ({r1}: [{ax0:.1f},{ay0:.1f}]-[{ax1:.1f},{ay1:.1f}] vs {r2}: [{bx0:.1f},{by0:.1f}]-[{bx1:.1f},{by1:.1f}])")

    pcbnew.SaveBoard(str(PCB), board)
    # Patch KiCad 10 stock SOIC-8-1EP missing .step filename -> existing EP2.41x3.81mm.step (pcbnew SWIG Models() is copy-only)
    txt = PCB.read_text(encoding="utf-8")
    txt = txt.replace(
        "SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.3mm.step",
        "SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.81mm.step",
    )
    PCB.write_text(txt, encoding="utf-8", newline="\n")
    print(f"Saved {PCB.name} ({len(placed_fps)} footprints, {len(net_objs)} nets)")
    print(f"Edge issues: {len(edge_issues)}")
    for e in edge_issues:
        print(e)
    print(f"Courtyard overlaps: {len(overlaps)}")
    for o in overlaps:
        print(o)
    if edge_issues or overlaps:
        sys.exit(2)


if __name__ == "__main__":
    main()
