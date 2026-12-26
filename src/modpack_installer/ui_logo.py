from __future__ import annotations

import base64
import math
import struct
import sys
import tkinter as tk
import weakref
import zlib
from functools import lru_cache
from pathlib import Path
from typing import Optional

_COS30 = 0.8660254037844386

# Minimalist 4x4 geometric stone-facet grids (indices 0..3 into each face palette).
# Carefully balanced so the stone texture feels calm, intentional, and minimal.
_TOP_GRID: tuple[tuple[int, ...], ...] = (
    (0, 0, 1, 2),
    (1, 1, 0, 1),
    (2, 1, 1, 0),
    (1, 2, 3, 1),
)
_LEFT_GRID: tuple[tuple[int, ...], ...] = (
    (1, 0, 0, 1),
    (2, 1, 1, 0),
    (1, 2, 2, 1),
    (3, 2, 1, 2),
)
_RIGHT_GRID: tuple[tuple[int, ...], ...] = (
    (0, 1, 2, 1),
    (1, 0, 1, 2),
    (2, 1, 2, 3),
    (1, 2, 3, 2),
)

# Calm, refined minimalist stone palettes (RGB)
_TOP_PALETTE: tuple[tuple[int, int, int], ...] = (
    (215, 220, 226),  # #D7DCE2
    (207, 212, 218),  # #CFD4DA
    (196, 201, 208),  # #C4C9D0
    (188, 194, 202),  # #BCC2CA
)
_LEFT_PALETTE: tuple[tuple[int, int, int], ...] = (
    (158, 165, 174),  # #9EA5AE
    (149, 156, 165),  # #959CA5
    (139, 146, 155),  # #8B929B
    (131, 138, 148),  # #838A94
)
_RIGHT_PALETTE: tuple[tuple[int, int, int], ...] = (
    (117, 124, 134),  # #757C86
    (108, 115, 125),  # #6C737D
    (98, 105, 115),   # #626973
    (91, 98, 108),    # #5B626C
)

_CONTOUR_RGB = (70, 76, 84)     # #464C54
_HIGHLIGHT_RGB = (236, 239, 243)  # #ECEFF3


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _blend(
    dst: tuple[float, float, float, float],
    src_r: float,
    src_g: float,
    src_b: float,
    src_a: float,
) -> tuple[float, float, float, float]:
    """Porter-Duff 'source over' blending in normalized [0, 1] alpha."""
    if src_a <= 0.0:
        return dst
    dr, dg, db, da = dst
    out_a = src_a + da * (1.0 - src_a)
    if out_a <= 1e-6:
        return (0.0, 0.0, 0.0, 0.0)
    out_r = (src_r * src_a + dr * da * (1.0 - src_a)) / out_a
    out_g = (src_g * src_a + dg * da * (1.0 - src_a)) / out_a
    out_b = (src_b * src_a + db * da * (1.0 - src_a)) / out_a
    return (out_r, out_g, out_b, out_a)


def _rounded_rect_sdf(px: float, py: float, cx: float, cy: float, half: float, rad: float) -> float:
    qx = abs(px - cx) - (half - rad)
    qy = abs(py - cy) - (half - rad)
    ox = max(qx, 0.0)
    oy = max(qy, 0.0)
    return math.hypot(ox, oy) + min(max(qx, qy), 0.0) - rad


def _encode_png(width: int, height: int, rgba: bytearray) -> bytes:
    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)

    stride = width * 4
    raw = bytearray((stride + 1) * height)
    for y in range(height):
        raw_off = y * (stride + 1)
        src_off = y * stride
        raw[raw_off] = 0  # Filter type None
        raw[raw_off + 1 : raw_off + 1 + stride] = rgba[src_off : src_off + stride]

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + _chunk(b"IEND", b"")


def _sample_stone_face(
    u: float,
    v: float,
    grid: tuple[tuple[int, ...], ...],
    palette: tuple[tuple[int, int, int], ...],
    grad_bias: float,
) -> tuple[float, float, float]:
    iu = min(3, max(0, int(u * 4.0)))
    iv = min(3, max(0, int(v * 4.0)))
    r, g, b = palette[grid[iv][iu]]
    return (
        max(0.0, min(255.0, r + grad_bias)),
        max(0.0, min(255.0, g + grad_bias)),
        max(0.0, min(255.0, b + grad_bias)),
    )


