#!/usr/bin/env python3
"""Deterministic, zero-dependency generator for ChessCoach Sightline Knight PWA icons.

Matches the exact 24x24 Sightline Knight geometry in frontend/src/components/BrandMark.tsx
using Warm Study Room tokens (#141311, #1B1916, #C89B54, #EFECE6).

Outputs under frontend/public/icons/:
  - sightline-knight.svg
  - icon-192.png           (192x192, purpose: any)
  - icon-512.png           (512x512, purpose: any)
  - icon-maskable-512.png  (512x512, purpose: maskable; mark inside W3C 80% safe circle)
  - apple-touch-icon.png   (180x180, opaque 24-bit RGB #141311; zero alpha for iOS)
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

BG_OUTER = (0x14, 0x13, 0x11)  # Warm deep charcoal
BG_FRAME = (0x1B, 0x19, 0x16)  # Sightline Knight card interior
BRASS = (0xC8, 0x9B, 0x54)  # Tournament Brass
ALABASTER = (0xEF, 0xEC, 0xE6)  # Alabaster Ink

SVG_CONTENT = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
  <rect x="1.5" y="1.5" width="21" height="21" rx="3" stroke="#C89B54" stroke-width="1.5" fill="#1B1916"/>
  <path d="M7.5 18.5H16.5V16.5H14.5L15.6 10.6C16 8.3 14.3 6.2 12 5.8L10.3 4.5L9.5 6.4L7.2 8.7L8.4 10.4L10.8 9.6L9.4 12.6L8.2 16.5H7.5V18.5Z" fill="#EFECE6"/>
  <circle cx="11.4" cy="7.9" r="0.85" fill="#C89B54"/>
</svg>
"""


def _build_knight_polygon() -> list[tuple[float, float]]:
    """Tessellate exact BrandMark.tsx knight SVG path into a closed 2D polygon."""
    pts: list[tuple[float, float]] = [
        (7.5, 18.5),
        (16.5, 18.5),
        (16.5, 16.5),
        (14.5, 16.5),
        (15.6, 10.6),
    ]
    # Cubic Bezier: (15.6, 10.6) -> C (16.0, 8.3) (14.3, 6.2) (12.0, 5.8)
    p0 = (15.6, 10.6)
    p1 = (16.0, 8.3)
    p2 = (14.3, 6.2)
    p3 = (12.0, 5.8)
    steps = 24
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = (
            (mt**3) * p0[0]
            + 3 * (mt**2) * t * p1[0]
            + 3 * mt * (t**2) * p2[0]
            + (t**3) * p3[0]
        )
        y = (
            (mt**3) * p0[1]
            + 3 * (mt**2) * t * p1[1]
            + 3 * mt * (t**2) * p2[1]
            + (t**3) * p3[1]
        )
        pts.append((x, y))

    pts.extend(
        [
            (10.3, 4.5),
            (9.5, 6.4),
            (7.2, 8.7),
            (8.4, 10.4),
            (10.8, 9.6),
            (9.4, 12.6),
            (8.2, 16.5),
            (7.5, 16.5),
        ]
    )
    return pts


KNIGHT_POLY = _build_knight_polygon()
KNIGHT_EDGES = [
    (KNIGHT_POLY[i], KNIGHT_POLY[(i + 1) % len(KNIGHT_POLY)])
    for i in range(len(KNIGHT_POLY))
]


def _point_in_knight(x: float, y: float) -> bool:
    if x < 7.0 or x > 16.6 or y < 4.4 or y > 18.6:
        return False
    inside = False
    for (x1, y1), (x2, y2) in KNIGHT_EDGES:
        if (y1 > y) != (y2 > y):
            x_intersect = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < x_intersect:
                inside = not inside
    return inside


def _signed_dist_rounded_rect(
    x: float, y: float, cx: float, cy: float, half_w: float, half_h: float, radius: float
) -> float:
    qx = abs(x - cx) - (half_w - radius)
    qy = abs(y - cy) - (half_h - radius)
    outside = math.hypot(max(qx, 0.0), max(qy, 0.0))
    inside = min(max(qx, qy), 0.0)
    return outside + inside - radius


def _sample_color(ux: float, uy: float) -> tuple[int, int, int]:
    """Evaluate exact Sightline Knight color at viewBox coordinate (ux, uy) in [0, 24]."""
    # Eye dot
    if (ux - 11.4) ** 2 + (uy - 7.9) ** 2 <= 0.85**2:
        return BRASS
    # Knight silhouette
    if _point_in_knight(ux, uy):
        return ALABASTER
    # Rounded brass frame: rect x=1.5..22.5 (center 12, half 10.5), rx=3.0, stroke-width=1.45
    sd = _signed_dist_rounded_rect(ux, uy, 12.0, 12.0, 10.5, 10.5, 3.0)
    if abs(sd) <= 0.725:
        return BRASS
    if sd < 0.0:
        return BG_FRAME
    return BG_OUTER


def _render_icon_rgb(size: int, *, scale: float, supersample: int = 3) -> bytes:
    """Render an opaque 24-bit RGB icon with supersampled anti-aliasing."""
    raw_rows = bytearray()
    inv_ss = 1.0 / supersample
    ss2 = supersample * supersample
    # Map pixel center in [0, size] into viewBox [0, 24] centered with given scale
    inv_scale = 24.0 / (size * scale)
    half_size = size * 0.5

    for py in range(size):
        raw_rows.append(0)  # PNG filter type 0 (None)
        for px in range(size):
            r_sum = 0
            g_sum = 0
            b_sum = 0
            for sy in range(supersample):
                vy = 12.0 + ((py + (sy + 0.5) * inv_ss) - half_size) * inv_scale
                for sx in range(supersample):
                    vx = 12.0 + ((px + (sx + 0.5) * inv_ss) - half_size) * inv_scale
                    r, g, b = _sample_color(vx, vy)
                    r_sum += r
                    g_sum += g
                    b_sum += b
            raw_rows.append(r_sum // ss2)
            raw_rows.append(g_sum // ss2)
            raw_rows.append(b_sum // ss2)
    return bytes(raw_rows)


def _write_png_rgb(path: Path, width: int, height: int, scanlines: bytes) -> None:
    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)  # 8-bit RGB (color_type=2, opaque)
    idat = zlib.compress(scanlines, level=9)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    path.write_bytes(png)


def generate_all(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "sightline-knight.svg").write_text(SVG_CONTENT, encoding="utf-8")

    specs = [
        ("icon-192.png", 192, 0.88, 3),
        ("icon-512.png", 512, 0.88, 2),
        # Maskable: 66% scale places the entire brass frame comfortably inside the W3C 80% safe circle
        ("icon-maskable-512.png", 512, 0.66, 2),
        # Apple touch icon: 180x180 opaque RGB (#141311 background)
        ("apple-touch-icon.png", 180, 0.80, 3),
    ]
    for filename, size, scale, ss in specs:
        scanlines = _render_icon_rgb(size, scale=scale, supersample=ss)
        _write_png_rgb(output_dir / filename, size, size, scanlines)
        print(f"Generated {output_dir / filename} ({size}x{size}, scale={scale})")


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    generate_all(repo_root / "frontend" / "public" / "icons")


if __name__ == "__main__":
    main()
