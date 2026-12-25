#!/usr/bin/env python3
"""Arrange exported helmet-liner STLs onto 2 Ender-3 S1 Pro plates and slice to G-code via PrusaSlicer CLI."""

from __future__ import annotations

import math
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPORTS = ROOT / "exports"
CONFIG = ROOT / "scripts" / "ender3-s1-pro-pla.ini"

# Official Creality Ender-3 S1 Pro printable area (PrusaSlicer Creality.ini)
BED_X_MIN, BED_X_MAX = 5.0, 215.0
BED_Y_MIN, BED_Y_MAX = 0.0, 220.0
BED_CX, BED_CY = 110.0, 110.0


def read_binary_stl(path: Path) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    data = path.read_bytes()
    tri_count = struct.unpack_from("<I", data, 80)[0]
    tris = []
    offset = 84
    for _ in range(tri_count):
        vals = struct.unpack_from("<12fH", data, offset)
        offset += 50
        v0 = (vals[3], vals[4], vals[5])
        v1 = (vals[6], vals[7], vals[8])
        v2 = (vals[9], vals[10], vals[11])
        tris.append((v0, v1, v2))
    return tris


def bbox_of(tris) -> tuple[float, float, float, float, float, float]:
    xs = [v[0] for t in tris for v in t]
    ys = [v[1] for t in tris for v in t]
    zs = [v[2] for t in tris for v in t]
    return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


def transform_tris(tris, rot_deg: float, target_cx: float, target_cy: float):
    """Rotate about Z around mesh XY center, drop bottom to Z=0, and place XY center at (target_cx, target_cy)."""
    xmin, xmax, ymin, ymax, zmin, _ = bbox_of(tris)
    cx = 0.5 * (xmin + xmax)
    cy = 0.5 * (ymin + ymax)
    rad = math.radians(rot_deg)
    c, s = math.cos(rad), math.sin(rad)

    rotated = []
    for t in tris:
        nt = []
        for x, y, z in t:
            dx, dy = x - cx, y - cy
            rx = dx * c - dy * s
            ry = dx * s + dy * c
            nt.append((rx, ry, z - zmin))
        rotated.append((nt[0], nt[1], nt[2]))

    rxmin, rxmax, rymin, rymax, _, _ = bbox_of(rotated)
    rcx = 0.5 * (rxmin + rxmax)
    rcy = 0.5 * (rymin + rymax)
    dx_shift = target_cx - rcx
    dy_shift = target_cy - rcy

    placed = []
    for t in rotated:
        placed.append(tuple((x + dx_shift, y + dy_shift, z) for (x, y, z) in t))
    return placed


def write_binary_stl(path: Path, tris) -> None:
    buf = bytearray(84 + 50 * len(tris))
    buf[:80] = b"Parametric Helmet Liner Plate Layout (Ender-3 S1 Pro)".ljust(80, b" ")
    struct.pack_into("<I", buf, 80, len(tris))
    offset = 84
    for v0, v1, v2 in tris:
        ux, uy, uz = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
        vx, vy, vz = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        nlen = math.hypot(nx, ny, nz)
        if nlen > 1e-12:
            nx, ny, nz = nx / nlen, ny / nlen, nz / nlen
        else:
            nx, ny, nz = 0.0, 0.0, 0.0
        struct.pack_into(
            "<12fH",
            buf,
            offset,
            nx, ny, nz,
            v0[0], v0[1], v0[2],
            v1[0], v1[1], v1[2],
            v2[0], v2[1], v2[2],
            0,
        )
        offset += 50
    path.write_bytes(buf)


def build_plate(name: str, placements: list[tuple[str, Path, float, float, float]], check_overlap: bool = True) -> Path:
    all_tris = []
    boxes: list[tuple[str, tuple[float, float, float, float, float, float]]] = []
    print(f"\n=== Building {name} ===")
    for label, stl_path, rot_deg, cx, cy in placements:
        tris = transform_tris(read_binary_stl(stl_path), rot_deg, cx, cy)
        bb = bbox_of(tris)
        print(
            f"  {label:16s}: X=[{bb[0]:6.2f}, {bb[1]:6.2f}]  Y=[{bb[2]:6.2f}, {bb[3]:6.2f}]  Z=[{bb[4]:5.2f}, {bb[5]:5.2f}]"
        )
        if bb[0] < BED_X_MIN + 1.0 or bb[1] > BED_X_MAX - 1.0 or bb[2] < BED_Y_MIN + 1.0 or bb[3] > BED_Y_MAX - 1.0:
            raise SystemExit(f"ERROR: {label} exceeds Ender-3 S1 Pro safe bed bounds!")
        boxes.append((label, bb))
        all_tris.extend(tris)

    if check_overlap:
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                n1, b1 = boxes[i]
                n2, b2 = boxes[j]
                if "Headband" in (n1, n2):
                    continue  # parts intentionally nested inside hollow headband ellipse
                ox = min(b1[1], b2[1]) - max(b1[0], b2[0])
                oy = min(b1[3], b2[3]) - max(b1[2], b2[2])
                if ox > -2.0 and oy > -2.0:
                    raise SystemExit(f"ERROR: {n1} and {n2} too close / overlapping (ox={ox:.2f}, oy={oy:.2f})!")

    out_stl = EXPORTS / f"{name}.stl"
    write_binary_stl(out_stl, all_tris)
    return out_stl


def find_prusaslicer() -> str:
    candidates = [
        shutil.which("prusa-slicer") or "",
        str(Path.home() / ".local" / "bin" / "prusa-slicer"),
    ]
    for c in candidates:
        if c and os.path.exists(c):
            return c
    raise SystemExit("ERROR: prusa-slicer not found!")


