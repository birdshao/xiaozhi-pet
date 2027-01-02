#!/usr/bin/env python3
"""Tuantuan 5.65" E-Ink (ED057TC2 + EL057TD1) + Waveshare ESP32-S3-AUDIO-Board
Product-Grade V2 4-piece 100% support-free handheld story machine enclosure.

Key V2 upgrades:
  1. Pillowed 5-station ergonomic shell + upright flat bottom + grip grooves + concealed lanyard loop
  2. Support-free sealed Ø40 mm acoustic chamber moved onto mid_tray with 45° self-supporting dome,
     labyrinth tongue-and-groove seal, and 4 anti-resonance ribs (original Waveshare Ø40.0 x 20.5 mm speaker)
  3. Dual-path microphones (rear arrays + bottom/forward pickup duct)
  4. 7x WS2812 RGB 0.60 mm dust-proof thin-wall diffuser wells (R=22.00 mm official coords)
  5. 4x side-load embedded DIN 934 M3 hex nut traps (tool-free, no heat-set iron needed)
  6. 4th printed part: captive power_slider with anti-drop flange & U-fork actuator
  7. CHG charging LED pinhole + single precision RESET pinhole with guide rib & outer cone chamfer
  8. Internal Dupont cable keeper posts, battery anti-slip strips, wire tie ear & screen locating nibs
  9. Crisp 0.60 mm cat face / blush / inner-ear / rear-paw engravings ready for single or multi-color slicing

Official CAD reference (readonly verification):
  ESP32-S3-AUDIO-Board.stp / .dxf / .pdf (https://docs.waveshare.net/ESP32-S3-AUDIO-Board/Resources-And-Documents/)
  Transform (+90° CCW about Z):
    x_enc = PCB_CX - y_stp,  y_enc = PCB_CY + x_stp,  z_enc = Z_PCB_BOT + (z_stp + 8.80)

Requires: cadquery, OCP, trimesh, shapely, numpy, networkx, lxml.
"""
from __future__ import annotations

import math
import tempfile
from pathlib import Path

import cadquery as cq
from cadquery import Vector
import trimesh
from shapely.geometry import LineString

from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Builder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.GProp import GProp_GProps
from OCP.Interface import Interface_Static
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.StlAPI import StlAPI_Writer
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS_Compound

OUT_DIR = Path(__file__).resolve().parent / "output"
OUT_DIR.mkdir(parents=True, exist_ok=True)
PREFIX = "Tuantuan_565_audio"

# ==============================================================================
# Parametric mechanical constants (mm)
# ==============================================================================
Z_BACK_OUT = 0.0
Z_WALL_BACK = 2.4
Z_PCB_BOT = 10.2          # 7.8 mm standoffs clear 5.80 mm rear BAT/SPK MX1.25 headers by 2.0 mm
Z_PCB_TOP = 11.4          # Official STEP PCB thickness = 1.20 mm
Z_SPLIT = 14.8            # Clears tallest PCB top component under mid_tray (2.01 mm) by 1.39 mm
Z_LIP_TOP = 17.0
Z_MID_BOT = 14.8
Z_MID_TOP = 16.8
Z_MID_RIM_TOP = 20.3
Z_FRONT_OUT = 35.5

# Screen: ED057TC2 + EL057TD1 touch glass
SCREEN_W = 125.4
SCREEN_H = 99.5
SCREEN_T = 2.30
SCREEN_CY = 4.25
SCREEN_POCKET_W = 126.4
SCREEN_POCKET_H = 100.5
Z_SCREEN_FLOOR = 30.40
Z_SCREEN_TOP = 33.00      # 2.6 mm pocket; glass rests Z=30.55..32.85, foam Z=29.40..30.40

# Active display area (top border 4.60 mm, bottom chin 9.11 mm)
AA_W = 114.9
AA_H = 85.8
AA_CY = (SCREEN_CY + SCREEN_H / 2.0) - 4.60 - AA_H / 2.0  # +6.50 mm
APERTURE_W = 115.6
APERTURE_H = 86.5

# Battery: 12 x 60 x 100 mm LiPo pouch (horizontal)
BAT_W = 100.0
BAT_H = 60.0
BAT_T = 12.0
BAT_CX = 0.0
BAT_CY = 23.5             # spans y = [-6.5, +53.5], clears 2x9 header (y <= -9.57)
BAT_BAY_W = 102.0
BAT_BAY_H = 61.2          # y = [-7.1, +54.1]
Z_BAT_BOT = Z_MID_TOP + 0.1  # 16.9 mm -> top 28.9 mm (0.5 mm under foam)

# Corner M3 screws with side-load embedded DIN 934 hex nut traps (no heat-set iron needed)
SCREWS_TOP = [(-59.5, 46.0), (59.5, 46.0)]
SCREWS_BOT = [(-59.5, -46.5), (59.5, -46.5)]
SCREWS = SCREWS_TOP + SCREWS_BOT
SCREW_POST_R = 4.80       # generous meat around M3 hex nut trap
BACK_BOSS_R = 4.55        # clears Ø43.3 sealed speaker chamber (gap 0.30 mm)
SCREW_PASS_R = 1.70       # Ø3.4 mm through hole
SCREW_CBORE_R = 3.00      # Ø6.0 mm counterbore in back outer wall
SCREW_CBORE_Z = 3.20
NUT_AF = 5.85             # DIN 934 M3 nut across-flats 5.50 + 0.35 clearance
NUT_H = 2.80              # DIN 934 M3 nut thickness 2.40 + 0.40 clearance
NUT_Z0 = 20.60            # Z = 20.6 .. 23.4

# Waveshare ESP32-S3-AUDIO-Board (Ø58 mm circular PCB, rotated +90° CCW from official STEP)
PCB_CX = 34.0
PCB_CY = -21.0
PCB_R = 29.0
PCB_MOUNTS = [
    (34.00, -44.75),
    (48.00,  -1.82),
    (20.00,  -1.82),
]
RGB_HOLES = [
    (34.00,   1.00),
    (16.81,  -7.27),
    (12.55, -25.87),
    (24.42, -40.81),
    (43.51, -40.84),
    (55.44, -25.95),
    (51.24,  -7.33),
]
MIC_PORTS = [
    (13.49,  -3.80),
    (13.45, -38.28),
]
CHG_LED_Y = -11.65
CHG_LED_Z = 11.80
SWITCH_CY = -4.80
SWITCH_CZ = 12.40
DUPONT_CX = 14.00
DUPONT_CY = -21.00
DUPONT_W = 13.00
DUPONT_H = 22.86
DUPONT_Z0 = Z_PCB_TOP
DUPONT_DZ = 17.5          # up to Z = 28.9 mm (< 29.4 mm screen foam bottom)

