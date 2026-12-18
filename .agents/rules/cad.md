# Parametric CAD Rules (build123d)

## Stack & Conventions
- Use `build123d` Builder mode (`with BuildPart()`, `with BuildSketch()`, `with BuildLine()`) exclusively. Never mix `cadquery` methods (`.workplane()`, `.faces(">Z")`).
- All units are millimeters (`MM = 1` default). Define user-tunable dimensions, tolerances, bolt pitches, and angles as typed constants at the top of each file.
- Always run Python with `-X utf8` on Windows (and pass `encoding="utf-8"` when writing files from scripts) so UTF-8 symbols (`°`, `Ø`, `±`) never break cp1252.

## Thermal & Enclosure Safety Rules (Active Chamber Heater)
- **High-Temp Materials Only:** Any printed duct, shroud, or mounting bracket near the PTC heater (outlet air up to 76 °C, ribs up to 90 °C) must be designed for **PA-CF / PC-CF / PPS-CF / ASA** (never PLA or PETG).
- **Air Gap / Thermal Isolation:** Maintain an explicit air gap or ceramic/silicone standoff between the aluminum PTC fins and printed housing walls.
- **Sensor Placement:** Provide dedicated mounting features for both heater NTCs (one directly sensing the aluminum ribs, one in the outlet airstream) and route the chamber NTC away from the direct outlet plume.

## Geometry & Topology Selectors
- **Planes & Positioning:** Use `Plane.XY`, `Plane.XZ`, `Plane.YZ`, `plane.offset(d)`, and `Pos(x, y, z) * Rot(rx, ry, rz)`.
- **Selectors:** Filter and sort topology via `.faces()`, `.edges()`, `.vertices()` chained with `.filter_by(Axis.Z)`, `.sort_by(Axis.Z)`, or `.group_by(Axis.Z)[-1]`.
- **Placing solids/sketches in Builder mode:** Always wrap placed primitives in `with Locations(Pos(...) * Rot(...)):` inside `BuildPart()` and `BuildSketch()`. Check every built part's bounding box against its intended extents.
- **No fillets ending on mating faces:** Select edges to fillet by position, not along a whole axis, and keep radii `<= wall_thickness * 0.45`.
- **No coincident boolean faces before hollowing:** Cut overlapping shells at least `0.3 mm` inside each other's walls before unioning/subtracting.

## Output, Rendering & Verification Pipeline
- Every part script owns one STEP and one STL next to the script plus one multi-view PNG in `renders/`.
- Always use PNG renders (`renders/*.png`), never SVGs. Visually inspect every updated PNG before finishing.
- Every fit/clearance claim in docs must come from scripted boolean / `BRepExtrema` verification on the real solids.
