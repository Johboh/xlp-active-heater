"""Generate the complete 5-sheet KiCad 10 hierarchical schematic for xlp-active-heater v1.

Run with KiCad 10 Python (or any Python 3.11+):
    "C:/Program Files/KiCad/10.0/bin/python.exe" -X utf8 hardware/v1/generate_schematic.py

Produces:
  - xlp-active-heater.kicad_sch    (Sheet 1: Architecture Overview)
  - power_rs485.kicad_sch          (Sheet 2: 24 V Input, 5.1 V / 3.3 V Rails, Dwarf 6 RS-485 & Reset)
  - mcu_stm32g070.kicad_sch        (Sheet 3: STM32G070RBT6, 12 MHz HSE, SWD, BOOT/RESET)
  - heater_power_safety.kicad_sch  (Sheet 4: Dual Series 24 V Switches, 2 mOhm Shunt + TSC103, 15.13 A HW OC Latch, 20 kHz PWM)
  - sensors_fans.kicad_sch         (Sheet 5: 3x NTC Dividers + ESD Clamps, 2x 4-Wire 24 V PWM Fans)
"""

from __future__ import annotations

import pathlib
import re
import uuid
from dataclasses import dataclass, field

HERE = pathlib.Path(__file__).resolve().parent
KICAD_SYM_DIR = pathlib.Path("C:/Program Files/KiCad/10.0/share/kicad/symbols")
LOCAL_SYM_FILE = HERE / "xlp-active-heater.kicad_sym"
PROJECT_NAME = "xlp-active-heater"
DATE_STR = "2026-12-18"
REV_STR = "v1"

ROOT_UUID = "a1000000-0000-4000-8000-000000000001"
SHEET_UUIDS = {
    "power_rs485.kicad_sch": "a1000000-0000-4000-8000-000000000002",
    "mcu_stm32g070.kicad_sch": "a1000000-0000-4000-8000-000000000003",
    "heater_power_safety.kicad_sch": "a1000000-0000-4000-8000-000000000004",
    "sensors_fans.kicad_sch": "a1000000-0000-4000-8000-000000000005",
}


def uid(seed: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"xlp-active-heater/v1/{seed}"))


def fmt(v: float) -> str:
    r = round(v, 4)
    if abs(r - round(r, 2)) < 1e-4:
        return f"{r:.2f}"
    return f"{r:.4f}".rstrip("0").rstrip(".")


# ---------------------------------------------------------------------------
# KiCad 10 Symbol Library Loader & Flattener
# ---------------------------------------------------------------------------

_LIB_CACHE: dict[str, str] = {}
_SYM_CACHE: dict[tuple[str, str], tuple[str, dict[int, dict[str, tuple[float, float, str, str]]]]] = {}


def _read_lib(lib_name: str) -> str:
    if lib_name not in _LIB_CACHE:
        if lib_name == "xlp-active-heater":
            _LIB_CACHE[lib_name] = LOCAL_SYM_FILE.read_text(encoding="utf-8")
        else:
            _LIB_CACHE[lib_name] = (KICAD_SYM_DIR / f"{lib_name}.kicad_sym").read_text(encoding="utf-8")
    return _LIB_CACHE[lib_name]


def _extract_top_symbol(lib_text: str, sym_name: str) -> str:
    needle = f'\t(symbol "{sym_name}"'
    idx = lib_text.find(needle)
    if idx < 0:
        needle = f'(symbol "{sym_name}"'
        idx = lib_text.find(needle)
    if idx < 0:
        raise KeyError(f"Symbol {sym_name!r} not found")
    start = lib_text.find("(", idx)
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(lib_text)):
        ch = lib_text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return lib_text[start : i + 1]
    raise ValueError(f"Unclosed symbol {sym_name!r}")


def _split_sexp_children(sexp: str) -> list[str]:
    """Split direct child S-expressions of a `(head ...)` block."""
    # skip `(head` and optional `"name"`
    i = 1
    n = len(sexp) - 1
    out: list[str] = []
    in_str = False
    esc = False
    while i < n:
        ch = sexp[i]
        if ch.isspace():
            i += 1
            continue
        if ch == "(":
            start = i
            depth = 0
            while i < n:
                c = sexp[i]
                if in_str:
                    if esc:
                        esc = False
                    elif c == "\\":
                        esc = True
                    elif c == '"':
                        in_str = False
                else:
                    if c == '"':
                        in_str = True
                    elif c == "(":
                        depth += 1
                    elif c == ")":
                        depth -= 1
                        if depth == 0:
                            out.append(sexp[start : i + 1])
                            i += 1
                            break
                i += 1
        elif ch == '"':
            # top-level string token (like symbol name), skip
            i += 1
            while i < n:
                if sexp[i] == "\\":
                    i += 2
                elif sexp[i] == '"':
                    i += 1
                    break
                else:
                    i += 1
        else:
            # bare atom (like head keyword), skip
            while i < n and not sexp[i].isspace() and sexp[i] not in "()":
                i += 1
    return out


def _flatten_symbol(lib_name: str, sym_name: str) -> str:
    lib_text = _read_lib(lib_name)
    raw = _extract_top_symbol(lib_text, sym_name)
    ext = re.search(r'\(extends "([^"]+)"\)', raw)
    if not ext:
        return raw

    parent_name = ext.group(1)
    parent_flat = _flatten_symbol(lib_name, parent_name)

    parent_children = _split_sexp_children(parent_flat)
    child_children = _split_sexp_children(raw)

    # Collect child overrides
    child_props: dict[str, str] = {}
    child_flags: list[str] = []
    for ch in child_children:
        if ch.startswith("(extends "):
            continue
        m = re.match(r'\(property\s+"([^"]+)"', ch)
        if m:
            child_props[m.group(1)] = ch
        elif not ch.startswith("(symbol "):
            child_flags.append(ch)

    merged: list[str] = []
    seen_props: set[str] = set()
    for ch in parent_children:
        m = re.match(r'\(property\s+"([^"]+)"', ch)
        if m:
            pname = m.group(1)
            seen_props.add(pname)
            merged.append(child_props.get(pname, ch))
        elif ch.startswith("(symbol "):
            # rename sub-symbol prefix from parent_name to sym_name
            renamed = re.sub(
                rf'^\(symbol\s+"{re.escape(parent_name)}_(\d+_\d+)"',
                f'(symbol "{sym_name}_\\1"',
                ch,
            )
            merged.append(renamed)
        else:
            merged.append(ch)

    for pname, pval in child_props.items():
        if pname not in seen_props:
            merged.append(pval)

    # Ensure child non-property flags aren't duplicated
    for fl in child_flags:
        head = fl.split()[0]
        if not any(x.startswith(head) for x in merged):
            merged.insert(0, fl)

    body = "\n\t\t".join(merged)
    return f'(symbol "{sym_name}"\n\t\t{body}\n\t)'


def load_symbol(lib_id: str) -> tuple[str, dict[int, dict[str, tuple[float, float, str, str]]]]:
    """Return (embedded_sexp_with_lib_id, {unit: {pin_num: (x, y, name, etype)}})."""
    lib_name, sym_name = lib_id.split(":", 1)
    key = (lib_name, sym_name)
    if key in _SYM_CACHE:
        return _SYM_CACHE[key]

    flat = _flatten_symbol(lib_name, sym_name)
    # Replace outer symbol name with lib_id for embedding in .kicad_sch (lib_symbols ...)
    embedded = re.sub(rf'^\(symbol\s+"{re.escape(sym_name)}"', f'(symbol "{lib_id}"', flat, count=1)

    pins_by_unit: dict[int, dict[str, tuple[float, float, str, str]]] = {}
    for ch in _split_sexp_children(flat):
        m = re.match(r'\(symbol\s+"[^"]+_(\d+)_(\d+)"', ch)
        if not m:
            continue
        unit = int(m.group(1))
        style = int(m.group(2))
        if style not in (0, 1):
            continue
        for sub in _split_sexp_children(ch):
            if not sub.startswith("(pin "):
                continue
            pm = re.match(r'\(pin\s+(\S+)\s+(\S+)', sub)
            am = re.search(r'\(at\s+([\d.-]+)\s+([\d.-]+)\s+([\d.-]+)\)', sub)
            nm = re.search(r'\(name\s+"([^"]*)"', sub)
            num = re.search(r'\(number\s+"([^"]*)"', sub)
            if pm and am and nm and num:
                u_dict = pins_by_unit.setdefault(unit, {})
                u_dict[num.group(1)] = (float(am.group(1)), float(am.group(2)), nm.group(1), pm.group(1))

    _SYM_CACHE[key] = (embedded, pins_by_unit)
    return embedded, pins_by_unit


def transform_pin(sx: float, sy: float, px: float, py: float, rot: int = 0, mirror: str | None = None) -> tuple[float, float]:
    """Convert symbol-library pin (px, py) to schematic (x, y) coordinates."""
    x, y = px, py
    if mirror == "x":
        y = -y
    elif mirror == "y":
        x = -x
    rot = rot % 360
    if rot == 0:
        rx, ry = x, y
    elif rot == 90:
        rx, ry = -y, x
    elif rot == 180:
        rx, ry = -x, -y
    elif rot == 270:
        rx, ry = y, -x
    else:
        raise ValueError(f"Unsupported rotation {rot}")
    return (round(sx + rx, 4), round(sy - ry, 4))


# ---------------------------------------------------------------------------
# Schematic Builder
# ---------------------------------------------------------------------------

@dataclass
class PlacedSym:
    ref: str
    lib_id: str
    x: float
    y: float
    rot: int
    mirror: str | None
    unit: int
    value: str
    footprint: str
    datasheet: str
    lcsc: str
    mpn: str
    jlc_type: str
    in_bom: bool = True
    on_board: bool = True
    dnp: bool = False
    is_power: bool = False
    alternates: dict[str, str] = field(default_factory=dict)
    ref_offset: tuple[float, float] = (0.0, -3.81)
    val_offset: tuple[float, float] = (0.0, 3.81)


