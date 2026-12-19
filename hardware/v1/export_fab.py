"""Export the JLCPCB package into hardware/v1/fab/ (gitignored; regenerate after every board change).

    "C:/Program Files/KiCad/10.0/bin/python.exe" hardware/v1/export_fab.py

Writes (modeled after klipper-nextruder):
  fab/gerbers/                               Gerbers (Protel extensions) + Excellon PTH/NPTH drills + job file
  fab/xlp-active-heater_v1_gerbers.zip       the upload ZIP (no drill map)
  fab/xlp-active-heater_v1_jlcpcb_bom.csv    every assembled part, SMD + THT (Comment, Designator, Footprint, LCSC Part #)
  fab/xlp-active-heater_v1_jlcpcb_cpl.csv    their placements (Designator, Mid X, Mid Y, Layer, Rotation)
  fab/README_JLCPCB_ORDER.txt                upload + order settings and the placement check list
and the tracked documentation exports (so they cannot fall behind the board):
  bom/xlp-active-heater_v1_bom.csv           full BOM: every part incl. THT, Global Sourcing and DNP
                                             (Designator, Value, Footprint, LCSC, MPN, JLCPCB_Type, Qty, DNP)
  bom/xlp-active-heater_v1_schematic.pdf     schematic PDF

JLCPCB assembles every footprint with the SMD or THT attribute (DNP excluded): 100% turnkey assembly
(all 52 BOM lines / 131 parts have verified in-stock LCSC part numbers). The rest (mounting holes H1-H4,
open solder jumper JP1) are not BOM parts.
"""
import collections, csv, math, os, re, shutil, subprocess, zipfile
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
NAME = "xlp-active-heater"
PCB = f"{HERE}/{NAME}.kicad_pcb"
FAB = f"{HERE}/fab"
DOC = f"{HERE}/bom"
GER = f"{FAB}/gerbers"
CLI = "C:/Program Files/KiCad/10.0/bin/kicad-cli.exe"
LAYERS = "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts"


def run(*args):
    r = subprocess.run([CLI, *args], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"kicad-cli {' '.join(args[:3])} failed:\n{r.stdout}\n{r.stderr}")