def verify_gcode(gcode_path: Path) -> None:
    txt = gcode_path.read_text(errors="replace")
    xs, ys, zs = [], [], []
    has_g28 = False
    has_m420 = False
    has_m109 = False
    has_m190 = False
    est_time = "unknown"
    fil_g = "unknown"
    fil_m = "unknown"

    in_print = False
    for line in txt.splitlines():
        s = line.strip()
        if s.startswith("G28"):
            has_g28 = True
        elif s.startswith("M420 S1"):
            has_m420 = True
        elif s.startswith("M109 "):
            has_m109 = True
        elif s.startswith("M190 "):
            has_m190 = True
        elif s.startswith("; estimated printing time (normal mode)"):
            est_time = s.split("=", 1)[-1].strip()
        elif s.startswith("; total filament used [g]"):
            fil_g = s.split("=", 1)[-1].strip()
        elif s.startswith("; filament used [mm]"):
            fil_m = f"{float(s.split('=', 1)[-1].strip()) / 1000.0:.2f} m"
        elif s.startswith(";AFTER_LAYER_CHANGE") or s.startswith(";LAYER_CHANGE"):
            in_print = True
        elif s.startswith("; filament used") or s.startswith("M140 S0"):
            in_print = False
        if in_print and (s.startswith("G1 ") or s.startswith("G0 ")):
            mx = re.search(r"\bX([-0-9.]+)", s)
            my = re.search(r"\bY([-0-9.]+)", s)
            mz = re.search(r"\bZ([-0-9.]+)", s)
            if mx:
                xs.append(float(mx.group(1)))
            if my:
                ys.append(float(my.group(1)))
            if mz:
                zs.append(float(mz.group(1)))

    print(f"  Verified {gcode_path.name}:")
    print(f"    Size: {gcode_path.stat().st_size / 1024:.0f} KB | Time: {est_time} | Filament: {fil_g} g ({fil_m})")
    print(f"    Move bounds: X=[{min(xs):.2f}, {max(xs):.2f}]  Y=[{min(ys):.2f}, {max(ys):.2f}]  Z=[{min(zs):.2f}, {max(zs):.2f}]")
    print(f"    Start checks: G28={has_g28}, M420_S1={has_m420}, M109={has_m109}, M190={has_m190}")
    if min(xs) < 0 or max(xs) > 220 or min(ys) < 0 or max(ys) > 220:
        raise SystemExit(f"ERROR: G-code move outside 220x220 bed in {gcode_path.name}!")
    if not (has_g28 and has_m420 and has_m109 and has_m190):
        raise SystemExit(f"ERROR: Missing required start G-code command in {gcode_path.name}!")


def slice_stl(slicer: str, stl_path: Path, out_gcode: Path) -> None:
    cmd = [
        slicer,
        "--export-gcode",
        "--load", str(CONFIG),
        "--dont-arrange",
        "--output", str(out_gcode),
        str(stl_path),
    ]
    print(f"  Running PrusaSlicer -> {out_gcode.name} ...")
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stdout)
        print(res.stderr)
        raise SystemExit(f"PrusaSlicer failed with exit code {res.returncode}")
    verify_gcode(out_gcode)


def main() -> None:
    slicer = find_prusaslicer()

    # Plate 1: 1x Headband + 4x SpacerArm neatly nested inside the hollow Headband ellipse
    # Headband inner ellipse centered at (110, 110) has semi-axes X=77.1 mm, Y=95.3 mm.
    # Each SpacerArm rotated -45 deg (so radial axis is horizontal) is ~47.4 x 40.9 mm.
    plate1_stl = build_plate(
        "_tmp_plate1",
        [
            ("Headband", EXPORTS / "headband.stl", 0.0, 110.0, 110.0),
            ("SpacerArm_1", EXPORTS / "spacer-arm.stl", -45.0, 81.0, 84.0),
            ("SpacerArm_2", EXPORTS / "spacer-arm.stl", 135.0, 139.0, 84.0),
            ("SpacerArm_3", EXPORTS / "spacer-arm.stl", -45.0, 81.0, 136.0),
            ("SpacerArm_4", EXPORTS / "spacer-arm.stl", 135.0, 139.0, 136.0),
        ],
    )

    # Plate 2: 1x CrownHub + 1x CrownHubCap + 4x CrownStrap
    plate2_stl = build_plate(
        "_tmp_plate2",
        [
            ("CrownStrap_1", EXPORTS / "crown-strap.stl", 0.0, 110.0, 52.0),
            ("CrownStrap_2", EXPORTS / "crown-strap.stl", 0.0, 110.0, 72.0),
            ("CrownStrap_3", EXPORTS / "crown-strap.stl", 0.0, 110.0, 92.0),
            ("CrownStrap_4", EXPORTS / "crown-strap.stl", 0.0, 110.0, 112.0),
            ("CrownHub", EXPORTS / "crown-hub.stl", 0.0, 82.0, 154.0),
            ("CrownHubCap", EXPORTS / "crown-hub-cap.stl", 0.0, 138.0, 154.0),
        ],
    )

    try:
        slice_stl(slicer, plate1_stl, EXPORTS / "ender3s1pro_plate1_headband_4x_arms.gcode")
        slice_stl(slicer, plate2_stl, EXPORTS / "ender3s1pro_plate2_crown_4x_straps.gcode")
    finally:
        plate1_stl.unlink(missing_ok=True)
        plate2_stl.unlink(missing_ok=True)

    print("\nALL G-CODE FILES GENERATED AND VERIFIED!")


if __name__ == "__main__":
    main()