# Waveshare original Ø40.0 x 20.5 mm speaker (sealed chamber with labyrinth lip + 45° dome on mid_tray)
SPK_CX = -38.6
SPK_CY = -30.2
SPK_R_IN = 20.20          # Ø40.40 mm inner bore (+0.2 mm radial clearance)
SPK_R_OUT = 21.65         # Ø43.30 mm outer wall (1.45 mm thick)
SPK_OPEN_R = 17.50        # Ø35.0 mm diaphragm grille zone (2.70 mm sealing shelf)
SPK_Z0 = Z_WALL_BACK + 0.20  # 2.60 mm (EVA gasket reserve) -> magnet top 23.10 mm
SPK_TOTAL_H = 20.50

# Blue H-L23-ABC adapter (20 x 23 mm, Dupont wires)
HL23_CX = -5.2
HL23_CY = -26.0
HL23_W = 20.0
HL23_H = 23.0
HL23_T = 12.0
HL23_PAD_TOP = Z_WALL_BACK + 2.0  # 4.4 mm
HL23_Z0 = HL23_PAD_TOP + 0.1      # 4.5 mm -> top 16.5 mm

# Integrated cat-ear outer silhouette with FLAT bottom center [-34, +34] for upright desk standing
HALF = [
    (0.0, -60.0),
    (34.0, -60.0),
    (48.0, -58.6),
    (59.0, -55.8),
    (66.5, -51.5),
    (70.5, -45.5),
    (72.2, -35.0),
    (72.5, -20.0),
    (71.0, 0.0),
    (71.8, 20.0),
    (72.6, 36.0),
    (71.0, 48.0),
    (67.2, 56.2),
    (62.2, 59.8),
    (58.8, 63.0),
    (55.2, 70.0),
    (50.8, 74.6),
    (46.8, 74.8),
    (42.2, 69.8),
    (36.0, 62.6),
    (26.5, 60.6),
    (0.0, 60.2),
]
OUT = HALF + [(-x, y) for x, y in HALF[-2:0:-1]]


def outer_x_at_y(y: float) -> float:
    """Linearly interpolate right outer silhouette X at given Y in side region [-45, +48]."""
    pts = [p for p in HALF if -46.0 <= p[1] <= 50.0]
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        if y0 <= y <= y1:
            t = (y - y0) / (y1 - y0) if abs(y1 - y0) > 1e-9 else 0.0
            return x0 + t * (x1 - x0)
    return 71.5


# ==============================================================================
# Low-level OCP / CadQuery helpers
# ==============================================================================
def raw(x):
    return x.wrapped if hasattr(x, "wrapped") else x


def count_solids(s) -> int:
    e = TopExp_Explorer(raw(s), TopAbs_SOLID)
    n = 0
    while e.More():
        n += 1
        e.Next()
    return n


def volume_mm3(s) -> float:
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(raw(s), p)
    return float(p.Mass())


def bbox(s) -> tuple[float, ...]:
    b = Bnd_Box()
    BRepBndLib.Add_s(raw(s), b)
    return tuple(round(v, 2) for v in b.Get())


def comp(ss):
    b = BRep_Builder()
    c = TopoDS_Compound()
    b.MakeCompound(c)
    for s in ss:
        b.Add(c, raw(s))
    return c


def op(cls, a, b, name: str, check_single: bool = True):
    r = cls(raw(a), raw(b))
    r.SetFuzzyValue(1.0e-5)
    r.Build()
    if not r.IsDone():
        raise RuntimeError(f"{name}: BUILD FAILED")
    s = r.Shape()
    ok = BRepCheck_Analyzer(s).IsValid()
    n = count_solids(s)
    if not ok or (check_single and n != 1):
        raise RuntimeError(f"{name}: INVALID (valid={ok}, solids={n}, vol={volume_mm3(s):.2f})")
    return s


def common_volume(a, b, fuzzy: float = 1.0e-5) -> float:
    r = BRepAlgoAPI_Common(raw(a), raw(b))
    r.SetFuzzyValue(fuzzy)
    r.Build()
    if not r.IsDone():
        raise RuntimeError("BRepAlgoAPI_Common failed")
    s = r.Shape()
    if count_solids(s) == 0:
        return 0.0
    return max(0.0, volume_mm3(s))


def rrect(cx: float, cy: float, w: float, h: float, r: float, z0: float, dz: float):
    rr = min(r, min(w, h) * 0.49)
    return (
        cq.Workplane("XY")
        .center(cx, cy)
        .rect(w, h)
        .extrude(dz)
        .edges("|Z")
        .fillet(rr)
        .translate((0, 0, z0))
        .val()
    )


def box_xyz(x0: float, y0: float, z0: float, dx: float, dy: float, dz: float):
    return cq.Solid.makeBox(dx, dy, dz, Vector(x0, y0, z0))


def box_cxy(cx: float, cy: float, w: float, h: float, z0: float, dz: float):
    return box_xyz(cx - w / 2.0, cy - h / 2.0, z0, w, h, dz)


def cyl(x: float, y: float, r: float, z0: float, dz: float):
    return cq.Solid.makeCylinder(r, dz, Vector(x, y, z0))


def ring(cx: float, cy: float, r_in: float, r_out: float, z0: float, dz: float):
    return op(
        BRepAlgoAPI_Cut,
        cyl(cx, cy, r_out, z0, dz),
        cyl(cx, cy, r_in, z0 - 0.1, dz + 0.2),
        "ring",
    )


def slot(x: float, y: float, L: float, W: float, angle: float, z0: float, dz: float):
    return (
        cq.Workplane("XY")
        .center(x, y)
        .slot2D(L, W, angle=angle)
        .extrude(dz)
        .translate((0, 0, z0))
        .val()
    )


def polyline_cut(points, width: float, z0: float, dz: float):
    geo = LineString(points).buffer(width / 2.0, resolution=8, cap_style=1, join_style=1)
    return (
        cq.Workplane("XY")
        .polyline(list(geo.exterior.coords)[:-1])
        .close()
        .extrude(dz)
        .translate((0, 0, z0))
        .val()
    )


def silhouette_wire(z: float, sx: float, sy: float, ear_factor: float = 1.0):
    pts = []
    for rx, ry in OUT:
        y = 60.2 + (ry - 60.2) * ear_factor if ry > 60.2 else ry
        pts.append((rx * sx, y * sy))
    new = []
    n = len(pts)
    for i in range(n):
        p = pts[i]
        q = pts[(i + 1) % n]
        new.append((0.75 * p[0] + 0.25 * q[0], 0.75 * p[1] + 0.25 * q[1]))
        new.append((0.25 * p[0] + 0.75 * q[0], 0.25 * p[1] + 0.75 * q[1]))
    return cq.Wire.makePolygon([Vector(x, y, z) for x, y in new], close=True)


def smooth_loft(stations, label: str):
    body = cq.Solid.makeLoft([silhouette_wire(*st) for st in stations], ruled=True)
    if not body.isValid():
        raise RuntimeError(f"Invalid loft: {label}")
    return body