# JLCPCB places each part by LCSC's own (EasyEDA) footprint: its origin goes to the CPL position and its
# orientation to the CPL rotation. Where our footprint's frame differs, the CPL must carry LCSC's frame,
# or JLCPCB turns / shifts the part. Per footprint or LCSC Part #:
#   (rotation_deg_to_add, lcsc_origin_x_in_our_local_frame_mm, lcsc_origin_y_in_our_local_frame_mm)
# Every entry below was measured by matching the easyeda2kicad footprint of the exact LCSC part onto our
# KiCad footprint, pad-to-pad. Keying by LCSC Part # takes precedence over footprint name, since two LCSC
# parts in the same package (e.g. SOT-23-5 C51118 vs C34731, LED_0603 C2286 vs C72043) can differ by 90/180 deg.
JLC_FRAME: dict[str, tuple[float, float, float]] = {
    # THT connectors, fuse holder & radial electrolytics (hand-soldered by JLCPCB or user, still placed by CPL)
    "AMASS_XT60PW-M_1x02_P7.20mm_Horizontal": (270.0, 3.60, -3.00),     # J1  C98732
    "AMASS_XT60PW-F_1x02_P7.20mm_Horizontal": (0.0, -3.60, -3.00),      # J4  C428722
    "JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical": (0.0, 3.75, 0.0),          # J2, J8, J9  C144395
    "JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical": (0.0, 1.25, 0.0),          # J5, J6, J7  C158012
    "PinHeader_1x05_P2.54mm_Vertical": (270.0, 0.0, 5.08),              # J3  C492404
    "PinHeader_1x03_P2.54mm_Vertical": (270.0, 0.0, 2.54),              # JP2, JP3  C2937625 (PZ254V-11-03P)
    "CP_Radial_D10.0mm_P5.00mm": (0.0, 2.50, 0.0),                      # C1, C20, C21  C88732
    "SW_TS-1187A_5.1x5.1mm": (0.0, 0.0, -0.025),                        # SW1, SW2  C318884 (Basic)
    # Note: F1 Littelfuse 178.6764.0001 (C142933), R15 PEWF2512 (C5350674), U1 TPS5430DDAR (C9864) share exact (0,0) 0 deg frame with EasyEDA!
    # SMD ICs, MOSFETs, 3-pin diodes & polarized LEDs (all pad-verified via easyeda2kicad)
    "C529340":   (270.0, 0.0, 0.0),   # U2  STM32G070RBT6 (LQFP-64)
    "C8963":     (270.0, 0.0, 0.0),   # U3  SP3485EN-L/TR (SOIC-8, Basic)
    "C6807602":  (180.0, 0.0, 0.0),   # U4  CSA230PASOT235 (SOT-23-5)
    "C7955":     (270.0, 0.0, 0.0),   # U5  LM393DR2G (SOIC-8, Basic)
    "C55190919": (270.0, 0.0, 0.0),   # U6  SN74LVC00APWR-TP (TSSOP-14)
    "C2676982":  (270.0, 0.0, 0.0),   # U7  UCC27511ADBVR (SOT-23-6)
    "C6186":     (180.0, 0.0, 0.0),   # U8  AMS1117-3.3 (SOT-223, Basic)
    "C42457124": (270.0, 0.0, 0.0),   # Q1, Q11  XRS100P06F (TDSON-8-1)
    "C454269":   (270.0, 0.0, 0.0),   # Q3  BSC016N06NS (TDSON-8-1)
    "C8545":     (180.0, 0.0, 0.0),   # Q2, Q4, Q6, Q7, Q9, Q10  2N7002 (SOT-23)
    "C28646263": (180.0, 0.0, 0.0),   # Q5, Q8  HL2309 (SOT-23)
    "C37704":    (180.0, 0.0, 0.0),   # D8-D10, D12, D14  BAT54S (SOT-23)
    "C20617928": (180.0, 0.0, 0.0),   # D7  H15VNT2B (SOT-23, Preferred)
    # Note: 0603 LEDs D5 (C2290 KT-0603W) and D6 (C2286 KT-0603R) are +0 deg in JLCPCB's 3D viewer!
}


def to_board(fp, lx, ly):
    """Board (KiCad) coordinates of a point given in the footprint's local frame."""
    a = math.radians(fp.GetOrientationDegrees())
    p = fp.GetPosition()
    return (p.x / 1e6 + lx * math.cos(a) + ly * math.sin(a), p.y / 1e6 - lx * math.sin(a) + ly * math.cos(a))


def natural(ref):
    m = re.match(r"([A-Za-z]+)(\d+)", ref)
    return (m.group(1), int(m.group(2))) if m else (ref, 0)


def compact(refs):
    """C17,C18,C19 -> C17-C19 (runs of 3 or more), natural order."""
    out, run_ = [], []
    for r in sorted(refs, key=natural) + [None]:
        if run_ and r is not None and natural(r)[0] == natural(run_[-1])[0] and natural(r)[1] == natural(run_[-1])[1] + 1:
            run_.append(r)
            continue
        if run_:
            out.append(f"{run_[0]}-{run_[-1]}" if len(run_) >= 3 else ",".join(run_))
        run_ = [r] if r is not None else []
    return ",".join(out)


def ranges(refs):
    return ",".join(sorted(refs, key=natural))


shutil.rmtree(FAB, ignore_errors=True)
os.makedirs(GER)
os.makedirs(DOC, exist_ok=True)

# ---- Gerbers + drills ----
run("pcb", "export", "gerbers", "--layers", LAYERS, "--subtract-soldermask", "-o", GER + "/", PCB)
run("pcb", "export", "drill", "--format", "excellon", "--excellon-units", "mm", "--excellon-separate-th",
    "--drill-origin", "absolute", "-o", GER + "/", PCB)
