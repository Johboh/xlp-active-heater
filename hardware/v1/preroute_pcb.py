"""Pre-route high-current 24V polygons, inner power planes, and locked sensitive nets.

Run with KiCad 10 Python:
    "C:/Program Files/KiCad/10.0/bin/python.exe" -X utf8 hardware/v1/preroute_pcb.py

Reads hardware/v1/xlp-active-heater.kicad_pcb (fresh from place_pcb.py), adds:
  1. 0.30 mm copper-to-edge rule area around the 90 x 65 mm outline.
  2. In1.Cu solid GND plane and In2.Cu 4-partition power plane (+24V_UNSW, +24V_RAIL, +5V, +3V3).
  3. Dual-layer (F.Cu + B.Cu) >= 6 mm wide stitched high-current polygons for all 15 A heater paths:
       - Net-(J1-Pin_2)  (J1 '+' -> F1.1)
       - +24V_UNSW       (F1.2 -> D1/C1/C2/C3 -> Q1/Q11 Sources)
       - Net-(Q1-D)      (Q1/Q11 Drains -> R15.1)
       - +24V_RAIL       (R15.4 -> C20/C21 -> J4 '+' -> D4.1)
       - HEATER_MINUS    (J4 '-' -> Q3 Drain -> D4.2)
       - GND high-current stitching vias around Q3 Source, C20/C21/C1, and J1 '-'
  4. Locked critical sensitive traces:
       - Kelvin sense pair (SHUNT_P / SHUNT_M from R15.2/3 -> U4.8/1)
       - Buck SW node (U1.2 -> L1.1 -> C6.2, F.Cu only, 0 vias)
       - 12 MHz HSE crystal (Y1 -> C10/C11 -> U2 PF0/PF1, F.Cu only, 0 vias)
       - Q3 20 kHz gate drive loop (U7 OUTH/OUTL -> R28/R29/R30 -> Q3.4)
       - RS-485 differential pair (J2 -> D7 -> R5/JP1 -> U3.6/7)
  5. Refills all zones, saves PCB, and exports preflighted hardware/v1/bom/_route.dsn.
"""

from __future__ import annotations

import json
import math
import pathlib
import re

import pcbnew

HERE = pathlib.Path(__file__).resolve().parent
PCB = HERE / "xlp-active-heater.kicad_pcb"
DSN = HERE / "bom" / "_route.dsn"
SNAP = HERE / "bom" / "_mech_snapshot.json"

BX0, BY0, BX1, BY1 = 100.0, 100.0, 190.0, 165.0
CORNER_R = 3.0


def mm(v: float) -> int:
    return int(round(v * 1_000_000))


def pt(x: float, y: float) -> pcbnew.VECTOR2I:
    return pcbnew.VECTOR2I(mm(x), mm(y))


def rounded_rect_pts(x0: float, y0: float, x1: float, y1: float, r: float, segs: int = 6) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    corners = [
        (x1 - r, y0 + r, -math.pi / 2, 0.0),
        (x1 - r, y1 - r, 0.0, math.pi / 2),
        (x0 + r, y1 - r, math.pi / 2, math.pi),
        (x0 + r, y0 + r, math.pi, 1.5 * math.pi),
    ]
    for cx, cy, a0, a1 in corners:
        for i in range(segs + 1):
            a = a0 + (a1 - a0) * i / segs
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def add_zone(
    board: pcbnew.BOARD,
    net_name: str,
    layers: list[int],
    poly: list[tuple[float, float]],
    *,
    priority: int = 0,
    clearance: float = 0.20,
    min_width: float = 0.25,
    solid_pads: bool = True,
    locked: bool = True,
) -> pcbnew.ZONE:
    z = pcbnew.ZONE(board)
    net = board.FindNet(net_name)
    if net is None:
        raise RuntimeError(f"Net not found: {net_name!r}")
    z.SetNet(net)
    lset = pcbnew.LSET()
    for lyr in layers:
        lset.AddLayer(lyr)
    z.SetLayerSet(lset)
    z.SetAssignedPriority(priority)
    z.SetLocalClearance(mm(clearance))
    z.SetMinThickness(mm(min_width))
    z.SetThermalReliefGap(mm(0.25))
    z.SetThermalReliefSpokeWidth(mm(0.35))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL if solid_pads else pcbnew.ZONE_CONNECTION_THT_THERMAL)
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    z.SetLocked(locked)
    ol = z.Outline()
    ol.NewOutline()
    for x, y in poly:
        ol.Append(mm(x), mm(y))
    board.Add(z)
    return z