def rrect_hollow(cx, cy, ow, oh, orad, iw, ih, irad, z0, dz):
    return op(
        BRepAlgoAPI_Cut,
        rrect(cx, cy, ow, oh, orad, z0, dz),
        rrect(cx, cy, iw, ih, irad, z0 - 0.1, dz + 0.2),
        "rrect_hollow",
    )


# ==============================================================================
# Build Back Shell (Z = 0.0 .. 14.8 mm, locating lip to 17.0 mm, labyrinth male spigot to 15.6 mm)
# ==============================================================================
def build_back():
    print("\n--- Building BACK shell (V2) ---", flush=True)
    back_stations = [
        (0.0, 0.958, 0.958, 0.95),
        (1.6, 0.980, 0.980, 0.98),
        (4.2, 0.996, 0.996, 0.99),
        (Z_SPLIT, 1.000, 1.000, 1.00),
    ]
    back = smooth_loft(back_stations, "back_outer")

    back_cavity_outer = rrect(0.0, 0.0, 134.8, 114.0, 15.0, Z_WALL_BACK, Z_SPLIT - Z_WALL_BACK + 0.5)
    back = op(BRepAlgoAPI_Cut, back, back_cavity_outer, "back main cavity")

    # 4 corner M3 reinforcing bosses (R=4.55 clears Ø43.3 sealed speaker chamber)
    bosses = []
    for x, y in SCREWS:
        b = cyl(x, y, BACK_BOSS_R, Z_WALL_BACK - 0.1, Z_SPLIT - Z_WALL_BACK + 0.1)
        sx = -66.5 if x < 0 else 66.5
        rib_x = box_cxy((x + sx) / 2.0, y, abs(sx - x) + 4.0, 5.0, Z_WALL_BACK - 0.1, Z_SPLIT - Z_WALL_BACK + 0.1)
        bosses.append(op(BRepAlgoAPI_Fuse, b, rib_x, "back screw boss"))
    back = op(BRepAlgoAPI_Fuse, back, comp(bosses), "attach back screw bosses")

    # Locating lip anchored radially via 1.4 mm flange (full continuous bottom edge restored!)
    lip_flange = rrect_hollow(0.0, 0.0, 136.0, 115.2, 15.5, 130.8, 110.0, 13.0, Z_SPLIT - 1.4, 1.4)
    lip_upper = rrect_hollow(0.0, 0.0, 134.4, 113.6, 14.8, 130.8, 110.0, 13.0, Z_SPLIT - 0.2, Z_LIP_TOP - Z_SPLIT + 0.2)
    lip = op(BRepAlgoAPI_Fuse, lip_flange, lip_upper, "locating lip with anchor flange")
    notches = [
        *[cyl(x, y, 6.2, Z_SPLIT - 1.6, 4.4) for x, y in SCREWS],
        *[box_xyz(x - 10.0 if x < 0 else x - 2.0, y - 5.2, Z_SPLIT - 1.6, 12.0, 10.4, 4.4) for x, y in SCREWS],
        box_xyz(60.0, -29.5, Z_SPLIT - 1.6, 15.0, 31.5, 4.4),   # right switch + Type-C zone only
        box_xyz(-72.0, 6.0, Z_SPLIT - 1.6, 18.0, 12.0, 4.4),    # mid_tray left wing notch
        box_xyz(54.0, 6.0, Z_SPLIT - 1.6, 18.0, 12.0, 4.4),     # mid_tray right wing notch
        box_xyz(-55.5, 50.0, Z_SPLIT - 1.6, 111.0, 12.0, 4.4),  # mid_tray top clearance
    ]
    for i, notch in enumerate(notches):
        lip = op(BRepAlgoAPI_Cut, lip, notch, f"notch locating lip {i}", check_single=False)
    back = op(BRepAlgoAPI_Fuse, back, lip, "attach locating lip")

    # M3 screw through-holes & counterbores
    pass_cuts = [cyl(x, y, SCREW_PASS_R, -0.2, Z_SPLIT + 0.6) for x, y in SCREWS]
    cbore_cuts = [cyl(x, y, SCREW_CBORE_R, -0.2, SCREW_CBORE_Z + 0.2) for x, y in SCREWS]
    back = op(BRepAlgoAPI_Cut, back, comp(pass_cuts), "back screw through holes")
    back = op(BRepAlgoAPI_Cut, back, comp(cbore_cuts), "back screw counterbores")

    # --- Waveshare ESP32-S3-AUDIO-Board standoffs (3x M2.5, h=7.8 mm) ---
    pcb_posts = [cyl(mx, my, 2.8, Z_WALL_BACK - 0.1, Z_PCB_BOT - Z_WALL_BACK + 0.1) for mx, my in PCB_MOUNTS]
    back = op(BRepAlgoAPI_Fuse, back, comp(pcb_posts), "PCB 3x M2.5 standoffs")
    pcb_holes = [cyl(mx, my, 1.1, Z_WALL_BACK + 0.8, Z_PCB_BOT - Z_WALL_BACK) for mx, my in PCB_MOUNTS]
    back = op(BRepAlgoAPI_Cut, back, comp(pcb_holes), "PCB standoff pilot holes")

    # Thin circular locating cradle arcs (inner R=29.6 > PCB R=29.0)
    cradle = ring(PCB_CX, PCB_CY, 29.6, 31.2, Z_WALL_BACK - 0.1, 2.3)
    cradle_cuts = [
        box_xyz(PCB_CX - 34.0, PCB_CY - 15.0, Z_WALL_BACK - 0.3, 18.0, 30.0, 3.2),
        box_xyz(PCB_CX + 16.0, PCB_CY - 12.0, Z_WALL_BACK - 0.3, 20.0, 38.0, 3.2),
        box_xyz(PCB_CX - 16.0, PCB_CY - 35.0, Z_WALL_BACK - 0.3, 32.0, 16.0, 3.2),
        box_xyz(PCB_CX - 22.0, PCB_CY + 14.0, Z_WALL_BACK - 0.3, 18.0, 20.0, 3.2),
        box_xyz(PCB_CX - 8.0, PCB_CY + 20.0, Z_WALL_BACK - 0.3, 28.0, 14.0, 3.2),
    ]
    cradle = op(BRepAlgoAPI_Cut, cradle, comp(cradle_cuts), "notch PCB cradle", check_single=False)
    back = op(BRepAlgoAPI_Fuse, back, cradle, "attach PCB cradle arcs")

    # --- Lower sealed Ø40 mm speaker chamber with labyrinth male spigot ---
    spk_base = ring(SPK_CX, SPK_CY, SPK_R_IN, SPK_R_OUT, Z_WALL_BACK - 0.1, Z_SPLIT - 0.2 - Z_WALL_BACK + 0.1)
    spk_spigot = ring(SPK_CX, SPK_CY, SPK_R_IN, 20.80, Z_SPLIT - 0.4, 1.2)  # rises to Z=15.6
    spk_wall = op(BRepAlgoAPI_Fuse, spk_base, spk_spigot, "speaker labyrinth lower wall")
    spk_notch = box_xyz(SPK_CX + SPK_R_IN - 0.6, SPK_CY + 0.2, 11.0, 3.6, 4.2, 4.9)
    spk_wall = op(BRepAlgoAPI_Cut, spk_wall, spk_notch, "speaker wire exit notch")
    back = op(BRepAlgoAPI_Fuse, back, spk_wall, "attach Ø40mm speaker lower chamber")

    # Circular child-safe speaker grille slots (R <= 16.6 < 17.5)
    spk_slots = [slot(SPK_CX, SPK_CY + k * 4.6, L, 2.2, 0.0, -0.2, Z_WALL_BACK + 0.5)
                 for k, L in [(-2, 18.0), (-1, 28.0), (0, 31.0), (1, 28.0), (2, 18.0)]]
    back = op(BRepAlgoAPI_Cut, back, comp(spk_slots), "Ø40mm speaker circular grille")

    # --- Blue H-L23-ABC adapter tray + Dupont cable keeper posts ---
    hl_pad = rrect(HL23_CX, HL23_CY, HL23_W + 2.2, HL23_H + 3.0, 2.0, Z_WALL_BACK - 0.1, 2.1)
    hl_rim = rrect_hollow(
        HL23_CX, HL23_CY,
        HL23_W + 3.2, HL23_H + 3.2, 2.0,
        HL23_W + 1.0, HL23_H + 1.0, 1.2,
        HL23_PAD_TOP - 0.1, 3.6,
    )
    hl_rim_cuts = [
        box_xyz(HL23_CX - 9.0, HL23_CY - HL23_H / 2.0 - 3.0, HL23_PAD_TOP - 0.2, 18.0, 5.0, 4.2),
        box_xyz(HL23_CX + HL23_W / 2.0 - 0.6, HL23_CY - HL23_H / 2.0 - 2.0, HL23_PAD_TOP - 0.2, 4.0, HL23_H + 4.0, 4.2),
        box_xyz(HL23_CX - 9.0, HL23_CY + HL23_H / 2.0 - 0.8, HL23_PAD_TOP - 0.2, 18.0, 4.0, 4.2),
    ]
    hl_rim = op(BRepAlgoAPI_Cut, hl_rim, comp(hl_rim_cuts), "notch H-L23-ABC rim", check_single=False)
    back = op(BRepAlgoAPI_Fuse, back, hl_pad, "attach H-L23-ABC pad")
    back = op(BRepAlgoAPI_Fuse, back, hl_rim, "attach H-L23-ABC rim")

    # 2 internal Dupont wire keeper posts between H-L23-ABC and PCB 2x9 header
    keepers = [
        cyl(6.2, -37.2, 1.35, Z_WALL_BACK - 0.1, 4.0),
        cyl(6.2, -14.8, 1.35, Z_WALL_BACK - 0.1, 4.0),
    ]
    back = op(BRepAlgoAPI_Fuse, back, comp(keepers), "attach Dupont wire keeper posts")

    # --- Side-wall cutouts (all support-free U-notches or small pinholes) ---
    # 1. USB Type-C on right side (+X)
    typec_cut = (
        cq.Workplane("YZ")
        .center(PCB_CY, 12.65)
        .slot2D(14.5, 7.7, angle=0)
        .extrude(15.0)
        .translate((62.0, 0, 0))
        .val()
    )
    typec_trim = box_xyz(62.0, PCB_CY - 7.25, 12.65, 15.0, 14.5, 2.6)
    typec_cut = op(BRepAlgoAPI_Fuse, typec_cut, typec_trim, "Type-C U-notch")
    back = op(BRepAlgoAPI_Cut, back, typec_cut, "cut Type-C port")

    # 2. Power slide switch precision rail for captive power_slider (Y = -9.6 .. 0.0, Z = 10.4 .. 14.8)
    switch_cut = box_xyz(62.0, -9.6, 10.4, 15.0, 9.6, 4.8)
    back = op(BRepAlgoAPI_Cut, back, switch_cut, "cut power_slider rail slot")

    # 3. CHG charging LED pinhole on right side (+X, aligned to official STEP (59.96, -11.65, 11.65))
    chg_hole = cq.Solid.makeCylinder(0.90, 12.0, Vector(63.0, CHG_LED_Y, CHG_LED_Z), Vector(1.0, 0.0, 0.0))
    chg_cone = cq.Solid.makeCone(0.90, 1.40, 1.8, Vector(70.5, CHG_LED_Y, CHG_LED_Z), Vector(1.0, 0.0, 0.0))
    back = op(BRepAlgoAPI_Cut, back, chg_hole, "cut CHG LED pinhole")
    back = op(BRepAlgoAPI_Cut, back, chg_cone, "cut CHG LED chamfer")

    # 4. Single precision RESET pinhole (guide rib + Ø2.6 mm bore + outer lead-in cone)
    rst_ux, rst_uy = 0.9008, -0.4342
    rst_ang = math.degrees(math.atan2(rst_uy, rst_ux))
    rst_z = 12.10
    t_mid = (31.8 + 38.5) / 2.0
    rib_cx = PCB_CX + t_mid * rst_ux
    rib_cy = PCB_CY + t_mid * rst_uy
    rst_rib = (
        cq.Workplane("XY")
        .center(rib_cx, rib_cy)
        .rect(38.5 - 31.8, 5.4)
        .rotate((rib_cx, rib_cy, 0), (rib_cx, rib_cy, 1), rst_ang)
        .extrude(Z_SPLIT - 0.2 - (Z_WALL_BACK - 0.1))
        .translate((0, 0, Z_WALL_BACK - 0.1))
        .val()
    )
    back = op(BRepAlgoAPI_Fuse, back, rst_rib, "attach RESET pinhole guide rib")
    rst_dir = Vector(rst_ux, rst_uy, 0.0)
    rst_hole = cq.Solid.makeCylinder(1.30, 15.5, Vector(PCB_CX + 31.0 * rst_ux, PCB_CY + 31.0 * rst_uy, rst_z), rst_dir)
    rst_chamfer = cq.Solid.makeCone(1.30, 2.65, 2.6, Vector(PCB_CX + 40.0 * rst_ux, PCB_CY + 40.0 * rst_uy, rst_z), rst_dir)
    back = op(BRepAlgoAPI_Cut, back, rst_hole, "cut RESET pinhole")
    back = op(BRepAlgoAPI_Cut, back, rst_chamfer, "cut RESET pinhole outer chamfer")

    # 5. Dual-path microphones: rear 3-hole arrays + bottom/forward pickup duct below locating lip
    mic_cuts = []
    for mx, my in MIC_PORTS:
        for dx in (-2.3, 0.0, 2.3):
            mic_cuts.append(cyl(mx + dx, my, 0.85, -0.2, Z_WALL_BACK + 0.5))
    back = op(BRepAlgoAPI_Cut, back, comp(mic_cuts), "rear dual MEMS mic ports")
    fwd_mic_duct = (
        cq.Workplane("XZ")
        .center(13.5, 11.9)
        .slot2D(8.0, 2.2, angle=0)
        .extrude(11.0)
        .translate((0, -52.5, 0))
        .val()
    )
    back = op(BRepAlgoAPI_Cut, back, fwd_mic_duct, "bottom forward mic pickup duct")

    # 6. 7x WS2812 RGB dust-proof 0.60 mm thin-wall diffuser wells (NO through-hole!)
    rgb_wells = [cyl(rx, ry, 1.90, 0.60, Z_WALL_BACK + 0.4) for rx, ry in RGB_HOLES]
    back = op(BRepAlgoAPI_Cut, back, comp(rgb_wells), "rear 7x RGB 0.6mm diffuser wells")

    # 7. Crisp 0.60 mm rear decorative cat paw engraving
    paw_x, paw_y = -12.0, 22.0
    paw = [
        cyl(paw_x, paw_y, 5.6, -0.1, 0.70),
        cyl(paw_x - 6.8, paw_y + 6.8, 2.2, -0.1, 0.70),
        cyl(paw_x - 2.4, paw_y + 9.2, 2.2, -0.1, 0.70),
        cyl(paw_x + 2.4, paw_y + 9.2, 2.2, -0.1, 0.70),
        cyl(paw_x + 6.8, paw_y + 6.8, 2.2, -0.1, 0.70),
    ]
    back = op(BRepAlgoAPI_Cut, back, comp(paw), "rear paw engraving")

    # Mid-tray resting ledges on left/right inner walls
    ledges = [
        box_xyz(-67.5, 6.5, Z_WALL_BACK - 0.1, 12.5, 11.0, Z_SPLIT - Z_WALL_BACK + 0.1),
        box_xyz(55.0, 6.5, Z_WALL_BACK - 0.1, 12.5, 11.0, Z_SPLIT - Z_WALL_BACK + 0.1),
    ]
    back = op(BRepAlgoAPI_Fuse, back, comp(ledges), "back mid_tray side ledges")

    print(f"BACK done: solids={count_solids(back)}, vol={volume_mm3(back)/1000:.2f} cm3, bbox={bbox(back)}", flush=True)
    return back


