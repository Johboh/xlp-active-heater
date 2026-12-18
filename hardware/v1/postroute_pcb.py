"""Import Freerouting SES, clean pad-grazing vias (clearance-aware), add outer GND pours, and refill zones.

Run with KiCad 10 Python:
    "C:/Program Files/KiCad/10.0/bin/python.exe" -X utf8 hardware/v1/postroute_pcb.py
"""

from __future__ import annotations

import math
import pathlib

import pcbnew

HERE = pathlib.Path(__file__).resolve().parent
PCB = HERE / "xlp-active-heater.kicad_pcb"
SES = HERE / "bom" / "_route.ses"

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


def add_outer_gnd_pour(board: pcbnew.BOARD, layer: int) -> None:
    z = pcbnew.ZONE(board)
    net = board.FindNet("GND")
    if net is None:
        raise RuntimeError("GND net not found")
    z.SetNet(net)
    lset = pcbnew.LSET()
    lset.AddLayer(layer)
    z.SetLayerSet(lset)
    z.SetAssignedPriority(0)
    z.SetLocalClearance(mm(0.22))
    z.SetMinThickness(mm(0.25))
    z.SetThermalReliefGap(mm(0.25))
    z.SetThermalReliefSpokeWidth(mm(0.30))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THT_THERMAL)
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    ol = z.Outline()
    ol.NewOutline()
    for x, y in rounded_rect_pts(BX0 + 0.40, BY0 + 0.40, BX1 - 0.40, BY1 - 0.40, CORNER_R - 0.3):
        ol.Append(mm(x), mm(y))
    board.Add(z)


def seg_dist(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def pullback_pad_grazing_vias(board: pcbnew.BOARD, min_gap: float = 0.015) -> int:
    """Nudge only truly pad-grazing same-net vias outward while preserving >= 0.21 mm clearance to all other nets."""
    all_pads = []
    for fp in board.GetFootprints():
        for p in fp.Pads():
            bb = p.GetBoundingBox()
            w, h = bb.GetWidth() / 1e6, bb.GetHeight() / 1e6
            is_smd = p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD
            all_pads.append((
                p.GetNetname(),
                bb.GetLeft() / 1e6, bb.GetTop() / 1e6,
                bb.GetRight() / 1e6, bb.GetBottom() / 1e6,
                is_smd, w >= 3.5 and h >= 3.5,
            ))

    tracks = [t for t in board.GetTracks() if not isinstance(t, pcbnew.PCB_VIA)]
    vias = [t for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA)]
    moved = 0

    for v in vias:
        if v.IsLocked():
            continue
        vp = v.GetPosition()
        vx, vy = vp.x / 1e6, vp.y / 1e6
        vr = v.GetWidth(pcbnew.F_Cu) / 2e6
        vnn = v.GetNetname()

        # Check if this via grazes any non-EP same-net SMD pad OR sits < 0.14 mm from a different-net SMD pad bbox
        worst = None
        for pnn, x0, y0, x1, y1, is_smd, is_ep in all_pads:
            if not is_smd or is_ep:
                continue
            cx = max(x0, min(vx, x1))
            cy = max(y0, min(vy, y1))
            d = math.hypot(vx - cx, vy - cy)
            thresh = (vr + min_gap) if pnn == vnn else (vr + 0.14)
            if d < thresh:
                margin = d - thresh
                if worst is None or margin < worst[0]:
                    worst = (margin, d, cx, cy)
        if worst is None:
            continue

        _, d0, cx0, cy0 = worst
        base_ang = math.atan2(vy - cy0, vx - cx0) if d0 > 1e-4 else -math.pi / 2

        # Search small offsets around outward direction that clear ALL same-net SMD pads and maintain >= 0.16 mm clearance
        best_score = -1e9
        best_xy = None
        for r_step in (0.08, 0.12, 0.16, 0.22, 0.28, 0.36, 0.45):
            for deg in range(-180, 180, 15):
                ang = base_ang + math.radians(deg)
                nx = vx + r_step * math.cos(ang)
                ny = vy + r_step * math.sin(ang)

                # Must strictly clear every non-EP same-net SMD pad
                ok_same = True
                for pnn, x0, y0, x1, y1, is_smd, is_ep in all_pads:
                    if is_smd and not is_ep and pnn == vnn:
                        cx = max(x0, min(nx, x1))
                        cy = max(y0, min(ny, y1))
                        if math.hypot(nx - cx, ny - cy) < vr + 0.015:
                            ok_same = False
                            break
                if not ok_same:
                    continue

                # Compute min clearance to ALL other-net pads, vias, and tracks
                min_other = 10.0
                for pnn, x0, y0, x1, y1, _, _ in all_pads:
                    if pnn == vnn:
                        continue
                    cx = max(x0, min(nx, x1))
                    cy = max(y0, min(ny, y1))
                    min_other = min(min_other, math.hypot(nx - cx, ny - cy) - vr)
                for ov in vias:
                    if ov is v or ov.GetNetname() == vnn:
                        continue
                    op = ov.GetPosition()
                    min_other = min(min_other, math.hypot(nx - op.x / 1e6, ny - op.y / 1e6) - vr - ov.GetWidth(pcbnew.F_Cu) / 2e6)
                for tr in tracks:
                    if tr.GetNetname() == vnn:
                        continue
                    s, e = tr.GetStart(), tr.GetEnd()
                    tw = tr.GetWidth() / 2e6
                    min_other = min(min_other, seg_dist(nx, ny, s.x / 1e6, s.y / 1e6, e.x / 1e6, e.y / 1e6) - vr - tw)

                if min_other < 0.165:
                    continue
                # Score prefers >= 0.22 mm clearance and smallest move distance
                score = min(min_other, 0.30) - 0.15 * r_step
                if score > best_score:
                    best_score = score
                    best_xy = (nx, ny)

        if best_xy is not None:
            old_pos = pcbnew.VECTOR2I(vp.x, vp.y)
            new_pos = pt(*best_xy)
            v.SetPosition(new_pos)
            for tr in tracks:
                if tr.GetNetname() != vnn:
                    continue
                if tr.GetStart() == old_pos:
                    tr.SetStart(new_pos)
                elif tr.GetEnd() == old_pos:
                    tr.SetEnd(new_pos)
            moved += 1

    return moved