class SheetBuilder:
    def __init__(self, filename: str, title: str, page_num: int, comment2: str):
        self.filename = filename
        self.sheet_uuid = SHEET_UUIDS[filename]
        self.title = title
        self.page_num = page_num
        self.comment2 = comment2
        self.used_libs: dict[str, str] = {}
        self.symbols: list[PlacedSym] = []
        self.sym_map: dict[tuple[str, int], PlacedSym] = {}
        self.wires: list[tuple[float, float, float, float]] = []
        self.junctions: list[tuple[float, float]] = []
        self.no_connects: list[tuple[float, float]] = []
        self.labels: list[tuple[str, float, float, int]] = []
        self.global_labels: list[tuple[str, str, float, float, int]] = []
        self.texts: list[tuple[str, float, float, float, bool]] = []
        self.rects: list[tuple[float, float, float, float]] = []
        self._pwr_idx = 0

    def add_sym(
        self,
        ref: str,
        lib_id: str,
        x: float,
        y: float,
        value: str,
        footprint: str = "",
        rot: int = 0,
        mirror: str | None = None,
        unit: int = 1,
        lcsc: str = "",
        mpn: str = "",
        jlc_type: str = "",
        datasheet: str = "",
        in_bom: bool = True,
        on_board: bool = True,
        dnp: bool = False,
        is_power: bool = False,
        alternates: dict[str, str] | None = None,
        ref_offset: tuple[float, float] | None = None,
        val_offset: tuple[float, float] | None = None,
    ) -> PlacedSym:
        emb, _ = load_symbol(lib_id)
        self.used_libs[lib_id] = emb
        if ref_offset is None:
            ref_offset = (2.54, -2.54) if rot in (0, 180) else (0.0, -3.81)
        if val_offset is None:
            val_offset = (2.54, 2.54) if rot in (0, 180) else (0.0, 3.81)
        s = PlacedSym(
            ref=ref,
            lib_id=lib_id,
            x=x,
            y=y,
            rot=rot,
            mirror=mirror,
            unit=unit,
            value=value,
            footprint=footprint,
            datasheet=datasheet,
            lcsc=lcsc,
            mpn=mpn,
            jlc_type=jlc_type,
            in_bom=in_bom,
            on_board=on_board,
            dnp=dnp,
            is_power=is_power,
            alternates=alternates or {},
            ref_offset=ref_offset,
            val_offset=val_offset,
        )
        self.symbols.append(s)
        self.sym_map[(ref, unit)] = s
        return s

    def pwr(self, rail: str, x: float, y: float, rot: int = 0) -> PlacedSym:
        self._pwr_idx += 1
        prefix = f"#FLG{self.page_num}" if rail == "PWR_FLAG" else f"#PWR{self.page_num}"
        ref = f"{prefix}{self._pwr_idx:02d}"
        return self.add_sym(
            ref=ref,
            lib_id=f"power:{rail}",
            x=x,
            y=y,
            value=rail,
            rot=rot,
            in_bom=False,
            on_board=False,
            is_power=True,
            ref_offset=(0.0, 0.0),
            val_offset=(0.0, 2.54 if rail == "GND" else -3.81),
        )

    def pin(self, ref: str, pin_num: str, unit: int = 1) -> tuple[float, float]:
        s = self.sym_map[(ref, unit)]
        _, pins_by_unit = load_symbol(s.lib_id)
        # Check unit-specific pins first, then unit 0 (common pins)
        pinfo = pins_by_unit.get(unit, {}).get(pin_num) or pins_by_unit.get(0, {}).get(pin_num)
        if pinfo is None:
            raise KeyError(f"Pin {pin_num!r} not found on {ref} ({s.lib_id} unit {unit})")
        return transform_pin(s.x, s.y, pinfo[0], pinfo[1], s.rot, s.mirror)

    def all_pins(self, ref: str, unit: int = 1) -> dict[str, tuple[float, float, str, str]]:
        s = self.sym_map[(ref, unit)]
        _, pins_by_unit = load_symbol(s.lib_id)
        out: dict[str, tuple[float, float, str, str]] = {}
        for u in (0, unit):
            for pnum, (px, py, pname, etype) in pins_by_unit.get(u, {}).items():
                wx, wy = transform_pin(s.x, s.y, px, py, s.rot, s.mirror)
                out[pnum] = (wx, wy, pname, etype)
        return out

    def wire(self, p1: tuple[float, float], p2: tuple[float, float]) -> None:
        if abs(p1[0] - p2[0]) < 1e-4 and abs(p1[1] - p2[1]) < 1e-4:
            return
        self.wires.append((p1[0], p1[1], p2[0], p2[1]))

    def wire_ortho(self, p1: tuple[float, float], p2: tuple[float, float], horiz_first: bool = True) -> None:
        if abs(p1[0] - p2[0]) < 1e-4 or abs(p1[1] - p2[1]) < 1e-4:
            self.wire(p1, p2)
            return
        mid = (p2[0], p1[1]) if horiz_first else (p1[0], p2[1])
        self.wire(p1, mid)
        self.wire(mid, p2)

    def junc(self, pt: tuple[float, float]) -> None:
        self.junctions.append(pt)

    def nc(self, pt: tuple[float, float]) -> None:
        self.no_connects.append(pt)

    def label(self, name: str, pt: tuple[float, float], rot: int = 0) -> None:
        self.labels.append((name, pt[0], pt[1], rot))

    def glabel(self, name: str, pt: tuple[float, float], shape: str = "bidirectional", rot: int = 0) -> None:
        self.global_labels.append((name, shape, pt[0], pt[1], rot))

    def stub_glabel(self, pt: tuple[float, float], dx: float, name: str, shape: str = "bidirectional") -> None:
        end = (round(pt[0] + dx, 4), pt[1])
        self.wire(pt, end)
        rot = 0 if dx > 0 else 180
        self.glabel(name, end, shape=shape, rot=rot)

    def stub_label(self, pt: tuple[float, float], dx: float, name: str) -> None:
        end = (round(pt[0] + dx, 4), pt[1])
        self.wire(pt, end)
        rot = 0 if dx > 0 else 180
        self.label(name, end, rot=rot)

    def stub_pwr(self, pt: tuple[float, float], rail: str, dy: float = 0.0, dx: float = 0.0) -> None:
        end = (round(pt[0] + dx, 4), round(pt[1] + dy, 4))
        self.wire(pt, end)
        self.pwr(rail, end[0], end[1])

    def text(self, s: str, x: float, y: float, size: float = 1.6, bold: bool = False) -> None:
        self.texts.append((s, x, y, size, bold))

    def box(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self.rects.append((x1, y1, x2, y2))

    def render(self) -> str:
        lines: list[str] = []
        lines.append("(kicad_sch")
        lines.append("\t(version 20250114)")
        lines.append('\t(generator "eeschema")')
        lines.append('\t(generator_version "10.0")')
        lines.append(f'\t(uuid "{self.sheet_uuid}")')
        lines.append('\t(paper "A3")')
        lines.append("\t(title_block")
        lines.append(f'\t\t(title "{self.title}")')
        lines.append(f'\t\t(date "{DATE_STR}")')
        lines.append(f'\t\t(rev "{REV_STR}")')
        lines.append('\t\t(company "xlp-active-heater — DIY 24V XL+ Active Chamber Heater (Path A)")')
        lines.append('\t\t(comment 1 "Compatible with stock Prusa XL/XL+ fw-htcontroller.bin (Dock 6, Boot 0x10, Modbus 0x20)")')
        lines.append(f'\t\t(comment 2 "{self.comment2}")')
        lines.append('\t\t(comment 3 "License: GNU GPL v3.0 — JLCPCB 4-Layer Single-Sided SMT")')
        lines.append("\t)")

        # lib_symbols
        lines.append("\t(lib_symbols")
        for lib_id in sorted(self.used_libs):
            indented = "\n".join("\t\t" + ln for ln in self.used_libs[lib_id].splitlines())
            lines.append(indented)
        lines.append("\t)")

        # Decorative boxes
        for idx, (x1, y1, x2, y2) in enumerate(self.rects):
            u = uid(f"{self.filename}/rect/{idx}")
            lines.append(
                f'\t(rectangle (start {fmt(x1)} {fmt(y1)}) (end {fmt(x2)} {fmt(y2)}) '
                f'(stroke (width 0.25) (type dash) (color 80 110 160 1)) (fill (type none)) (uuid "{u}"))'
            )

        # Notes / section headings
        for idx, (txt, x, y, sz, bold) in enumerate(self.texts):
            u = uid(f"{self.filename}/text/{idx}")
            esc = txt.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
            bstr = " (bold yes)" if bold else ""
            lines.append(
                f'\t(text "{esc}" (exclude_from_sim no) (at {fmt(x)} {fmt(y)} 0) '
                f'(effects (font (size {fmt(sz)} {fmt(sz)}){bstr}) (justify left top)) (uuid "{u}"))'
            )

        # Junctions
        for idx, (x, y) in enumerate(self.junctions):
            u = uid(f"{self.filename}/junc/{idx}/{x}/{y}")
            lines.append(f'\t(junction (at {fmt(x)} {fmt(y)}) (diameter 0) (color 0 0 0 0) (uuid "{u}"))')

        # No-connects
        for idx, (x, y) in enumerate(self.no_connects):
            u = uid(f"{self.filename}/nc/{idx}/{x}/{y}")
            lines.append(f'\t(no_connect (at {fmt(x)} {fmt(y)}) (uuid "{u}"))')

        # Wires
        for idx, (x1, y1, x2, y2) in enumerate(self.wires):
            u = uid(f"{self.filename}/wire/{idx}/{x1}/{y1}/{x2}/{y2}")
            lines.append(
                f'\t(wire (pts (xy {fmt(x1)} {fmt(y1)}) (xy {fmt(x2)} {fmt(y2)})) '
                f'(stroke (width 0) (type default)) (uuid "{u}"))'
            )

        # Local labels
        for idx, (name, x, y, rot) in enumerate(self.labels):
            u = uid(f"{self.filename}/lbl/{idx}/{name}/{x}/{y}")
            just = "left bottom" if rot == 0 else "right bottom"
            lines.append(
                f'\t(label "{name}" (at {fmt(x)} {fmt(y)} {rot}) (fields_autoplaced yes) '
                f'(effects (font (size 1.27 1.27)) (justify {just})) (uuid "{u}"))'
            )

        # Global labels
        for idx, (name, shape, x, y, rot) in enumerate(self.global_labels):
            u = uid(f"{self.filename}/glbl/{idx}/{name}/{x}/{y}")
            just = "left" if rot == 0 else "right"
            lines.append(
                f'\t(global_label "{name}" (shape {shape}) (at {fmt(x)} {fmt(y)} {rot}) (fields_autoplaced yes) '
                f'(effects (font (size 1.27 1.27)) (justify {just})) (uuid "{u}")'
            )
            lines.append(
                f'\t\t(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {fmt(x)} {fmt(y)} 0) '
                f'(effects (font (size 1.27 1.27)) (hide yes)))'
            )
            lines.append("\t)")

        # Placed symbols
        for idx, s in enumerate(self.symbols):
            su = uid(f"{self.filename}/sym/{s.ref}/u{s.unit}/{idx}")
            mir = f" (mirror {s.mirror})" if s.mirror else ""
            lines.append(f'\t(symbol (lib_id "{s.lib_id}") (at {fmt(s.x)} {fmt(s.y)} {s.rot}){mir} (unit {s.unit})')
            lines.append(
                f'\t\t(exclude_from_sim no) (in_bom {"yes" if s.in_bom else "no"}) '
                f'(on_board {"yes" if s.on_board else "no"}) (dnp {"yes" if s.dnp else "no"}) (fields_autoplaced yes)'
            )
            lines.append(f'\t\t(uuid "{su}")')

            rx, ry = s.x + s.ref_offset[0], s.y + s.ref_offset[1]
            vx, vy = s.x + s.val_offset[0], s.y + s.val_offset[1]
            ref_hide = " (hide yes)" if s.is_power else ""
            val_hide = " (hide yes)" if s.value == "PWR_FLAG" else ""
            lines.append(
                f'\t\t(property "Reference" "{s.ref}" (at {fmt(rx)} {fmt(ry)} 0) '
                f'(effects (font (size 1.27 1.27)){ref_hide}))'
            )
            lines.append(
                f'\t\t(property "Value" "{s.value}" (at {fmt(vx)} {fmt(vy)} 0) '
                f'(effects (font (size 1.27 1.27)){val_hide}))'
            )
            lines.append(
                f'\t\t(property "Footprint" "{s.footprint}" (at {fmt(s.x)} {fmt(s.y)} 0) '
                f'(effects (font (size 1.27 1.27)) (hide yes)))'
            )
            lines.append(
                f'\t\t(property "Datasheet" "{s.datasheet}" (at {fmt(s.x)} {fmt(s.y)} 0) '
                f'(effects (font (size 1.27 1.27)) (hide yes)))'
            )
            if s.lcsc:
                lines.append(
                    f'\t\t(property "LCSC" "{s.lcsc}" (at {fmt(s.x)} {fmt(s.y)} 0) '
                    f'(effects (font (size 1.27 1.27)) (hide yes)))'
                )
            if s.mpn:
                lines.append(
                    f'\t\t(property "MPN" "{s.mpn}" (at {fmt(s.x)} {fmt(s.y)} 0) '
                    f'(effects (font (size 1.27 1.27)) (hide yes)))'
                )
            if s.jlc_type:
                lines.append(
                    f'\t\t(property "JLCPCB_Type" "{s.jlc_type}" (at {fmt(s.x)} {fmt(s.y)} 0) '
                    f'(effects (font (size 1.27 1.27)) (hide yes)))'
                )

            # Pin UUIDs & alternates
            _, pins_by_unit = load_symbol(s.lib_id)
            pnums: list[str] = []
            for u_k in (0, s.unit):
                for pn in pins_by_unit.get(u_k, {}):
                    if pn not in pnums:
                        pnums.append(pn)
            for pn in sorted(pnums, key=lambda z: (int(z) if z.isdigit() else 999, z)):
                pu = uid(f"{self.filename}/sym/{s.ref}/u{s.unit}/pin/{pn}")
                alt = f' (alternate "{s.alternates[pn]}")' if pn in s.alternates else ""
                lines.append(f'\t\t(pin "{pn}" (uuid "{pu}"){alt})')

            lines.append("\t\t(instances")
            lines.append(f'\t\t\t(project "{PROJECT_NAME}"')
            lines.append(f'\t\t\t\t(path "/{ROOT_UUID}/{self.sheet_uuid}" (reference "{s.ref}") (unit {s.unit}))')
            lines.append("\t\t\t)")
            lines.append("\t\t)")
            lines.append("\t)")

        lines.append("\t(sheet_instances")
        lines.append(f'\t\t(path "/{ROOT_UUID}/{self.sheet_uuid}" (page "{self.page_num}"))')
        lines.append("\t)")
        lines.append(")")
        return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Sheet 1: Root Architecture Overview
# ---------------------------------------------------------------------------

def build_root() -> str:
    sheets = [
        (
            "power_rs485.kicad_sch",
            "1. Power Supply & Dwarf 6 RS-485",
            2,
            35.0,
            45.0,
            "XT60 24V Dedicated Input (J1) + 20A Fuse (F1) + SMBJ26CA (D1)\n"
            "LMR51430XFDDCR (24V -> 5.10V 3A Buck) + AP2112K-3.3 (3.30V +/-1.5% LDO)\n"
            "Dwarf 6 Bus (J2): THVD1450D RS-485 (230400 8N1) + SM712 ESD + 120R Jumper (JP1)\n"
            "Active-HIGH dwarf6Reset Inverter (Q4 2N7002 -> MCU_NRST) + 4x M3 Mounting Holes",
        ),
        (
            "mcu_stm32g070.kicad_sch",
            "2. STM32G070RBT6 MCU & Debug",
            3,
            215.0,
            45.0,
            "STM32G070RBT6 (LQFP-64, 128KB Flash, 36KB RAM) — exact htcontroller.ioc pinout\n"
            "12 MHz HSE Crystal (Y1, PF0/PF1) -> 64 MHz SYSCLK\n"
            "SWD 1x5 Header (J3) for initial Prusa-Bootloader-Puppy (hw_type=47, addr 0x10) flash\n"
            "BOOT0 (SW1) + RESET (SW2) Tactile Buttons | +3V3 Power LED (D5)",
        ),
        (
            "heater_power_safety.kicad_sch",
            "3. Heater Power Switches, Shunt & HW OC Latch",
            4,
            35.0,
            135.0,
            "Dual Series 24V Switches: Parallel High-Side P-FETs (Q1/Q11) + Low-Side 20kHz N-FET (Q3)\n"
            "2 mOhm 3W Kelvin Shunt (R15) between rail switch & loads -> TSC103IYPT (Gain 100, 0.2V/A)\n"
            "RC Filter (1k + 470n, tau=0.47ms) -> PB0 | LMV331 HW OC Comparator (15.13A trip)\n"
            "SN74LVC00A Quad NAND: Active-LOW SR Latch (~D_FAULT PA8 / ~D_RS_RESET PA10) + Rail AND Gate\n"
            "UCC27511ADBV 4A/8A Gate Driver (PB3 TIM1_CH2) + BSC028N06LS3 + B560C Flyback -> J4 Heater Out",
        ),
        (
            "sensors_fans.kicad_sch",
            "4. NTCs & 12V/24V 4-Wire Fans",
            5,
            215.0,
            135.0,
            "3x NTC Dividers (NTC to GND, Pull-up to +3V3) + 100nF Filter + BAT54S Overvoltage Clamps:\n"
            "  J5 Chamber Air (PA4, 33k 0.1%, 104NT B=4267K) | J6 Outlet (PB2, 33k 0.1%, B=3950K)\n"
            "  J7 Ribs (PA5, 4.7k 0.1%, B=3950K)\n"
            "2x 4-Wire 12V/24V PWM Fans (J8 Fan 0 Element Fan, J9 Fan 1 Opt.) + U9 12.2V Buck (TPS5430DDAR):\n"
            "  JP2/JP3 Voltage Select (24V/12V), High-side switch (PD8/PD9), 25kHz 5V PWM (PC6/PC7), 3.3V Tach",
        ),
    ]

    lines = [
        "(kicad_sch",
        "\t(version 20250114)",
        '\t(generator "eeschema")',
        '\t(generator_version "10.0")',
        f'\t(uuid "{ROOT_UUID}")',
        '\t(paper "A3")',
        "\t(title_block",
        '\t\t(title "XL+ Active Heater (htcontroller) — v1 Overview")',
        f'\t\t(date "{DATE_STR}")',
        f'\t\t(rev "{REV_STR}")',
        '\t\t(company "xlp-active-heater — DIY 24V XL+ Active Chamber Heater (Path A)")',
        '\t\t(comment 1 "100% Firmware-Compatible with Stock Prusa XL/XL+ fw-htcontroller.bin")',
        '\t\t(comment 2 "Dock 6 (Dwarf 6) RS-485 230400 8N1 | Boot Addr 0x10 (hw_type=47) | Modbus Addr 0x20")',
        '\t\t(comment 3 "License: GNU GPL v3.0 — Inter-sheet nets via Global Labels & Power Symbols")',
        "\t)",
        "\t(lib_symbols)",
        '\t(text "XL+ ACTIVE HEATER CONTROLLER — ARCHITECTURE OVERVIEW (v1, Path A)\\n'
        '24V DC 320W PTC Chamber Heater PCB running stock Prusa fw-htcontroller.bin on XL / XL+ (Dwarf 6 slot)" '
        '(exclude_from_sim no) (at 35.0 22.0 0) '
        '(effects (font (size 2.5 2.5) (bold yes)) (justify left top)) '
        f'(uuid "{uid("root/header")}"))',
    ]

    for fname, sname, page, x, y, desc in sheets:
        su = SHEET_UUIDS[fname]
        desc_esc = desc.replace("\n", "\\n")
        du = uid(f"root/desc/{fname}")
        lines.extend(
            [
                f"\t(sheet (at {fmt(x)} {fmt(y)}) (size 165.00 72.00) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (fields_autoplaced yes)",
                "\t\t(stroke (width 0.3) (type solid) (color 40 70 140 1)) (fill (color 242 246 255 1))",
                f'\t\t(uuid "{su}")',
                f'\t\t(property "Sheetname" "{sname}" (at {fmt(x)} {fmt(y - 2.0)} 0) (effects (font (size 2.0 2.0) (bold yes)) (justify left bottom)))',
                f'\t\t(property "Sheetfile" "{fname}" (at {fmt(x)} {fmt(y + 74.5)} 0) (effects (font (size 1.4 1.4)) (justify left top)))',
                "\t\t(instances",
                f'\t\t\t(project "{PROJECT_NAME}" (path "/{ROOT_UUID}" (page "{page}")))',
                "\t\t)",
                "\t)",
                f'\t(text "{desc_esc}" (exclude_from_sim no) (at {fmt(x + 4.0)} {fmt(y + 6.0)} 0) '
                f'(effects (font (size 1.55 1.55)) (justify left top)) (uuid "{du}"))',
            ]
        )

    lines.append(
        '\t(text "SAFETY & BRING-UP NOTES:\\n'
        '1. Dedicated 24V >=15A PSU on J1 (XT60). Do NOT pull heater power from the XLBuddy Dwarf 6 harness.\\n'
        '2. Flash Prusa-Bootloader-Puppy (hw_type=47, FIXED_ADDRESS=0x10, USART1 PC4/PC5/PA12) once via SWD (J3).\\n'
        '3. XLBuddy automatically verifies & flashes /system/res/puppies/fw-htcontroller.bin on boot.\\n'
        '4. Wire an external 85-95C bimetal Klixon thermal cutoff directly in series with the PTC element on the heatsink." '
        '(exclude_from_sim no) (at 35.0 222.0 0) '
        '(effects (font (size 1.6 1.6)) (justify left top)) '
        f'(uuid "{uid("root/notes")}"))'
    )
    lines.append(f'\t(sheet_instances (path "/{ROOT_UUID}" (page "1")))')
    lines.append(")")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Sheet 2: Power Supply & Dwarf 6 RS-485 Interface
# ---------------------------------------------------------------------------

def build_power_rs485() -> str:
    s = SheetBuilder(
        "power_rs485.kicad_sch",
        "XL+ Active Heater — 1. Power Supply & Dwarf 6 RS-485",
        2,
        "24V Dedicated Input (20A Fuse + SMBJ26CA) | LMR51430 (5.10V) | AP2112K-3.3 | THVD1450D RS-485 + Reset Inverter",
    )

    # --- Section 1: 24V Dedicated Input ---
    s.box(20.32, 20.32, 182.88, 96.52)
    s.text("1A. DEDICATED 24V POWER INPUT (15A CONTINUOUS / 20A FUSE)", 25.4, 24.13, 1.9, True)

    # Amass XT60PW-M pinout (LCSC C98732 & KiCad AMASS): Pin 1 = '-' (GND), Pin 2 = '+' (+24V IN)
    s.add_sym("J1", "Connector_Generic:Conn_01x02", 45.72, 48.26, "XT60PW-M_24V_IN",
              footprint="xlp-active-heater:AMASS_XT60PW-M_1x02_P7.20mm_Horizontal", rot=180, mirror="x",
              lcsc="C98732", mpn="XT60PW-M", jlc_type="THT", ref_offset=(-7.62, -5.08), val_offset=(-7.62, 5.08))
    s.add_sym("F1", "Device:Fuse", 73.66, 45.72, "20A_32V",
              footprint="xlp-active-heater:Fuseholder_Littelfuse_178.6764.0001", rot=90,
              lcsc="C142933", mpn="178.6764.0001", jlc_type="THT")
    s.add_sym("D1", "Device:D_TVS", 96.52, 58.42, "SMBJ26CA",
              footprint="Diode_SMD:D_SMB", rot=90,
              lcsc="C19077581", mpn="SMBJ26CA", jlc_type="Preferred", ref_offset=(3.81, -1.27), val_offset=(3.81, 1.27))
    s.add_sym("C1", "Device:C_Polarized", 116.84, 58.42, "470uF_35V",
              footprint="Capacitor_THT:CP_Radial_D10.0mm_P5.00mm",
              lcsc="C88732", mpn="35YXJ470M10x16", jlc_type="THT", ref_offset=(3.81, -1.27), val_offset=(3.81, 1.27))
    s.add_sym("C2", "Device:C", 137.16, 58.42, "10uF_50V_X7R",
              footprint="Capacitor_SMD:C_1206_3216Metric",
              lcsc="C13585", mpn="CL31B106KBHNNNE", jlc_type="Basic", ref_offset=(3.81, -1.27), val_offset=(3.81, 1.27))
    s.add_sym("C3", "Device:C", 154.94, 58.42, "100nF_50V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic", ref_offset=(3.81, -1.27), val_offset=(3.81, 1.27))

    # Wiring 24V input bus (Amass XT60PW-M: Pin 2 = '+' -> F1 20A fuse; Pin 1 = '-' -> GND)
    j1_1 = s.pin("J1", "1")
    j1_2 = s.pin("J1", "2")
    f1_1 = s.pin("F1", "1")
    f1_2 = s.pin("F1", "2")
    # F1 rot=90: pin 1 at x-3.81, pin 2 at x+3.81
    s.wire_ortho(j1_2, f1_1, horiz_first=True)
    s.wire_ortho(j1_1, (j1_1[0] + 5.08, 76.2), horiz_first=True)
    s.pwr("GND", j1_1[0] + 5.08, 76.2)
    s.pwr("PWR_FLAG", j1_1[0] + 5.08, 76.2)

    bus_y = f1_2[1]
    bus_end = (172.72, bus_y)
    s.wire(f1_2, bus_end)
    s.glabel("+24V_UNSW", bus_end, shape="output", rot=0)

    for ref in ("D1", "C1", "C2", "C3"):
        p1 = s.pin(ref, "1")
        p2 = s.pin(ref, "2")
        s.wire((p1[0], bus_y), p1)
        s.junc((p1[0], bus_y))
        s.stub_pwr(p2, "GND", dy=5.08)

    # --- Section 2: 24V -> 5.29V Buck (TPS5430DDAR Basic) + 5.29V -> 3.30V LDO (AMS1117-3.3 Basic) ---
    s.box(20.32, 104.14, 396.24, 187.96)
    s.text("1B. LOGIC POWER: 24V -> 5.29V BUCK (TPS5430DDAR) & 3.30V +/-1% LDO (AMS1117-3.3)", 25.4, 107.95, 1.9, True)

    s.add_sym("D2", "Device:D_Schottky", 50.8, 129.54, "SS34",
              footprint="Diode_SMD:D_SMA", rot=180,
              lcsc="C8678", mpn="SS34", jlc_type="Basic", ref_offset=(0.0, -3.81), val_offset=(0.0, 3.81))
    s.add_sym("C4", "Device:C", 71.12, 144.78, "10uF_50V_X7R",
              footprint="Capacitor_SMD:C_1206_3216Metric",
              lcsc="C13585", mpn="CL31B106KBHNNNE", jlc_type="Basic")
    s.add_sym("C5", "Device:C", 88.9, 144.78, "100nF_50V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")
    s.add_sym("U1", "Regulator_Switching:TPS5430DDA", 132.08, 134.62, "TPS5430DDAR",
              footprint="Package_SO:SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.3mm",
              lcsc="C9864", mpn="TPS5430DDAR", jlc_type="Basic",
              ref_offset=(0.0, -12.7), val_offset=(0.0, 15.24))
    s.add_sym("C6", "Device:C", 154.94, 124.46, "100nF_50V",
              footprint="Capacitor_SMD:C_0603_1608Metric", rot=90,
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")
    s.add_sym("D15", "Device:D_Schottky", 160.02, 147.32, "SS34",
              footprint="Diode_SMD:D_SMA", rot=270,
              lcsc="C8678", mpn="SS34", jlc_type="Basic")
    s.add_sym("L1", "Device:L", 177.8, 134.62, "15uH_2.05A",
              footprint="Inductor_SMD:L_Changjiang_FNR5040S", rot=90,
              lcsc="C167969", mpn="FNR5040S150MT", jlc_type="Extended")
    s.add_sym("C7", "Device:C", 200.66, 147.32, "22uF_16V",
              footprint="Capacitor_SMD:C_0805_2012Metric",
              lcsc="C45783", mpn="CL21A226KOQNNNE", jlc_type="Basic")
    s.add_sym("C8", "Device:C", 218.44, 147.32, "22uF_16V",
              footprint="Capacitor_SMD:C_0805_2012Metric",
              lcsc="C45783", mpn="CL21A226KOQNNNE", jlc_type="Basic")
    s.add_sym("C9", "Device:C", 236.22, 147.32, "100nF_16V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")
    # TPS5430 Vref = 1.221V -> 10k / 3.0k (both already Basic on BOM!) = 5.29V
    s.add_sym("R3", "Device:R", 254.0, 144.78, "10k_1%",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C25804", mpn="0603WAF1002T5E", jlc_type="Basic")
    s.add_sym("R4", "Device:R", 254.0, 160.02, "3.0k_1%",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C22978", mpn="0603WAF3001T5E", jlc_type="Basic")

    # D2 rot=180: pin 2 (A) at x-3.81, pin 1 (K) at x+3.81
    s.stub_glabel(s.pin("D2", "2"), -7.62, "+24V_UNSW", "input")
    d2_k = s.pin("D2", "1")
    u1_vin = s.pin("U1", "7")
    s.wire(d2_k, u1_vin)
    s.pwr("PWR_FLAG", 63.5, d2_k[1])
    s.junc((63.5, d2_k[1]))
    s.glabel("24V_LOGIC", (63.5, d2_k[1]), shape="output", rot=90)

    for ref in ("C4", "C5"):
        p1, p2 = s.pin(ref, "1"), s.pin(ref, "2")
        s.wire((p1[0], d2_k[1]), p1)
        s.junc((p1[0], d2_k[1]))
        s.stub_pwr(p2, "GND", dy=5.08)

    # TPS5430 NC pins (2, 3), floating ENA (5 -> internal pull-up), GND (6) + GNDPAD (9)
    s.nc(s.pin("U1", "2"))
    s.nc(s.pin("U1", "3"))
    s.nc(s.pin("U1", "5"))
    s.stub_pwr(s.pin("U1", "6"), "GND", dy=10.16)
    s.stub_pwr(s.pin("U1", "9"), "GND", dy=10.16)

    # U1 BOOT (1), PH (8), VSENSE (4), catch diode D15 (SS34), L1
    u1_cb = s.pin("U1", "1")
    u1_sw = s.pin("U1", "8")
    u1_fb = s.pin("U1", "4")
    c6_1, c6_2 = s.pin("C6", "1"), s.pin("C6", "2")
    l1_1, l1_2 = s.pin("L1", "1"), s.pin("L1", "2")
    s.wire_ortho(u1_cb, c6_1, horiz_first=False)
    s.wire(u1_sw, l1_1)
    s.wire_ortho(c6_2, (c6_2[0], u1_sw[1]), horiz_first=False)
    s.junc((c6_2[0], u1_sw[1]))
    s.wire((s.pin("D15", "1")[0], u1_sw[1]), s.pin("D15", "1"))
    s.junc((s.pin("D15", "1")[0], u1_sw[1]))
    s.stub_pwr(s.pin("D15", "2"), "GND", dy=5.08)

    # +5V rail (5.29V) from L1 pin 2 to AMS1117-3.3 (Basic)
    rail5_y = l1_2[1]
    s.add_sym("C12", "Device:C", 287.02, 147.32, "1uF_16V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C15849", mpn="CL10A105KB8NNNC", jlc_type="Basic")
    s.add_sym("U8", "Regulator_Linear:AMS1117-3.3", 314.96, 134.62, "AMS1117-3.3",
              footprint="Package_TO_SOT_SMD:SOT-223-3_TabPin2",
              lcsc="C6186", mpn="AMS1117-3.3", jlc_type="Basic",
              ref_offset=(0.0, -7.62), val_offset=(0.0, 12.7))
    s.add_sym("C13", "Device:C", 345.44, 147.32, "22uF_16V",
              footprint="Capacitor_SMD:C_0805_2012Metric",
              lcsc="C45783", mpn="CL21A226KOQNNNE", jlc_type="Basic")
    s.add_sym("C14", "Device:C", 363.22, 147.32, "100nF_16V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")

    u8_vin = s.pin("U8", "3")
    s.wire(l1_2, u8_vin)
    s.stub_pwr((190.5, rail5_y), "+5V", dy=-5.08)
    s.junc((190.5, rail5_y))
    s.pwr("PWR_FLAG", 190.5, rail5_y - 5.08)

    for ref in ("C7", "C8", "C9", "C12"):
        p1, p2 = s.pin(ref, "1"), s.pin(ref, "2")
        s.wire((p1[0], rail5_y), p1)
        s.junc((p1[0], rail5_y))
        s.stub_pwr(p2, "GND", dy=5.08)

    # FB divider back to U1_VSENSE
    r3_1, r3_2 = s.pin("R3", "1"), s.pin("R3", "2")
    r4_1, r4_2 = s.pin("R4", "1"), s.pin("R4", "2")
    s.wire((r3_1[0], rail5_y), r3_1)
    s.junc((r3_1[0], rail5_y))
    s.wire(r3_2, r4_1)
    s.stub_pwr(r4_2, "GND", dy=5.08)
    fb_mid = (r3_2[0], round((r3_2[1] + r4_1[1]) / 2, 2))
    s.junc(fb_mid)
    s.label("BUCK_FB", fb_mid, rot=0)
    s.stub_label(u1_fb, 7.62, "BUCK_FB")

    # U8 GND (1), +3V3 out (2)
    s.stub_pwr(s.pin("U8", "1"), "GND", dy=10.16)
    u8_vout = s.pin("U8", "2")
    rail3_y = u8_vout[1]
    s.wire(u8_vout, (381.0, rail3_y))
    s.stub_pwr((381.0, rail3_y), "+3V3", dy=-5.08)
    for ref in ("C13", "C14"):
        p1, p2 = s.pin(ref, "1"), s.pin(ref, "2")
        s.wire((p1[0], rail3_y), p1)
        s.junc((p1[0], rail3_y))
        s.stub_pwr(p2, "GND", dy=5.08)

    # --- Section 3: Dwarf 6 RS-485 Transceiver & Reset Inverter ---
    s.box(20.32, 195.58, 304.8, 274.32)
    s.text("1C. DWARF 6 BUS INTERFACE: RS-485 (SP3485EN Basic, 230400 8N1) & ACTIVE-HIGH RESET INVERTER", 25.4, 199.39, 1.9, True)

    s.add_sym("U3", "Interface_UART:SP3485EN", 101.6, 233.68, "SP3485EN-L/TR",
              footprint="Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
              lcsc="C8963", mpn="SP3485EN-L/TR", jlc_type="Basic",
              ref_offset=(0.0, -17.78), val_offset=(0.0, 17.78))
    s.add_sym("C15", "Device:C", 119.38, 223.52, "100nF_16V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")
    s.add_sym("R6", "Device:R", 78.74, 218.44, "10k",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C25804", mpn="0603WAF1002T5E", jlc_type="Basic")
    s.add_sym("R7", "Device:R", 78.74, 246.38, "10k",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C25804", mpn="0603WAF1002T5E", jlc_type="Basic")
    s.add_sym("R5", "Device:R", 132.08, 233.68, "120R",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C22787", mpn="0603WAF1200T5E", jlc_type="Basic")
    s.add_sym("JP1", "Jumper:SolderJumper_2_Open", 132.08, 246.38, "TERM_120R",
              footprint="Jumper:SolderJumper-2_P1.3mm_Open_Pad1.0x1.5mm", rot=90,
              in_bom=False, ref_offset=(3.81, -1.27), val_offset=(3.81, 1.27))
    s.add_sym("D7", "Diode:SM712_SOT23", 154.94, 241.3, "H15VNT2B",
              footprint="Package_TO_SOT_SMD:SOT-23",
              lcsc="C20617928", mpn="H15VNT2B", jlc_type="Preferred",
              ref_offset=(0.0, -5.08), val_offset=(0.0, 7.62))
    s.add_sym("J2", "Connector_Generic:Conn_01x04", 190.5, 233.68, "DWARF6_RS485_BUS",
              footprint="Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical",
              lcsc="C144395", mpn="B4B-XH-A(LF)(SN)", jlc_type="THT",
              ref_offset=(5.08, -6.35), val_offset=(5.08, 7.62))

    # U3 power & signals
    u3_vcc = s.pin("U3", "8")
    s.stub_pwr(u3_vcc, "+3V3", dy=-5.08)
    s.stub_pwr(s.pin("U3", "5"), "GND", dy=5.08)
    s.wire_ortho(s.pin("C15", "1"), (u3_vcc[0], u3_vcc[1] - 2.54), horiz_first=False)
    s.junc((u3_vcc[0], u3_vcc[1] - 2.54))
    s.stub_pwr(s.pin("C15", "2"), "GND", dy=5.08)

    u3_ro = s.pin("U3", "1")
    u3_re = s.pin("U3", "2")
    u3_de = s.pin("U3", "3")
    u3_di = s.pin("U3", "4")
    s.wire(u3_ro, (66.04, u3_ro[1]))
    s.glabel("RS485_RX", (66.04, u3_ro[1]), shape="output", rot=180)
    s.wire(s.pin("R6", "2"), (s.pin("R6", "2")[0], u3_ro[1]))
    s.junc((s.pin("R6", "2")[0], u3_ro[1]))
    s.stub_pwr(s.pin("R6", "1"), "+3V3", dy=-2.54)

    # Tie ~RE and DE together -> RS485_DE with 10k pull-down
    s.wire(u3_re, (86.36, u3_re[1]))
    s.wire(u3_de, (86.36, u3_de[1]))
    s.wire((86.36, u3_re[1]), (86.36, u3_de[1]))
    s.junc((86.36, u3_de[1]))
    s.wire((86.36, u3_de[1]), (66.04, u3_de[1]))
    s.glabel("RS485_DE", (66.04, u3_de[1]), shape="input", rot=180)
    s.wire(s.pin("R7", "1"), (s.pin("R7", "1")[0], u3_de[1]))
    s.junc((s.pin("R7", "1")[0], u3_de[1]))
    s.stub_pwr(s.pin("R7", "2"), "GND", dy=5.08)

    s.wire(u3_di, (66.04, u3_di[1]))
    s.glabel("RS485_TX", (66.04, u3_di[1]), shape="input", rot=180)

    # RS485_A (pin 6, y=226.06) & RS485_B (pin 7, y=231.14) -> route B down to y=256.54 so R5+JP1 sit cleanly between A and B!
    u3_a = s.pin("U3", "6")
    u3_b = s.pin("U3", "7")
    j2_1 = s.pin("J2", "1")
    j2_2 = s.pin("J2", "2")
    j2_3 = s.pin("J2", "3")
    j2_4 = s.pin("J2", "4")

    y_a = u3_a[1]        # 226.06
    y_b = 256.54         # well below JP1 bottom pin (250.19)
    s.wire(u3_a, (175.26, y_a))
    s.wire_ortho((175.26, y_a), j2_2, horiz_first=False)
    s.wire(u3_b, (124.46, u3_b[1]))
    s.wire((124.46, u3_b[1]), (124.46, y_b))
    s.wire((124.46, y_b), (170.18, y_b))
    s.wire_ortho((170.18, y_b), j2_3, horiz_first=False)
    s.label("RS485_A", (152.4, y_a))
    s.label("RS485_B", (152.4, y_b))

    # R5 + JP1 in series between RS485_A (top) and RS485_B (bottom)
    s.wire(s.pin("R5", "1"), (s.pin("R5", "1")[0], y_a))
    s.junc((s.pin("R5", "1")[0], y_a))
    s.wire(s.pin("R5", "2"), s.pin("JP1", "1"))
    s.wire(s.pin("JP1", "2"), (s.pin("JP1", "2")[0], y_b))
    s.junc((s.pin("JP1", "2")[0], y_b))

    # SM712 ESD clamp: A1 (pin 1) -> RS485_A, A2 (pin 2) -> RS485_B, common (pin 3) -> GND
    s.wire_ortho(s.pin("D7", "1"), (s.pin("D7", "1")[0], y_a), horiz_first=False)
    s.junc((s.pin("D7", "1")[0], y_a))
    s.wire_ortho(s.pin("D7", "2"), (s.pin("D7", "2")[0], y_b), horiz_first=False)
    s.junc((s.pin("D7", "2")[0], y_b))
    s.stub_pwr(s.pin("D7", "3"), "GND", dy=5.08)

    # J2 pin 1 = GND, pin 4 = DWARF6_RST_IN -> Q4 inverter -> MCU_NRST
    s.stub_pwr(j2_1, "GND", dx=-7.62, dy=0.0)
    s.stub_label(j2_4, -7.62, "DWARF6_RST_IN")

    # Reset inverter block (right side of section 1C)
    s.add_sym("R8", "Device:R", 233.68, 241.3, "10k",
              footprint="Resistor_SMD:R_0603_1608Metric", rot=90,
              lcsc="C25804", mpn="0603WAF1002T5E", jlc_type="Basic")
    s.add_sym("R9", "Device:R", 243.84, 254.0, "100k",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C25803", mpn="0603WAF1003T5E", jlc_type="Basic")
    s.add_sym("Q4", "Transistor_FET:2N7002", 261.62, 241.3, "2N7002",
              footprint="Package_TO_SOT_SMD:SOT-23",
              lcsc="C8545", mpn="2N7002", jlc_type="Basic",
              ref_offset=(5.08, -2.54), val_offset=(5.08, 2.54))

    s.stub_label(s.pin("R8", "1"), -7.62, "DWARF6_RST_IN")
    s.wire(s.pin("R8", "2"), s.pin("Q4", "1"))
    s.wire(s.pin("R9", "1"), (s.pin("R9", "1")[0], s.pin("Q4", "1")[1]))
    s.junc((s.pin("R9", "1")[0], s.pin("Q4", "1")[1]))
    s.stub_pwr(s.pin("R9", "2"), "GND", dy=5.08)
    s.stub_pwr(s.pin("Q4", "2"), "GND", dy=7.62)
    s.stub_glabel(s.pin("Q4", "3"), 15.24, "MCU_NRST", "output")

    # --- Section 4: Mounting Holes ---
    s.box(314.96, 195.58, 396.24, 274.32)
    s.text("1D. MECHANICAL (4x M3)", 320.04, 199.39, 1.9, True)
    for i, (mx, my) in enumerate([(332.74, 223.52), (373.38, 223.52), (332.74, 251.46), (373.38, 251.46)], 1):
        s.add_sym(f"H{i}", "Mechanical:MountingHole", mx, my, "M3_Hole",
                  footprint="MountingHole:MountingHole_3.2mm_M3", in_bom=False)

    return s.render()


# ---------------------------------------------------------------------------
# Sheet 3: STM32G070RBT6 MCU, 12 MHz HSE, SWD, Buttons
# ---------------------------------------------------------------------------

def build_mcu() -> str:
    s = SheetBuilder(
        "mcu_stm32g070.kicad_sch",
        "XL+ Active Heater — 2. STM32G070RBT6 MCU & Debug",
        3,
        "STM32G070RBT6 (LQFP-64) Exact htcontroller.ioc Pinout | 12MHz HSE | SWD (J3) | BOOT0/RESET",
    )

    s.text("2A. STM32G070RBT6 MICROCONTROLLER (EXACT htcontroller.ioc PINOUT)", 25.4, 20.32, 1.9, True)

    # Place STM32G070RBTx centered on A3 sheet with generous margin for labels
    mcu_x, mcu_y = 177.8, 142.24
    s.add_sym(
        "U2",
        "MCU_ST_STM32G0:STM32G070RBTx",
        mcu_x,
        mcu_y,
        "STM32G070RBT6",
        footprint="Package_QFP:LQFP-64_10x10mm_P0.5mm",
        lcsc="C529340",
        mpn="STM32G070RBT6",
        jlc_type="Extended",
        alternates={"42": "PA10"},
        ref_offset=(0.0, -53.34),
        val_offset=(0.0, 53.34),
    )

    # Power pins: 6 (VBAT), 8 (VDD), 7 (VREF+), 9 (VSS)
    p_vbat = s.pin("U2", "6")
    p_vdd = s.pin("U2", "8")
    p_vref = s.pin("U2", "7")
    p_vss = s.pin("U2", "9")
    s.wire(p_vbat, (p_vbat[0], p_vbat[1] - 5.08))
    s.wire(p_vdd, (p_vdd[0], p_vdd[1] - 5.08))
    s.wire((p_vbat[0], p_vbat[1] - 5.08), (p_vdd[0], p_vdd[1] - 5.08))
    s.junc((p_vdd[0], p_vdd[1] - 5.08))
    s.stub_pwr((p_vdd[0], p_vdd[1] - 5.08), "+3V3", dy=-2.54)
    s.stub_pwr(p_vref, "+3V3", dx=-5.08, dy=-2.54)
    s.stub_pwr(p_vss, "GND", dy=7.62)

    # Named pin assignments (verified 1:1 against src/puppy/htcontroller/htcontroller.ioc & peripherals.hpp)
    left_signals = {
        "12": ("MCU_NRST", "input"),
        "14": ("FAN_1_TACH", "input"),
        "15": ("FAN_0_TACH", "input"),
        "25": ("RS485_TX", "output"),
        "26": ("RS485_RX", "input"),
        "38": ("FAN_0_PWM", "output"),
        "39": ("FAN_1_PWM", "output"),
        "40": ("FAN_0_ENABLE", "output"),
        "41": ("FAN_1_ENABLE", "output"),
        "42": ("~{D_RS_RESET}", "output"),
    }
    right_signals = {
        "21": ("A_NTC_AMBIENT", "input"),
        "22": ("A_NTC_HEATER", "input"),
        "27": ("A_HEATER_CURRENT", "input"),
        "28": ("D_ENABLE", "output"),
        "29": ("A_NTC_CHAMBER", "input"),
        "36": ("~{D_FAULT}", "input"),
        "44": ("RS485_DE", "output"),
        "57": ("D_HEATER_PWM", "output"),
    }
    local_pins = {
        "10": ("HSE_IN", -12.7),
        "11": ("HSE_OUT", -12.7),
        "45": ("SWDIO", 12.7),
        "46": ("SWCLK_BOOT0", 12.7),
    }

    for pnum, (name, shape) in left_signals.items():
        s.stub_glabel(s.pin("U2", pnum), -15.24, name, shape)
    for pnum, (name, shape) in right_signals.items():
        s.stub_glabel(s.pin("U2", pnum), 15.24, name, shape)
    for pnum, (name, dx) in local_pins.items():
        s.stub_label(s.pin("U2", pnum), dx, name)

    # Mark EVERY remaining unused pin with explicit No-Connect so ERC = 0
    used_pins = set(left_signals) | set(right_signals) | set(local_pins) | {"6", "7", "8", "9"}
    for pnum, (px, py, _pname, _etype) in s.all_pins("U2").items():
        if pnum not in used_pins:
            s.nc((px, py))

    # --- Section 2B: 12 MHz HSE Crystal (PF0 / PF1) ---
    s.box(25.4, 30.48, 114.3, 101.6)
    s.text("2B. 12 MHz HSE CRYSTAL (64 MHz PLL)", 30.48, 34.29, 1.8, True)
    s.add_sym("Y1", "Device:Crystal_GND24", 68.58, 63.5, "12MHz_18pF",
              footprint="Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
              lcsc="C9002", mpn="X322512MSB4SI", jlc_type="Basic",
              ref_offset=(0.0, -5.08), val_offset=(0.0, -7.62))
    s.add_sym("C10", "Device:C", 53.34, 78.74, "18pF_C0G",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C1647", mpn="CL10C180JB8NNNC", jlc_type="Basic")
    s.add_sym("C11", "Device:C", 83.82, 78.74, "18pF_C0G",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C1647", mpn="CL10C180JB8NNNC", jlc_type="Basic")

    y1_1, y1_3, y1_2 = s.pin("Y1", "1"), s.pin("Y1", "3"), s.pin("Y1", "2")
    s.wire_ortho(y1_1, (53.34, y1_1[1]), horiz_first=True)
    s.wire((53.34, y1_1[1]), s.pin("C10", "1"))
    s.junc((53.34, y1_1[1]))
    s.stub_label((53.34, y1_1[1]), -10.16, "HSE_IN")
    s.wire_ortho(y1_3, (83.82, y1_3[1]), horiz_first=True)
    s.wire((83.82, y1_3[1]), s.pin("C11", "1"))
    s.junc((83.82, y1_3[1]))
    s.stub_label((83.82, y1_3[1]), 10.16, "HSE_OUT")
    s.stub_pwr(y1_2, "GND", dy=22.86)
    s.stub_pwr(s.pin("C10", "2"), "GND", dy=5.08)
    s.stub_pwr(s.pin("C11", "2"), "GND", dy=5.08)

    # --- Section 2C: SWD Header + BOOT0 & RESET Buttons ---
    s.box(266.7, 30.48, 396.24, 165.1)
    s.text("2C. SWD PROGRAMMING (J3) & BOOT0 / RESET", 271.78, 34.29, 1.8, True)

    s.add_sym("J3", "Connector_Generic:Conn_01x05", 304.8, 60.96, "SWD_1x5",
              footprint="Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical",
              lcsc="C492404", mpn="PZ254V-11-05P", jlc_type="THT",
              ref_offset=(5.08, -7.62), val_offset=(5.08, 7.62))
    s.stub_pwr(s.pin("J3", "1"), "+3V3", dx=-7.62, dy=-2.54)
    s.stub_label(s.pin("J3", "2"), -10.16, "SWDIO")
    s.stub_label(s.pin("J3", "3"), -10.16, "SWCLK_BOOT0")
    s.stub_glabel(s.pin("J3", "4"), -10.16, "MCU_NRST", "bidirectional")
    s.stub_pwr(s.pin("J3", "5"), "GND", dx=-7.62, dy=2.54)

    # RESET button SW2 + 10k pull-up R10 + 100nF C16
    s.add_sym("R10", "Device:R", 294.64, 101.6, "10k",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C25804", mpn="0603WAF1002T5E", jlc_type="Basic")
    s.add_sym("C16", "Device:C", 314.96, 121.92, "100nF_16V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")
    s.add_sym("SW2", "Switch:SW_Push", 294.64, 121.92, "RESET",
              footprint="xlp-active-heater:SW_TS-1187A_5.1x5.1mm", rot=90,
              lcsc="C318884", mpn="TS-1187A-B-A-B", jlc_type="Basic")
    s.stub_pwr(s.pin("R10", "1"), "+3V3", dy=-2.54)
    rst_y = 111.76
    s.wire(s.pin("R10", "2"), (294.64, rst_y))
    s.wire((294.64, rst_y), (314.96, rst_y))
    s.junc((294.64, rst_y))
    s.stub_glabel((294.64, rst_y), -12.7, "MCU_NRST", "bidirectional")
    s.wire((294.64, rst_y), s.pin("SW2", "1"))
    s.wire((314.96, rst_y), s.pin("C16", "1"))
    s.stub_pwr(s.pin("SW2", "2"), "GND", dy=5.08)
    s.stub_pwr(s.pin("C16", "2"), "GND", dy=5.08)

    # BOOT0 button SW1 + R11 (1k) + R12 (10k pull-down)
    s.add_sym("SW1", "Switch:SW_Push", 355.6, 101.6, "BOOT0",
              footprint="xlp-active-heater:SW_TS-1187A_5.1x5.1mm", rot=90,
              lcsc="C318884", mpn="TS-1187A-B-A-B", jlc_type="Basic")
    s.add_sym("R11", "Device:R", 355.6, 121.92, "1k",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C21190", mpn="0603WAF1001T5E", jlc_type="Basic")
    s.add_sym("R12", "Device:R", 355.6, 142.24, "10k",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C25804", mpn="0603WAF1002T5E", jlc_type="Basic")
    s.stub_pwr(s.pin("SW1", "1"), "+3V3", dy=-2.54)
    s.wire(s.pin("SW1", "2"), s.pin("R11", "1"))
    boot_y = 132.08
    s.wire(s.pin("R11", "2"), (355.6, boot_y))
    s.wire((355.6, boot_y), s.pin("R12", "1"))
    s.junc((355.6, boot_y))
    s.stub_label((355.6, boot_y), 12.7, "SWCLK_BOOT0")
    s.stub_pwr(s.pin("R12", "2"), "GND", dy=5.08)

    # --- Section 2D: MCU Decoupling & 3.3V Power LED ---
    s.box(266.7, 175.26, 396.24, 241.3)
    s.text("2D. MCU DECOUPLING & +3V3 LED", 271.78, 179.07, 1.8, True)
    decouple = [
        ("C17", 284.48, "4.7uF_16V", "C19666", "CL10A475KO8NNNC"),
        ("C18", 304.80, "100nF_16V", "C14663", "CC0603KRX7R9BB104"),
        ("C19", 325.12, "100nF_16V", "C14663", "CC0603KRX7R9BB104"),
        ("C35", 345.44, "1uF_16V", "C15849", "CL10A105KB8NNNC"),
    ]
    for ref, cx, val, lcsc, mpn in decouple:
        s.add_sym(ref, "Device:C", cx, 208.28, val,
                  footprint="Capacitor_SMD:C_0603_1608Metric", lcsc=lcsc, mpn=mpn, jlc_type="Basic")
        s.stub_pwr(s.pin(ref, "1"), "+3V3", dy=-5.08)
        s.stub_pwr(s.pin(ref, "2"), "GND", dy=5.08)

    s.add_sym("R13", "Device:R", 373.38, 198.12, "2k",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C22975", mpn="0603WAF2001T5E", jlc_type="Basic")
    s.add_sym("D5", "Device:LED", 373.38, 215.9, "WHITE_3V3",
              footprint="LED_SMD:LED_0603_1608Metric", rot=90,
              lcsc="C2290", mpn="KT-0603W", jlc_type="Basic")
    # LED rot=90: pin 2 (A) at y-3.81, pin 1 (K) at y+3.81
    s.stub_pwr(s.pin("R13", "1"), "+3V3", dy=-2.54)
    s.wire(s.pin("R13", "2"), s.pin("D5", "2"))
    s.stub_pwr(s.pin("D5", "1"), "GND", dy=5.08)

    return s.render()


# ---------------------------------------------------------------------------
# Sheet 4: Heater Power Switches, Kelvin Shunt, TSC103 & HW Overcurrent Latch
# ---------------------------------------------------------------------------

def build_heater_power_safety() -> str:
    s = SheetBuilder(
        "heater_power_safety.kicad_sch",
        "XL+ Active Heater — 3. Heater Power Switches, Shunt & HW OC Latch",
        4,
        "Dual Series 24V Switches (Q1A/B + Q3) | 2mOhm Shunt + TSC103 (x100) | LMV331 (15.13A) + SN74LVC00A SR Latch | UCC27511A",
    )

    # --- Section 3A: High-Side 24V Rail Switch + 2 mOhm Kelvin Shunt + Bulk Cap Bank ---
    s.box(17.78, 17.78, 256.54, 129.54)
    s.text("3A. HIGH-SIDE 24V RAIL ENABLE (Q1/Q11) -> 2mOhm KELVIN SHUNT (R15) -> BULK CAPS (+24V_RAIL)", 22.86, 21.59, 1.8, True)

    # Parallel P-FETs Q1A, Q1B rotated 90 deg so Source(1-3) is on LEFT and Drain(5) is on RIGHT, Gate(4) on BOTTOM
    # Check transform for AON6411: S=(2.54,-5.08), G=(-5.08,0), D=(2.54,5.08).
    # With rot=90: rx=-py, ry=px -> S=(+5.08, +2.54)->sch(x+5.08, y-2.54), D=(-5.08,+2.54)->sch(x-5.08,y-2.54), G=(0,-5.08)->sch(x,y+5.08)
    # With rot=270: rx=py, ry=-px -> S=(-5.08,-2.54)->sch(x-5.08, y+2.54), D=(+5.08,-2.54)->sch(x+5.08, y+2.54), G=(0,5.08)->sch(x, y-5.08)
    # With rot=90, mirror='y' (negates x before rot): S=(-5.08, -2.54)->sch(x-5.08, y+2.54)? Let's use rot=270 (Source LEFT, Drain RIGHT, Gate TOP) — super clean!
    s.add_sym("Q1", "Transistor_FET:AON6411", 68.58, 48.26, "XRS100P06F",
              footprint="Package_TO_SOT_SMD:TDSON-8-1", rot=270,
              lcsc="C42457124", mpn="XRS100P06F", jlc_type="Extended",
              ref_offset=(0.0, 7.62), val_offset=(0.0, 10.16))
    s.add_sym("Q11", "Transistor_FET:AON6411", 68.58, 76.2, "XRS100P06F",
              footprint="Package_TO_SOT_SMD:TDSON-8-1", rot=270,
              lcsc="C42457124", mpn="XRS100P06F", jlc_type="Extended",
              ref_offset=(0.0, 7.62), val_offset=(0.0, 10.16))

    # Gate drive: R16 (10k G-S), D3 (BZT52C12 12V Zener G-S), R17 (10k pulldown), Q2 (2N7002), R18 (100k gate pulldown)
    s.add_sym("R16", "Device:R", 45.72, 96.52, "10k",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C25804", mpn="0603WAF1002T5E", jlc_type="Basic")
    s.add_sym("D3", "Device:D_Zener", 58.42, 96.52, "BZT52C12",
              footprint="Diode_SMD:D_SOD-123", rot=270,
              lcsc="C19077410", mpn="BZT52C12", jlc_type="Preferred")
    # D_Zener: K=(-3.81,0), A=(3.81,0). rot=270: rx=y, ry=-x -> K=(0,+3.81)->sch(x,y-3.81 TOP), A=(0,-3.81)->sch(x,y+3.81 BOTTOM)!
    s.add_sym("R17", "Device:R", 78.74, 96.52, "10k",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C25804", mpn="0603WAF1002T5E", jlc_type="Basic")
    s.add_sym("Q2", "Transistor_FET:2N7002", 76.2, 114.3, "2N7002",
              footprint="Package_TO_SOT_SMD:SOT-23",
              lcsc="C8545", mpn="2N7002", jlc_type="Basic")
    s.add_sym("R18", "Device:R", 58.42, 119.38, "100k",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C25803", mpn="0603WAF1003T5E", jlc_type="Basic")

    # Wire Q1 & Q11 sources to +24V_UNSW
    s1a, d1a, g1a = s.pin("Q1", "1"), s.pin("Q1", "5"), s.pin("Q1", "4")
    s1b, d1b, g1b = s.pin("Q11", "1"), s.pin("Q11", "5"), s.pin("Q11", "4")
    unsw_x = 38.1
    s.wire((unsw_x, s1a[1]), s1a)
    s.wire((unsw_x, s1b[1]), s1b)
    s.wire((unsw_x, s1a[1]), (unsw_x, 86.36))
    s.junc((unsw_x, s1b[1]))
    s.glabel("+24V_UNSW", (unsw_x, s1a[1]), shape="input", rot=180)
    # Connect R16 top & D3 cathode (top) to +24V_UNSW
    s.wire((unsw_x, 86.36), (58.42, 86.36))
    s.wire((45.72, 86.36), s.pin("R16", "1"))
    s.junc((45.72, 86.36))
    s.wire((58.42, 86.36), s.pin("D3", "1"))

    # Common gate bus for Q1A, Q1B, R16 bot, D3 anode, R17 top
    gate_bus_x = 68.58
    s.wire(g1a, (gate_bus_x, g1a[1] - 2.54))
    s.wire((gate_bus_x, g1a[1] - 2.54), (91.44, g1a[1] - 2.54))
    s.wire((91.44, g1a[1] - 2.54), (91.44, 104.14))
    s.wire(g1b, (91.44, g1b[1]))
    s.junc((91.44, g1b[1]))
    s.wire((45.72, 104.14), (91.44, 104.14))
    s.wire(s.pin("R16", "2"), (45.72, 104.14))
    s.wire(s.pin("D3", "2"), (58.42, 104.14))
    s.junc((58.42, 104.14))
    s.wire(s.pin("R17", "1"), (78.74, 88.9))
    s.wire((78.74, 88.9), (91.44, 88.9))
    s.junc((91.44, 88.9))
    # R17 bottom -> Q2 drain (pin 3), Q2 source (pin 2) -> GND, Q2 gate (pin 1) -> RAIL_EN_GATED
    s.wire(s.pin("R17", "2"), s.pin("Q2", "3"))
    s.stub_pwr(s.pin("Q2", "2"), "GND", dy=5.08)
    s.wire(s.pin("Q2", "1"), (43.18, s.pin("Q2", "1")[1]))
    s.wire(s.pin("R18", "1"), (58.42, s.pin("Q2", "1")[1]))
    s.junc((58.42, s.pin("Q2", "1")[1]))
    s.stub_pwr(s.pin("R18", "2"), "GND", dy=2.54)
    s.label("RAIL_EN_GATED", (43.18, s.pin("Q2", "1")[1]), rot=180)

    # Shunt R15 (2 mOhm 4-pin Kelvin) rotated 90 deg so pin 1 is LEFT, pin 4 is RIGHT, sense pins 2/3 on BOTTOM
    # R_Shunt: 1=(0,5.08), 2=(2.54,2.54), 3=(2.54,-2.54), 4=(0,-5.08)
    # rot=90: rx=-y, ry=x -> 1=(-5.08,0)->sch(x-5.08,y), 4=(+5.08,0)->sch(x+5.08,y), 2=(-2.54,2.54)->sch(x-2.54,y-2.54), 3=(+2.54,2.54)->sch(x+2.54,y-2.54)
    s.add_sym("R15", "Device:R_Shunt", 129.54, 50.8, "2mOhm_5W_1%",
              footprint="xlp-active-heater:R_Shunt_2512_Kelvin", rot=90,
              lcsc="C5350674", mpn="PEWF2512F2L00Q9", jlc_type="Extended",
              ref_offset=(0.0, 5.08), val_offset=(0.0, 7.62))

    # Connect Q1A & Q1B drains -> R15 pin 1
    s.wire(d1a, s.pin("R15", "1"))
    s.wire(d1b, (101.6, d1b[1]))
    s.wire((101.6, d1b[1]), (101.6, d1a[1]))
    s.junc((101.6, d1a[1]))

    # Kelvin sense taps from R15 pins 2 & 3 -> local labels SHUNT_P, SHUNT_M
    r15_2, r15_3 = s.pin("R15", "2"), s.pin("R15", "3")
    s.wire(r15_2, (r15_2[0], 35.56))
    s.stub_label((r15_2[0], 35.56), -12.7, "SHUNT_P")
    s.wire(r15_3, (r15_3[0], 35.56))
    s.stub_label((r15_3[0], 35.56), 12.7, "SHUNT_M")

    # Bulk Cap Bank downstream of R15 (+24V_RAIL)
    r15_4 = s.pin("R15", "4")
    rail24_y = r15_4[1]
    s.wire(r15_4, (243.84, rail24_y))
    s.glabel("+24V_RAIL", (243.84, rail24_y), shape="output", rot=0)

    s.add_sym("C20", "Device:C_Polarized", 165.1, 71.12, "470uF_35V",
              footprint="Capacitor_THT:CP_Radial_D10.0mm_P5.00mm",
              lcsc="C88732", mpn="35YXJ470M10x16", jlc_type="THT")
    s.add_sym("C21", "Device:C_Polarized", 190.5, 71.12, "470uF_35V",
              footprint="Capacitor_THT:CP_Radial_D10.0mm_P5.00mm",
              lcsc="C88732", mpn="35YXJ470M10x16", jlc_type="THT")
    s.add_sym("C22", "Device:C", 215.9, 71.12, "10uF_50V_X7R",
              footprint="Capacitor_SMD:C_1206_3216Metric",
              lcsc="C13585", mpn="CL31B106KBHNNNE", jlc_type="Basic")
    for ref in ("C20", "C21", "C22"):
        p1, p2 = s.pin(ref, "1"), s.pin(ref, "2")
        s.wire((p1[0], rail24_y), p1)
        s.junc((p1[0], rail24_y))
        s.stub_pwr(p2, "GND", dy=7.62)

    # --- Section 3B: Low-Side 20 kHz Heater PWM Stage (UCC27511A + BSC028N06LS3 + B560C + J4) ---
    s.box(266.7, 17.78, 401.32, 129.54)
    s.text("3B. 20 kHz HEATER PWM STAGE (UCC27511A + Q3 + J4)", 271.78, 21.59, 1.8, True)

    s.add_sym("U7", "Driver_FET:UCC27511ADBV", 304.8, 76.2, "UCC27511ADBV",
              footprint="Package_TO_SOT_SMD:SOT-23-6",
              lcsc="C2676982", mpn="UCC27511ADBVR", jlc_type="Extended",
              ref_offset=(0.0, -10.16), val_offset=(0.0, 10.16))
    s.add_sym("R27", "Device:R", 284.48, 86.36, "100k",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C25803", mpn="0603WAF1003T5E", jlc_type="Basic")
    s.add_sym("C29", "Device:C", 289.56, 55.88, "1uF_16V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C15849", mpn="CL10A105KB8NNNC", jlc_type="Basic")
    s.add_sym("C30", "Device:C", 317.5, 55.88, "100nF_16V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")
    s.add_sym("R28", "Device:R", 327.66, 73.66, "10R",
              footprint="Resistor_SMD:R_0603_1608Metric", rot=90,
              lcsc="C22859", mpn="0603WAF100JT5E", jlc_type="Basic")
    s.add_sym("R29", "Device:R", 327.66, 81.28, "4.7R",
              footprint="Resistor_SMD:R_0603_1608Metric", rot=90,
              lcsc="C23164", mpn="0603WAF470KT5E", jlc_type="Basic")
    s.add_sym("R30", "Device:R", 342.9, 96.52, "10k",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C25804", mpn="0603WAF1002T5E", jlc_type="Basic")
    s.add_sym("Q3", "Transistor_FET:BSC028N06LS3", 358.14, 76.2, "BSC016N06NS",
              footprint="Package_TO_SOT_SMD:TDSON-8-1",
              lcsc="C454269", mpn="BSC016N06NS", jlc_type="Extended",
              ref_offset=(6.35, -2.54), val_offset=(6.35, 2.54))
    s.add_sym("D4", "Device:D_Schottky", 360.68, 50.8, "SS56C_60V_5A",
              footprint="Diode_SMD:D_SMC", rot=270,
              lcsc="C18199187", mpn="SS56C", jlc_type="Preferred",
              ref_offset=(-10.16, -1.27), val_offset=(-10.16, 1.27))
    # Amass XT60PW-F pinout (LCSC C428722 & KiCad AMASS): Pin 1 = '-' (HEATER_MINUS), Pin 2 = '+' (+24V_RAIL)
    s.add_sym("J4", "Connector_Generic:Conn_01x02", 388.62, 50.8, "XT60PW-F_HEATER_OUT",
              footprint="xlp-active-heater:AMASS_XT60PW-F_1x02_P7.20mm_Horizontal", mirror="x",
              lcsc="C428722", mpn="XT60PW-F", jlc_type="THT",
              ref_offset=(-5.08, -7.62), val_offset=(-5.08, 7.62))

    # U7 power & inputs
    u7_vdd = s.pin("U7", "1")
    s.stub_pwr(u7_vdd, "+5V", dy=-17.78)
    s.wire_ortho(s.pin("C29", "1"), (u7_vdd[0], 50.8), horiz_first=False)
    s.junc((u7_vdd[0], 50.8))
    s.wire_ortho(s.pin("C30", "1"), (u7_vdd[0], 50.8), horiz_first=False)
    s.stub_pwr(s.pin("C29", "2"), "GND", dy=2.54)
    s.stub_pwr(s.pin("C30", "2"), "GND", dy=2.54)
    s.stub_pwr(s.pin("U7", "4"), "GND", dy=7.62)
    s.stub_pwr(s.pin("U7", "5"), "GND", dx=-5.08, dy=12.7)

    u7_inp = s.pin("U7", "6")
    s.wire(u7_inp, (274.32, u7_inp[1]))
    s.glabel("D_HEATER_PWM", (274.32, u7_inp[1]), shape="input", rot=180)
    s.wire(s.pin("R27", "1"), (s.pin("R27", "1")[0], u7_inp[1]))
    s.junc((s.pin("R27", "1")[0], u7_inp[1]))
    s.stub_pwr(s.pin("R27", "2"), "GND", dy=5.08)

    # U7 OUTH/OUTL -> R28/R29 -> Q3 gate
    s.wire(s.pin("U7", "2"), s.pin("R28", "1"))
    s.wire_ortho(s.pin("U7", "3"), s.pin("R29", "1"), horiz_first=False)
    q3_g = s.pin("Q3", "4")
    s.wire_ortho(s.pin("R28", "2"), (342.9, q3_g[1]), horiz_first=True)
    s.wire((342.9, q3_g[1]), q3_g)
    s.wire_ortho(s.pin("R29", "2"), (342.9, q3_g[1]), horiz_first=True)
    s.junc((342.9, q3_g[1]))
    s.wire((342.9, q3_g[1]), s.pin("R30", "1"))
    s.stub_pwr(s.pin("R30", "2"), "GND", dy=5.08)

    # Q3 source -> GND, Q3 drain -> HEATER_MINUS -> D4 anode -> J4 pin 1 ('-'); +24V_RAIL -> D4 cathode -> J4 pin 2 ('+')
    s.stub_pwr(s.pin("Q3", "1"), "GND", dy=10.16)
    q3_d = s.pin("Q3", "5")
    d4_k = s.pin("D4", "1")
    d4_a = s.pin("D4", "2")
    j4_1 = s.pin("J4", "1")
    j4_2 = s.pin("J4", "2")
    s.wire(q3_d, d4_a)
    s.wire_ortho(d4_a, j4_1, horiz_first=True)
    s.junc(d4_a)
    s.label("HEATER_MINUS", (370.84, d4_a[1]))
    s.wire_ortho(d4_k, j4_2, horiz_first=False)
    s.stub_glabel((d4_k[0], j4_2[1] - 7.62), -12.7, "+24V_RAIL", "input")
    s.wire(d4_k, (d4_k[0], j4_2[1] - 7.62))
    s.junc((d4_k[0], j4_2[1]))

    # --- Section 3C: High-Side Current Sense (CSA230 x100) + 15.13A OC Comparator (LMV331) ---
    s.box(17.78, 139.7, 215.9, 274.32)
    s.text("3C. CURRENT SENSE (CSA230 x100 = 0.2V/A) & 15.13A HW OVERCURRENT COMPARATOR", 22.86, 143.51, 1.8, True)

    s.add_sym("U4", "xlp-active-heater:CSA230PASOT235", 66.04, 187.96, "CSA230PASOT235",
              footprint="Package_TO_SOT_SMD:SOT-23-5",
              lcsc="C6807602", mpn="CSA230PASOT235", jlc_type="Extended",
              ref_offset=(0.0, -12.7), val_offset=(0.0, 12.7))
    s.add_sym("C23", "Device:C", 45.72, 165.1, "100nF_16V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")

    # CSA230PASOT235 (SOT-23-5) pins: 1=GND, 2=OUT, 3=VDD(+3V3), 4=RS-, 5=RS+
    s.stub_label(s.pin("U4", "5"), -12.7, "SHUNT_P")
    s.stub_label(s.pin("U4", "4"), -12.7, "SHUNT_M")

    u4_vcc = s.pin("U4", "3")
    s.stub_pwr(u4_vcc, "+3V3", dy=-5.08)
    s.stub_pwr(s.pin("C23", "1"), "+3V3", dy=-2.54)
    s.stub_pwr(s.pin("C23", "2"), "GND", dy=2.54)
    s.stub_pwr(s.pin("U4", "1"), "GND", dy=5.08)

    # Branch 1: ADC filter R21 (1k) + C24 (470nF, tau=0.47ms) -> A_HEATER_CURRENT (PB0)
    s.add_sym("R21", "Device:R", 104.14, 175.26, "1k",
              footprint="Resistor_SMD:R_0603_1608Metric", rot=90,
              lcsc="C21190", mpn="0603WAF1001T5E", jlc_type="Basic")
    s.add_sym("C24", "Device:C", 119.38, 187.96, "470nF_16V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C1623", mpn="CL10B474KA8NNNC", jlc_type="Basic")
    u4_out = s.pin("U4", "2")
    s.wire_ortho(u4_out, s.pin("R21", "1"), horiz_first=True)
    r21_2 = s.pin("R21", "2")
    s.wire(r21_2, (134.62, r21_2[1]))
    s.wire((119.38, r21_2[1]), s.pin("C24", "1"))
    s.junc((119.38, r21_2[1]))
    s.stub_pwr(s.pin("C24", "2"), "GND", dy=5.08)
    s.glabel("A_HEATER_CURRENT", (134.62, r21_2[1]), shape="output", rot=0)

    # Branch 2: OC comparator filter R22 (1k) + C25 (100nF) -> U5 LMV331 IN- (pin 3)
    s.add_sym("R22", "Device:R", 104.14, 223.52, "1k",
              footprint="Resistor_SMD:R_0603_1608Metric", rot=90,
              lcsc="C21190", mpn="0603WAF1001T5E", jlc_type="Basic")
    s.add_sym("C25", "Device:C", 119.38, 236.22, "100nF_16V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")
    # Vref divider for 15.13A (3.025V = 3.3V * 33k / (3k + 33k)) -> U5 IN+ (pin 1)
    s.add_sym("R23", "Device:R", 137.16, 200.66, "3.0k_1%",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C22978", mpn="0603WAF3001T5E", jlc_type="Basic")
    s.add_sym("R24", "Device:R", 137.16, 241.3, "33k_1%",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C22979", mpn="0603WAF3302T5E", jlc_type="Basic")
    s.add_sym("C26", "Device:C", 149.86, 241.3, "100nF_16V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")
    u5_kw = dict(value="LM393DR2G", footprint="Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
                 lcsc="C7955", mpn="LM393DR2G", jlc_type="Basic")
    s.add_sym("U5", "Comparator:LM393", 175.26, 220.98, unit=1, ref_offset=(0.0, -7.62), val_offset=(0.0, 7.62), **u5_kw)
    s.add_sym("U5", "Comparator:LM393", 175.26, 256.54, unit=2, ref_offset=(0.0, -7.62), val_offset=(0.0, 7.62), **u5_kw)
    s.add_sym("U5", "Comparator:LM393", 175.26, 187.96, unit=3, ref_offset=(5.08, -2.54), val_offset=(5.08, 2.54), **u5_kw)
    s.add_sym("C27", "Device:C", 160.02, 187.96, "100nF_50V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")
    s.add_sym("R25", "Device:R", 195.58, 205.74, "10k",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C25804", mpn="0603WAF1002T5E", jlc_type="Basic")

    # Wire U4_OUT -> R22 -> C25 -> U5 IN1- (pin 2)
    s.wire((88.9, u4_out[1]), (88.9, s.pin("R22", "1")[1]))
    s.junc((88.9, u4_out[1]))
    s.wire((88.9, s.pin("R22", "1")[1]), s.pin("R22", "1"))
    r22_2 = s.pin("R22", "2")
    u5_inm = s.pin("U5", "2", unit=1)
    s.wire(r22_2, u5_inm)
    s.wire((119.38, r22_2[1]), s.pin("C25", "1"))
    s.junc((119.38, r22_2[1]))
    s.stub_pwr(s.pin("C25", "2"), "GND", dy=5.08)

    # Wire Vref -> U5 IN1+ (pin 3)
    u5_inp = s.pin("U5", "3", unit=1)
    s.stub_pwr(s.pin("R23", "1"), "+3V3", dy=-2.54)
    s.wire(s.pin("R23", "2"), (137.16, u5_inp[1]))
    s.wire((137.16, u5_inp[1]), u5_inp)
    s.wire((137.16, u5_inp[1]), s.pin("R24", "1"))
    s.junc((137.16, u5_inp[1]))
    s.wire((149.86, u5_inp[1]), s.pin("C26", "1"))
    s.junc((149.86, u5_inp[1]))
    s.stub_pwr(s.pin("R24", "2"), "GND", dy=5.08)
    s.stub_pwr(s.pin("C26", "2"), "GND", dy=5.08)

    # U5 power (Unit 3: 24V_LOGIC -> wide 0..21.5V input common-mode margin; open-collector OUT1 pulled up to +3V3!)
    u5_vp = s.pin("U5", "8", unit=3)
    s.wire(u5_vp, (160.02, u5_vp[1]))
    s.glabel("24V_LOGIC", (160.02, u5_vp[1]), shape="input", rot=180)
    s.wire((160.02, u5_vp[1]), s.pin("C27", "1"))
    s.junc((160.02, u5_vp[1]))
    s.stub_pwr(s.pin("C27", "2"), "GND", dy=2.54)
    s.stub_pwr(s.pin("U5", "4", unit=3), "GND", dy=5.08)

    # Unused comparator B (Unit 2): IN2+ (pin 5, top) -> GND, IN2- (pin 6, bottom) -> +3V3, OUT2 -> NC
    s.stub_pwr(s.pin("U5", "5", unit=2), "GND", dx=-5.08, dy=-2.54)
    s.stub_pwr(s.pin("U5", "6", unit=2), "+3V3", dx=-5.08, dy=2.54)
    s.nc(s.pin("U5", "7", unit=2))

    u5_out = s.pin("U5", "1", unit=1)
    s.wire(u5_out, (205.74, u5_out[1]))
    s.wire(s.pin("R25", "2"), (195.58, u5_out[1]))
    s.junc((195.58, u5_out[1]))
    s.stub_pwr(s.pin("R25", "1"), "+3V3", dy=-2.54)
    s.label("~{OC_TRIP}", (205.74, u5_out[1]), rot=0)

    # --- Section 3D: SN74LVC00A Quad NAND (SR Overcurrent Latch + Rail Enable AND Gate) ---
    s.box(226.06, 139.7, 401.32, 274.32)
    s.text("3D. HARDWARE NAND SR LATCH (U6A/B) & RAIL ENABLE AND GATE (U6C/D)", 231.14, 143.51, 1.8, True)

    u6_kw = dict(value="SN74LVC00APWR", footprint="Package_SO:TSSOP-14_4.4x5mm_P0.65mm",
                 lcsc="C55190919", mpn="SN74LVC00APWR-TP", jlc_type="Extended")
    s.add_sym("U6", "74xx:74HC00", 274.32, 167.64, unit=1, **u6_kw)
    s.add_sym("U6", "74xx:74HC00", 274.32, 198.12, unit=2, **u6_kw)
    s.add_sym("U6", "74xx:74HC00", 342.9, 198.12, unit=3, **u6_kw)
    s.add_sym("U6", "74xx:74HC00", 373.38, 198.12, unit=4, **u6_kw)
    s.add_sym("U6", "74xx:74HC00", 243.84, 248.92, unit=5, **u6_kw)
    s.add_sym("C28", "Device:C", 261.62, 248.92, "100nF_16V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")

    # U6 power (unit 5: pin 14 = VCC, pin 7 = GND)
    s.stub_pwr(s.pin("U6", "14", unit=5), "+3V3", dy=-2.54)
    s.stub_pwr(s.pin("U6", "7", unit=5), "GND", dy=2.54)
    s.stub_pwr(s.pin("C28", "1"), "+3V3", dy=-2.54)
    s.stub_pwr(s.pin("C28", "2"), "GND", dy=2.54)

    # Gate 1 (U6A): pin 1 = ~OC_TRIP, pin 2 = ~D_FAULT, pin 3 = FAULT_ACTIVE (high on fault -> drives D6 red LED)
    # Gate 2 (U6B): pin 4 = FAULT_ACTIVE, pin 5 = ~D_RS_RESET (PA10, 100k pull-up R20), pin 6 = ~D_FAULT (PA8, active LOW)
    s.stub_label(s.pin("U6", "1", unit=1), -15.24, "~{OC_TRIP}")
    u6a_out = s.pin("U6", "3", unit=1)
    u6b_out = s.pin("U6", "6", unit=2)
    u6a_in2 = s.pin("U6", "2", unit=1)
    u6b_in1 = s.pin("U6", "4", unit=2)
    u6b_in2 = s.pin("U6", "5", unit=2)

    # Cross-coupling wires cleanly routed between U6A and U6B
    s.wire(u6a_out, (292.1, u6a_out[1]))
    s.wire((292.1, u6a_out[1]), (292.1, 180.34))
    s.wire((292.1, 180.34), (256.54, 180.34))
    s.wire((256.54, 180.34), (256.54, u6b_in1[1]))
    s.wire((256.54, u6b_in1[1]), u6b_in1)

    s.wire(u6b_out, (297.18, u6b_out[1]))
    s.wire((297.18, u6b_out[1]), (297.18, 185.42))
    s.wire((297.18, 185.42), (261.62, 185.42))
    s.wire((261.62, 185.42), (261.62, u6a_in2[1]))
    s.wire((261.62, u6a_in2[1]), u6a_in2)

    # Fault LED D6 + R26 driven by U6A output (HIGH = HW OC fault latched)
    s.add_sym("R26", "Device:R", 314.96, 167.64, "1k",
              footprint="Resistor_SMD:R_0603_1608Metric", rot=90,
              lcsc="C21190", mpn="0603WAF1001T5E", jlc_type="Basic")
    s.add_sym("D6", "Device:LED", 332.74, 167.64, "RED_OC_FAULT",
              footprint="LED_SMD:LED_0603_1608Metric", rot=180,
              lcsc="C2286", mpn="KT-0603R", jlc_type="Basic")
    # LED rot=180: pin 2 (A) at x-3.81, pin 1 (K) at x+3.81
    s.wire((292.1, u6a_out[1]), s.pin("R26", "1"))
    s.junc((292.1, u6a_out[1]))
    s.wire(s.pin("R26", "2"), s.pin("D6", "2"))
    s.stub_pwr(s.pin("D6", "1"), "GND", dx=5.08, dy=5.08)

    # ~D_RS_RESET (PA10) with R20 100k pull-up -> U6B pin 5
    s.add_sym("R20", "Device:R", 254.0, 213.36, "100k",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C25803", mpn="0603WAF1003T5E", jlc_type="Basic")
    s.wire(u6b_in2, (238.76, u6b_in2[1]))
    s.glabel("~{D_RS_RESET}", (238.76, u6b_in2[1]), shape="input", rot=180)
    s.wire(s.pin("R20", "2"), (254.0, u6b_in2[1]))
    s.junc((254.0, u6b_in2[1]))
    s.stub_pwr(s.pin("R20", "1"), "+3V3", dy=-2.54)

    # ~D_FAULT (PA8) output from U6B pin 6 -> global label + U6C pin 10
    s.wire((297.18, u6b_out[1]), (325.12, u6b_out[1]))
    s.junc((297.18, u6b_out[1]))
    s.glabel("~{D_FAULT}", (312.42, 215.9), shape="output", rot=180)
    s.wire((312.42, u6b_out[1]), (312.42, 215.9))
    s.junc((312.42, u6b_out[1]))
    s.wire_ortho((325.12, u6b_out[1]), s.pin("U6", "10", unit=3), horiz_first=False)

    # D_ENABLE (PB1) with R19 100k pull-down -> U6C pin 9
    s.add_sym("R19", "Device:R", 322.58, 241.3, "100k",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C25803", mpn="0603WAF1003T5E", jlc_type="Basic")
    u6c_in1 = s.pin("U6", "9", unit=3)
    s.wire_ortho(u6c_in1, (322.58, 228.6), horiz_first=True)
    s.wire((322.58, 228.6), s.pin("R19", "1"))
    s.junc((322.58, 228.6))
    s.stub_glabel((322.58, 228.6), -12.7, "D_ENABLE", "input")
    s.stub_pwr(s.pin("R19", "2"), "GND", dy=5.08)

    # U6C out (pin 8) -> U6D both inputs (pins 12 & 13) -> U6D out (pin 11) = RAIL_EN_GATED
    u6c_out = s.pin("U6", "8", unit=3)
    u6d_in1 = s.pin("U6", "12", unit=4)
    u6d_in2 = s.pin("U6", "13", unit=4)
    s.wire(u6c_out, (358.14, u6c_out[1]))
    s.wire((358.14, u6d_in1[1]), (358.14, u6d_in2[1]))
    s.junc((358.14, u6c_out[1]))
    s.wire((358.14, u6d_in1[1]), u6d_in1)
    s.wire((358.14, u6d_in2[1]), u6d_in2)
    s.stub_label(s.pin("U6", "11", unit=4), 12.7, "RAIL_EN_GATED")

    return s.render()


# ---------------------------------------------------------------------------
# Sheet 5: 3x NTC Thermistor Dividers, 2x 4-Wire 12V/24V PWM Fans & 12V Buck
# ---------------------------------------------------------------------------

def build_sensors_fans() -> str:
    s = SheetBuilder(
        "sensors_fans.kicad_sch",
        "XL+ Active Heater — 4. NTC Thermistors & 4-Wire 12V/24V Fans",
        5,
        "3x NTC Dividers (33k/33k/4.7k 0.1% + BAT54S) | 2x 4-Wire 12V/24V Fans (JP2/JP3 VSEL + U9 TPS5430 12.2V Buck)",
    )

    # --- Section 4A: 3x NTC Thermistor Inputs ---
    s.box(17.78, 15.24, 401.32, 78.74)
    s.text("4A. NTC THERMISTOR CHANNELS (NTC TO GND, 0.1% PULL-UP TO +3V3, BAT54S ESD/24V CLAMP)", 22.86, 19.05, 1.8, True)

    ntcs = [
        ("J5", "CHAMBER_NTC_104NT", "R31", "33k_0.1%", "C22979", "0603WAF3302T5E", "C31", "D8", "A_NTC_AMBIENT", 38.1),
        ("J6", "OUTLET_NTC_3950", "R32", "33k_0.1%", "C22979", "0603WAF3302T5E", "C32", "D9", "A_NTC_CHAMBER", 165.1),
        ("J7", "RIBS_NTC_3950", "R33", "4.7k_0.1%", "C23162", "0603WAF4701T5E", "C33", "D10", "A_NTC_HEATER", 292.1),
    ]
    for jref, jval, rref, rval, rlcsc, rmpn, cref, dref, gname, x0 in ntcs:
        s.add_sym(jref, "Connector_Generic:Conn_01x02", x0, 48.26, jval,
                  footprint="Connector_JST:JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical", rot=180,
                  lcsc="C158012", mpn="B2B-XH-A(LF)(SN)", jlc_type="THT",
                  ref_offset=(-5.08, -6.35), val_offset=(-5.08, 6.35))
        s.add_sym(rref, "Device:R", x0 + 27.94, 33.02, rval,
                  footprint="Resistor_SMD:R_0603_1608Metric", lcsc=rlcsc, mpn=rmpn, jlc_type="Basic")
        s.add_sym(cref, "Device:C", x0 + 43.18, 63.5, "100nF_16V",
                  footprint="Capacitor_SMD:C_0603_1608Metric", lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")
        s.add_sym(dref, "Diode:BAT54S", x0 + 60.96, 48.26, "BAT54S",
                  footprint="Package_TO_SOT_SMD:SOT-23", rot=90,
                  lcsc="C37704", mpn="BAT54S", jlc_type="Basic",
                  ref_offset=(5.08, -2.54), val_offset=(5.08, 2.54))

        j_sig = s.pin(jref, "1")
        j_gnd = s.pin(jref, "2")
        s.stub_pwr(j_gnd, "GND", dx=5.08, dy=7.62)
        s.wire(j_sig, (x0 + 81.28, j_sig[1]))
        s.glabel(gname, (x0 + 81.28, j_sig[1]), shape="output", rot=0)

        s.wire(s.pin(rref, "2"), (x0 + 27.94, j_sig[1]))
        s.junc((x0 + 27.94, j_sig[1]))
        s.stub_pwr(s.pin(rref, "1"), "+3V3", dy=-2.54)

        s.wire(s.pin(cref, "1"), (x0 + 43.18, j_sig[1]))
        s.junc((x0 + 43.18, j_sig[1]))
        s.stub_pwr(s.pin(cref, "2"), "GND", dy=5.08)

        d_com = s.pin(dref, "3")
        s.junc(d_com)
        s.stub_pwr(s.pin(dref, "2"), "+3V3", dy=-5.08)
        s.stub_pwr(s.pin(dref, "1"), "GND", dy=5.08)

    # --- Section 4B & 4C: Fan 0 (Element Fan, Monitored) & Fan 1 (Optional) ---
    fans = [
        (
            0,
            "4B. FAN 0 — ELEMENT FAN (REQUIRED, JP2: 1-2=24V, 2-3=12V; MONITORED BY INTERLOCK & SELFTEST)",
            83.82,
            dict(
                jp="JP2", j="J8", q_pfet="Q5", q_pwm="Q6", q_en="Q7", d_fly="D11", d_esd="D12",
                r_gs="R34", r_drop="R35", r_enpd="R36", r_pwmg="R37", r_pwmpd="R38", r_pwmpu="R39",
                r_tpu="R40", r_tser="R41", c_tach="C34",
            ),
        ),
        (
            1,
            "4C. FAN 1 — AUXILIARY HEATER FAN (OPTIONAL, JP3: 1-2=24V, 2-3=12V)",
            154.94,
            dict(
                jp="JP3", j="J9", q_pfet="Q8", q_pwm="Q9", q_en="Q10", d_fly="D13", d_esd="D14",
                r_gs="R42", r_drop="R43", r_enpd="R44", r_pwmg="R45", r_pwmpd="R46", r_pwmpu="R47",
                r_tpu="R48", r_tser="R49", c_tach="C36",
            ),
        ),
    ]

    for fidx, title, y0, r in fans:
        s.box(17.78, y0, 401.32, y0 + 66.04)
        s.text(title, 22.86, y0 + 3.81, 1.8, True)

        # 3-pin Fan Voltage Select Jumper (Pin 1 = +24V_RAIL, Pin 2 = FANx_VBUS, Pin 3 = +12V_FAN)
        s.add_sym(r["jp"], "Connector_Generic:Conn_01x03", 53.34, y0 + 22.86, f"FAN{fidx}_VSEL_24V_12V",
                  footprint="Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",
                  lcsc="C2937625", mpn="PZ254V-11-03P", jlc_type="THT",
                  ref_offset=(5.08, -7.62), val_offset=(5.08, 7.62))
        jp1, jp2, jp3 = s.pin(r["jp"], "1"), s.pin(r["jp"], "2"), s.pin(r["jp"], "3")
        s.wire(jp1, (jp1[0] - 5.08, jp1[1]))
        s.wire((jp1[0] - 5.08, jp1[1]), (jp1[0] - 5.08, jp1[1] - 2.54))
        s.stub_glabel((jp1[0] - 5.08, jp1[1] - 2.54), -7.62, "+24V_RAIL", "input")
        s.stub_label(jp2, -12.7, f"FAN{fidx}_VBUS")
        s.wire(jp3, (jp3[0] - 5.08, jp3[1]))
        s.wire((jp3[0] - 5.08, jp3[1]), (jp3[0] - 5.08, jp3[1] + 2.54))
        s.stub_label((jp3[0] - 5.08, jp3[1] + 2.54), -7.62, "+12V_FAN")

        # High-side 12V/24V supply switch (HL2309 P-FET + 2N7002 driver; Vgs=-12V@24V, -6V@12V)
        pfet_x, pfet_y = 104.14, y0 + 22.86
        s.add_sym(r["q_pfet"], "Transistor_FET:AO3401A", pfet_x, pfet_y, "HL2309_60V",
                  footprint="Package_TO_SOT_SMD:SOT-23", rot=270,
                  lcsc="C28646263", mpn="HL2309", jlc_type="Preferred",
                  ref_offset=(0.0, 6.35), val_offset=(0.0, 8.89))
        s.add_sym(r["r_gs"], "Device:R", 86.36, y0 + 15.24, "10k",
                  footprint="Resistor_SMD:R_0603_1608Metric", rot=90,
                  lcsc="C25804", mpn="0603WAF1002T5E", jlc_type="Basic")
        s.add_sym(r["r_drop"], "Device:R", 104.14, y0 + 38.1, "10k",
                  footprint="Resistor_SMD:R_0603_1608Metric",
                  lcsc="C25804", mpn="0603WAF1002T5E", jlc_type="Basic")
        s.add_sym(r["q_en"], "Transistor_FET:2N7002", 101.6, y0 + 50.8, "2N7002",
                  footprint="Package_TO_SOT_SMD:SOT-23",
                  lcsc="C8545", mpn="2N7002", jlc_type="Basic")
        s.add_sym(r["r_enpd"], "Device:R", 76.2, y0 + 55.88, "100k",
                  footprint="Resistor_SMD:R_0603_1608Metric",
                  lcsc="C25803", mpn="0603WAF1003T5E", jlc_type="Basic")
        s.add_sym(r["d_fly"], "Device:D_Schottky", 132.08, y0 + 43.18, "SS14",
                  footprint="Diode_SMD:D_SMA", rot=270,
                  lcsc="C2480", mpn="SS14", jlc_type="Basic")

        # Wire high-side switch from FANx_VBUS
        p_s, p_d, p_g = s.pin(r["q_pfet"], "2"), s.pin(r["q_pfet"], "3"), s.pin(r["q_pfet"], "1")
        s.wire(p_s, (71.12, p_s[1]))
        s.label(f"FAN{fidx}_VBUS", (71.12, p_s[1]), rot=180)
        s.wire_ortho(s.pin(r["r_gs"], "1"), (78.74, p_s[1]), horiz_first=False)
        s.junc((78.74, p_s[1]))
        s.wire_ortho(s.pin(r["r_gs"], "2"), p_g, horiz_first=True)
        # Gate down to R_drop -> Q_en drain
        s.wire(p_g, (pfet_x + 12.7, p_g[1]))
        s.wire((pfet_x + 12.7, p_g[1]), (pfet_x + 12.7, y0 + 33.02))
        s.wire((pfet_x + 12.7, y0 + 33.02), (104.14, y0 + 33.02))
        s.wire((104.14, y0 + 33.02), s.pin(r["r_drop"], "1"))
        s.junc(p_g)
        s.wire(s.pin(r["r_drop"], "2"), s.pin(r["q_en"], "3"))
        s.stub_pwr(s.pin(r["q_en"], "2"), "GND", dy=5.08)

        qen_g = s.pin(r["q_en"], "1")
        s.wire(qen_g, (58.42, qen_g[1]))
        s.glabel(f"FAN_{fidx}_ENABLE", (58.42, qen_g[1]), shape="input", rot=180)
        s.wire(s.pin(r["r_enpd"], "1"), (76.2, qen_g[1]))
        s.junc((76.2, qen_g[1]))
        s.stub_pwr(s.pin(r["r_enpd"], "2"), "GND", dy=2.54)

        # Output FANx_VOUT (12V or 24V per JPx) + flyback diode D_fly
        s.wire(p_d, (147.32, p_d[1]))
        s.wire((132.08, p_d[1]), s.pin(r["d_fly"], "1"))
        s.junc((132.08, p_d[1]))
        s.stub_pwr(s.pin(r["d_fly"], "2"), "GND", dy=5.08)
        s.label(f"FAN{fidx}_VOUT", (147.32, p_d[1]), rot=0)

        # Inverting 25 kHz PWM driver (2N7002 open-drain + 10k pull-up to +5V; works for both 12V & 24V 4-wire fans)
        s.add_sym(r["r_pwmg"], "Device:R", 185.42, y0 + 43.18, "1k",
                  footprint="Resistor_SMD:R_0603_1608Metric", rot=90,
                  lcsc="C21190", mpn="0603WAF1001T5E", jlc_type="Basic")
        s.add_sym(r["r_pwmpd"], "Device:R", 198.12, y0 + 53.34, "100k",
                  footprint="Resistor_SMD:R_0603_1608Metric",
                  lcsc="C25803", mpn="0603WAF1003T5E", jlc_type="Basic")
        s.add_sym(r["q_pwm"], "Transistor_FET:2N7002", 215.9, y0 + 43.18, "2N7002",
                  footprint="Package_TO_SOT_SMD:SOT-23",
                  lcsc="C8545", mpn="2N7002", jlc_type="Basic")
        s.add_sym(r["r_pwmpu"], "Device:R", 218.44, y0 + 20.32, "10k",
                  footprint="Resistor_SMD:R_0603_1608Metric",
                  lcsc="C25804", mpn="0603WAF1002T5E", jlc_type="Basic")

        s.stub_glabel(s.pin(r["r_pwmg"], "1"), -12.7, f"FAN_{fidx}_PWM", "input")
        s.wire(s.pin(r["r_pwmg"], "2"), s.pin(r["q_pwm"], "1"))
        s.wire(s.pin(r["r_pwmpd"], "1"), (198.12, s.pin(r["q_pwm"], "1")[1]))
        s.junc((198.12, s.pin(r["q_pwm"], "1")[1]))
        s.stub_pwr(s.pin(r["r_pwmpd"], "2"), "GND", dy=2.54)
        s.stub_pwr(s.pin(r["q_pwm"], "2"), "GND", dy=5.08)

        qpwm_d = s.pin(r["q_pwm"], "3")
        s.wire(qpwm_d, s.pin(r["r_pwmpu"], "2"))
        s.stub_pwr(s.pin(r["r_pwmpu"], "1"), "+5V", dy=-2.54)
        pwm_out_y = round(y0 + 30.48, 2)
        s.junc((qpwm_d[0], pwm_out_y))
        s.stub_label((qpwm_d[0], pwm_out_y), 12.7, f"FAN{fidx}_PWM_5V")

        # Tachometer pull-up (10k to +3V3) + 1k series + 1nF filter + BAT54S clamp -> FAN_x_TACH
        s.add_sym(r["r_tpu"], "Device:R", 274.32, y0 + 20.32, "10k",
                  footprint="Resistor_SMD:R_0603_1608Metric",
                  lcsc="C25804", mpn="0603WAF1002T5E", jlc_type="Basic")
        s.add_sym(r["r_tser"], "Device:R", 292.1, y0 + 33.02, "1k",
                  footprint="Resistor_SMD:R_0603_1608Metric", rot=90,
                  lcsc="C21190", mpn="0603WAF1001T5E", jlc_type="Basic")
        s.add_sym(r["c_tach"], "Device:C", 304.8, y0 + 45.72, "1nF_50V",
                  footprint="Capacitor_SMD:C_0603_1608Metric",
                  lcsc="C1588", mpn="CL10B102KB8NNNC", jlc_type="Basic")
        s.add_sym(r["d_esd"], "Diode:BAT54S", 320.04, y0 + 33.02, "BAT54S",
                  footprint="Package_TO_SOT_SMD:SOT-23", rot=90,
                  lcsc="C37704", mpn="BAT54S", jlc_type="Basic")

        t_in = s.pin(r["r_tser"], "1")
        s.wire(t_in, (261.62, t_in[1]))
        s.label(f"FAN{fidx}_TACH_IN", (261.62, t_in[1]), rot=180)
        s.wire(s.pin(r["r_tpu"], "2"), (274.32, t_in[1]))
        s.junc((274.32, t_in[1]))
        s.stub_pwr(s.pin(r["r_tpu"], "1"), "+3V3", dy=-2.54)

        t_out = s.pin(r["r_tser"], "2")
        s.wire(t_out, (337.82, t_out[1]))
        s.wire((304.8, t_out[1]), s.pin(r["c_tach"], "1"))
        s.junc((304.8, t_out[1]))
        s.stub_pwr(s.pin(r["c_tach"], "2"), "GND", dy=5.08)
        s.junc(s.pin(r["d_esd"], "3"))
        s.stub_pwr(s.pin(r["d_esd"], "2"), "+3V3", dy=-5.08)
        s.stub_pwr(s.pin(r["d_esd"], "1"), "GND", dy=5.08)
        s.glabel(f"FAN_{fidx}_TACH", (337.82, t_out[1]), shape="output", rot=0)

        # 4-Pin Fan Header (1:GND, 2:FANx_VOUT [12V/24V], 3:TACH, 4:PWM)
        s.add_sym(r["j"], "Connector_Generic:Conn_01x04", 386.08, y0 + 33.02, f"FAN_{fidx}_4WIRE_12V_24V",
                  footprint="Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical",
                  lcsc="C144395", mpn="B4B-XH-A(LF)(SN)", jlc_type="THT",
                  ref_offset=(5.08, -6.35), val_offset=(5.08, 7.62))
        s.stub_pwr(s.pin(r["j"], "1"), "GND", dx=-7.62, dy=-5.08)
        s.stub_label(s.pin(r["j"], "2"), -12.7, f"FAN{fidx}_VOUT")
        s.stub_label(s.pin(r["j"], "3"), -12.7, f"FAN{fidx}_TACH_IN")
        s.stub_label(s.pin(r["j"], "4"), -12.7, f"FAN{fidx}_PWM_5V")

    # --- Section 4D: 24V -> 12.21V Fan Buck (TPS5430DDAR Basic, powered from +24V_RAIL post-shunt) ---
    s.box(17.78, 226.06, 401.32, 284.48)
    s.text("4D. 12V FAN BUCK: +24V_RAIL (POST-SHUNT) -> +12V_FAN (12.21V, 3A MAX, TPS5430DDAR BASIC)", 22.86, 229.87, 1.8, True)
    s.text("Powered downstream of Q1/Q11 & R15 shunt so boot self-test & ~D_FAULT cut 12V fans too. Vout = 1.221*(1+27k/3k) = 12.21V.",
           292.1, 241.3, 1.3)

    s.add_sym("C37", "Device:C", 71.12, 261.62, "10uF_50V_X7R",
              footprint="Capacitor_SMD:C_1206_3216Metric",
              lcsc="C13585", mpn="CL31B106KBHNNNE", jlc_type="Basic")
    s.add_sym("C38", "Device:C", 88.9, 261.62, "100nF_50V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")
    s.add_sym("U9", "Regulator_Switching:TPS5430DDA", 132.08, 254.0, "TPS5430DDAR",
              footprint="Package_SO:SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.3mm",
              lcsc="C9864", mpn="TPS5430DDAR", jlc_type="Basic",
              ref_offset=(0.0, -12.7), val_offset=(0.0, 15.24))
    s.add_sym("C39", "Device:C", 154.94, 243.84, "100nF_50V",
              footprint="Capacitor_SMD:C_0603_1608Metric", rot=90,
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")
    s.add_sym("D16", "Device:D_Schottky", 160.02, 264.16, "SS34",
              footprint="Diode_SMD:D_SMA", rot=270,
              lcsc="C8678", mpn="SS34", jlc_type="Basic")
    s.add_sym("L2", "Device:L", 177.8, 254.0, "15uH_2.05A",
              footprint="Inductor_SMD:L_Changjiang_FNR5040S", rot=90,
              lcsc="C167969", mpn="FNR5040S150MT", jlc_type="Extended")
    s.add_sym("C40", "Device:C", 203.2, 266.7, "10uF_50V_X7R",
              footprint="Capacitor_SMD:C_1206_3216Metric",
              lcsc="C13585", mpn="CL31B106KBHNNNE", jlc_type="Basic")
    s.add_sym("C41", "Device:C", 220.98, 266.7, "10uF_50V_X7R",
              footprint="Capacitor_SMD:C_1206_3216Metric",
              lcsc="C13585", mpn="CL31B106KBHNNNE", jlc_type="Basic")
    s.add_sym("C42", "Device:C", 238.76, 266.7, "100nF_50V",
              footprint="Capacitor_SMD:C_0603_1608Metric",
              lcsc="C14663", mpn="CC0603KRX7R9BB104", jlc_type="Basic")
    s.add_sym("R50", "Device:R", 261.62, 261.62, "27k_1%",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C22967", mpn="0603WAF2702T5E", jlc_type="Basic")
    s.add_sym("R51", "Device:R", 261.62, 274.32, "3.0k_1%",
              footprint="Resistor_SMD:R_0603_1608Metric",
              lcsc="C22978", mpn="0603WAF3001T5E", jlc_type="Basic")

    u9_vin = s.pin("U9", "7")
    s.wire((45.72, u9_vin[1]), u9_vin)
    s.glabel("+24V_RAIL", (45.72, u9_vin[1]), shape="input", rot=180)
    s.pwr("PWR_FLAG", 55.88, u9_vin[1])
    s.junc((55.88, u9_vin[1]))
    for ref in ("C37", "C38"):
        p1, p2 = s.pin(ref, "1"), s.pin(ref, "2")
        s.wire((p1[0], u9_vin[1]), p1)
        s.junc((p1[0], u9_vin[1]))
        s.stub_pwr(p2, "GND", dy=5.08)

    s.nc(s.pin("U9", "2"))
    s.nc(s.pin("U9", "3"))
    s.nc(s.pin("U9", "5"))
    s.stub_pwr(s.pin("U9", "6"), "GND", dy=7.62)
    s.stub_pwr(s.pin("U9", "9"), "GND", dy=7.62)

    u9_cb = s.pin("U9", "1")
    u9_sw = s.pin("U9", "8")
    u9_fb = s.pin("U9", "4")
    c39_1, c39_2 = s.pin("C39", "1"), s.pin("C39", "2")
    l2_1, l2_2 = s.pin("L2", "1"), s.pin("L2", "2")
    s.wire_ortho(u9_cb, c39_1, horiz_first=False)
    s.wire(u9_sw, l2_1)
    s.wire_ortho(c39_2, (c39_2[0], u9_sw[1]), horiz_first=False)
    s.junc((c39_2[0], u9_sw[1]))
    s.wire((s.pin("D16", "1")[0], u9_sw[1]), s.pin("D16", "1"))
    s.junc((s.pin("D16", "1")[0], u9_sw[1]))
    s.stub_pwr(s.pin("D16", "2"), "GND", dy=5.08)

    rail12_y = l2_2[1]
    s.wire(l2_2, (284.48, rail12_y))
    s.label("+12V_FAN", (284.48, rail12_y), rot=0)
    for ref in ("C40", "C41", "C42"):
        p1, p2 = s.pin(ref, "1"), s.pin(ref, "2")
        s.wire((p1[0], rail12_y), p1)
        s.junc((p1[0], rail12_y))
        s.stub_pwr(p2, "GND", dy=5.08)

    r50_1, r50_2 = s.pin("R50", "1"), s.pin("R50", "2")
    r51_1, r51_2 = s.pin("R51", "1"), s.pin("R51", "2")
    s.wire((r50_1[0], rail12_y), r50_1)
    s.junc((r50_1[0], rail12_y))
    s.wire(r50_2, r51_1)
    s.stub_pwr(r51_2, "GND", dy=2.54)
    fb12_mid = (r50_2[0], round((r50_2[1] + r51_1[1]) / 2, 2))
    s.junc(fb12_mid)
    s.label("FAN12_FB", fb12_mid, rot=0)
    s.stub_label(u9_fb, 7.62, "FAN12_FB")

    return s.render()


def main() -> None:
    outputs = {
        "xlp-active-heater.kicad_sch": build_root(),
        "power_rs485.kicad_sch": build_power_rs485(),
        "mcu_stm32g070.kicad_sch": build_mcu(),
        "heater_power_safety.kicad_sch": build_heater_power_safety(),
        "sensors_fans.kicad_sch": build_sensors_fans(),
    }
    for fname, content in outputs.items():
        p = HERE / fname
        p.write_text(content, encoding="utf-8", newline="\n")
        print(f"Wrote {p.name} ({len(content):,} bytes)")


if __name__ == "__main__":
    main()