# ==============================================================================
# Build Mid Tray (Battery shield + integrated 45° self-supporting speaker dome!)
# ==============================================================================
def build_mid_tray():
    print("\n--- Building MID_TRAY (with sealed 45° speaker dome) ---", flush=True)
    plate = rrect(0.0, 23.6, 106.4, 64.0, 3.2, Z_MID_BOT, Z_MID_TOP - Z_MID_BOT)

    # Top M3 mounting ears + side resting tabs
    ears = []
    for x, y in SCREWS_TOP:
        disk = cyl(x, y, 4.8, Z_MID_BOT, Z_MID_TOP - Z_MID_BOT)
        sx = -51.5 if x < 0 else 51.5
        arm = box_cxy((x + sx) / 2.0, y, abs(x - sx) + 2.0, 9.6, Z_MID_BOT, Z_MID_TOP - Z_MID_BOT)
        ears.append(op(BRepAlgoAPI_Fuse, disk, arm, "mid_tray top ear"))
    side_tabs = [
        rrect(-58.5, 12.0, 13.8, 9.6, 2.0, Z_MID_BOT, Z_MID_TOP - Z_MID_BOT),
        rrect(58.5, 12.0, 13.8, 9.6, 2.0, Z_MID_BOT, Z_MID_TOP - Z_MID_BOT),
    ]
    tray = op(BRepAlgoAPI_Fuse, plate, comp(ears + side_tabs), "mid_tray ears and tabs")

    ear_holes = [cyl(x, y, 1.8, Z_MID_BOT - 0.2, Z_MID_TOP - Z_MID_BOT + 0.4) for x, y in SCREWS_TOP]
    tray = op(BRepAlgoAPI_Cut, tray, comp(ear_holes), "mid_tray top screw holes")

    # Battery retention rim + wire exit notch + lift notch + anti-slip floor strips
    rim = rrect_hollow(
        BAT_CX, BAT_CY,
        BAT_BAY_W + 3.2, BAT_BAY_H + 2.4, 2.8,
        BAT_BAY_W, BAT_BAY_H, 1.8,
        Z_MID_TOP - 0.1, Z_MID_RIM_TOP - Z_MID_TOP + 0.1,
    )
    wire_notch = box_xyz(22.0, BAT_CY - BAT_BAY_H / 2.0 - 3.0, Z_MID_TOP - 0.1, 12.0, 5.0, 4.0)
    rim = op(BRepAlgoAPI_Cut, rim, wire_notch, "battery wire exit notch")
    tray = op(BRepAlgoAPI_Fuse, tray, rim, "attach battery retention rim")

    lift_notch = box_xyz(-12.0, BAT_CY + BAT_BAY_H / 2.0 - 0.5, Z_MID_TOP + 0.5, 24.0, 4.0, 4.0)
    tray = op(BRepAlgoAPI_Cut, tray, lift_notch, "battery lift finger notch")

    # Subtle 0.4 mm anti-slip strips under battery? Wait Z_BAT_BOT = Z_MID_TOP + 0.1, keep 0.08 mm relief -> use 0.08 or skip to keep 0.000 clash!
    # Put battery wire retention ear right outside lower-right rim (zero battery clash!)
    wire_ear = box_xyz(35.0, BAT_CY - BAT_BAY_H / 2.0 - 1.5, Z_MID_BOT, 2.6, 1.8, 3.8)
    tray = op(BRepAlgoAPI_Fuse, tray, wire_ear, "battery wire retention tab")

    # --- Integrated upper sealed acoustic dome (0-support: prints bottom-down with 45° dome!) ---
    # Labyrinth female skirt (R = 21.00 .. 21.65, Z = 14.8 .. 15.8) mates around back male spigot (20.20..20.80)
    skirt = ring(SPK_CX, SPK_CY, 21.00, SPK_R_OUT, Z_MID_BOT, 1.1)
    # Main upper cylinder wall (Z = 15.8 .. 24.0)
    dome_wall = ring(SPK_CX, SPK_CY, SPK_R_IN, SPK_R_OUT, 15.8, 24.0 - 15.8)
    # 45° self-supporting conical dome taper (Z = 24.0 .. 28.4) + sealed flat roof (Z = 28.4 .. 29.0)
    dome_cone_out = cq.Solid.makeCone(SPK_R_OUT, 17.25, 4.4, Vector(SPK_CX, SPK_CY, 24.0))
    dome_cone_in = cq.Solid.makeCone(SPK_R_IN, 15.80, 4.5, Vector(SPK_CX, SPK_CY, 23.95))
    dome_cone = op(BRepAlgoAPI_Cut, dome_cone_out, dome_cone_in, "speaker 45° dome cone")
    dome_cap = cyl(SPK_CX, SPK_CY, 17.25, 28.35, 0.75)  # top Z = 29.10 (< foam 29.40, magnet 23.10 -> 5.3 mm air!)
    dome_full = op(BRepAlgoAPI_Fuse, skirt, dome_wall, "dome skirt+wall")
    dome_full = op(BRepAlgoAPI_Fuse, dome_full, dome_cone, "dome +cone")
    dome_full = op(BRepAlgoAPI_Fuse, dome_full, dome_cap, "dome +cap")

    # 4 radial anti-resonance ribs along cylinder exterior (angles chosen away from screw/H-L23-ABC)
    ribs = []
    for deg in (55.0, 145.0, 245.0, 325.0):
        ang = math.radians(deg)
        rcx = SPK_CX + (SPK_R_OUT + 0.35) * math.cos(ang)
        rcy = SPK_CY + (SPK_R_OUT + 0.35) * math.sin(ang)
        rib = (
            cq.Workplane("XY")
            .center(rcx, rcy)
            .rect(1.3, 1.2)
            .rotate((rcx, rcy, 0), (rcx, rcy, 1), deg)
            .extrude(23.8 - 15.8)
            .translate((0, 0, 15.8))
            .val()
        )
        ribs.append(rib)
    dome_full = op(BRepAlgoAPI_Fuse, dome_full, comp(ribs), "dome anti-resonance ribs")

    # Rigid bridge connecting speaker dome to battery plate at Z = 15.8 .. 16.8 (clears back spigot Z<=15.6)
    bridge = box_xyz(SPK_CX - 6.5, -10.8, 15.8, 13.0, 3.6, 1.0)
    tray = op(BRepAlgoAPI_Fuse, tray, bridge, "dome bridge to mid_tray")
    tray = op(BRepAlgoAPI_Fuse, tray, dome_full, "attach sealed speaker dome to mid_tray")

    print(f"MID_TRAY done: solids={count_solids(tray)}, vol={volume_mm3(tray)/1000:.2f} cm3, bbox={bbox(tray)}", flush=True)
    return tray