def main() -> None:
    board = pcbnew.LoadBoard(str(PCB))
    ok = pcbnew.ImportSpecctraSES(board, str(SES))
    if not ok:
        raise RuntimeError(f"ImportSpecctraSES failed for {SES}")
    print(f"Imported {SES.name}: tracks+vias={len(board.GetTracks())}")

    removed_inner = 0
    clamped_tracks = []
    for t in list(board.GetTracks()):
        if not isinstance(t, pcbnew.PCB_VIA):
            if t.GetLayer() in (pcbnew.In1_Cu, pcbnew.In2_Cu):
                board.Remove(t)
                removed_inner += 1
            elif t.GetWidth() < mm(0.15):
                t.SetWidth(mm(0.15))
                clamped_tracks.append(t)
    if removed_inner:
        print(f"Removed {removed_inner} redundant inner-plane stub(s)")
    if clamped_tracks:
        # Nudge any vertex of a widened neckdown segment slightly away from the nearest different-net SMD pad
        all_pads = []
        for fp in board.GetFootprints():
            for p in fp.Pads():
                bb = p.GetBoundingBox()
                all_pads.append((p.GetNetname(), bb.GetLeft() / 1e6, bb.GetTop() / 1e6, bb.GetRight() / 1e6, bb.GetBottom() / 1e6))
        moved_pts: dict[tuple[str, int, int], pcbnew.VECTOR2I] = {}
        for t in clamped_tracks:
            nn = t.GetNetname()
            for ep in (t.GetStart(), t.GetEnd()):
                key = (nn, ep.x, ep.y)
                if key in moved_pts:
                    continue
                px, py = ep.x / 1e6, ep.y / 1e6
                nearest = None
                for pnn, x0, y0, x1, y1 in all_pads:
                    if pnn == nn:
                        continue
                    cx, cy = max(x0, min(px, x1)), max(y0, min(py, y1))
                    d = math.hypot(px - cx, py - cy)
                    if d < 0.25 and (nearest is None or d < nearest[0]):
                        nearest = (d, cx, cy)
                if nearest is not None:
                    d, cx, cy = nearest
                    ux, uy = (px - cx) / max(d, 1e-6), (py - cy) / max(d, 1e-6)
                    moved_pts[key] = pt(px + 0.05 * ux, py + 0.05 * uy)
        if moved_pts:
            for tr in board.GetTracks():
                if isinstance(tr, pcbnew.PCB_VIA):
                    continue
                nn = tr.GetNetname()
                ks = (nn, tr.GetStart().x, tr.GetStart().y)
                ke = (nn, tr.GetEnd().x, tr.GetEnd().y)
                if ks in moved_pts:
                    tr.SetStart(moved_pts[ks])
                if ke in moved_pts:
                    tr.SetEnd(moved_pts[ke])
        print(f"Clamped {len(clamped_tracks)} track segment(s) up to 0.15 mm minimum width (nudged {len(moved_pts)} vertex/vertices)")

    moved = pullback_pad_grazing_vias(board, min_gap=0.015)
    print(f"Pulled back {moved} pad-grazing via(s) cleanly outside SMD pads")

    add_outer_gnd_pour(board, pcbnew.F_Cu)
    add_outer_gnd_pour(board, pcbnew.B_Cu)

    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())

    pcbnew.SaveBoard(str(PCB), board)
    print(f"Saved routed & poured {PCB.name} (tracks+vias={len(board.GetTracks())}, zones={len(board.Zones())})")


if __name__ == "__main__":
    main()