def _dist_to_segment(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    vx = x2 - x1
    vy = y2 - y1
    denom = vx * vx + vy * vy
    if denom <= 1e-9:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * vx + (py - y1) * vy) / denom))
    return math.hypot(px - (x1 + t * vx), py - (y1 + t * vy))


def _render_stone_rgba(
    size: int = 64,
    *,
    with_badge: bool = False,
    badge_bg: Optional[tuple[int, int, int]] = None,
    badge_border: Optional[tuple[int, int, int]] = None,
) -> bytearray:
    """Render an original, ultra-minimal isometric stone-block logo as an RGBA buffer."""
    s = max(16, int(size))
    cx = s / 2.0
    cy = s / 2.0 + (s * 0.01 if with_badge else 0.0)
    radius = (0.37 if with_badge else 0.43) * s
    dx = radius * _COS30
    dy = radius * 0.5

    # Cube vertices
    v_t = (cx, cy - radius)
    v_tr = (cx + dx, cy - dy)
    v_br = (cx + dx, cy + dy)
    v_b = (cx, cy + radius)
    v_bl = (cx - dx, cy + dy)
    v_tl = (cx - dx, cy - dy)
    v_c = (cx, cy)

    outer_edges = (
        (v_t, v_tr),
        (v_tr, v_br),
        (v_br, v_b),
        (v_b, v_bl),
        (v_bl, v_tl),
        (v_tl, v_t),
    )
    contour_half = max(0.55, s * 0.014)
    seam_half = max(0.45, s * 0.010)

    b_bg = badge_bg or (249, 249, 249)
    b_border = badge_border or (229, 229, 229)
    badge_half = s * 0.48
    badge_rad = s * 0.22
    border_w = max(0.85, s * 0.018)

    rgba = bytearray(s * s * 4)
    sub_offsets = (0.25, 0.75)

    for y in range(s):
        for x in range(s):
            acc_r = acc_g = acc_b = acc_a = 0.0
            for oy in sub_offsets:
                py = y + oy
                for ox in sub_offsets:
                    px = x + ox
                    col = (0.0, 0.0, 0.0, 0.0)

                    # Optional Fluent rounded-square badge backdrop
                    if with_badge:
                        sd = _rounded_rect_sdf(px, py, s / 2.0, s / 2.0, badge_half, badge_rad)
                        if sd <= 0.0:
                            col = (float(b_bg[0]), float(b_bg[1]), float(b_bg[2]), 1.0)
                            if sd >= -border_w:
                                col = _blend(col, float(b_border[0]), float(b_border[1]), float(b_border[2]), 1.0)

                            # Ultra-subtle elliptical drop shadow directly below the cube
                            sh_dx = (px - cx) / (dx * 0.96)
                            sh_dy = (py - (v_b[1] - radius * 0.14)) / (radius * 0.26)
                            sh_d2 = sh_dx * sh_dx + sh_dy * sh_dy
                            if sh_d2 < 1.0:
                                sh_a = (1.0 - sh_d2) * 0.13
                                col = _blend(col, 0.0, 0.0, 0.0, sh_a)

                    # Isometric cube faces
                    rx = px - cx
                    ry = py - cy
                    drawn_face = False

                    # 1. Top face: P = T + u*(TR-T) + v*(TL-T)
                    u_t = 0.5 * ((ry + radius) / dy + rx / dx)
                    v_t_coord = 0.5 * ((ry + radius) / dy - rx / dx)
                    if 0.0 <= u_t <= 1.0 and 0.0 <= v_t_coord <= 1.0:
                        bias = (1.0 - (u_t + v_t_coord) * 0.5) * 8.0 - 3.0
                        fr, fg, fb = _sample_stone_face(u_t, v_t_coord, _TOP_GRID, _TOP_PALETTE, bias)
                        col = _blend(col, fr, fg, fb, 1.0)
                        drawn_face = True

                    # 2. Left face: P = TL + u*(C-TL) + v*(BL-TL)
                    if not drawn_face:
                        u_l = 1.0 + rx / dx
                        v_l = (ry + dy - u_l * dy) / radius
                        if 0.0 <= u_l <= 1.0 and 0.0 <= v_l <= 1.0:
                            bias = (1.0 - v_l) * 6.0 - 3.0
                            fr, fg, fb = _sample_stone_face(u_l, v_l, _LEFT_GRID, _LEFT_PALETTE, bias)
                            col = _blend(col, fr, fg, fb, 1.0)
                            drawn_face = True

                    # 3. Right face: P = C + u*(TR-C) + v*(B-C)
                    if not drawn_face:
                        u_r = rx / dx
                        v_r = (ry + u_r * dy) / radius
                        if 0.0 <= u_r <= 1.0 and 0.0 <= v_r <= 1.0:
                            bias = (1.0 - v_r) * 5.0 - 3.0
                            fr, fg, fb = _sample_stone_face(u_r, v_r, _RIGHT_GRID, _RIGHT_PALETTE, bias)
                            col = _blend(col, fr, fg, fb, 1.0)
                            drawn_face = True

                    # Crisp inner Y-seam highlight where the three faces meet
                    if drawn_face:
                        d_top_l = _dist_to_segment(px, py, v_tl[0], v_tl[1], v_c[0], v_c[1])
                        d_top_r = _dist_to_segment(px, py, v_tr[0], v_tr[1], v_c[0], v_c[1])
                        d_vert = _dist_to_segment(px, py, v_c[0], v_c[1], v_b[0], v_b[1])
                        if min(d_top_l, d_top_r) <= seam_half:
                            col = _blend(col, _HIGHLIGHT_RGB[0], _HIGHLIGHT_RGB[1], _HIGHLIGHT_RGB[2], 0.42)
                        elif d_vert <= seam_half * 0.85:
                            col = _blend(col, _CONTOUR_RGB[0], _CONTOUR_RGB[1], _CONTOUR_RGB[2], 0.28)

                    # Crisp dark-slate outer contour around the cube silhouette
                    min_edge = min(
                        _dist_to_segment(px, py, p1[0], p1[1], p2[0], p2[1])
                        for p1, p2 in outer_edges
                    )
                    if min_edge <= contour_half:
                        col = _blend(col, _CONTOUR_RGB[0], _CONTOUR_RGB[1], _CONTOUR_RGB[2], 0.82)

                    acc_r += col[0] * col[3]
                    acc_g += col[1] * col[3]
                    acc_b += col[2] * col[3]
                    acc_a += col[3]

            avg_a = acc_a * 0.25
            off = (y * s + x) * 4
            if avg_a > 1e-4:
                rgba[off] = max(0, min(255, int(round(acc_r / acc_a))))
                rgba[off + 1] = max(0, min(255, int(round(acc_g / acc_a))))
                rgba[off + 2] = max(0, min(255, int(round(acc_b / acc_a))))
                rgba[off + 3] = max(0, min(255, int(round(avg_a * 255.0))))
            else:
                rgba[off] = 0
                rgba[off + 1] = 0
                rgba[off + 2] = 0
                rgba[off + 3] = 0

    return rgba