# ==============================================================================
# Build Front Shell (100% support-free, M3 hex nut traps, grip grooves, lanyard loop)
# ==============================================================================
def build_front():
    print("\n--- Building FRONT shell (V2, 100% support-free) ---", flush=True)
    front_stations = [
        (Z_SPLIT, 1.000, 1.000, 1.00),
        (27.5, 1.004, 1.004, 1.00),
        (31.6, 0.995, 0.995, 1.00),
        (33.9, 0.982, 0.982, 0.98),
        (Z_FRONT_OUT, 0.970, 0.970, 0.97),
    ]
    front = smooth_loft(front_stations, "front_outer")

    # Internal cavities
    lip_clear = rrect(0.0, 0.0, 134.9, 114.1, 15.05, Z_SPLIT - 0.2, Z_LIP_TOP - Z_SPLIT + 0.7)
    front = op(BRepAlgoAPI_Cut, front, lip_clear, "front locating lip recess")
    inner_cav = rrect(0.0, 0.0, 132.4, 112.4, 14.0, Z_SPLIT - 0.2, 29.6 - Z_SPLIT + 0.2)
    front = op(BRepAlgoAPI_Cut, front, inner_cav, "front main electronics cavity")

    # Matching top arch for USB Type-C
    typec_arch = (
        cq.Workplane("YZ")
        .center(PCB_CY, 14.8)
        .slot2D(14.5, 3.6, angle=0)
        .extrude(15.0)
        .translate((62.0, 0, 0))
        .val()
    )
    front = op(BRepAlgoAPI_Cut, front, typec_arch, "front Type-C top arch")

    # Screen recess & beveled drop-protection recessed aperture
    foam_recess = rrect(0.0, SCREEN_CY, SCREEN_POCKET_W - 2.4, SCREEN_POCKET_H - 2.4, 2.0, 29.4, 1.2)
    front = op(BRepAlgoAPI_Cut, front, foam_recess, "screen foam recess")
    glass_pocket = rrect(0.0, SCREEN_CY, SCREEN_POCKET_W, SCREEN_POCKET_H, 1.0, Z_SCREEN_FLOOR, Z_SCREEN_TOP - Z_SCREEN_FLOOR)
    front = op(BRepAlgoAPI_Cut, front, glass_pocket, "screen glass pocket")

    # Subtle 0.20 mm glass centering nibs on all 4 pocket edges (keeps 0.30 mm clearance to real glass)
    nibs = [
        box_cxy(-SCREEN_POCKET_W / 2.0 + 0.1, SCREEN_CY, 0.25, 16.0, Z_SCREEN_FLOOR + 0.2, 2.0),
        box_cxy(SCREEN_POCKET_W / 2.0 - 0.1, SCREEN_CY, 0.25, 16.0, Z_SCREEN_FLOOR + 0.2, 2.0),
        box_cxy(0.0, SCREEN_CY - SCREEN_POCKET_H / 2.0 + 0.1, 20.0, 0.25, Z_SCREEN_FLOOR + 0.2, 2.0),
        box_cxy(0.0, SCREEN_CY + SCREEN_POCKET_H / 2.0 - 0.1, 20.0, 0.25, Z_SCREEN_FLOOR + 0.2, 2.0),
    ]
    front = op(BRepAlgoAPI_Fuse, front, comp(nibs), "screen locating nibs")

    def ap_wire(w, h, z):
        return cq.Wire.makePolygon(
            [
                Vector(-w / 2.0, AA_CY - h / 2.0, z),
                Vector(w / 2.0, AA_CY - h / 2.0, z),
                Vector(w / 2.0, AA_CY + h / 2.0, z),
                Vector(-w / 2.0, AA_CY + h / 2.0, z),
            ],
            close=True,
        )

    window = cq.Solid.makeLoft(
        [
            ap_wire(APERTURE_W, APERTURE_H, Z_SCREEN_TOP - 0.2),
            ap_wire(APERTURE_W, APERTURE_H, 33.4),
            ap_wire(APERTURE_W + 2.6, APERTURE_H + 2.6, Z_FRONT_OUT + 0.4),
        ],
        ruled=True,
    )
    front = op(BRepAlgoAPI_Cut, front, window, "front display drop-safe aperture")

    # Smooth bottom dual-FPC bend channel
    fpc_trough = rrect(16.0, -49.0, 74.0, 8.6, 2.4, 28.0, 4.7)
    front = op(BRepAlgoAPI_Cut, front, fpc_trough, "bottom dual FPC bend channel")

    # Four hidden M3 screw pillars with side-load embedded DIN 934 M3 hex nut traps!
    posts = []
    for x, y in SCREWS_TOP:
        p = cyl(x, y, SCREW_POST_R, Z_MID_TOP, 28.8 - Z_MID_TOP)
        sx = -66.5 if x < 0 else 66.5
        rib = box_cxy((x + sx) / 2.0, y, abs(sx - x) + 4.0, 4.8, Z_MID_TOP, 28.8 - Z_MID_TOP)
        posts.append(op(BRepAlgoAPI_Fuse, p, rib, "front top screw pillar"))
    for x, y in SCREWS_BOT:
        p = cyl(x, y, SCREW_POST_R, Z_SPLIT, 28.8 - Z_SPLIT)
        sx = -66.5 if x < 0 else 66.5
        rib = box_cxy((x + sx) / 2.0, y, abs(sx - x) + 4.0, 4.8, Z_SPLIT, 28.8 - Z_SPLIT)
        posts.append(op(BRepAlgoAPI_Fuse, p, rib, "front bot screw pillar"))
    front = op(BRepAlgoAPI_Fuse, front, comp(posts), "attach front screw pillars")

    # Ø3.4 mm through-holes for M3 screws + inward-facing side-load hex nut traps (Z=20.6..23.4)
    screw_bores = [cyl(x, y, SCREW_PASS_R, Z_SPLIT - 0.2, 27.6 - Z_SPLIT) for x, y in SCREWS]
    front = op(BRepAlgoAPI_Cut, front, comp(screw_bores), "front M3 screw bores")
    nut_traps = []
    for x, y in SCREWS:
        if x < 0:
            # Open toward +X (inward)
            nut_traps.append(box_xyz(x - 3.0, y - NUT_AF / 2.0, NUT_Z0, 8.2, NUT_AF, NUT_H))
        else:
            # Open toward -X (inward)
            nut_traps.append(box_xyz(x - 5.2, y - NUT_AF / 2.0, NUT_Z0, 8.2, NUT_AF, NUT_H))
    front = op(BRepAlgoAPI_Cut, front, comp(nut_traps), "front embedded M3 hex nut traps")

    # Ergonomic side anti-slip grip grooves (left: y=-8..12; right: y=8..26 clear of switch)
    grips = []
    for y in (-8.0, -3.5, 1.0, 5.5, 10.0):
        xo = outer_x_at_y(y)
        grips.append(box_xyz(-xo - 1.5, y - 0.8, 19.0, 2.25, 1.6, 10.5))
    for y in (9.0, 13.5, 18.0, 22.5, 27.0):
        xo = outer_x_at_y(y)
        grips.append(box_xyz(xo - 0.75, y - 0.8, 19.0, 2.25, 1.6, 10.5))
    front = op(BRepAlgoAPI_Cut, front, comp(grips), "ergonomic side grip grooves")

    # Concealed anti-drop lanyard loop on left upper shoulder (2 angled Ø3.0 mm holes meeting inside thick wall)
    xo_l = outer_x_at_y(31.0)
    lan1 = cq.Solid.makeCylinder(1.5, 7.2, Vector(-xo_l - 1.5, 27.4, 21.0), Vector(0.75, 0.66, 0.0))
    lan2 = cq.Solid.makeCylinder(1.5, 7.2, Vector(-xo_l - 1.5, 34.6, 21.0), Vector(0.75, -0.66, 0.0))
    front = op(BRepAlgoAPI_Cut, front, lan1, "lanyard hole 1")
    front = op(BRepAlgoAPI_Cut, front, lan2, "lanyard hole 2")

    # Crisp 0.60 mm front cat face & inner-ear engravings (great for single or multi-color slicing)
    z_eng = Z_FRONT_OUT - 0.60
    nose = (
        cq.Workplane("XY")
        .polyline([(-3.8, -42.6), (3.8, -42.6), (0.0, -47.0)])
        .close()
        .extrude(1.4)
        .edges("|Z")
        .fillet(0.95)
        .translate((0, 0, z_eng))
        .val()
    )
    facial = [
        nose,
        polyline_cut([(0.0, -47.1), (-0.7, -49.0), (-2.5, -49.5), (-4.2, -48.9), (-5.3, -47.6)], 0.9, z_eng, 1.4),
        polyline_cut([(0.0, -47.1), (0.7, -49.0), (2.5, -49.5), (4.2, -48.9), (5.3, -47.6)], 0.9, z_eng, 1.4),
        slot(-28.0, -43.6, 15.5, 1.15, 8.0, z_eng, 1.4),
        slot(-28.0, -49.2, 15.0, 1.15, -9.0, z_eng, 1.4),
        slot(28.0, -43.6, 15.5, 1.15, -8.0, z_eng, 1.4),
        slot(28.0, -49.2, 15.0, 1.15, 9.0, z_eng, 1.4),
        cyl(-14.5, -46.8, 2.7, z_eng, 1.4),
        cyl(14.5, -46.8, 2.7, z_eng, 1.4),
    ]
    for i, detail in enumerate(facial):
        front = op(BRepAlgoAPI_Cut, front, detail, f"front facial engraving {i}")

    for k, xc in enumerate((-48.8, 48.8)):
        ear = (
            cq.Workplane("XY")
            .polyline([(xc - 6.6, 61.5), (xc + 6.6, 61.5), (xc + 1.5, 70.6), (xc - 1.5, 70.6)])
            .close()
            .extrude(1.4)
            .edges("|Z")
            .fillet(1.4)
            .translate((0, 0, z_eng))
            .val()
        )
        front = op(BRepAlgoAPI_Cut, front, ear, f"inner cat ear {k}")

    print(f"FRONT done: solids={count_solids(front)}, vol={volume_mm3(front)/1000:.2f} cm3, bbox={bbox(front)}", flush=True)
    return front


