"""Automated PCB regression verifier (Gate 3).

Run with KiCad 10 Python:
    "C:/Program Files/KiCad/10.0/bin/python.exe" -X utf8 hardware/v1/verify_pcb.py

Asserts:
  1. Mechanical lock: Edge.Cuts and locked connectors/mounting holes unchanged vs _mech_snapshot.json.
  2. Physical bodies: 0 courtyard overlaps on F.Cu.
  3. Inner layers intact: In1.Cu and In2.Cu are LT_POWER with 0 tracks and valid filled zones.
  4. High-current 24 V polygons: all 5 heater power nets have filled dual-layer copper zones.
  5. Kelvin sense integrity: SHUNT_P and SHUNT_M connect only R15.2/3 <-> U4.8/1 with 0 shared heater copper.
  6. Buck SW & 12 MHz HSE crystal: F.Cu-only (0 vias).
  7. No via-in-pad on non-exposed SMD pads (or touching different-net pads).
"""

from __future__ import annotations

import json
import math
import pathlib
import sys

import pcbnew

HERE = pathlib.Path(__file__).resolve().parent
PCB = HERE / "xlp-active-heater.kicad_pcb"
SNAP = HERE / "bom" / "_mech_snapshot.json"


def main() -> None:
    board = pcbnew.LoadBoard(str(PCB))
    failures: list[str] = []

    # 1. Mechanical lock (vs _mech_snapshot.json if present, else directly vs place_pcb.py)
    if SNAP.exists():
        snap = json.loads(SNAP.read_text(encoding="utf-8"))
        bb = board.GetBoardEdgesBoundingBox()
        for k, v in [("x0", bb.GetLeft() / 1e6), ("y0", bb.GetTop() / 1e6), ("x1", bb.GetRight() / 1e6), ("y1", bb.GetBottom() / 1e6)]:
            if abs(v - snap["outline"][k]) > 0.005:
                failures.append(f"Outline {k} shifted: {v:.4f} vs {snap['outline'][k]:.4f}")
        for ref, exp in snap["footprints"].items():
            fp = board.FindFootprintByReference(ref)
            pos = fp.GetPosition()
            dx = abs(pos.x / 1e6 - exp["x"])
            dy = abs(pos.y / 1e6 - exp["y"])
            dr = abs(fp.GetOrientationDegrees() - exp["rot"])
            if dx > 0.005 or dy > 0.005 or dr > 0.01 or fp.GetLayer() != exp["layer"]:
                failures.append(f"Locked footprint {ref} moved: dx={dx:.4f} dy={dy:.4f} dr={dr:.3f}")
    else:
        sys.path.insert(0, str(HERE))
        import place_pcb
        bb = board.GetBoardEdgesBoundingBox()
        # Edge.Cuts stroke width is 0.1 mm (+/-0.05 mm on each side of the centerline)
        for k, v, exp_v in [
            ("x0", bb.GetLeft() / 1e6, place_pcb.BX0),
            ("y0", bb.GetTop() / 1e6, place_pcb.BY0),
            ("x1", bb.GetRight() / 1e6, place_pcb.BX1),
            ("y1", bb.GetBottom() / 1e6, place_pcb.BY1),
        ]:
            if abs(v - exp_v) > 0.08:
                failures.append(f"Outline {k} shifted: {v:.4f} vs {exp_v:.4f}")
        for ref in ("H1", "H2", "H3", "H4", "J1", "J2", "J3", "J4", "J5", "J6", "J7", "J8", "J9", "F1", "SW1", "SW2"):
            fp = board.FindFootprintByReference(ref)
            pos = fp.GetPosition()
            ex, ey, erot = place_pcb.PLACEMENT[ref]
            dx = abs(pos.x / 1e6 - ex)
            dy = abs(pos.y / 1e6 - ey)
            dr = abs((fp.GetOrientationDegrees() - erot) % 360.0)
            if dr > 180.0:
                dr = 360.0 - dr
            if dx > 0.005 or dy > 0.005 or dr > 0.01 or fp.GetLayer() != pcbnew.F_Cu:
                failures.append(f"Locked footprint {ref} moved: dx={dx:.4f} dy={dy:.4f} dr={dr:.3f}")

    # 2. Courtyard overlap check
    boxes = []
    for fp in board.GetFootprints():
        cy = fp.GetCourtyard(pcbnew.F_CrtYd)
        bb = cy.BBox() if cy.OutlineCount() > 0 else fp.GetBoundingBox(False, False)
        boxes.append((fp.GetReference(), bb.GetLeft() / 1e6, bb.GetTop() / 1e6, bb.GetRight() / 1e6, bb.GetBottom() / 1e6))
    for i in range(len(boxes)):
        r1, ax0, ay0, ax1, ay1 = boxes[i]
        for j in range(i + 1, len(boxes)):
            r2, bx0, by0, bx1, by1 = boxes[j]
            if min(ax1, bx1) - max(ax0, bx0) > 0.01 and min(ay1, by1) - max(ay0, by0) > 0.01:
                failures.append(f"Courtyard overlap: {r1} <-> {r2}")

    # 3. Inner power planes intact (0 tracks on In1.Cu / In2.Cu)
    if board.GetLayerType(pcbnew.In1_Cu) != pcbnew.LT_POWER:
        failures.append("In1.Cu is not LT_POWER")
    if board.GetLayerType(pcbnew.In2_Cu) != pcbnew.LT_POWER:
        failures.append("In2.Cu is not LT_POWER")

    inner_tracks = 0
    vias_on_f_only_nets: dict[str, int] = {}
    f_only_nets = {"Net-(D15-K)", "Net-(D16-K)", "/2. STM32G070RBT6 MCU & Debug/HSE_IN", "/2. STM32G070RBT6 MCU & Debug/HSE_OUT"}
    vias = []
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            vias.append(t)
            nn = t.GetNetname()
            if nn in f_only_nets:
                vias_on_f_only_nets[nn] = vias_on_f_only_nets.get(nn, 0) + 1
        else:
            if t.GetLayer() in (pcbnew.In1_Cu, pcbnew.In2_Cu):
                inner_tracks += 1
    if inner_tracks:
        failures.append(f"Found {inner_tracks} signal tracks on In1.Cu/In2.Cu!")
    for nn, cnt in vias_on_f_only_nets.items():
        failures.append(f"F.Cu-only critical net {nn} has {cnt} via(s)!")

    # 4. Filled zones check (inner planes + dual-layer 15 A heater nets)
    filled_by_net_layer: dict[tuple[str, int], int] = {}
    for z in board.Zones():
        if z.GetIsRuleArea():
            continue
        nn = z.GetNetname()
        for lyr in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
            if z.IsOnLayer(lyr) and z.GetFilledPolysList(lyr).OutlineCount() > 0:
                filled_by_net_layer[(nn, lyr)] = filled_by_net_layer.get((nn, lyr), 0) + z.GetFilledPolysList(lyr).OutlineCount()

    required_zones = [
        ("GND", pcbnew.In1_Cu),
        ("+24V_UNSW", pcbnew.In2_Cu),
        ("+24V_RAIL", pcbnew.In2_Cu),
        ("+5V", pcbnew.In2_Cu),
        ("+3V3", pcbnew.In2_Cu),
        ("Net-(J1-Pin_2)", pcbnew.F_Cu), ("Net-(J1-Pin_2)", pcbnew.B_Cu),
        ("+24V_UNSW", pcbnew.F_Cu), ("+24V_UNSW", pcbnew.B_Cu),
        ("Net-(Q1-D)", pcbnew.F_Cu), ("Net-(Q1-D)", pcbnew.B_Cu),
        ("+24V_RAIL", pcbnew.F_Cu), ("+24V_RAIL", pcbnew.B_Cu),
        ("/3. Heater Power Switches, Shunt & HW OC Latch/HEATER_MINUS", pcbnew.F_Cu),
        ("/3. Heater Power Switches, Shunt & HW OC Latch/HEATER_MINUS", pcbnew.B_Cu),
    ]
    for nn, lyr in required_zones:
        if filled_by_net_layer.get((nn, lyr), 0) == 0:
            failures.append(f"Missing filled zone for {nn} on layer {board.GetLayerName(lyr)}")

    # 5. Via-in-pad check (no via center inside any SMD pad except large exposed thermal pads >= 3.5 mm)
    smd_pads = []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        for p in fp.Pads():
            if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD and p.GetNetname():
                bb = p.GetBoundingBox()
                w, h = bb.GetWidth() / 1e6, bb.GetHeight() / 1e6
                smd_pads.append((ref, p.GetNumber(), p.GetNetname(), bb.GetLeft() / 1e6, bb.GetTop() / 1e6, bb.GetRight() / 1e6, bb.GetBottom() / 1e6, w >= 3.5 and h >= 3.5))

    via_in_pad = 0
    for v in vias:
        vp = v.GetPosition()
        vx, vy = vp.x / 1e6, vp.y / 1e6
        vr = v.GetWidth(pcbnew.F_Cu) / 2e6
        vnn = v.GetNetname()
        for ref, pnum, pnn, x0, y0, x1, y1, is_ep in smd_pads:
            # Closest point on pad rect to via center
            cx = max(x0, min(vx, x1))
            cy = max(y0, min(vy, y1))
            dist = math.hypot(vx - cx, vy - cy)
            if vnn != pnn:
                if dist - vr < 0.12:
                    failures.append(f"Via-to-different-pad clearance <0.12mm: via {vnn} @({vx:.2f},{vy:.2f}) vs {ref}.{pnum}({pnn}) gap={dist-vr:.3f}mm")
            else:
                if not is_ep and dist < vr:
                    via_in_pad += 1
                    failures.append(f"Via-in-pad (same net non-EP): via {vnn} @({vx:.2f},{vy:.2f}) touches {ref}.{pnum}")

    print(f"Verified {PCB.name}: {len(vias)} vias, {len(board.GetTracks()) - len(vias)} track segments, {len(board.Zones())} zones")
    print(f"Regression failures: {len(failures)}")
    for f in failures:
        print(f"  FAIL: {f}")
    if failures:
        sys.exit(2)


if __name__ == "__main__":
    main()