@lru_cache(maxsize=32)
def render_stone_logo_png(
    size: int = 64,
    *,
    with_badge: bool = False,
    badge_bg: Optional[tuple[int, int, int]] = None,
    badge_border: Optional[tuple[int, int, int]] = None,
) -> bytes:
    """Render an original, ultra-minimal isometric stone-block logo as PNG bytes."""
    s = max(16, int(size))
    rgba = _render_stone_rgba(s, with_badge=with_badge, badge_bg=badge_bg, badge_border=badge_border)
    return _encode_png(s, s, rgba)


def _encode_dib_bmp_for_ico(size: int, rgba: bytearray) -> bytes:
    """Encode a 32-bit BGRA bottom-up DIB BMP + 1-bit AND mask for Win32 .ico resources."""
    and_row_bytes = ((size + 31) // 32) * 4
    pixel_data = bytearray(size * size * 4)
    and_mask = bytearray(and_row_bytes * size)

    for y in range(size):
        src_y = size - 1 - y  # bottom-up storage
        dst_row_off = y * size * 4
        src_row_off = src_y * size * 4
        mask_row_off = y * and_row_bytes
        for x in range(size):
            si = src_row_off + x * 4
            di = dst_row_off + x * 4
            r, g, b, a = rgba[si], rgba[si + 1], rgba[si + 2], rgba[si + 3]
            pixel_data[di] = b
            pixel_data[di + 1] = g
            pixel_data[di + 2] = r
            pixel_data[di + 3] = a
            if a < 128:
                and_mask[mask_row_off + (x >> 3)] |= 0x80 >> (x & 7)

    bi_size_image = len(pixel_data) + len(and_mask)
    header = struct.pack(
        "<IIIHHIIIIII",
        40,              # biSize (BITMAPINFOHEADER)
        size,            # biWidth
        size * 2,        # biHeight (XOR + AND mask)
        1,               # biPlanes
        32,              # biBitCount
        0,               # biCompression (BI_RGB)
        bi_size_image,   # biSizeImage
        0,               # biXPelsPerMeter
        0,               # biYPelsPerMeter
        0,               # biClrUsed
        0,               # biClrImportant
    )
    return header + bytes(pixel_data) + bytes(and_mask)


def render_stone_logo_ico(sizes: tuple[int, ...] = (16, 24, 32, 48, 64, 128, 256)) -> bytes:
    """Render a Win32 spec-compliant multi-resolution .ico (32-bit DIB BMP for <256, PNG for 256)."""
    blobs: list[tuple[int, bytes]] = []
    for sz in sizes:
        s = int(sz)
        if s >= 256:
            blobs.append((s, render_stone_logo_png(s, with_badge=False)))
        else:
            rgba = _render_stone_rgba(s, with_badge=False)
            blobs.append((s, _encode_dib_bmp_for_ico(s, rgba)))

    icondir = struct.pack("<HHH", 0, 1, len(blobs))
    offset = 6 + 16 * len(blobs)
    entries = bytearray()
    for s, blob in blobs:
        w_byte = 0 if s >= 256 else s
        h_byte = 0 if s >= 256 else s
        entries += struct.pack("<BBBBHHII", w_byte, h_byte, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)

    return icondir + bytes(entries) + b"".join(blob for _, blob in blobs)


def save_stone_logo_ico(dest: Path, sizes: tuple[int, ...] = (16, 24, 32, 48, 64, 128, 256)) -> Path:
    """Save the Win32 spec-compliant multi-resolution stone-block .ico to disk."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(render_stone_logo_ico(sizes))
    return dest


# Per-root PhotoImage cache keyed by root widget to avoid cross-interpreter reuse
_PHOTO_CACHE: weakref.WeakKeyDictionary[tk.Misc, dict[tuple, tk.PhotoImage]] = weakref.WeakKeyDictionary()


def get_stone_logo_photo(
    master: tk.Misc,
    size: int = 64,
    *,
    with_badge: bool = False,
    badge_bg_hex: Optional[str] = None,
    badge_border_hex: Optional[str] = None,
) -> tk.PhotoImage:
    """Return a cached Tk PhotoImage of the minimal stone-block logo for the given widget tree."""
    root = master.winfo_toplevel()
    cache = _PHOTO_CACHE.get(root)
    if cache is None:
        cache = {}
        _PHOTO_CACHE[root] = cache

    key = (int(size), bool(with_badge), badge_bg_hex, badge_border_hex)
    cached = cache.get(key)
    if cached is not None:
        return cached

    bg_rgb = _hex_to_rgb(badge_bg_hex) if badge_bg_hex else None
    border_rgb = _hex_to_rgb(badge_border_hex) if badge_border_hex else None
    png = render_stone_logo_png(
        size=int(size),
        with_badge=with_badge,
        badge_bg=bg_rgb,
        badge_border=border_rgb,
    )
    photo = tk.PhotoImage(master=root, data=base64.b64encode(png))
    cache[key] = photo
    return photo


def apply_window_icon(root: tk.Tk) -> None:
    """Set the minimal stone-block logo as the window titlebar and taskbar icon."""
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        try:
            root.iconbitmap(default=sys.executable)
        except Exception:
            pass
    try:
        icon64 = get_stone_logo_photo(root, size=64, with_badge=False)
        icon32 = get_stone_logo_photo(root, size=32, with_badge=False)
        root._app_logo_icons = (icon64, icon32)  # Prevent garbage collection
        root.iconphoto(True, icon64, icon32)
    except tk.TclError:
        pass