# ==============================================================================
# Build 4th Printable Part: Captive Power Slider Button (0-support!)
# ==============================================================================
def build_power_slider():
    print("\n--- Building POWER_SLIDER (4th printable part) ---", flush=True)
    # Inner anti-drop flange inside right cavity wall (x = 65.8 .. 67.1, wider than 9.6 mm slot!)
    flange = rrect(66.45, SWITCH_CY, 1.3, 10.6, 0.5, 10.9, 3.2)
    # Neck sliding smoothly inside back's 9.6 mm rail (y = -7.3 .. -2.3 -> ±2.3 mm travel)
    neck = box_cxy(69.5, SWITCH_CY, 5.2, 5.0, 11.0, 3.0)
    # Exterior thumb cap (protruding past outer wall ~71.3 mm) + 3 tactile ridges
    cap = rrect(72.5, SWITCH_CY, 1.6, 5.6, 0.6, 10.7, 3.6)
    ridges = [
        box_cxy(73.3, SWITCH_CY + dy, 0.55, 0.7, 11.0, 3.0)
        for dy in (-1.6, 0.0, 1.6)
    ]
    # Inward U-fork arm stopping cleanly at x = 59.75 (0.38 mm clear of static STEP switch body)
    fork_bar = box_xyz(59.75, SWITCH_CY - 2.6, 11.5, 6.2, 5.2, 2.0)
    fork_slot = box_xyz(59.5, SWITCH_CY - 1.4, 11.3, 3.6, 2.8, 2.4)
    fork = op(BRepAlgoAPI_Cut, fork_bar, fork_slot, "power_slider U-fork slot")

    slider = op(BRepAlgoAPI_Fuse, flange, neck, "slider flange+neck")
    slider = op(BRepAlgoAPI_Fuse, slider, cap, "slider +cap")
    slider = op(BRepAlgoAPI_Fuse, slider, comp(ridges), "slider +ridges")
    slider = op(BRepAlgoAPI_Fuse, slider, fork, "slider +fork")
    print(f"POWER_SLIDER done: solids={count_solids(slider)}, vol={volume_mm3(slider)/1000:.3f} cm3, bbox={bbox(slider)}", flush=True)
    return slider