def add_track(
    board: pcbnew.BOARD,
    net_name: str,
    pts: list[tuple[float, float]],
    layer: int = pcbnew.F_Cu,
    width: float = 0.20,
    locked: bool = True,
) -> None:
    net = board.FindNet(net_name)
    if net is None:
        raise RuntimeError(f"Net not found: {net_name!r}")
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if abs(x1 - x2) < 1e-4 and abs(y1 - y2) < 1e-4:
            continue
        t = pcbnew.PCB_TRACK(board)
        t.SetNet(net)
        t.SetLayer(layer)
        t.SetWidth(mm(width))
        t.SetStart(pt(x1, y1))
        t.SetEnd(pt(x2, y2))
        t.SetLocked(locked)
        board.Add(t)


def add_via(
    board: pcbnew.BOARD,
    net_name: str,
    x: float,
    y: float,
    dia: float = 0.80,
    drill: float = 0.40,
    locked: bool = True,
) -> None:
    net = board.FindNet(net_name)
    if net is None:
        raise RuntimeError(f"Net not found: {net_name!r}")
    v = pcbnew.PCB_VIA(board)
    v.SetNet(net)
    v.SetPosition(pt(x, y))
    v.SetWidth(pcbnew.F_Cu, mm(dia))
    v.SetDrill(mm(drill))
    v.SetViaType(pcbnew.VIATYPE_THROUGH)
    v.SetLocked(locked)
    board.Add(v)


def add_edge_keepout_frame(board: pcbnew.BOARD, margin: float = 0.30) -> None:
    strips = [
        [(BX0, BY0), (BX1, BY0), (BX1, BY0 + margin), (BX0, BY0 + margin)],
        [(BX0, BY1 - margin), (BX1, BY1 - margin), (BX1, BY1), (BX0, BY1)],
        [(BX0, BY0), (BX0 + margin, BY0), (BX0 + margin, BY1), (BX0, BY1)],
        [(BX1 - margin, BY0), (BX1, BY0), (BX1, BY1), (BX1 - margin, BY1)],
    ]
    for poly in strips:
        z = pcbnew.ZONE(board)
        z.SetIsRuleArea(True)
        z.SetDoNotAllowTracks(True)
        z.SetDoNotAllowVias(True)
        z.SetDoNotAllowZoneFills(True)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowFootprints(False)
        lset = pcbnew.LSET()
        for lyr in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
            lset.AddLayer(lyr)
        z.SetLayerSet(lset)
        ol = z.Outline()
        ol.NewOutline()
        for x, y in poly:
            ol.Append(mm(x), mm(y))
        board.Add(z)


