#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Generate a compact 60 x 36 x 18 mm watertight calibration & quality test STL.

Features on a 60 x 36 x 2.8 mm baseplate:
  1. 20 x 20 x 10 mm dimensional block with a 10 mm through-bore
  2. 12 mm diameter smooth arc cylinder (64 segments, 12 mm tall above base)
  3. 45 deg / 55 deg / 65 deg stepped overhang ramp
  4. 10 mm and 12 mm unsupported bridges (2 mm decks, 8 mm clearance above base)
  5. Twin retraction towers rising to 18 mm total height (14 mm clear gap)

Writes orca/test_prints/hypercube_quality_test.stl and verifies that the
resulting mesh is strictly watertight (every edge shared by exactly two
oppositely oriented triangles), has positive signed volume, and matches
60.0 x 36.0 x 18.0 mm.
"""

import math
import struct
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT_STL = HERE / "test_prints" / "hypercube_quality_test.stl"

BASE_Z = 2.8


def qpt(p):
    """Quantize a 3D point so shared vertices hash identically."""
    return (round(p[0], 5), round(p[1], 5), round(p[2], 5))


class Mesh:
    def __init__(self):
        self.tris = []

    def add_tri(self, a, b, c):
        qa, qb, qc = qpt(a), qpt(b), qpt(c)
        if qa == qb or qb == qc or qc == qa:
            return
        self.tris.append((qa, qb, qc))

    def add_quad(self, a, b, c, d):
        self.add_tri(a, b, c)
        self.add_tri(a, c, d)

    def verify(self, expected_size=(60.0, 36.0, 18.0)):
        if not self.tris:
            raise ValueError("Empty mesh")
        edges = Counter()
        vol6 = 0.0
        xs, ys, zs = [], [], []
        for a, b, c in self.tris:
            for p in (a, b, c):
                xs.append(p[0])
                ys.append(p[1])
                zs.append(p[2])
            edges[(a, b)] += 1
            edges[(b, c)] += 1
            edges[(c, a)] += 1
            vol6 += (
                a[0] * (b[1] * c[2] - b[2] * c[1])
                - a[1] * (b[0] * c[2] - b[2] * c[0])
                + a[2] * (b[0] * c[1] - b[1] * c[0])
            )

        bad_half = [e for e, cnt in edges.items() if cnt != 1]
        unmatched = [e for e in edges if edges.get((e[1], e[0]), 0) != 1]
        if bad_half or unmatched:
            raise ValueError(
                f"Mesh is not watertight 2-manifold: "
                f"{len(bad_half)} duplicate half-edges, {len(unmatched)} unmatched edges"
            )
        vol = vol6 / 6.0
        if vol <= 0:
            raise ValueError(f"Non-positive mesh volume: {vol:.3f}")

        dims = (max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))
        for got, exp, axis in zip(dims, expected_size, ("X", "Y", "Z")):
            if abs(got - exp) > 1e-3:
                raise ValueError(f"Axis {axis} dimension {got:.4f} != expected {exp:.4f}")
        return dims, vol

    def write_binary_stl(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        header = b"HyperCube 300 V2 Quality Test 60x36x18mm".ljust(80, b"\x00")[:80]
        buf = bytearray(header)
        buf += struct.pack("<I", len(self.tris))
        for a, b, c in self.tris:
            ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
            vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
            nx = uy * vz - uz * vy
            ny = uz * vx - ux * vz
            nz = ux * vy - uy * vx
            length = math.sqrt(nx * nx + ny * ny + nz * nz)
            if length > 0:
                nx, ny, nz = nx / length, ny / length, nz / length
            buf += struct.pack(
                "<12fH",
                nx, ny, nz,
                a[0], a[1], a[2],
                b[0], b[1], b[2],
                c[0], c[1], c[2],
                0,
            )
        path.write_bytes(buf)


def rect_perimeter(xs, ys, x0, x1, y0, y1):
    """CCW boundary vertices of rectangle [x0, x1] x [y0, y1] including grid ticks."""
    sub_x = [x for x in xs if x0 - 1e-9 <= x <= x1 + 1e-9]
    sub_y = [y for y in ys if y0 - 1e-9 <= y <= y1 + 1e-9]
    pts = []
    for x in sub_x[:-1]:
        pts.append((x, y0))
    for y in sub_y[:-1]:
        pts.append((x1, y))
    for x in reversed(sub_x[1:]):
        pts.append((x, y1))
    for y in reversed(sub_y[1:]):
        pts.append((x0, y))
    return pts


def circle_points(cx, cy, r, n):
    """CCW circle points around (cx, cy)."""
    return [
        (cx + r * math.cos(2.0 * math.pi * k / n), cy + r * math.sin(2.0 * math.pi * k / n))
        for k in range(n)
    ]


def add_annulus(mesh: Mesh, outer_ccw, inner_ccw, cx, cy, z, flip=False):
    """Triangulate the annulus between a convex outer loop and an inner circle at height z."""
    def angle(p):
        a = math.atan2(p[1] - cy, p[0] - cx)
        return a if a >= 0 else a + 2.0 * math.pi

    outer = sorted(outer_ccw, key=angle)
    inner = sorted(inner_ccw, key=angle)
    no, ni = len(outer), len(inner)
    ao = [angle(p) for p in outer]
    ai = [angle(p) for p in inner]

    # Extend by one full turn to sweep cleanly from 0 to 2*pi
    ao_ext = ao + [ao[0] + 2.0 * math.pi]
    ai_ext = ai + [ai[0] + 2.0 * math.pi]

    i = 0
    j = 0
    while i < no or j < ni:
        p0 = (outer[i % no][0], outer[i % no][1], z)
        q0 = (inner[j % ni][0], inner[j % ni][1], z)
        if i < no and (j == ni or ao_ext[i + 1] <= ai_ext[j + 1]):
            p1 = (outer[(i + 1) % no][0], outer[(i + 1) % no][1], z)
            if flip:
                mesh.add_tri(p0, q0, p1)
            else:
                mesh.add_tri(p0, p1, q0)
            i += 1
        else:
            q1 = (inner[(j + 1) % ni][0], inner[(j + 1) % ni][1], z)
            if flip:
                mesh.add_tri(p0, q0, q1)
            else:
                mesh.add_tri(p0, q1, q0)
            j += 1


def add_vertical_loop(mesh: Mesh, loop_ccw, z0, z1, inward=False):
    """Extrude a CCW 2D loop vertically from z0 to z1."""
    n = len(loop_ccw)
    for k in range(n):
        x0, y0 = loop_ccw[k]
        x1, y1 = loop_ccw[(k + 1) % n]
        a, b = (x0, y0, z0), (x1, y1, z0)
        c, d = (x1, y1, z1), (x0, y0, z1)
        if inward:
            mesh.add_quad(b, a, d, c)
        else:
            mesh.add_quad(a, b, c, d)


def add_frustum(mesh: Mesh, cx, cy, r0, r1, z0, z1, n):
    """Add cylinder/frustum side wall and top cap (open bottom joins baseplate annulus)."""
    bot = circle_points(cx, cy, r0, n)
    top = circle_points(cx, cy, r1, n)
    for k in range(n):
        k1 = (k + 1) % n
        a = (bot[k][0], bot[k][1], z0)
        b = (bot[k1][0], bot[k1][1], z0)
        c = (top[k1][0], top[k1][1], z1)
        d = (top[k][0], top[k][1], z1)
        mesh.add_quad(a, b, c, d)
    center = (cx, cy, z1)
    for k in range(n):
        k1 = (k + 1) % n
        mesh.add_tri(center, (top[k][0], top[k][1], z1), (top[k1][0], top[k1][1], z1))
    return bot


def add_overhang_ramp(mesh: Mesh, x_ticks, y_ticks, x0, x1, y0, y1, z0):
    """Add 45 / 55 / 65 deg stepped overhang ramp anchored on [x0, x1] x [y0, y1] at z0."""
    # Profile in (X, Z) CCW looking from -Y toward +Y:
    # Bottom open edge is (x0, z0) -> (x1, z0), matching the baseplate grid ticks.
    dx45 = 3.5 * math.tan(math.radians(45.0))
    dx55 = 3.5 * math.tan(math.radians(55.0))
    dx65 = 3.0 * math.tan(math.radians(65.0))
    z1 = z0 + 3.5
    z2 = z1 + 3.5
    z3 = z2 + 3.0
    z_top = z3 + 2.0  # 14.8 mm

    px1 = x1 + dx45
    px2 = px1 + dx55
    px3 = px2 + dx65

    # Bottom grid ticks along X between x0 and x1 (left to right)
    bot_x = [x for x in x_ticks if x0 - 1e-9 <= x <= x1 + 1e-9]
    sub_y = [y for y in y_ticks if y0 - 1e-9 <= y <= y1 + 1e-9]

    # Closed 2D polygon in (X, Z), CCW in X-Z plane (front face normal -Y, back +Y):
    # Start at (x0, z0), go right along bottom ticks to (x1, z0), up overhang, top, down back.
    poly = [(x, z0) for x in bot_x] + [
        (px1, z1),
        (px2, z2),
        (px3, z3),
        (px3, z_top),
        (x0, z_top),
    ]
    n = len(poly)
    n_bot_edges = len(bot_x) - 1  # these edges open into the baseplate!

    # Extruded side walls (skip bottom opening edges 0..n_bot_edges-1)
    for i in range(n_bot_edges, n):
        p0 = poly[i]
        p1 = poly[(i + 1) % n]
        # Walk along Y ticks so front/back edge boundaries match baseplate grid
        for ky in range(len(sub_y) - 1):
            ya, yb = sub_y[ky], sub_y[ky + 1]
            # Looking at +Y extrusion of CCW (X, Z) polygon: outward normal is right of (p1-p0)
            a = (p0[0], ya, p0[1])
            b = (p0[0], yb, p0[1])
            c = (p1[0], yb, p1[1])
            d = (p1[0], ya, p1[1])
            mesh.add_quad(a, b, c, d)

    # Triangulate front (Y = y0, normal -Y) and back (Y = y1, normal +Y) faces.
    # Fan from interior point (x0, z_top) is NOT valid because (x0, z_top) is on the boundary
    # and the overhang is slightly concave; instead fan from interior vertex (x1, z_top - 1.0)
    # which sees every single edge of this star-shaped polygon cleanly!
    cx_p = x1 + 0.5
    cz_p = z2 + 1.0
    for i in range(n):
        p0 = poly[i]
        p1 = poly[(i + 1) % n]
        # Front face at y0 (outward normal -Y -> CCW in (X, Z) gives normal -Y: (p1-p0)x(c-p0))
        mesh.add_tri((cx_p, y0, cz_p), (p0[0], y0, p0[1]), (p1[0], y0, p1[1]))
        # Back face at y1 (outward normal +Y)
        mesh.add_tri((cx_p, y1, cz_p), (p1[0], y1, p1[1]), (p0[0], y1, p0[1]))


def add_bridge(mesh: Mesh, x_ticks, y_ticks, xl0, xl1, xr0, xr1, y0, y1, z0, z_under, z_top):
    """Add a two-pillar unsupported bridge spanning [xl1, xr0] with deck [z_under, z_top]."""
    sub_y = [y for y in y_ticks if y0 - 1e-9 <= y <= y1 + 1e-9]
    xl_ticks = [x for x in x_ticks if xl0 - 1e-9 <= x <= xl1 + 1e-9]
    xr_ticks = [x for x in x_ticks if xr0 - 1e-9 <= x <= xr1 + 1e-9]
    span_ticks = [x for x in x_ticks if xl1 - 1e-9 <= x <= xr0 + 1e-9]
    all_x = [x for x in x_ticks if xl0 - 1e-9 <= x <= xr1 + 1e-9]

    # Left and right pillar lower shafts: z0 -> z_under (open bottom, open top into deck)
    for px0, px1 in ((xl0, xl1), (xr0, xr1)):
        perim = rect_perimeter(x_ticks, y_ticks, px0, px1, y0, y1)
        add_vertical_loop(mesh, perim, z0, z_under, inward=False)

    # Bridge deck outer vertical perimeter: z_under -> z_top (uses exact grid ticks)
    deck_perim = rect_perimeter(x_ticks, y_ticks, xl0, xr1, y0, y1)
    add_vertical_loop(mesh, deck_perim, z_under, z_top, inward=False)

    # Bridge underside over the clear span [xl1, xr0] at z_under (normal -Z)
    for ix in range(len(span_ticks) - 1):
        xa, xb = span_ticks[ix], span_ticks[ix + 1]
        for iy in range(len(sub_y) - 1):
            ya, yb = sub_y[iy], sub_y[iy + 1]
            mesh.add_quad((xa, ya, z_under), (xa, yb, z_under), (xb, yb, z_under), (xb, ya, z_under))

    # Bridge deck top face over [xl0, xr1] at z_top (normal +Z)
    for ix in range(len(all_x) - 1):
        xa, xb = all_x[ix], all_x[ix + 1]
        for iy in range(len(sub_y) - 1):
            ya, yb = sub_y[iy], sub_y[iy + 1]
            mesh.add_quad((xa, ya, z_top), (xb, ya, z_top), (xb, yb, z_top), (xa, yb, z_top))


def build_test_print() -> Mesh:
    m = Mesh()

    # Exact grid lines covering every feature boundary (60 x 36 mm base)
    xs = [0.0, 2.0, 22.0, 24.0, 28.0, 38.0, 40.0, 42.0, 44.0, 48.0, 57.0, 60.0]
    ys = [0.0, 1.5, 2.5, 12.5, 16.5, 21.5, 22.5, 26.5, 32.5, 35.5, 36.0]

    # Regions that replace flat baseplate faces:
    # - block_rect: 20 x 20 x 10 mm block + 10 mm through-bore (replaces both bottom & top)
    block_rect = (2.0, 22.0, 1.5, 21.5)
    # - top-open rectangular footprints (pillars & ramp root): replace top face only
    open_top_rects = [
        (24.0, 28.0, 2.5, 12.5),   # overhang ramp root
        (24.0, 28.0, 16.5, 22.5),  # 10 mm bridge left pillar
        (38.0, 42.0, 16.5, 22.5),  # 10 mm bridge right pillar
        (24.0, 28.0, 26.5, 32.5),  # 12 mm bridge left pillar
        (40.0, 44.0, 26.5, 32.5),  # 12 mm bridge right pillar
    ]
    # - circular features mounted on top of z = BASE_Z: replace top face with annulus
    cyl_cells = [
        # (rect, cx, cy, r_bot, r_top, z_top, segs)
        ((2.0, 22.0, 22.5, 35.5), 12.0, 29.0, 6.0, 6.0, BASE_Z + 12.0, 64),  # 12 mm arc cylinder
        ((48.0, 57.0, 2.5, 12.5), 52.5, 7.5, 3.0, 2.0, 18.0, 32),            # retraction tower 1
        ((48.0, 57.0, 22.5, 32.5), 52.5, 27.5, 3.0, 2.0, 18.0, 32),          # retraction tower 2
    ]

    def in_rect(cx, cy, r):
        return r[0] < cx < r[1] and r[2] < cy < r[3]

    # 1. Baseplate grid cells (bottom Z = 0, top Z = BASE_Z)
    for ix in range(len(xs) - 1):
        xa, xb = xs[ix], xs[ix + 1]
        cx = 0.5 * (xa + xb)
        for iy in range(len(ys) - 1):
            ya, yb = ys[iy], ys[iy + 1]
            cy = 0.5 * (ya + yb)

            in_block = in_rect(cx, cy, block_rect)
            in_open_top = any(in_rect(cx, cy, r) for r in open_top_rects)
            in_cyl_top = any(in_rect(cx, cy, c[0]) for c in cyl_cells)

            if not in_block:
                # Bottom face (normal -Z)
                m.add_quad((xa, ya, 0.0), (xa, yb, 0.0), (xb, yb, 0.0), (xb, ya, 0.0))

            if not (in_block or in_open_top or in_cyl_top):
                # Top face (normal +Z)
                m.add_quad((xa, ya, BASE_Z), (xb, ya, BASE_Z), (xb, yb, BASE_Z), (xa, yb, BASE_Z))

    # 2. Baseplate outer vertical walls (Z = 0 .. BASE_Z)
    base_perim = rect_perimeter(xs, ys, 0.0, 60.0, 0.0, 36.0)
    add_vertical_loop(m, base_perim, 0.0, BASE_Z, inward=False)

    # 3. Feature 1: 20 x 20 x 10 mm block + 10 mm through-bore
    bx0, bx1, by0, by1 = block_rect
    block_z_top = BASE_Z + 10.0  # 12.8 mm
    bore_cx, bore_cy, bore_r = 12.0, 11.5, 5.0
    block_perim = rect_perimeter(xs, ys, bx0, bx1, by0, by1)
    bore_loop = circle_points(bore_cx, bore_cy, bore_r, 64)
    # Bottom annulus (Z = 0, normal -Z) and top annulus (Z = 12.8, normal +Z)
    add_annulus(m, block_perim, bore_loop, bore_cx, bore_cy, 0.0, flip=True)
    add_annulus(m, block_perim, bore_loop, bore_cx, bore_cy, block_z_top, flip=False)
    # Block outer walls above base (Z = BASE_Z .. 12.8)
    add_vertical_loop(m, block_perim, BASE_Z, block_z_top, inward=False)
    # Bore inner wall through full height (Z = 0 .. 12.8)
    add_vertical_loop(m, bore_loop, 0.0, block_z_top, inward=True)

    # 4. Features 2 & 5: 12 mm smooth arc cylinder + twin retraction towers
    for rect, cx, cy, r_bot, r_top, z_top, segs in cyl_cells:
        cell_perim = rect_perimeter(xs, ys, *rect)
        base_circle = add_frustum(m, cx, cy, r_bot, r_top, BASE_Z, z_top, segs)
        add_annulus(m, cell_perim, base_circle, cx, cy, BASE_Z, flip=False)

    # 5. Feature 3: 45 / 55 / 65 deg overhang ramp
    add_overhang_ramp(m, xs, ys, 24.0, 28.0, 2.5, 12.5, BASE_Z)

    # 6. Feature 4: 10 mm and 12 mm bridges
    bridge_under = BASE_Z + 8.0   # 10.8 mm
    bridge_top = bridge_under + 2.0  # 12.8 mm
    add_bridge(m, xs, ys, 24.0, 28.0, 38.0, 42.0, 16.5, 22.5, BASE_Z, bridge_under, bridge_top)
    add_bridge(m, xs, ys, 24.0, 28.0, 40.0, 44.0, 26.5, 32.5, BASE_Z, bridge_under, bridge_top)

    return m


def main():
    mesh = build_test_print()
    dims, vol = mesh.verify(expected_size=(60.0, 36.0, 18.0))
    mesh.write_binary_stl(OUT_STL)
    print(
        f"wrote {OUT_STL.relative_to(HERE.parent)}: "
        f"{len(mesh.tris)} tris, "
        f"{dims[0]:.1f} x {dims[1]:.1f} x {dims[2]:.1f} mm, "
        f"volume {vol / 1000.0:.2f} cm^3 (watertight 2-manifold)"
    )


if __name__ == "__main__":
    main()