# ==============================================================================
# Build Virtual Component Envelopes & Interference Assertions
# ==============================================================================
def build_virtual_parts():
    spk_rim = cyl(SPK_CX, SPK_CY, 20.0, SPK_Z0, 3.2)
    spk_bsk = cyl(SPK_CX, SPK_CY, 17.2, SPK_Z0 + 3.2, 9.6)
    spk_mag = cyl(SPK_CX, SPK_CY, 10.9, SPK_Z0 + 12.8, 7.7)
    spk_stepped = op(BRepAlgoAPI_Fuse, op(BRepAlgoAPI_Fuse, spk_rim, spk_bsk, "spk_a"), spk_mag, "spk_b")
    return {
        "screen_glass": box_cxy(0.0, SCREEN_CY, SCREEN_W, SCREEN_H, 30.55, SCREEN_T),
        "battery_1260100": box_cxy(BAT_CX, BAT_CY, BAT_W, BAT_H, Z_BAT_BOT, BAT_T),
        "audio_board_pcb": cyl(PCB_CX, PCB_CY, PCB_R, Z_PCB_BOT, Z_PCB_TOP - Z_PCB_BOT),
        "mx125_bat_spk": box_cxy(34.43, -3.19, 15.6, 4.5, Z_PCB_BOT - 5.80, 5.80),
        "center_18p_fpc": box_cxy(34.19, -21.00, 4.82, 17.70, Z_PCB_TOP, 5.68),
        "dupont_2x9_keepout": box_cxy(DUPONT_CX, DUPONT_CY, DUPONT_W, DUPONT_H, DUPONT_Z0, DUPONT_DZ),
        "hl23_adapter": box_cxy(HL23_CX, HL23_CY, HL23_W, HL23_H, HL23_Z0, HL23_T),
        "speaker_waveshare_40mm": spk_stepped,
    }