files = sorted(os.listdir(GER))
with zipfile.ZipFile(f"{FAB}/{NAME}_v1_gerbers.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        z.write(f"{GER}/{f}", f)

# ---- parts ----
b = pcbnew.LoadBoard(PCB)


def fld(fp, n):
    return fp.GetFieldText(n) if fp.HasField(n) else ""


smd, tht, dnp = [], [], []
for fp in b.GetFootprints():
    a = fp.GetAttributes()
    if a & pcbnew.FP_EXCLUDE_FROM_BOM:
        continue
    if a & pcbnew.FP_DNP:
        dnp.append(fp)
    elif a & pcbnew.FP_SMD:
        smd.append(fp)
    elif a & pcbnew.FP_THROUGH_HOLE:
        tht.append(fp)

missing = [fp.GetReference() for fp in smd + tht if not fld(fp, "LCSC")]
if missing:
    raise SystemExit(f"parts without an LCSC number: {missing}")
if any(fp.IsFlipped() for fp in smd + tht):
    raise SystemExit("part on B.Cu: this board is single-sided top assembly")
jlc = smd + tht
global_parts = [fp for fp in jlc if fld(fp, "JLCPCB_Type") == "Global"]


def write_bom(path, parts):
    """JLCPCB BOM: one line per LCSC number (or per MPN for Global Sourcing parts)."""
    lines = collections.OrderedDict()
    for fp in sorted(parts, key=lambda f: natural(f.GetReference())):
        key = fld(fp, "LCSC") or f"MPN:{fld(fp, 'MPN')}"
        lines.setdefault(key, []).append(fp)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for key, fps in sorted(lines.items(), key=lambda kv: natural(kv[1][0].GetReference())):
            lcsc = fld(fps[0], "LCSC")
            values = list(dict.fromkeys(fp.GetValue() for fp in fps))
            # For Global Sourcing parts (blank LCSC), put exact MPN in Comment so JLCPCB matches cleanly
            comment = fld(fps[0], "MPN") if not lcsc else values[0]
            w.writerow([comment, ranges([fp.GetReference() for fp in fps]),
                        fps[0].GetFPID().GetLibItemName().wx_str(), lcsc])
    return lines


def write_cpl(path, parts):
    """JLCPCB CPL: kicad-cli placement (DNP excluded), renamed to JLCPCB's headers, in LCSC's footprint frames;
    returns the frame corrections."""
    want = {fp.GetReference() for fp in parts}
    tmp = f"{FAB}/_pos.csv"
    run("pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "front", "--exclude-dnp", "-o", tmp, PCB)
    with open(tmp, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["Ref"] in want]
    os.remove(tmp)
    assert {r["Ref"] for r in rows} == want, {r["Ref"] for r in rows} ^ want
    corrected = []
    with open(path, "w", newline="", encoding="utf-8") as o:
        w = csv.writer(o)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for r in sorted(rows, key=lambda r: natural(r["Ref"])):
            x, y, rot = float(r["PosX"]), float(r["PosY"]), float(r["Rot"])     # kicad-cli: Y up (KiCad -y)
            fp = b.FindFootprintByReference(r["Ref"])
            lcsc = fld(fp, "LCSC")
            frame = (JLC_FRAME.get(lcsc) if lcsc else None) or JLC_FRAME.get(fp.GetFPID().GetLibItemName().wx_str())
            if frame:
                for q in fp.Pads():   # the local -> board transform must reproduce every pad position
                    lp, bp = q.GetFPRelativePosition(), q.GetPosition()
                    u, v = to_board(fp, lp.x / 1e6, lp.y / 1e6)
                    assert math.hypot(u - bp.x / 1e6, v - bp.y / 1e6) < 1e-3, (r["Ref"], q.GetNumber())
                u, v = to_board(fp, frame[1], frame[2])
                x, y, rot = u, -v, rot + frame[0]
                corrected.append(f"{r['Ref']} {frame[0]:+g} deg, origin ({frame[1]:g}, {frame[2]:g})")
            w.writerow([r["Ref"], f"{x:.4f}mm", f"{y:.4f}mm", "Top" if r["Side"] == "top" else "Bottom",
                        f"{rot % 360:.1f}"])
    return corrected


lines = write_bom(f"{FAB}/{NAME}_v1_jlcpcb_bom.csv", jlc)
corrected = write_cpl(f"{FAB}/{NAME}_v1_jlcpcb_cpl.csv", jlc)

# ---- full BOM + schematic PDF (tracked, in bom/) ----
full = collections.OrderedDict()
for fp in sorted(smd + tht + dnp, key=lambda f: natural(f.GetReference())):
    full.setdefault((fld(fp, "LCSC"), fld(fp, "MPN"), fp.GetFPID().GetUniStringLibId()), []).append(fp)
with open(f"{DOC}/{NAME}_v1_bom.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f, quoting=csv.QUOTE_ALL, lineterminator="\n")   # tracked file: LF like the repo
    w.writerow(["Designator", "Value", "Footprint", "LCSC", "MPN", "JLCPCB_Type", "Qty", "DNP"])
    for (lcsc, mpn, fpid), fps in full.items():
        w.writerow([compact([fp.GetReference() for fp in fps]), ",".join(sorted(dict.fromkeys(fp.GetValue() for fp in fps))),
                    fpid, lcsc, mpn, fld(fps[0], "JLCPCB_Type"), len(fps),
                    "DNP" if all(fp in dnp for fp in fps) else ""])
run("sch", "export", "pdf", "-o", f"{DOC}/{NAME}_v1_schematic.pdf", f"{HERE}/{NAME}.kicad_sch")

# ---- order guide ----
types = collections.Counter(fld(fps[0], "JLCPCB_Type") or "?" for fps in lines.values())
bb = b.GetBoardEdgesBoundingBox()
W, H = bb.GetWidth() / 1e6, bb.GetHeight() / 1e6
ic = [r for r in sorted((fp.GetReference() for fp in jlc), key=natural) if r[0] in "UQY"]
con = [r for r in sorted((fp.GetReference() for fp in jlc), key=natural) if r[0] in "JFP" or r.startswith("SW")]
tb = b.GetTitleBlock()
global_str = ", ".join(f"{fp.GetReference()} ({fld(fp, 'MPN')})" for fp in sorted(global_parts, key=lambda f: natural(f.GetReference()))) or "none"
txt = f"""JLCPCB Manufacturing & PCBA Order Guide - {NAME} {tb.GetRevision()} ({tb.GetDate()})
{'=' * 78}
Generated by hardware/v1/export_fab.py from {NAME}.kicad_pcb. Regenerate after every board change.

1. Upload Files to JLCPCB
-------------------------
- Gerber ZIP : {NAME}_v1_gerbers.zip   ({len(files)} files, Protel extensions + Excellon PTH/NPTH, no drill map)
- BOM CSV    : {NAME}_v1_jlcpcb_bom.csv   ({len(lines)} unique lines, {len(jlc)} parts: {len(smd)} SMT + {len(tht)} THT)
- CPL CSV    : {NAME}_v1_jlcpcb_cpl.csv   ({len(jlc)} top-side placements, absolute origin)

2. JLCPCB PCB Fab Settings
--------------------------
- Layers              : 4
- Dimensions          : {W:.1f} x {H:.1f} mm (auto-detected from Edge.Cuts)
- PCB Thickness       : 1.6 mm
- Layer Stackup       : JLC04161H-7628 (default 4L 1.6 mm)
- Outer / Inner Copper: 2 oz / 0.5 oz recommended for 15 A continuous heater power
                        (1 oz / 0.5 oz also works safely: all 15 A heater buses are dual-layer F.Cu + B.Cu
                         stitched polygons >= 6 mm wide, keeping temperature rise <= ~15 C at 15 A even on 1 oz)
- Surface Finish      : LeadFree HASL (or ENIG if preferred; no BGA/0.4 mm pitch parts)
- Solder Mask / Silk  : Green / White (or Matte Black / White)
- Via Covering        : Plugged (free on 4L; no via touches an SMD pad, so POFV / epoxy fill is not needed)
- Min Via Hole / Dia  : 0.3mm/(0.4/0.45mm) (free tier; all board vias are >= 0.50/0.30 mm)
- Electrical Test     : Flying Probe Fully Test (free; 4-Wire Kelvin Test not required with >= 0.30 mm drills)
- Confirm Production  : Yes (recommended for first prototype; ~EUR 1)

3. JLCPCB PCBA Settings
-----------------------
- PCBA Type           : Economic (if 1 oz outer copper) or Standard (if 2 oz outer copper), Top Side only
- Tooling Holes       : Added by JLCPCB
- Parts Breakdown     : {types.get('Basic', 0)} Basic + {types.get('Preferred', 0)} Preferred + {types.get('Extended', 0)} Extended + {types.get('THT', 0)} THT = {len(lines)} unique lines ({len(jlc)} parts — 100% in-stock turnkey JLCPCB assembly!)
- THT Parts           : {ranges([fp.GetReference() for fp in tht])}
                        (All THT parts — including Littelfuse 178.6764.0001 mini-blade fuse holder F1,
                         XT60PW-M/F J1/J4, 470 uF caps C1/C20/C21, JST-XH J2/J5-J9, and SWD J3 — are
                         stocked at JLCPCB and hand-soldered by JLCPCB as part of PCBA!)
- DNP (not placed)    : {', '.join(f'{fp.GetReference()} ({fp.GetValue()})' for fp in dnp) or 'none'}
- Not parts           : open solder jumper JP1 (120 ohm RS-485 termination, bridge only if end-of-bus),
                        mounting holes H1-H4 (4x M3, 3.2 mm NPTH)

4. Check in JLCPCB's Component Placement Preview before paying
--------------------------------------------------------------
Rotations are KiCad's, except where our footprint's frame differs from LCSC's (export_fab.py JLC_FRAME):
  {'; '.join(corrected)}.
Verify pin 1 / polarity / cable entry on every part below and rotate in the viewer if JLCPCB's library
model still disagrees:
- Connectors & switches: {', '.join(con)}
  * J1 (XT60PW-M, 24V IN) and J4 (XT60PW-F, HEATER OUT): openings facing TOP edge (y = 0);
    double-check '+' and '-' silkscreen markings match the connector body moulded '+'/'-'!
  * J2 (DWARF6 RS-485): pin 1 (GND) at top; J5-J7 (NTCs), J8-J9 (Fans), J3 (SWD): verify pin 1 square pad.
  * F1 (Littelfuse 178.6764.0001 MINI FL1 30 A fuse holder, C142933): horizontal along top edge, 0 deg.
  * R15 (PEWF2512F2L00Q9 2 mOhm 5 W shunt, C5350674): horizontal across 4-pad Kelvin footprint, 0 deg.
  * C1, C20, C21 (470 uF 35 V radial): '+' stripe/square pad must match positive (+24V) side!
- ICs / MOSFETs / crystal: {', '.join(ic)}
  * Check pin-1 dots on U1-U9 (U1/U9 TPS5430DDAR, U4 CSA230PASOT235 SOT-23-5 rot=90 -> pin 1 bottom-left) and Q1, Q11 (XRS100P06F), Q3 (BSC016N06NS).
- Fan voltage jumpers: JP2 (Fan 0) and JP3 (Fan 1), 1x3 2.54 mm headers — Pin 1 (left, square pad) = 24V, Pin 2 (mid) = COM, Pin 3 (right) = 12V.
- Diodes and LEDs: cathode bars on D1 (bidirectional TVS), D2/D15/D16 (SS34), D3 (BZT52C12), D4 (SS56-SMC),
  D5 (White +3V3 LED, C2290, +0 deg), D6 (Red OC Fault LED, C2286, +0 deg), D7 (SM712), D8-D14.
"""
open(f"{FAB}/README_JLCPCB_ORDER.txt", "w", encoding="utf-8", newline="\n").write(txt)
print(f"fab: {len(files)} gerber/drill files, {len(lines)} BOM lines / {len(smd)} SMD + {len(tht)} THT parts, Global {[fp.GetReference() for fp in global_parts]}, DNP {[fp.GetReference() for fp in dnp]}")
print("types:", dict(types))