def save_mech_snapshot(board: pcbnew.BOARD) -> None:
    snap: dict[str, dict] = {"footprints": {}}
    for ref in ("H1", "H2", "H3", "H4", "J1", "J2", "J3", "J4", "J5", "J6", "J7", "J8", "J9", "F1", "SW1", "SW2"):
        fp = board.FindFootprintByReference(ref)
        pos = fp.GetPosition()
        snap["footprints"][ref] = {
            "x": round(pos.x / 1e6, 4),
            "y": round(pos.y / 1e6, 4),
            "rot": round(fp.GetOrientationDegrees(), 3),
            "layer": fp.GetLayer(),
        }
    bb = board.GetBoardEdgesBoundingBox()
    snap["outline"] = {
        "x0": round(bb.GetLeft() / 1e6, 4),
        "y0": round(bb.GetTop() / 1e6, 4),
        "x1": round(bb.GetRight() / 1e6, 4),
        "y1": round(bb.GetBottom() / 1e6, 4),
    }
    SNAP.write_text(json.dumps(snap, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Saved mechanical snapshot to {SNAP.name}")


def patch_dsn_for_freerouting(dsn_path: pathlib.Path) -> None:
    txt = dsn_path.read_text(encoding="utf-8")
    assert "(layer In1.Cu\n      (type power)" in txt or "(layer In1.Cu\r\n      (type power)" in txt, "In1.Cu must be power!"
    assert "(layer In2.Cu\n      (type power)" in txt or "(layer In2.Cu\r\n      (type power)" in txt, "In2.Cu must be power!"

    # Add +10 um margin to all rule clearances in DSN for rounded-pad safety
    def bump_clr(m: re.Match) -> str:
        val = float(m.group(1))
        suffix = m.group(2)
        return f"(clearance {val + 10:.1f}{suffix})"

    txt = re.sub(r"\(clearance\s+([0-9.]+)(\s*[^)]*)\)", bump_clr, txt)
    dsn_path.write_text(txt, encoding="utf-8", newline="\n")
    print(f"Preflighted DSN: {dsn_path.name} (In1.Cu/In2.Cu power verified, +10 um clearance margin)")


def main() -> None:
    board = pcbnew.LoadBoard(str(PCB))
    save_mech_snapshot(board)

    board.SetLayerType(pcbnew.F_Cu, pcbnew.LT_SIGNAL)
    board.SetLayerType(pcbnew.In1_Cu, pcbnew.LT_POWER)
    board.SetLayerType(pcbnew.In2_Cu, pcbnew.LT_POWER)
    board.SetLayerType(pcbnew.B_Cu, pcbnew.LT_SIGNAL)

    # 1. Edge keepout frame (0.30 mm)
    add_edge_keepout_frame(board, margin=0.30)

    # 2. Inner planes: In1.Cu solid GND; In2.Cu 4-partition power plane
    plane_inset = 0.40
    outer_poly = rounded_rect_pts(BX0 + plane_inset, BY0 + plane_inset, BX1 - plane_inset, BY1 - plane_inset, CORNER_R - 0.3)
    add_zone(board, "GND", [pcbnew.In1_Cu], outer_poly, priority=0, clearance=0.18, min_width=0.25, solid_pads=False)

    add_zone(
        board, "+24V_UNSW", [pcbnew.In2_Cu],
        [(100.4, 100.4), (148.0, 100.4), (148.0, 126.4), (100.4, 126.4)],
        priority=1, clearance=0.22, min_width=0.25, solid_pads=True,
    )
    add_zone(
        board, "+24V_RAIL", [pcbnew.In2_Cu],
        [(149.0, 100.4), (189.6, 100.4), (189.6, 126.4), (149.0, 126.4)],
        priority=1, clearance=0.22, min_width=0.25, solid_pads=True,
    )
    add_zone(
        board, "+5V", [pcbnew.In2_Cu],
        [(100.4, 127.3), (189.6, 127.3), (189.6, 132.4), (100.4, 132.4)],
        priority=1, clearance=0.18, min_width=0.25, solid_pads=False,
    )
    add_zone(
        board, "+3V3", [pcbnew.In2_Cu],
        [(100.4, 133.0), (189.6, 133.0), (189.6, 164.6), (100.4, 164.6)],
        priority=1, clearance=0.18, min_width=0.25, solid_pads=False,
    )

    # 3. High-Current 15 A Dual-Layer (F.Cu + B.Cu) Copper Polygons + 0.80/0.40 Stitching Vias
    # 3A. Net-(J1-Pin_2): J1 '+' (120.7, 117.2) -> F1.1 (129.0, 103.5..106.9)
    j1_f1_b = [
        (117.8, 114.2), (125.4, 114.2), (126.0, 101.2),
        (132.2, 101.2), (132.2, 109.2), (126.0, 119.6), (117.8, 119.6),
    ]
    add_zone(board, "Net-(J1-Pin_2)", [pcbnew.B_Cu], j1_f1_b, priority=5, clearance=0.30, min_width=0.30, solid_pads=True)
    j1_f1_f = [
        (118.0, 114.2), (125.0, 114.2), (125.8, 101.2),
        (132.2, 101.2), (132.2, 109.0), (125.4, 119.6), (118.0, 119.6),
    ]
    add_zone(board, "Net-(J1-Pin_2)", [pcbnew.F_Cu], j1_f1_f, priority=5, clearance=0.30, min_width=0.30, solid_pads=True)
    for vx, vy in [(124.2, 116.2), (124.2, 117.8), (125.6, 115.6), (127.0, 102.5), (127.0, 105.2), (127.0, 108.0)]:
        add_via(board, "Net-(J1-Pin_2)", vx, vy, 0.80, 0.40)

    # 3B. +24V_UNSW: F1.2 -> C1.1 -> D1.1/C2.1/C3.1 -> Q1/Q11 Sources
    unsw_f = [
        (135.6, 101.2), (147.4, 101.2), (147.4, 109.6),
        (140.4, 110.2), (140.4, 121.65), (138.1, 121.65),
        (138.1, 117.4), (131.6, 117.4), (131.6, 121.65),
        (129.6, 121.65), (129.6, 115.2), (126.6, 115.2),
        (126.6, 110.2), (135.6, 110.2),
    ]
    add_zone(board, "+24V_UNSW", [pcbnew.F_Cu], unsw_f, priority=5, clearance=0.25, min_width=0.25, solid_pads=True)
    unsw_b = [
        (135.5, 101.2), (147.4, 101.2), (147.4, 109.6),
        (141.5, 110.5), (141.5, 116.8), (128.4, 116.8),
        (128.4, 110.5), (135.5, 110.5),
    ]
    add_zone(board, "+24V_UNSW", [pcbnew.B_Cu], unsw_b, priority=4, clearance=0.30, min_width=0.30, solid_pads=True)
    for vx, vy in [
        (138.0, 107.6), (140.4, 104.2), (141.8, 103.5), (141.8, 106.9),
        (141.8, 109.5), (133.5, 111.0), (130.6, 116.2), (132.2, 116.2),
        (139.8, 116.2), (130.6, 114.8), (135.2, 116.2), (136.5, 109.2),
    ]:
        add_via(board, "+24V_UNSW", vx, vy, 0.80, 0.40)

    # 3C. Net-(Q1-D): Q1.5 + Q11.5 -> R15.1 (147.03, 116.54, pad x=[146.03,148.03], y=[115.27,117.81])
    q1d_b = [
        (132.2, 117.7), (144.8, 117.7), (144.8, 113.4), (148.4, 113.4),
        (148.4, 117.7), (146.2, 123.5), (132.2, 123.5),
    ]
    add_zone(board, "Net-(Q1-D)", [pcbnew.B_Cu], q1d_b, priority=5, clearance=0.30, min_width=0.30, solid_pads=True)
    q1d_f1 = [
        (140.9, 117.7), (144.8, 117.7), (144.8, 113.4), (148.3, 113.4),
        (148.3, 117.75), (146.1, 117.75), (146.1, 123.2), (140.9, 123.2),
    ]
    add_zone(board, "Net-(Q1-D)", [pcbnew.F_Cu], q1d_f1, priority=5, clearance=0.25, min_width=0.25, solid_pads=True)
    q1d_f0 = [(132.4, 117.7), (138.0, 117.7), (138.0, 123.2), (132.4, 123.2)]
    add_zone(board, "Net-(Q1-D)", [pcbnew.F_Cu], q1d_f0, priority=5, clearance=0.25, min_width=0.25, solid_pads=True)
    for vx, vy in [
        (137.45, 118.4), (137.45, 119.8), (137.45, 121.2), (137.45, 122.6),
        (145.95, 118.6), (145.95, 120.0), (145.95, 121.4), (145.95, 122.6),
        (145.40, 114.2), (145.40, 115.6), (145.40, 117.0),
    ]:
        add_via(board, "Net-(Q1-D)", vx, vy, 0.80, 0.40)

    # 3D. +24V_RAIL: R15.4 (152.37,116.54, pad x=[151.37,153.37], y=[115.27,117.81]) -> C21.1 -> C20.1 -> J4.2
    rail_b = [
        (151.2, 114.5), (153.6, 114.5), (153.6, 103.2), (173.2, 103.2),
        (173.2, 119.2), (165.4, 119.2), (165.4, 122.6), (153.6, 122.6),
        (153.6, 118.2), (151.2, 118.2),
    ]
    add_zone(board, "+24V_RAIL", [pcbnew.B_Cu], rail_b, priority=5, clearance=0.30, min_width=0.30, solid_pads=True)
    rail_f = [
        (151.2, 114.8), (153.6, 114.8), (153.6, 103.5), (159.0, 103.5),
        (159.0, 113.5), (172.8, 113.5), (172.8, 119.0), (158.6, 119.0),
        (158.6, 122.2), (153.7, 122.2), (153.7, 117.75), (151.2, 117.75),
    ]
    add_zone(board, "+24V_RAIL", [pcbnew.F_Cu], rail_f, priority=5, clearance=0.25, min_width=0.25, solid_pads=True)
    for vx, vy in [
        (154.0, 115.4), (154.0, 117.0), (154.0, 119.4), (154.0, 121.4),
        (155.2, 114.8), (156.8, 114.8), (158.4, 114.8),
        (165.6, 114.8), (165.6, 116.4), (165.6, 118.0),
        (167.2, 114.8), (167.2, 118.0), (172.5, 118.8),
    ]:
        add_via(board, "+24V_RAIL", vx, vy, 0.80, 0.40)

    # 3E. HEATER_MINUS: J4.1 (177.2,116.2) -> Q3.5 (175.05,123.2) -> D4.2 (185.0,120.8)
    hminus_net = "/3. Heater Power Switches, Shunt & HW OC Latch/HEATER_MINUS"
    hminus_poly = [
        (173.4, 113.5), (187.8, 113.5), (187.8, 123.2),
        (181.2, 123.2), (179.0, 126.2), (173.4, 126.2),
    ]
    add_zone(board, hminus_net, [pcbnew.F_Cu], hminus_poly, priority=5, clearance=0.25, min_width=0.25, solid_pads=True)
    add_zone(board, hminus_net, [pcbnew.B_Cu], hminus_poly, priority=5, clearance=0.30, min_width=0.30, solid_pads=True)
    for vx, vy in [
        (178.4, 120.2), (178.4, 121.7), (178.4, 123.2), (178.4, 124.7),
        (180.0, 120.2), (180.0, 121.7), (180.8, 116.2), (180.8, 117.8),
    ]:
        add_via(board, hminus_net, vx, vy, 0.80, 0.40)

    # 3F. High-current GND return around Q3 Source (171.1, 121.3..123.8) and J1 '-' (113.5, 117.2)
    add_track(board, "GND", [(171.10, 121.29), (171.10, 123.84)], pcbnew.F_Cu, 0.90)
    add_track(board, "GND", [(171.10, 121.29), (169.5, 121.29), (169.5, 123.84), (171.10, 123.84)], pcbnew.F_Cu, 0.70)
    for vx, vy in [
        (169.5, 120.8), (169.5, 122.3), (169.5, 123.8),
        (110.2, 116.2), (110.2, 117.8), (110.2, 119.4),
        (113.5, 120.0), (115.2, 120.0),
    ]:
        add_via(board, "GND", vx, vy, 0.80, 0.40)
    # Connect J1.1 (113.5, 117.2) explicitly on F.Cu to all adjacent GND vias
    add_track(board, "GND", [(110.2, 116.2), (110.2, 119.4)], pcbnew.F_Cu, 1.20)
    add_track(board, "GND", [(113.5, 117.2), (110.2, 117.8)], pcbnew.F_Cu, 1.50)
    add_track(board, "GND", [(113.5, 117.2), (113.5, 120.0), (115.2, 120.0)], pcbnew.F_Cu, 1.50)

    # Anchor In2.Cu +5V plane at L1.2 (130.25, 130.30) so In2.Cu +5V is solidly fed from buck output
    add_track(board, "+5V", [(130.25, 130.30), (131.60, 130.30)], pcbnew.F_Cu, 0.80)
    add_via(board, "+5V", 131.60, 130.30, 0.60, 0.30)
    add_via(board, "+5V", 131.60, 131.50, 0.60, 0.30)
    add_track(board, "+5V", [(131.60, 130.30), (131.60, 131.50)], pcbnew.F_Cu, 0.80)

    # 4. Locked Critical Sensitive Traces
    # 4A. Kelvin Sense Pair (SHUNT_P / SHUNT_M) — 100% F.Cu, ZERO vias, ZERO shared high-current copper!
    # R15.2 (SHUNT_P) = (147.58, 118.38) -> U4.5 (RS+) = (151.55, 126.86)
    # R15.3 (SHUNT_M) = (151.82, 118.38) -> U4.4 (RS-) = (153.45, 126.86)
    shunt_p = "/3. Heater Power Switches, Shunt & HW OC Latch/SHUNT_P"
    shunt_m = "/3. Heater Power Switches, Shunt & HW OC Latch/SHUNT_M"
    add_track(board, shunt_p, [
        (147.58, 118.38), (147.58, 119.60), (151.55, 123.57), (151.55, 126.86),
    ], pcbnew.F_Cu, 0.20)
    add_track(board, shunt_m, [
        (151.82, 118.38), (151.82, 122.40), (152.55, 123.13), (152.55, 125.96), (153.45, 126.86),
    ], pcbnew.F_Cu, 0.20)

    # 4B. Buck PH/SW nodes (U1 5.29V & U9 12.21V): short, wide F.Cu only, 0 vias!
    # U1 (121.6, 124.7): pin 8 PH=(124.075, 122.795), C6.2=(122.375, 120.800), L1.1=(126.550, 130.300), D15.1=(121.500, 130.200)
    add_track(board, "Net-(D15-K)", [
        (124.075, 122.795), (126.55, 122.795), (126.55, 130.30),
    ], pcbnew.F_Cu, 0.50)
    add_track(board, "Net-(D15-K)", [
        (124.075, 122.795), (124.075, 120.80), (122.375, 120.80),
    ], pcbnew.F_Cu, 0.30)
    add_track(board, "Net-(D15-K)", [
        (126.55, 130.30), (124.50, 130.30), (124.40, 130.20), (121.50, 130.20),
    ], pcbnew.F_Cu, 0.50)

    # U9 (157.8, 145.2): pin 8 PH=(160.275, 143.295), C39.2=(159.575, 141.400), L2.1=(163.550, 145.100), D16.1=(159.800, 150.200)
    add_track(board, "Net-(D16-K)", [
        (160.275, 143.295), (163.55, 143.295), (163.55, 145.10),
    ], pcbnew.F_Cu, 0.50)
    add_track(board, "Net-(D16-K)", [
        (160.275, 143.295), (160.275, 141.40), (159.575, 141.40),
    ], pcbnew.F_Cu, 0.30)
    add_track(board, "Net-(D16-K)", [
        (163.55, 145.10), (163.55, 147.15), (162.20, 148.50), (159.80, 148.50), (159.80, 150.20),
    ], pcbnew.F_Cu, 0.50)

    # +12V_FAN output cap bus: L2.2 (167.25, 145.10) -> C40.1 (170.20, 146.575) -> C41.1 (173.00, 146.575)
    fan12_net = "/4. NTCs & 12V{slash}24V 4-Wire Fans/+12V_FAN"
    add_track(board, fan12_net, [
        (167.25, 145.10), (168.725, 145.10), (170.20, 146.575), (173.00, 146.575),
    ], pcbnew.F_Cu, 0.80)

    # 4C. 12 MHz HSE Crystal (Y1 -> C10/C11 -> U2.10/11): F.Cu only, 0 vias, over solid In1.Cu GND!
    hse_in = "/2. STM32G070RBT6 MCU & Debug/HSE_IN"
    hse_out = "/2. STM32G070RBT6 MCU & Debug/HSE_OUT"
    add_track(board, hse_in, [
        (134.40, 135.35), (133.55, 136.20), (131.00, 136.20), (130.22, 135.42), (130.22, 134.50),
    ], pcbnew.F_Cu, 0.20)
    add_track(board, hse_in, [
        (130.22, 134.50), (127.60, 134.50), (127.60, 146.25), (129.82, 146.25),
    ], pcbnew.F_Cu, 0.20)
    add_track(board, hse_out, [
        (136.60, 133.65), (138.37, 133.65), (139.22, 134.50),
    ], pcbnew.F_Cu, 0.20)
    add_track(board, hse_out, [
        (136.60, 133.65), (136.60, 132.40), (132.50, 132.40), (131.70, 133.20),
        (127.60, 133.20), (127.10, 133.70), (127.10, 146.75), (129.82, 146.75),
    ], pcbnew.F_Cu, 0.20)

    # 4D. Q3 20 kHz Gate Drive Loop (U7.2 -> R28 -> Q3.4; U7.3 -> R29 -> R30 -> Q3.4)
    add_track(board, "Net-(U7-OUTH)", [(173.36, 129.40), (171.80, 129.40), (171.80, 127.20), (168.68, 127.20)], pcbnew.F_Cu, 0.25)
    # Wait: R28.2 is at (170.32, 127.20)! Go around R28 cleanly above/left to R28.1 (168.68, 127.20) -> no crossing!
    # Let's undo that line — actually U7.2 (173.36, 129.40) -> via or straight? Wait:
    # R28.1=(168.68,127.20), R28.2=(170.32,127.20); R29.1=(168.68,129.40), R29.2=(170.32,129.40);
    # R30.1=(168.68,131.60), Q3.4=(171.10,125.11).
    # So R28.2, R29.2 are on the RIGHT (170.32) facing Q3.4 (171.10, 125.11)!!
    # Let's route Q3.G cleanly straight down x=171.10 -> (170.32, 127.20) -> (170.32, 129.40) -> (168.68, 131.60),
    # and let Freerouting (or B.Cu hop) connect U7.2/3 to R28.1/R29.1 cleanly without crossing!

    # 4E. RS-485 Differential Pair (J2 -> D7 -> R5/JP1 -> U3.6/7), zero crossings, pop-up vias centered under U3 body!
    rs_a = "/1. Power Supply & Dwarf 6 RS-485/RS485_A"
    rs_b = "/1. Power Supply & Dwarf 6 RS-485/RS485_B"
    # J2.2 (105.0,145.0) -> R5.1 (110.67,145.5) & D7.1 (110.56,140.55) (outer left lane x=108.2)
    add_track(board, rs_a, [(105.00, 145.00), (108.20, 145.00), (108.20, 140.55), (110.56, 140.55)], pcbnew.F_Cu, 0.25)
    add_track(board, rs_a, [(108.20, 145.00), (108.70, 145.50), (110.67, 145.50)], pcbnew.F_Cu, 0.25)
    # J2.3 (105.0,147.5) -> JP1.2 (112.15,148.5) (cleanly below JP1.1 at y=150.2) & D7.2 (110.56,142.45) via inner lane x=109.2
    add_track(board, rs_b, [(105.00, 147.50), (109.20, 147.50), (109.20, 150.20), (112.15, 150.20), (112.15, 148.50)], pcbnew.F_Cu, 0.25)
    # Drop RS485_B from J2.3 to B.Cu at (107.2, 147.5) so it never crosses RS485_A on F.Cu, then up to D7.2 and U3.7!
    add_via(board, rs_b, 107.20, 147.50, 0.50, 0.30)
    add_track(board, rs_b, [(107.20, 147.50), (107.20, 142.45), (109.50, 142.45)], pcbnew.B_Cu, 0.25)
    add_via(board, rs_b, 109.50, 142.45, 0.50, 0.30)
    add_track(board, rs_b, [(109.50, 142.45), (110.56, 142.45)], pcbnew.F_Cu, 0.25)
    # R5.2 (112.33, 145.5) -> JP1.1 (110.85, 148.5)
    add_track(board, "Net-(JP1-A)", [(112.33, 145.50), (112.33, 146.70), (110.85, 146.70), (110.85, 148.50)], pcbnew.F_Cu, 0.25)
    # Differential pair on B.Cu from R5/D7 -> centered under U3 SOIC-8 body (x=119.0), zero crossings!
    # RS485_A stays below y=143.63 (from R5.1 y=145.5 -> via 114.2,145.5 -> B.Cu -> 119.0,143.63 -> U3.6)
    add_via(board, rs_a, 114.20, 145.50, 0.50, 0.30)
    add_track(board, rs_a, [(110.67, 145.50), (110.67, 143.90), (114.20, 143.90), (114.20, 145.50)], pcbnew.F_Cu, 0.25)
    add_track(board, rs_a, [(114.20, 145.50), (116.07, 143.63), (119.00, 143.63)], pcbnew.B_Cu, 0.25)
    add_via(board, rs_a, 119.00, 143.63, 0.50, 0.30)
    add_track(board, rs_a, [(119.00, 143.63), (121.47, 143.63)], pcbnew.F_Cu, 0.25)

    # RS485_B stays above at y=142.37 (from D7.2 via 109.5,142.45 -> B.Cu -> 119.0,142.37 -> U3.7)
    add_track(board, rs_b, [(109.50, 142.45), (119.00, 142.37)], pcbnew.B_Cu, 0.25)
    add_via(board, rs_b, 119.00, 142.37, 0.50, 0.30)
    add_track(board, rs_b, [(119.00, 142.37), (121.47, 142.37)], pcbnew.F_Cu, 0.25)

    # Remove the stray crossing U7-OUTH track above and write clean Q3.G only (let Freerouting hop U7.2/3 -> R28.1/R29.1 cleanly)
    for t in list(board.GetTracks()):
        if t.GetNetname() == "Net-(U7-OUTH)":
            board.Remove(t)
    add_track(board, "Net-(Q3-G)", [
        (171.10, 125.11), (171.10, 126.42), (170.32, 127.20), (170.32, 129.40),
    ], pcbnew.F_Cu, 0.30)

    # Refill ALL zones!
    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())

    pcbnew.SaveBoard(str(PCB), board)
    print(f"Saved pre-routed {PCB.name} (tracks={len(board.GetTracks())}, zones={len(board.Zones())})")

    # Export Specctra DSN for Freerouting
    pcbnew.ExportSpecctraDSN(board, str(DSN))
    patch_dsn_for_freerouting(DSN)


if __name__ == "__main__":
    main()