def check_interferences(shells: dict, virtuals: dict):
    print("\n--- Checking pairwise B-Rep interferences (4 shells + 8 virtuals) ---", flush=True)
    tol = 1.0e-3
    shell_names = list(shells.keys())
    for i in range(len(shell_names)):
        for j in range(i + 1, len(shell_names)):
            a, b = shell_names[i], shell_names[j]
            v = common_volume(shells[a], shells[b])
            print(f"  shell clash {a:12s} x {b:12s}: {v:.5f} mm3", flush=True)
            if v > tol:
                raise RuntimeError(f"SHELL INTERFERENCE: {a} x {b} = {v:.4f} mm3")

    for vname, vshape in virtuals.items():
        for sname, sshape in shells.items():
            v = common_volume(vshape, sshape)
            if v > tol:
                print(f"  FAIL virtual clash {vname} x {sname}: {v:.4f} mm3", flush=True)
                raise RuntimeError(f"COMPONENT INTERFERENCE: {vname} x {sname} = {v:.4f} mm3")
            else:
                print(f"  OK   {vname:22s} x {sname:12s}: {v:.5f} mm3", flush=True)


def export_part(stem: str, shape, flip_x: bool = False):
    brep_path = OUT_DIR / f"{stem}.brep"
    step_path = OUT_DIR / f"{stem}.step"
    stl_path = OUT_DIR / f"{stem}.stl"
    threemf_path = OUT_DIR / f"{stem}.3mf"

    assert BRepTools.Write_s(raw(shape), str(brep_path))
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    assert writer.Transfer(raw(shape), STEPControl_AsIs) == 1
    assert writer.Write(str(step_path)) == 1

    with tempfile.TemporaryDirectory() as td:
        tmp_stl = Path(td) / "part.stl"
        BRepMesh_IncrementalMesh(raw(shape), 0.085, False, 0.16, False)
        assert StlAPI_Writer().Write(raw(shape), str(tmp_stl))
        mesh = trimesh.load_mesh(str(tmp_stl), process=True)
        assert mesh.is_watertight, f"{stem} is NOT watertight!"
        assert mesh.is_winding_consistent, f"{stem} winding is NOT consistent!"
        assert mesh.volume > 50.0, f"{stem} volume too small: {mesh.volume}"
        if flip_x:
            mesh.apply_transform(trimesh.transformations.rotation_matrix(math.pi, [1, 0, 0]))
        mesh.apply_translation([0.0, 0.0, -mesh.bounds[0, 2]])
        mesh.export(str(stl_path), file_type="stl")
        mesh.export(str(threemf_path), file_type="3mf")
        vol_cm3 = mesh.volume / 1000.0
        print(
            f"EXPORTED {stem}: watertight={mesh.is_watertight}, winding={mesh.is_winding_consistent}, "
            f"vol={vol_cm3:.2f} cm3, est_mass={vol_cm3*1.24:.1f}-{vol_cm3*1.27:.1f} g (100% solid ref)",
            flush=True,
        )


def export_assembly(shells: dict):
    asm_path = OUT_DIR / f"{PREFIX}_assembly.step"
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    for s in shells.values():
        assert writer.Transfer(raw(s), STEPControl_AsIs) == 1
    assert writer.Write(str(asm_path)) == 1
    print(f"EXPORTED assembly STEP -> {asm_path}", flush=True)


def main():
    front = build_front()
    mid_tray = build_mid_tray()
    back = build_back()
    power_slider = build_power_slider()

    shells = {
        "front": front,
        "mid_tray": mid_tray,
        "back": back,
        "power_slider": power_slider,
    }
    virtuals = build_virtual_parts()
    check_interferences(shells, virtuals)

    print("\n--- Exporting 4-piece zero-support files ---", flush=True)
    export_part(f"{PREFIX}_front", front, flip_x=True)
    export_part(f"{PREFIX}_mid_tray", mid_tray, flip_x=False)
    export_part(f"{PREFIX}_back", back, flip_x=False)
    export_part(f"{PREFIX}_power_slider", power_slider, flip_x=False)
    export_assembly(shells)
    print(f"\nALL DONE -> {OUT_DIR}", flush=True)


if __name__ == "__main__":
    main()
