#!/usr/bin/env python3
"""
Sunday 6 December 2026 — Newspaper Front Page Renderer (1024x1024 PNG)
Self-contained Python standard library implementation:
- Custom TrueType (.ttf) parser (cmap, glyf simple & composite, hmtx, kern)
- Exact 4x4 supersampled scanline glyph & vector polygon rasterizer
- Deterministic anti-aliased 2D illustration & cartography engine
- Strict text-box overlap & card-bounds verification gate
"""

import math
import os
import struct
import zlib


# =============================================================================
# 1. DETERMINISTIC PNG ENCODER (RGB, 8-bit)
# =============================================================================

def write_png(path, width, height, rgb):
    def chunk(tag, payload):
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    raw = bytearray((width * 3 + 1) * height)
    stride = width * 3
    out_stride = stride + 1
    for y in range(height):
        raw[y * out_stride] = 0  # Filter type 0 (None)
        src = y * stride
        dst = y * out_stride + 1
        raw[dst:dst + stride] = rgb[src:src + stride]

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    comp = zlib.compress(bytes(raw), 9)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", comp)
        + chunk(b"IEND", b"")
    )
    with open(path, "wb") as f:
        f.write(png)


# =============================================================================
# 2. TRUETYPE FONT PARSER & 4x4 SUPERSAMPLED RASTERIZER
# =============================================================================

class TTFFont:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.data = f.read()
        self.tables = {}
        num_tables = struct.unpack(">H", self.data[4:6])[0]
        for i in range(num_tables):
            off = 12 + i * 16
            tag = self.data[off:off + 4].decode("latin1")
            _, toff, tlen = struct.unpack(">III", self.data[off + 4:off + 16])
            self.tables[tag] = (toff, tlen)

        head_off, _ = self.tables["head"]
        self.units_per_em = struct.unpack(">H", self.data[head_off + 18:head_off + 20])[0]
        self.loc_format = struct.unpack(">h", self.data[head_off + 50:head_off + 52])[0]

        hhea_off, _ = self.tables["hhea"]
        self.ascent, self.descent, self.line_gap = struct.unpack(
            ">hhh", self.data[hhea_off + 4:hhea_off + 10]
        )
        self.num_hmetrics = struct.unpack(">H", self.data[hhea_off + 34:hhea_off + 36])[0]

        maxp_off, _ = self.tables["maxp"]
        self.num_glyphs = struct.unpack(">H", self.data[maxp_off + 4:maxp_off + 6])[0]

        self._parse_hmtx()
        self._parse_loca()
        self._parse_cmap()
        self._parse_kern()
        self._contour_cache = {}
        self._bitmap_cache = {}

    def _parse_hmtx(self):
        off, _ = self.tables["hmtx"]
        self.advances = [0] * self.num_glyphs
        self.lsbs = [0] * self.num_glyphs
        pos = off
        last_adv = 0
        for g in range(self.num_glyphs):
            if g < self.num_hmetrics:
                adv, lsb = struct.unpack(">Hh", self.data[pos:pos + 4])
                pos += 4
                last_adv = adv
                self.advances[g] = adv
                self.lsbs[g] = lsb
            else:
                lsb = struct.unpack(">h", self.data[pos:pos + 2])[0]
                pos += 2
                self.advances[g] = last_adv
                self.lsbs[g] = lsb

    def _parse_loca(self):
        off, _ = self.tables["loca"]
        n = self.num_glyphs + 1
        if self.loc_format == 0:
            vals = struct.unpack(f">{n}H", self.data[off:off + 2 * n])
            self.loca = [v * 2 for v in vals]
        else:
            self.loca = list(struct.unpack(f">{n}I", self.data[off:off + 4 * n]))

    def _parse_cmap(self):
        off, _ = self.tables["cmap"]
        _, num_sub = struct.unpack(">HH", self.data[off:off + 4])
        self.cmap = {}
        fmt12_off = None
        fmt4_off = None
        for i in range(num_sub):
            pid, eid, sub_off = struct.unpack(">HHI", self.data[off + 4 + i * 8:off + 12 + i * 8])
            abs_off = off + sub_off
            fmt = struct.unpack(">H", self.data[abs_off:abs_off + 2])[0]
            if fmt == 12 and (pid in (0, 3)):
                fmt12_off = abs_off
            elif fmt == 4 and (pid in (0, 3)) and fmt4_off is None:
                fmt4_off = abs_off

        if fmt12_off is not None:
            n_groups = struct.unpack(">I", self.data[fmt12_off + 12:fmt12_off + 16])[0]
            pos = fmt12_off + 16
            for _ in range(n_groups):
                start_cc, end_cc, start_gid = struct.unpack(">III", self.data[pos:pos + 12])
                pos += 12
                if start_cc <= 0x3000:
                    limit = min(end_cc, 0x3000)
                    for cc in range(start_cc, limit + 1):
                        self.cmap[cc] = start_gid + (cc - start_cc)
        elif fmt4_off is not None:
            seg_count = struct.unpack(">H", self.data[fmt4_off + 6:fmt4_off + 8])[0] // 2
            pos = fmt4_off + 14
            end_codes = struct.unpack(f">{seg_count}H", self.data[pos:pos + 2 * seg_count])
            pos += 2 * seg_count + 2
            start_codes = struct.unpack(f">{seg_count}H", self.data[pos:pos + 2 * seg_count])
            pos += 2 * seg_count
            id_deltas = struct.unpack(f">{seg_count}h", self.data[pos:pos + 2 * seg_count])
            pos += 2 * seg_count
            id_range_pos = pos
            id_ranges = struct.unpack(f">{seg_count}H", self.data[pos:pos + 2 * seg_count])
            for i in range(seg_count):
                sc, ec, delta, ro = start_codes[i], end_codes[i], id_deltas[i], id_ranges[i]
                if sc == 0xFFFF:
                    break
                for cc in range(sc, min(ec, 0x3000) + 1):
                    if ro == 0:
                        gid = (cc + delta) & 0xFFFF
                    else:
                        idx = id_range_pos + 2 * i + ro + 2 * (cc - sc)
                        gid = struct.unpack(">H", self.data[idx:idx + 2])[0]
                        if gid != 0:
                            gid = (gid + delta) & 0xFFFF
                    self.cmap[cc] = gid

    def _parse_kern(self):
        self.kern = {}
        if "kern" not in self.tables:
            return
        off, length = self.tables["kern"]
        if length < 4:
            return
        ver, n_tables = struct.unpack(">HH", self.data[off:off + 4])
        if ver != 0:
            return
        pos = off + 4
        for _ in range(n_tables):
            if pos + 6 > off + length:
                break
            _, sub_len, coverage = struct.unpack(">HHH", self.data[pos:pos + 6])
            fmt = coverage >> 8
            horizontal = coverage & 1
            if fmt == 0 and horizontal and pos + 14 <= off + length:
                n_pairs = struct.unpack(">H", self.data[pos + 6:pos + 8])[0]
                p = pos + 14
                end_p = min(off + length, p + n_pairs * 6)
                while p + 6 <= end_p:
                    left, right, val = struct.unpack(">HHh", self.data[p:p + 6])
                    self.kern[(left << 16) | right] = val
                    p += 6
            if sub_len == 0:
                break
            pos += sub_len

    def glyph_id(self, ch):
        return self.cmap.get(ord(ch), 0)

    def get_contours(self, gid):
        if gid in self._contour_cache:
            return self._contour_cache[gid]
        glyf_off, _ = self.tables["glyf"]
        g0 = self.loca[gid]
        g1 = self.loca[gid + 1]
        if g0 == g1:
            self._contour_cache[gid] = []
            return []

        pos = glyf_off + g0
        num_contours = struct.unpack(">h", self.data[pos:pos + 2])[0]
        pos += 10  # skip numContours + bbox

        if num_contours >= 0:
            end_pts = struct.unpack(f">{num_contours}H", self.data[pos:pos + 2 * num_contours])
            pos += 2 * num_contours
            instr_len = struct.unpack(">H", self.data[pos:pos + 2])[0]
            pos += 2 + instr_len
            n_pts = end_pts[-1] + 1 if num_contours > 0 else 0

            flags = []
            while len(flags) < n_pts:
                fl = self.data[pos]
                pos += 1
                flags.append(fl)
                if fl & 0x08:
                    rep = self.data[pos]
                    pos += 1
                    flags.extend([fl] * rep)

            xs = []
            x = 0
            for fl in flags:
                if fl & 0x02:
                    dx = self.data[pos]
                    pos += 1
                    x += dx if (fl & 0x10) else -dx
                else:
                    if not (fl & 0x10):
                        dx = struct.unpack(">h", self.data[pos:pos + 2])[0]
                        pos += 2
                        x += dx
                xs.append(x)

            ys = []
            y = 0
            for fl in flags:
                if fl & 0x04:
                    dy = self.data[pos]
                    pos += 1
                    y += dy if (fl & 0x20) else -dy
                else:
                    if not (fl & 0x20):
                        dy = struct.unpack(">h", self.data[pos:pos + 2])[0]
                        pos += 2
                        y += dy
                ys.append(y)

            contours = []
            start = 0
            for ep in end_pts:
                pts = [(xs[i], ys[i], bool(flags[i] & 0x01)) for i in range(start, ep + 1)]
                contours.append(self._flatten_contour(pts))
                start = ep + 1
            self._contour_cache[gid] = contours
            return contours
        else:
            # Composite glyph
            contours = []
            while True:
                flags, comp_gid = struct.unpack(">HH", self.data[pos:pos + 4])
                pos += 4
                if flags & 0x0001:  # ARG_1_AND_2_ARE_WORDS
                    if flags & 0x0002:
                        dx, dy = struct.unpack(">hh", self.data[pos:pos + 4])
                    else:
                        dx, dy = 0, 0
                    pos += 4
                else:
                    if flags & 0x0002:
                        dx, dy = struct.unpack(">bb", self.data[pos:pos + 2])
                    else:
                        dx, dy = 0, 0
                    pos += 2

                xx, xy, yx, yy = 1.0, 0.0, 0.0, 1.0
                if flags & 0x0008:  # WE_HAVE_A_SCALE
                    s = struct.unpack(">h", self.data[pos:pos + 2])[0] / 16384.0
                    xx = yy = s
                    pos += 2
                elif flags & 0x0040:  # WE_HAVE_AN_X_AND_Y_SCALE
                    s1, s2 = struct.unpack(">hh", self.data[pos:pos + 4])
                    xx, yy = s1 / 16384.0, s2 / 16384.0
                    pos += 4
                elif flags & 0x0080:  # WE_HAVE_A_TWO_BY_TWO
                    a, b, c, d = struct.unpack(">hhhh", self.data[pos:pos + 8])
                    xx, xy, yx, yy = a / 16384.0, b / 16384.0, c / 16384.0, d / 16384.0
                    pos += 8

                for sub in self.get_contours(comp_gid):
                    tc = [(px * xx + py * yx + dx, px * xy + py * yy + dy) for (px, py) in sub]
                    contours.append(tc)

                if not (flags & 0x0020):  # MORE_COMPONENTS
                    break
            self._contour_cache[gid] = contours
            return contours

    @staticmethod
    def _flatten_contour(pts):
        n = len(pts)
        if n == 0:
            return []
        # Expand implicit on-curve midpoints
        exp = []
        for i in range(n):
            p = pts[i]
            nxt = pts[(i + 1) % n]
            exp.append(p)
            if (not p[2]) and (not nxt[2]):
                exp.append(((p[0] + nxt[0]) * 0.5, (p[1] + nxt[1]) * 0.5, True))

        # Ensure first point is on-curve
        if not exp[0][2]:
            for idx, pt in enumerate(exp):
                if pt[2]:
                    exp = exp[idx:] + exp[:idx]
                    break
            else:
                mid = ((exp[0][0] + exp[-1][0]) * 0.5, (exp[0][1] + exp[-1][1]) * 0.5, True)
                exp = [mid] + exp

        poly = []
        i = 0
        m = len(exp)
        steps = 8
        while i < m:
            p0 = exp[i]
            p1 = exp[(i + 1) % m]
            if p1[2]:
                poly.append((p0[0], p0[1]))
                i += 1
            else:
                p2 = exp[(i + 2) % m]
                poly.append((p0[0], p0[1]))
                for s in range(1, steps):
                    t = s / steps
                    mt = 1.0 - t
                    qx = mt * mt * p0[0] + 2.0 * mt * t * p1[0] + t * t * p2[0]
                    qy = mt * mt * p0[1] + 2.0 * mt * t * p1[1] + t * t * p2[1]
                    poly.append((qx, qy))
                i += 2
        return poly

    def measure_width(self, text, size_px):
        if not text:
            return 0.0
        scale = size_px / self.units_per_em
        total = 0.0
        prev_gid = None
        for ch in text:
            gid = self.glyph_id(ch)
            if prev_gid is not None:
                total += self.kern.get((prev_gid << 16) | gid, 0) * scale
            total += self.advances[gid] * scale
            prev_gid = gid
        return total

    def rasterize_glyph(self, gid, size_px, phase_q=0, shear=0.0):
        """4x4 supersampled non-zero winding scanline rasterizer."""
        size_key = int(round(size_px * 4))
        shear_key = int(round(shear * 100))
        key = (gid, size_key, phase_q, shear_key)
        if key in self._bitmap_cache:
            return self._bitmap_cache[key]

        contours = self.get_contours(gid)
        if not contours:
            res = (0, 0, 0, 0, b"")
            self._bitmap_cache[key] = res
            return res

        scale = (size_key / 4.0) / self.units_per_em
        sub_offset = phase_q * 0.25

        # Transform font units -> pixel coords (baseline at y=0, y向下)
        edges = []
        min_x = 1e9
        max_x = -1e9
        min_y = 1e9
        max_y = -1e9
        for poly in contours:
            plen = len(poly)
            if plen < 2:
                continue
            tpts = []
            for fx, fy in poly:
                sy = -fy * scale
                sx = fx * scale - shear * sy + sub_offset
                if sx < min_x:
                    min_x = sx
                if sx > max_x:
                    max_x = sx
                if sy < min_y:
                    min_y = sy
                if sy > max_y:
                    max_y = sy
                tpts.append((sx, sy))
            for i in range(plen):
                x0, y0 = tpts[i]
                x1, y1 = tpts[(i + 1) % plen]
                if y0 == y1:
                    continue
                if y0 < y1:
                    edges.append((y0, y1, x0, (x1 - x0) / (y1 - y0), 1))
                else:
                    edges.append((y1, y0, x1, (x0 - x1) / (y0 - y1), -1))

        if not edges:
            res = (0, 0, 0, 0, b"")
            self._bitmap_cache[key] = res
            return res

        ix0 = int(math.floor(min_x))
        iy0 = int(math.floor(min_y))
        ix1 = int(math.ceil(max_x))
        iy1 = int(math.ceil(max_y))
        w = max(1, ix1 - ix0)
        h = max(1, iy1 - iy0)
        sw = w * 4
        counts = [0] * (w * h)

        # 4x vertical sub-scanlines x 4x horizontal sub-columns = 16 samples/pixel
        for py in range(h):
            row_off = py * w
            for sr in range(4):
                scan_y = iy0 + py + (sr + 0.5) * 0.25
                crossings = []
                for ey0, ey1, ex0, inv_slope, wind in edges:
                    if ey0 <= scan_y < ey1:
                        cx = ex0 + (scan_y - ey0) * inv_slope
                        crossings.append((cx, wind))
                if not crossings:
                    continue
                crossings.sort(key=lambda item: item[0])

                # Convert non-zero winding spans to sub-column [0..sw] intervals
                w_acc = 0
                span_start = 0.0
                for cx, wind in crossings:
                    prev_w = w_acc
                    w_acc += wind
                    if prev_w == 0 and w_acc != 0:
                        span_start = cx
                    elif prev_w != 0 and w_acc == 0:
                        # Sub-column sample center is ix0 + (sc + 0.5) * 0.25 >= span_start
                        # => sc >= (span_start - ix0) * 4 - 0.5
                        sc0 = int(math.ceil((span_start - ix0) * 4.0 - 0.5))
                        sc1 = int(math.ceil((cx - ix0) * 4.0 - 0.5))
                        if sc0 < 0:
                            sc0 = 0
                        if sc1 > sw:
                            sc1 = sw
                        for sc in range(sc0, sc1):
                            counts[row_off + (sc >> 2)] += 1

        alpha = bytearray((c * 255 + 8) >> 4 for c in counts)
        res = (ix0, iy0, w, h, bytes(alpha))
        self._bitmap_cache[key] = res
        return res


# =============================================================================
# 3. 2D ANTI-ALIASED CANVAS & STRICT TEXT OVERLAP VERIFIER
# =============================================================================

def hex_rgb(h):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def lerp_rgb(c1, c2, t):
    if t <= 0.0:
        return c1
    if t >= 1.0:
        return c2
    mt = 1.0 - t
    return (
        int(c1[0] * mt + c2[0] * t + 0.5),
        int(c1[1] * mt + c2[1] * t + 0.5),
        int(c1[2] * mt + c2[2] * t + 0.5),
    )


class Canvas:
    def __init__(self, width, height, bg=(247, 244, 237)):
        self.w = width
        self.h = height
        self.buf = bytearray(bytes(bg) * (width * height))
        self.clip = (0, 0, width, height)
        self.text_boxes = []
        self.overflows = []

    def set_clip(self, x0, y0, x1, y1):
        self.clip = (
            max(0, int(x0)),
            max(0, int(y0)),
            min(self.w, int(x1)),
            min(self.h, int(y1)),
        )

    def reset_clip(self):
        self.clip = (0, 0, self.w, self.h)

    def blend_pixel(self, x, y, color, alpha):
        cx0, cy0, cx1, cy1 = self.clip
        if x < cx0 or x >= cx1 or y < cy0 or y >= cy1 or alpha <= 0:
            return
        idx = (y * self.w + x) * 3
        if alpha >= 255:
            self.buf[idx] = color[0]
            self.buf[idx + 1] = color[1]
            self.buf[idx + 2] = color[2]
        else:
            inv = 255 - alpha
            self.buf[idx] = (self.buf[idx] * inv + color[0] * alpha + 127) // 255
            self.buf[idx + 1] = (self.buf[idx + 1] * inv + color[1] * alpha + 127) // 255
            self.buf[idx + 2] = (self.buf[idx + 2] * inv + color[2] * alpha + 127) // 255

    def fill_rect(self, x0, y0, x1, y1, color, alpha=255):
        cx0, cy0, cx1, cy1 = self.clip
        ix0 = max(cx0, int(round(x0)))
        iy0 = max(cy0, int(round(y0)))
        ix1 = min(cx1, int(round(x1)))
        iy1 = min(cy1, int(round(y1)))
        if ix0 >= ix1 or iy0 >= iy1:
            return
        if alpha >= 255:
            row_bytes = bytes(color) * (ix1 - ix0)
            span = len(row_bytes)
            w3 = self.w * 3
            for y in range(iy0, iy1):
                start = y * w3 + ix0 * 3
                self.buf[start:start + span] = row_bytes
        else:
            inv = 255 - alpha
            cr, cg, cb = color[0] * alpha, color[1] * alpha, color[2] * alpha
            w3 = self.w * 3
            for y in range(iy0, iy1):
                idx = y * w3 + ix0 * 3
                for _ in range(ix1 - ix0):
                    self.buf[idx] = (self.buf[idx] * inv + cr + 127) // 255
                    self.buf[idx + 1] = (self.buf[idx + 1] * inv + cg + 127) // 255
                    self.buf[idx + 2] = (self.buf[idx + 2] * inv + cb + 127) // 255
                    idx += 3

    def stroke_rect(self, x0, y0, x1, y1, color, width=1):
        w = int(max(1, round(width)))
        self.fill_rect(x0, y0, x1, y0 + w, color)
        self.fill_rect(x0, y1 - w, x1, y1, color)
        self.fill_rect(x0, y0 + w, x0 + w, y1 - w, color)
        self.fill_rect(x1 - w, y0 + w, x1, y1 - w, color)

    def fill_vgrad(self, x0, y0, x1, y1, stops):
        """stops: list of (t in 0..1, rgb_tuple)"""
        cx0, cy0, cx1, cy1 = self.clip
        ix0 = max(cx0, int(round(x0)))
        iy0 = max(cy0, int(round(y0)))
        ix1 = min(cx1, int(round(x1)))
        iy1 = min(cy1, int(round(y1)))
        if ix0 >= ix1 or iy0 >= iy1:
            return
        denom = max(1.0, float(y1 - y0 - 1))
        w3 = self.w * 3
        span_px = ix1 - ix0
        for y in range(iy0, iy1):
            t = max(0.0, min(1.0, (y - y0) / denom))
            col = stops[-1][1]
            for i in range(len(stops) - 1):
                t0, c0 = stops[i]
                t1, c1 = stops[i + 1]
                if t <= t1:
                    lt = (t - t0) / max(1e-6, t1 - t0)
                    col = lerp_rgb(c0, c1, lt)
                    break
            row_bytes = bytes(col) * span_px
            start = y * w3 + ix0 * 3
            self.buf[start:start + span_px * 3] = row_bytes

    def add_glow(self, cx, cy, radius, color, strength=0.75):
        """Smooth radial additive/screen light source glow."""
        cx0, cy0, cx1, cy1 = self.clip
        ix0 = max(cx0, int(math.floor(cx - radius)))
        iy0 = max(cy0, int(math.floor(cy - radius)))
        ix1 = min(cx1, int(math.ceil(cx + radius)))
        iy1 = min(cy1, int(math.ceil(cy + radius)))
        r2 = radius * radius
        if r2 <= 0:
            return
        w3 = self.w * 3
        cr, cg, cb = color
        for y in range(iy0, iy1):
            dy = y + 0.5 - cy
            dy2 = dy * dy
            for x in range(ix0, ix1):
                dx = x + 0.5 - cx
                d2 = dx * dx + dy2
                if d2 >= r2:
                    continue
                falloff = 1.0 - math.sqrt(d2 / r2)
                a = falloff * falloff * strength
                idx = y * w3 + x * 3
                # Screen-like warm blend
                self.buf[idx] = min(255, int(self.buf[idx] + (cr - self.buf[idx] * 0.35) * a))
                self.buf[idx + 1] = min(255, int(self.buf[idx + 1] + (cg - self.buf[idx + 1] * 0.35) * a))
                self.buf[idx + 2] = min(255, int(self.buf[idx + 2] + (cb - self.buf[idx + 2] * 0.35) * a))

    def add_paper_grain(self, x0, y0, x1, y1, amp=3):
        """Deterministic subtle texture for atmospheric realism."""
        cx0, cy0, cx1, cy1 = self.clip
        ix0, iy0 = max(cx0, int(x0)), max(cy0, int(y0))
        ix1, iy1 = min(cx1, int(x1)), min(cy1, int(y1))
        w3 = self.w * 3
        for y in range(iy0, iy1):
            yh = (y * 668265263) & 0xFFFFFFFF
            idx = y * w3 + ix0 * 3
            for x in range(ix0, ix1):
                h = ((x * 374761393) ^ yh) & 0xFFFFFFFF
                h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
                delta = ((h >> 24) % (2 * amp + 1)) - amp
                if delta != 0:
                    r = self.buf[idx] + delta
                    g = self.buf[idx + 1] + delta
                    b = self.buf[idx + 2] + delta
                    self.buf[idx] = 0 if r < 0 else (255 if r > 255 else r)
                    self.buf[idx + 1] = 0 if g < 0 else (255 if g > 255 else g)
                    self.buf[idx + 2] = 0 if b < 0 else (255 if b > 255 else b)
                idx += 3

    def water_reflect(self, x0, y_horizon, x1, y_bottom, opacity=0.30, ripple=1.6):
        """Vertical reflection of scene above y_horizon onto water below at given opacity."""
        cx0, cy0, cx1, cy1 = self.clip
        ix0 = max(cx0, int(round(x0)))
        ix1 = min(cx1, int(round(x1)))
        yh = int(round(y_horizon))
        iy1 = min(cy1, int(round(y_bottom)))
        w3 = self.w * 3
        alpha_base = int(opacity * 255)
        height_water = max(1, iy1 - yh)
        for y in range(max(cy0, yh), iy1):
            dy = y - yh
            src_y = yh - 1 - dy
            if src_y < cy0:
                src_y = cy0
            fade = 1.0 - 0.35 * (dy / height_water)
            a = int(alpha_base * fade)
            inv = 255 - a
            dx_shift = int(round(math.sin(dy * 0.75) * ripple))
            for x in range(ix0, ix1):
                sx = min(ix1 - 1, max(ix0, x + dx_shift))
                sidx = src_y * w3 + sx * 3
                didx = y * w3 + x * 3
                self.buf[didx] = (self.buf[didx] * inv + self.buf[sidx] * a + 127) // 255
                self.buf[didx + 1] = (self.buf[didx + 1] * inv + self.buf[sidx + 1] * a + 127) // 255
                self.buf[didx + 2] = (self.buf[didx + 2] * inv + self.buf[sidx + 2] * a + 127) // 255

    def fill_circle_aa(self, cx, cy, r, color, alpha=255):
        cx0, cy0, cx1, cy1 = self.clip
        ix0 = max(cx0, int(math.floor(cx - r - 1)))
        iy0 = max(cy0, int(math.floor(cy - r - 1)))
        ix1 = min(cx1, int(math.ceil(cx + r + 1)))
        iy1 = min(cy1, int(math.ceil(cy + r + 1)))
        r_in = max(0.0, r - 0.75)
        r_out = r + 0.75
        rin2 = r_in * r_in
        rout2 = r_out * r_out
        r2 = r * r
        for y in range(iy0, iy1):
            dy = y + 0.5 - cy
            dy2 = dy * dy
            for x in range(ix0, ix1):
                dx = x + 0.5 - cx
                d2 = dx * dx + dy2
                if d2 <= rin2:
                    self.blend_pixel(x, y, color, alpha)
                elif d2 < rout2:
                    hits = 0
                    for sr in range(4):
                        sy = y + (sr + 0.5) * 0.25 - cy
                        sy2 = sy * sy
                        for sc in range(4):
                            sx = x + (sc + 0.5) * 0.25 - cx
                            if sx * sx + sy2 <= r2:
                                hits += 1
                    if hits:
                        self.blend_pixel(x, y, color, (alpha * hits + 8) >> 4)

    def stroke_circle_aa(self, cx, cy, r, thickness, color, alpha=255):
        cx0, cy0, cx1, cy1 = self.clip
        ro = r + thickness * 0.5
        ri = max(0.0, r - thickness * 0.5)
        ix0 = max(cx0, int(math.floor(cx - ro - 1)))
        iy0 = max(cy0, int(math.floor(cy - ro - 1)))
        ix1 = min(cx1, int(math.ceil(cx + ro + 1)))
        iy1 = min(cy1, int(math.ceil(cy + ro + 1)))
        ro2 = ro * ro
        ri2 = ri * ri
        max2 = (ro + 0.8) ** 2
        min2 = max(0.0, ri - 0.8) ** 2
        for y in range(iy0, iy1):
            dy = y + 0.5 - cy
            dy2 = dy * dy
            for x in range(ix0, ix1):
                dx = x + 0.5 - cx
                d2 = dx * dx + dy2
                if d2 > max2 or d2 < min2:
                    continue
                hits = 0
                for sr in range(4):
                    sy = y + (sr + 0.5) * 0.25 - cy
                    sy2 = sy * sy
                    for sc in range(4):
                        sx = x + (sc + 0.5) * 0.25 - cx
                        sd2 = sx * sx + sy2
                        if ri2 <= sd2 <= ro2:
                            hits += 1
                if hits:
                    self.blend_pixel(x, y, color, (alpha * hits + 8) >> 4)

    def fill_rrect_aa(self, x0, y0, x1, y1, radius, color, alpha=255):
        r = min(radius, (x1 - x0) * 0.5, (y1 - y0) * 0.5)
        cx0, cy0, cx1, cy1 = self.clip
        ix0 = max(cx0, int(math.floor(x0)))
        iy0 = max(cy0, int(math.floor(y0)))
        ix1 = min(cx1, int(math.ceil(x1)))
        iy1 = min(cy1, int(math.ceil(y1)))
        r2 = r * r
        for y in range(iy0, iy1):
            for x in range(ix0, ix1):
                # Fast interior check
                if (x0 + r <= x and x + 1 <= x1 - r and y0 <= y and y + 1 <= y1) or (
                    x0 <= x and x + 1 <= x1 and y0 + r <= y and y + 1 <= y1 - r
                ):
                    self.blend_pixel(x, y, color, alpha)
                    continue
                hits = 0
                for sr in range(4):
                    sy = y + (sr + 0.5) * 0.25
                    if sy < y0 or sy > y1:
                        continue
                    cy_c = y0 + r if sy < y0 + r else (y1 - r if sy > y1 - r else sy)
                    dy2 = (sy - cy_c) ** 2
                    for sc in range(4):
                        sx = x + (sc + 0.5) * 0.25
                        if sx < x0 or sx > x1:
                            continue
                        cx_c = x0 + r if sx < x0 + r else (x1 - r if sx > x1 - r else sx)
                        if (sx - cx_c) ** 2 + dy2 <= r2:
                            hits += 1
                if hits:
                    self.blend_pixel(x, y, color, (alpha * hits + 8) >> 4)

    def stroke_rrect_aa(self, x0, y0, x1, y1, radius, border_w, border_col, fill_col=None):
        self.fill_rrect_aa(x0, y0, x1, y1, radius, border_col)
        if fill_col is not None:
            self.fill_rrect_aa(
                x0 + border_w,
                y0 + border_w,
                x1 - border_w,
                y1 - border_w,
                max(0.0, radius - border_w),
                fill_col,
            )

    def fill_poly_aa(self, pts, color, alpha=255):
        """4x4 supersampled anti-aliased polygon fill."""
        n = len(pts)
        if n < 3:
            return
        cx0, cy0, cx1, cy1 = self.clip
        min_x = min(p[0] for p in pts)
        max_x = max(p[0] for p in pts)
        min_y = min(p[1] for p in pts)
        max_y = max(p[1] for p in pts)
        ix0 = max(cx0, int(math.floor(min_x)))
        iy0 = max(cy0, int(math.floor(min_y)))
        ix1 = min(cx1, int(math.ceil(max_x)))
        iy1 = min(cy1, int(math.ceil(max_y)))
        if ix0 >= ix1 or iy0 >= iy1:
            return

        edges = []
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            if y0 == y1:
                continue
            if y0 < y1:
                edges.append((y0, y1, x0, (x1 - x0) / (y1 - y0), 1))
            else:
                edges.append((y1, y0, x1, (x0 - x1) / (y0 - y1), -1))

        w = ix1 - ix0
        sw = w * 4
        for py in range(iy0, iy1):
            row_counts = [0] * w
            for sr in range(4):
                scan_y = py + (sr + 0.5) * 0.25
                crossings = []
                for ey0, ey1, ex0, inv_s, wind in edges:
                    if ey0 <= scan_y < ey1:
                        crossings.append((ex0 + (scan_y - ey0) * inv_s, wind))
                if not crossings:
                    continue
                crossings.sort(key=lambda t: t[0])
                w_acc = 0
                span_s = 0.0
                for cx_val, wind in crossings:
                    pw = w_acc
                    w_acc += wind
                    if pw == 0 and w_acc != 0:
                        span_s = cx_val
                    elif pw != 0 and w_acc == 0:
                        sc0 = max(0, int(math.ceil((span_s - ix0) * 4.0 - 0.5)))
                        sc1 = min(sw, int(math.ceil((cx_val - ix0) * 4.0 - 0.5)))
                        for sc in range(sc0, sc1):
                            row_counts[sc >> 2] += 1
            for px_i, cnt in enumerate(row_counts):
                if cnt:
                    self.blend_pixel(ix0 + px_i, py, color, (alpha * cnt + 8) >> 4)

    def draw_line_aa(self, x0, y0, x1, y1, color, width=1.2, alpha=255):
        dx = x1 - x0
        dy = y1 - y0
        length = math.hypot(dx, dy)
        if length < 1e-5:
            self.fill_circle_aa(x0, y0, width * 0.5, color, alpha)
            return
        nx = -dy / length * (width * 0.5)
        ny = dx / length * (width * 0.5)
        poly = [(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)]
        self.fill_poly_aa(poly, color, alpha)

    def draw_quad_aa(self, p0, p1, p2, color, width=1.2, alpha=255, steps=20):
        prev = p0
        for s in range(1, steps + 1):
            t = s / steps
            mt = 1.0 - t
            cur = (
                mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
                mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1],
            )
            self.draw_line_aa(prev[0], prev[1], cur[0], cur[1], color, width, alpha)
            prev = cur

    # -------------------------------------------------------------------------
    # Text Rendering + Automatic Bounding-Box Registration
    # -------------------------------------------------------------------------

    def draw_text(
        self,
        font,
        text,
        x,
        y_top,
        size_px,
        color,
        shear=0.0,
        align="left",
        bounds=None,
        label="",
        register=True,
    ):
        """
        Draws single-line text with 4x4 supersampled glyphs.
        y_top is the visual cap/ascent top so layout math is exact and intuitive.
        Returns (x0, y0, x1, y1) bounding box of this text run.
        """
        if not text:
            return (x, y_top, x, y_top)
        if size_px < 9.0:
            raise ValueError(f"Font size {size_px}px < 9px minimum for {text!r}")

        w_px = font.measure_width(text, size_px)
        if align == "center":
            start_x = x - w_px * 0.5
        elif align == "right":
            start_x = x - w_px
        else:
            start_x = x

        scale = size_px / font.units_per_em
        # Map cap/ascent cleanly: DejaVu ascent is ~0.928 em, cap height is ~0.73 em
        baseline_y = int(round(y_top + size_px * 0.78))

        pen_x = start_x
        prev_gid = None
        ink_x0 = start_x
        ink_x1 = start_x + w_px

        cx0, cy0, cx1, cy1 = self.clip
        w3 = self.w * 3
        cr, cg, cb = color

        for ch in text:
            gid = font.glyph_id(ch)
            if prev_gid is not None:
                pen_x += font.kern.get((prev_gid << 16) | gid, 0) * scale
            ix_pen = int(math.floor(pen_x))
            frac = pen_x - ix_pen
            phase_q = int(frac * 4.0) & 3
            gx0, gy0, gw, gh, alpha_bytes = font.rasterize_glyph(gid, size_px, phase_q, shear)
            if alpha_bytes:
                dst_x0 = ix_pen + gx0
                dst_y0 = baseline_y + gy0
                for gy in range(gh):
                    py = dst_y0 + gy
                    if py < cy0 or py >= cy1:
                        continue
                    a_row = gy * gw
                    for gx in range(gw):
                        a = alpha_bytes[a_row + gx]
                        if a == 0:
                            continue
                        px = dst_x0 + gx
                        if px < cx0 or px >= cx1:
                            continue
                        idx = py * w3 + px * 3
                        if a >= 255:
                            self.buf[idx] = cr
                            self.buf[idx + 1] = cg
                            self.buf[idx + 2] = cb
                        else:
                            inv = 255 - a
                            self.buf[idx] = (self.buf[idx] * inv + cr * a + 127) // 255
                            self.buf[idx + 1] = (self.buf[idx + 1] * inv + cg * a + 127) // 255
                            self.buf[idx + 2] = (self.buf[idx + 2] * inv + cb * a + 127) // 255
            pen_x += font.advances[gid] * scale
            prev_gid = gid

        # Tight vertical box covering cap-top through descender
        box = (
            ink_x0 + 0.4,
            y_top + 0.4,
            ink_x1 - 0.4,
            y_top + size_px * 0.96,
        )
        if register and box[2] > box[0]:
            self.text_boxes.append((label or text[:28], text, box))
            if bounds is not None:
                bx0, by0, bx1, by1 = bounds
                if (
                    box[0] < bx0 - 1.5
                    or box[2] > bx1 + 1.5
                    or box[1] < by0 - 1.5
                    or box[3] > by1 + 1.5
                ):
                    self.overflows.append((label or text[:28], text, box, bounds))
        return box

    def fit_size_1line(self, font, text, max_w, preferred_px, min_px=9.0):
        sz = float(preferred_px)
        while sz > min_px and font.measure_width(text, sz) > max_w:
            sz = max(min_px, round(sz - 0.25, 2))
        return sz

    def wrap_lines(self, font, text, max_w, size_px):
        words = text.split(" ")
        lines = []
        cur = ""
        for w in words:
            cand = w if not cur else (cur + " " + w)
            if font.measure_width(cand, size_px) <= max_w or not cur:
                cur = cand
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        return lines

    def draw_paragraph(
        self,
        font,
        text,
        x,
        y_top,
        max_w,
        max_h,
        preferred_px,
        line_Step_ratio,
        color,
        bounds=None,
        label="",
        min_px=9.0,
        exact_lines=None,
    ):
        """Wraps text cleanly within (max_w, max_h), shrinking down to min_px=9.0 if needed."""
        sz = float(preferred_px)
        while sz >= min_px:
            lines = self.wrap_lines(font, text, max_w, sz)
            step = sz * line_Step_ratio
            total_h = (len(lines) - 1) * step + sz
            widest = max((font.measure_width(ln, sz) for ln in lines), default=0.0)
            ok_lines = (exact_lines is None) or (len(lines) <= exact_lines)
            if total_h <= max_h + 0.5 and widest <= max_w + 0.5 and ok_lines:
                break
            if sz == min_px:
                break
            sz = max(min_px, round(sz - 0.25, 2))

        lines = self.wrap_lines(font, text, max_w, sz)
        step = sz * line_Step_ratio
        cy = y_top
        for idx, ln in enumerate(lines):
            self.draw_text(
                font,
                ln,
                x,
                cy,
                sz,
                color,
                bounds=bounds,
                label=f"{label}:L{idx + 1}",
            )
            cy += step
        return cy - step + sz

    def verify_layout(self):
        overlaps = []
        n = len(self.text_boxes)
        for i in range(n):
            la, ta, (ax0, ay0, ax1, ay1) = self.text_boxes[i]
            for j in range(i + 1, n):
                lb, tb, (bx0, by0, bx1, by1) = self.text_boxes[j]
                if max(ax0, bx0) < min(ax1, bx1) and max(ay0, by0) < min(ay1, by1):
                    overlaps.append((la, ta, (ax0, ay0, ax1, ay1), lb, tb, (bx0, by0, bx1, by1)))
        return overlaps, self.overflows


# =============================================================================
# 4. COLOR PALETTE, BADGES & EDITORIAL CONSTANTS
# =============================================================================

BG_PAPER = hex_rgb("#F7F4EC")
BG_CARD = hex_rgb("#FDFBF7")
BORDER_CARD = hex_rgb("#D6CFC2")
NAVY_DARK = hex_rgb("#0F1A2C")
NAVY_BAR = hex_rgb("#132038")
RED_ACCENT = hex_rgb("#B3261E")
GOLD_LIGHT = hex_rgb("#F4C552")
TEXT_INK = hex_rgb("#161B24")
TEXT_BODY = hex_rgb("#272E3B")
TEXT_MUTED = hex_rgb("#5A6270")
RULE_LIGHT = hex_rgb("#DED7C9")

REGION_COLORS = {
    "MIDDLE EAST": hex_rgb("#B82925"),
    "EUROPE": hex_rgb("#1E4E8C"),
    "E. ASIA": hex_rgb("#0E7475"),
    "S. ASIA": hex_rgb("#B85A14"),
    "SE ASIA": hex_rgb("#1F753B"),
    "AFRICA": hex_rgb("#966610"),
    "OCEANIA": hex_rgb("#0B6E99"),
    "N. AMERICA": hex_rgb("#263D7A"),
    "LATIN AMERICA": hex_rgb("#8B2865"),
    "WORLD": hex_rgb("#485366"),
}

# 5 Epistemic Verification Badges (including CONFIRMED dark-green outline & SCHEDULED purple-grey)
BADGE_STYLES = {
    "OFFICIAL": {"fill": hex_rgb("#196837"), "border": None, "text": (255, 255, 255)},
    "CONFIRMED": {"fill": hex_rgb("#EAF5EE"), "border": hex_rgb("#155E30"), "text": hex_rgb("#13542B")},
    "REPORTED": {"fill": hex_rgb("#A66712"), "border": None, "text": (255, 255, 255)},
    "CLAIM": {"fill": hex_rgb("#454987"), "border": None, "text": (255, 255, 255)},
    "SCHEDULED": {"fill": hex_rgb("#5F5475"), "border": None, "text": (255, 255, 255)},
}


def draw_badge(cv, font_bold, kind, x_right_or_left, y_top, align="right", height=14, bounds=None, label="badge"):
    style = BADGE_STYLES[kind]
    sz = 9.0
    tw = font_bold.measure_width(kind, sz)
    pad_x = 4.5
    bw = tw + pad_x * 2
    if align == "right":
        bx0 = x_right_or_left - bw
        bx1 = x_right_or_left
    else:
        bx0 = x_right_or_left
        bx1 = x_right_or_left + bw
    by0 = y_top
    by1 = y_top + height
    if style["border"] is not None:
        cv.stroke_rrect_aa(bx0, by0, bx1, by1, 2.5, 1.4, style["border"], style["fill"])
    else:
        cv.fill_rrect_aa(bx0, by0, bx1, by1, 2.5, style["fill"])
    ty = by0 + (height - sz) * 0.5 + 0.3
    cv.draw_text(font_bold, kind, (bx0 + bx1) * 0.5, ty, sz, style["text"], align="center", bounds=bounds, label=label)
    return bx0, by0, bx1, by1


def draw_scene_overlays(cv, font_bold, x0, y0, x1, y1, num_str, top_right_tag, bottom_left_tag, bounds=None):
    """Uniform overlays for the 3 lead illustrations: top-left number, uniform top-right pill, bottom-left corner tag."""
    # Top-left dark badge circle
    cx, cy = x0 + 13, y0 + 13
    cv.fill_circle_aa(cx, cy, 9.5, (10, 16, 28), 230)
    cv.stroke_circle_aa(cx, cy, 9.5, 1.0, (255, 255, 255), 110)
    cv.draw_text(font_bold, num_str, cx, cy - 4.5, 9.5, (255, 255, 255), align="center", bounds=bounds, label=f"lead_num_{num_str}")

    # Uniform top-right callout pill (all 3 lead cards exact 15px height)
    pill_h = 15
    sz = 9.0
    tw = font_bold.measure_width(top_right_tag, sz)
    px1 = x1 - 5
    px0 = px1 - (tw + 10)
    py0 = y0 + 5
    cv.fill_rrect_aa(px0, py0, px1, py0 + pill_h, 2.5, hex_rgb("#B8251E"), 240)
    cv.draw_text(font_bold, top_right_tag, (px0 + px1) * 0.5, py0 + 3.0, sz, (255, 255, 255), align="center", bounds=bounds, label=f"lead_tr_{num_str}")

    # Bottom-left location/time corner label
    bw = font_bold.measure_width(bottom_left_tag, 9.0) + 10
    bx0 = x0 + 5
    by1 = y1 - 5
    by0 = by1 - 15
    cv.fill_rrect_aa(bx0, by0, bx0 + bw, by1, 2.5, (10, 15, 26), 215)
    cv.stroke_rrect_aa(bx0, by0, bx0 + bw, by1, 2.5, 0.8, (210, 190, 150), None)
    # Re-fill interior softly so stroke stays crisp
    cv.fill_rrect_aa(bx0 + 1, by0 + 1, bx0 + bw - 1, by1 - 1, 2.0, (10, 15, 26), 215)
    cv.draw_text(font_bold, bottom_left_tag, bx0 + 5, by0 + 3.0, 9.0, (245, 238, 222), bounds=bounds, label=f"lead_bl_{num_str}")


# =============================================================================
# 5. PROCEDURAL ILLUSTRATIONS (3 LEAD SCENES + 10 70x78 THUMBNAILS)
# =============================================================================

def draw_lead1_gaza(cv, x0, y0, x1, y1, font_bold):
    cv.set_clip(x0, y0, x1, y1)
    w = x1 - x0
    h = y1 - y0
    # 1. Deep blue night sky gradient
    cv.fill_vgrad(x0, y0, x1, y1, [
        (0.0, (9, 15, 32)),
        (0.52, (20, 34, 62)),
        (0.82, (42, 46, 70)),
        (1.0, (24, 22, 34)),
    ])
    # Subtle stars in upper night sky
    for sx, sy, a in [(28, 18, 150), (62, 12, 120), (96, 24, 160), (135, 10, 130), (172, 22, 110), (210, 28, 140)]:
        cv.fill_circle_aa(x0 + sx, y0 + sy, 0.9, (220, 232, 255), a)

    # Radial blast glow erupting above/between central Gaza apartment blocks
    bx, by = x0 + w * 0.54, y0 + h * 0.54
    cv.add_glow(bx, by, 76, (255, 108, 22), 0.85)
    cv.add_glow(bx, by, 40, (255, 204, 98), 0.90)

    # 2. Far skyline silhouette layer (Layer 1, including distant dome & minaret)
    far_blds = [(0, 70, 26), (24, 60, 22), (44, 66, 28), (70, 54, 24), (92, 62, 22), (154, 58, 28), (180, 50, 26), (204, 61, 42)]
    for rx, top_off, rw in far_blds:
        cv.fill_rect(x0 + rx, y0 + top_off, x0 + rx + rw, y1, (19, 28, 48))
    cv.fill_circle_aa(x0 + 60, y0 + 64, 6.5, (19, 28, 48))
    cv.fill_rect(x0 + 69, y0 + 46, x0 + 72, y0 + 66, (19, 28, 48))

    # Volumetric rising grey smoke plume lit warm orange from below
    smoke_puffs = [
        (bx + 2, by - 12, 18, (148, 94, 66), 220),
        (bx + 8, by - 26, 21, (104, 88, 88), 210),
        (bx + 16, by - 41, 24, (78, 80, 92), 195),
        (bx + 27, by - 54, 26, (60, 66, 82), 165),
        (bx - 7, by - 28, 16, (92, 80, 82), 190),
    ]
    for sx, sy, sr, scol, sa in smoke_puffs:
        cv.fill_circle_aa(sx, sy, sr, scol, sa)

    # 3. Near building silhouettes (Layer 2) framing the central strike fireball
    near_blds = [
        (4, 56, 35, True),
        (43, 46, 36, True),
        (83, 66, 26, False),
        (149, 49, 39, True),
        (193, 43, 49, True),
    ]
    for rx, top_off, rw, has_win in near_blds:
        bx0_b = x0 + rx
        by0_b = y0 + top_off
        cv.fill_rect(bx0_b, by0_b, bx0_b + rw, y1, (12, 17, 29))
        if bx0_b + rw < bx:
            cv.fill_rect(bx0_b + rw - 2, by0_b, bx0_b + rw, y1 - 18, (235, 122, 46), 185)
        elif bx0_b > bx:
            cv.fill_rect(bx0_b, by0_b, bx0_b + 2, y1 - 18, (235, 122, 46), 185)
        if has_win:
            for wy in range(int(by0_b) + 7, int(y1) - 26, 9):
                for wx in range(int(bx0_b) + 5, int(bx0_b + rw) - 6, 8):
                    if ((wx * 17 + wy * 31) % 7) in (0, 2):
                        cv.fill_rect(wx, wy, wx + 3, wy + 4, (255, 206, 112), 220)

    # Struck central building lower floors + visible glowing orange fireball erupting at roofline!
    cv.fill_rect(x0 + 113, y0 + 75, x0 + 145, y1, (13, 17, 28))
    cv.fill_circle_aa(bx, by + 6, 17.5, (255, 112, 24), 245)
    cv.fill_circle_aa(bx - 1, by + 7, 11.5, (255, 198, 68), 252)
    cv.fill_circle_aa(bx, by + 8, 6.2, (255, 248, 212), 255)
    # Jagged shattered concrete parapet silhouette in front of lower blast edge + glowing floor fire
    cv.fill_poly_aa([
        (x0 + 113, y0 + 78), (x0 + 120, y0 + 69), (x0 + 127, y0 + 79),
        (x0 + 135, y0 + 71), (x0 + 141, y0 + 77), (x0 + 145, y0 + 72),
        (x0 + 145, y0 + 88), (x0 + 113, y0 + 88),
    ], (12, 16, 27))
    for wx_f in (118, 127, 136):
        cv.fill_rect(x0 + wx_f, y0 + 82, x0 + wx_f + 4, y0 + 87, (255, 152, 48), 230)
    # Strike vector & hot sparks
    cv.draw_line_aa(x0 + w - 26, y0 + 18, bx + 2, by + 4, (255, 218, 155), 1.1, 165)
    for ex, ey in [(-16, -8), (-11, -17), (14, -14), (20, -6), (9, -22)]:
        cv.fill_circle_aa(bx + ex, by + ey, 1.1, (255, 224, 130), 220)

    # 4. Foreground rubble & concrete slabs + ground shadows & blast rim highlight (Layer 3)
    cv.fill_poly_aa([
        (x0, y1), (x0, y1 - 18), (x0 + 36, y1 - 23), (x0 + 68, y1 - 15),
        (x0 + 106, y1 - 21), (x0 + 144, y1 - 14), (x0 + 186, y1 - 22),
        (x1, y1 - 16), (x1, y1)
    ], (8, 11, 18))
    # Angled concrete slab debris with warm blast top edge
    slabs = [
        [(x0 + 54, y1 - 14), (x0 + 76, y1 - 22), (x0 + 82, y1 - 17), (x0 + 60, y1 - 9)],
        [(x0 + 126, y1 - 12), (x0 + 150, y1 - 21), (x0 + 156, y1 - 15), (x0 + 132, y1 - 7)],
        [(x0 + 92, y1 - 11), (x0 + 112, y1 - 18), (x0 + 116, y1 - 13), (x0 + 96, y1 - 6)],
    ]
    for sp in slabs:
        cv.fill_poly_aa(sp, (26, 28, 38))
        cv.draw_line_aa(sp[0][0], sp[0][1], sp[1][0], sp[1][1], (230, 125, 55), 1.2, 190)

    cv.add_paper_grain(x0, y0, x1, y1, 2)
    draw_scene_overlays(cv, font_bold, x0, y0, x1, y1, "1", "5TH COMMANDER", "GAZA CITY · OVERNIGHT", bounds=(x0, y0, x1, y1))
    cv.reset_clip()


def draw_lead2_kaniv(cv, x0, y0, x1, y1, font_bold):
    cv.set_clip(x0, y0, x1, y1)
    w = x1 - x0
    h = y1 - y0
    y_water = y0 + int(h * 0.63)

    # 1. Cold Ukrainian dawn sky gradient
    cv.fill_vgrad(x0, y0, x1, y_water, [
        (0.0, (17, 30, 52)),
        (0.55, (42, 66, 96)),
        (1.0, (92, 112, 136)),
    ])

    # Far Dnipro forested horizon + power pylons (Layer 1)
    cv.fill_poly_aa([
        (x0, y_water), (x0, y_water - 18), (x0 + 48, y_water - 22),
        (x0 + 110, y_water - 16), (x0 + 178, y_water - 24), (x1, y_water - 19), (x1, y_water)
    ], (34, 49, 70))
    for px_t in (x0 + 52, x0 + 196):
        cv.draw_line_aa(px_t, y_water - 36, px_t - 4, y_water - 18, (60, 78, 100), 1.1, 190)
        cv.draw_line_aa(px_t, y_water - 36, px_t + 4, y_water - 18, (60, 78, 100), 1.1, 190)
        cv.draw_line_aa(px_t - 6, y_water - 31, px_t + 6, y_water - 31, (60, 78, 100), 1.0, 190)

    # Strike glow & rising smoke on right-center dam powerhouse
    sx_hit, sy_hit = x0 + w * 0.66, y_water - 16
    cv.add_glow(sx_hit, sy_hit, 46, (255, 130, 38), 0.78)
    for ox, oy, rad, col, al in [
        (0, -10, 13, (125, 92, 76), 210),
        (7, -22, 16, (88, 88, 98), 195),
        (16, -35, 19, (68, 76, 92), 170),
    ]:
        cv.fill_circle_aa(sx_hit + ox, sy_hit + oy, rad, col, al)

    # 2. Kaniv Hydroelectric Dam structure spanning river (Layer 2)
    dam_top = y_water - 20
    # Main concrete deck & turbine hall
    cv.fill_rect(x0 + 14, dam_top, x1 - 14, y_water, (142, 150, 160))
    cv.fill_rect(x0 + 14, dam_top - 4, x1 - 14, dam_top + 2, (186, 193, 200))
    # Turbine powerhouse block on left
    cv.fill_rect(x0 + 22, dam_top - 10, x0 + 82, y_water, (118, 128, 140))
    for wx in range(int(x0) + 28, int(x0) + 76, 9):
        cv.fill_rect(wx, dam_top - 5, wx + 5, dam_top + 2, (255, 214, 128), 220)
    # Spillway piers & shadowed bays
    for bx_p in range(int(x0) + 88, int(x1) - 24, 15):
        cv.fill_rect(bx_p, dam_top + 3, bx_p + 9, y_water, (52, 63, 78))
        # White foaming spillway water at base
        cv.fill_rect(bx_p + 1, y_water - 3, bx_p + 8, y_water, (212, 226, 240), 200)

    # Bright strike fireball on dam transformer section
    cv.fill_circle_aa(sx_hit, sy_hit + 2, 10.5, (255, 122, 28), 245)
    cv.fill_circle_aa(sx_hit, sy_hit + 3, 6.0, (255, 225, 130), 255)

    # Crisp thin white missile trails in upper sky
    cv.draw_quad_aa((x0 + 46, y0 + 8), (x0 + 118, y0 + 18), (sx_hit - 2, sy_hit), (245, 250, 255), 1.3, 225)
    cv.draw_quad_aa((x0 + 88, y0 + 4), (x0 + 146, y0 + 16), (x0 + 178, sy_hit + 3), (235, 244, 255), 1.0, 185)

    # 3. Dnipro River + 30% opacity rippled reflection of dam, blast & sky!
    cv.fill_vgrad(x0, y_water, x1, y1, [
        (0.0, (26, 46, 70)),
        (0.6, (17, 32, 52)),
        (1.0, (11, 22, 38)),
    ])
    cv.water_reflect(x0, y_water, x1, y1, opacity=0.30, ripple=1.5)
    # Subtle horizontal specular water shimmer lines
    for ry in range(y_water + 4, int(y1) - 6, 6):
        cv.draw_line_aa(x0 + 20, ry, x1 - 25, ry, (170, 198, 225), 0.7, 45)
        cv.draw_line_aa(sx_hit - 14, ry, sx_hit + 14, ry, (255, 175, 85), 0.9, 95)

    # Foreground snowy river bank silhouette (Layer 3)
    cv.fill_poly_aa([(x0, y1), (x0, y1 - 14), (x0 + 54, y1 - 7), (x0 + 90, y1)], (14, 22, 35))
    cv.fill_poly_aa([(x1 - 72, y1), (x1 - 38, y1 - 10), (x1, y1 - 16), (x1, y1)], (14, 22, 35))

    cv.add_paper_grain(x0, y0, x1, y1, 2)
    draw_scene_overlays(cv, font_bold, x0, y0, x1, y1, "2", "12 KILLED", "KANIV HPP · DNIPRO", bounds=(x0, y0, x1, y1))
    cv.reset_clip()


def draw_lead3_knesset(cv, x0, y0, x1, y1, font_bold):
    cv.set_clip(x0, y0, x1, y1)
    w = x1 - x0
    h = y1 - y0
    y_plaza = y0 + int(h * 0.73)

    # 1. Deep Jerusalem midnight-approaching twilight sky gradient
    cv.fill_vgrad(x0, y0, x1, y_plaza, [
        (0.0, (12, 18, 38)),
        (0.55, (30, 38, 70)),
        (1.0, (74, 58, 84)),
    ])
    # Far Jerusalem hills silhouette (Layer 1)
    cv.fill_poly_aa([
        (x0, y_plaza), (x0, y_plaza - 20), (x0 + 55, y_plaza - 28),
        (x0 + 130, y_plaza - 21), (x0 + 195, y_plaza - 26), (x1, y_plaza - 18), (x1, y_plaza)
    ], (22, 26, 46))

    # Warm floodlight glow behind Knesset colonnade & around clock
    cv.add_glow(x0 + w * 0.40, y_plaza - 18, 62, (255, 190, 92), 0.58)
    clk_x, clk_y, clk_r = x0 + w * 0.80, y0 + h * 0.43, 22.0
    cv.add_glow(clk_x, clk_y, 34, (255, 200, 105), 0.55)

    # 2. Knesset classical Jerusalem-stone colonnade building (Layer 2)
    kx0, kx1 = x0 + 16, x0 + 164
    ky_top = y_plaza - 44
    # Recessed warmly-lit glass/stone interior hall
    cv.fill_rect(kx0 + 6, ky_top + 9, kx1 - 6, y_plaza, (86, 66, 46))
    for gx in range(int(kx0) + 12, int(kx1) - 12, 14):
        cv.fill_rect(gx, ky_top + 13, gx + 8, y_plaza - 2, (255, 205, 118), 210)
    # Flat stepped limestone entablature / cornice roof
    cv.fill_rect(kx0, ky_top, kx1, ky_top + 6, (226, 210, 182))
    cv.fill_rect(kx0 + 3, ky_top + 6, kx1 - 3, ky_top + 10, (194, 176, 146))
    cv.fill_rect(kx0 + 8, ky_top - 4, kx1 - 8, ky_top, (198, 182, 154))
    # 10 rhythmic limestone columns
    for col_x in range(int(kx0) + 8, int(kx1) - 6, 14):
        cv.fill_rect(col_x, ky_top + 9, col_x + 5, y_plaza, (232, 218, 192))
        cv.fill_rect(col_x + 4, ky_top + 9, col_x + 5, y_plaza, (165, 148, 122))

    # 3. Forecourt plaza with warm golden light bands & column cast shadows (Layer 3)
    cv.fill_vgrad(x0, y_plaza, x1, y1, [
        (0.0, (44, 42, 58)),
        (1.0, (18, 20, 32)),
    ])
    for gx in range(int(kx0) + 12, int(kx1) - 12, 14):
        cv.fill_poly_aa([
            (gx, y_plaza), (gx + 8, y_plaza),
            (gx + 14, y1), (gx - 4, y1)
        ], (255, 198, 108), 55)
    # Forecourt stone steps
    cv.draw_line_aa(x0 + 8, y_plaza + 6, x0 + 174, y_plaza + 6, (130, 122, 138), 1.0, 130)
    cv.draw_line_aa(x0 + 4, y_plaza + 13, x0 + 182, y_plaza + 13, (105, 100, 118), 1.0, 120)

    # Prominent illuminated Midnight Clock (11:57 -> approaching midnight deadline)
    cv.fill_circle_aa(clk_x, clk_y, clk_r + 2.5, (34, 30, 46), 245)
    cv.stroke_circle_aa(clk_x, clk_y, clk_r + 1.5, 2.2, (230, 188, 102), 255)
    cv.fill_circle_aa(clk_x, clk_y, clk_r - 0.5, (250, 244, 228), 255)
    # 12 hour tick marks + red midnight top marker
    for hr in range(12):
        ang = hr * math.pi / 6.0 - math.pi * 0.5
        r_in = clk_r - (5.5 if hr % 3 == 0 else 3.8)
        r_out = clk_r - 1.8
        tcol = hex_rgb("#B8251E") if hr == 0 else (35, 40, 54)
        tw = 1.8 if hr % 3 == 0 else 1.0
        cv.draw_line_aa(
            clk_x + math.cos(ang) * r_in, clk_y + math.sin(ang) * r_in,
            clk_x + math.cos(ang) * r_out, clk_y + math.sin(ang) * r_out,
            tcol, tw,
        )
    # Hour hand near 12, minute hand at 58 min (2 mins to midnight)
    cv.draw_line_aa(clk_x, clk_y, clk_x - 1.5, clk_y - 11.5, (22, 26, 38), 2.2)
    cv.draw_line_aa(clk_x, clk_y, clk_x - 2.6, clk_y - 16.5, hex_rgb("#B8251E"), 1.6)
    cv.fill_circle_aa(clk_x, clk_y, 2.2, (22, 26, 38))

    cv.add_paper_grain(x0, y0, x1, y1, 2)
    draw_scene_overlays(cv, font_bold, x0, y0, x1, y1, "3", "61 SEATS NEEDED", "MIDNIGHT · 22:00 UTC", bounds=(x0, y0, x1, y1))
    cv.reset_clip()


def draw_small_thumb(cv, card_num, x0, y0, x1, y1):
    """
    70x78 square-ish left-side scene thumbnail for small cards #4..#13.
    Every thumbnail has: multi-stop sky gradient, far/mid/near 3 depth layers,
    a clear light source (sun, blast, floodlight, screen glow), and ground shadow/reflection.
    """
    cv.set_clip(x0, y0, x1, y1)
    w = x1 - x0
    h = y1 - y0

    if card_num == 4:
        # #4 Reko Diq copper-gold mine, Balochistan: desert dusk sun + mountains + terraced pit & halted truck + shadow
        yg = y0 + int(h * 0.68)
        cv.fill_vgrad(x0, y0, x1, yg, [(0.0, (54, 30, 44)), (0.55, (148, 74, 42)), (1.0, (230, 154, 72))])
        cv.fill_circle_aa(x0 + 52, y0 + 20, 8.5, (255, 224, 140), 235)
        cv.add_glow(x0 + 52, y0 + 20, 22, (255, 180, 75), 0.55)
        # Far Chagai peaks
        cv.fill_poly_aa([(x0, yg), (x0 + 16, y0 + 28), (x0 + 36, y0 + 38), (x0 + 54, y0 + 26), (x1, y0 + 36), (x1, yg)], (88, 48, 38))
        # Mid terraced open-pit mine + headframe/truck
        cv.fill_vgrad(x0, yg, x1, y1, [(0.0, (164, 102, 56)), (0.5, (124, 74, 40)), (1.0, (68, 40, 24))])
        cv.draw_line_aa(x0 + 4, yg + 6, x1 - 4, yg + 6, (92, 54, 30), 1.4)
        cv.draw_line_aa(x0 + 8, yg + 13, x1 - 8, yg + 13, (78, 44, 24), 1.4)
        # Mine haul truck + long sunset shadow
        cv.fill_poly_aa([(x0 + 10, yg + 3), (x0 + 36, yg + 3), (x0 + 22, yg + 9), (x0 + 2, yg + 9)], (44, 24, 16), 170)
        cv.fill_rect(x0 + 24, yg - 9, x0 + 42, yg + 2, (42, 34, 32))
        cv.fill_poly_aa([(x0 + 22, yg - 13), (x0 + 39, yg - 11), (x0 + 42, yg - 7), (x0 + 24, yg - 7)], (210, 146, 54))
        cv.fill_circle_aa(x0 + 28, yg + 2, 3.8, (24, 20, 20))
        cv.fill_circle_aa(x0 + 38, yg + 2, 3.8, (24, 20, 20))
        # Foreground warning barrier
        cv.fill_rect(x0 + 8, y1 - 8, x1 - 8, y1 - 4, (190, 44, 36))

    elif card_num == 5:
        # #5 Hormuz 5 tankers ablaze & US F-16 probe
        yw = y0 + int(h * 0.48)
        cv.fill_vgrad(x0, y0, x1, yw, [(0.0, (13, 22, 44)), (1.0, (38, 54, 84))])
        # Far coast ridge
        cv.fill_poly_aa([(x0, yw), (x0 + 18, yw - 9), (x0 + 44, yw - 6), (x1, yw - 11), (x1, yw)], (24, 34, 54))
        # F-16 silhouette + search vector in upper sky
        cv.fill_poly_aa([(x0 + 44, y0 + 11), (x0 + 57, y0 + 13), (x0 + 48, y0 + 16), (x0 + 42, y0 + 14)], (188, 204, 226))
        cv.stroke_circle_aa(x0 + 49, y0 + 13, 8.5, 0.8, (255, 195, 95), 140)
        # Sea + 5 burning tankers with orange water reflections
        cv.fill_vgrad(x0, yw, x1, y1, [(0.0, (22, 38, 62)), (1.0, (10, 19, 34))])
        ships = [(10, yw + 5, 11), (30, yw + 3, 12), (50, yw + 7, 12), (16, yw + 19, 15), (41, yw + 22, 17)]
        for sx, sy, sw_s in ships:
            bx_s = x0 + sx
            cv.add_glow(bx_s + sw_s * 0.5, sy - 3, 10, (255, 125, 30), 0.55)
            cv.fill_circle_aa(bx_s + sw_s * 0.55, sy - 7, 4.2, (82, 80, 90), 185)
            cv.fill_circle_aa(bx_s + sw_s * 0.5, sy - 3, 3.2, (255, 145, 35), 245)
            cv.fill_circle_aa(bx_s + sw_s * 0.5, sy - 2.5, 1.8, (255, 232, 140), 255)
            cv.fill_poly_aa([(bx_s, sy), (bx_s + sw_s, sy), (bx_s + sw_s - 2, sy + 4), (bx_s + 2, sy + 4)], (15, 20, 30))
            # Water fire reflection shadow/glow
            cv.fill_rect(bx_s + 3, sy + 5, bx_s + sw_s - 3, sy + 10, (235, 120, 35), 115)

    elif card_num == 6:
        # #6 Fujian Jikeng tunnel fire: misty mountains + semicircular highway tunnel mouth + blazing fire & reflection on wet road
        yr = y0 + int(h * 0.68)
        cv.fill_vgrad(x0, y0, x1, yr, [(0.0, (24, 44, 58)), (1.0, (56, 84, 94))])
        # Far mountain + green hillside around tunnel
        cv.fill_poly_aa([(x0, yr), (x0, y0 + 24), (x0 + 25, y0 + 12), (x0 + 52, y0 + 18), (x1, y0 + 10), (x1, yr)], (34, 62, 52))
        # Concrete tunnel arch portal
        tx, ty = x0 + w * 0.5, yr
        cv.fill_circle_aa(tx, ty, 22, (156, 162, 166))
        cv.fill_circle_aa(tx, ty, 17, (22, 18, 22))
        # Smoke billowing up from tunnel mouth
        cv.fill_circle_aa(tx + 2, ty - 20, 9, (76, 76, 84), 205)
        cv.fill_circle_aa(tx + 7, ty - 30, 11, (64, 68, 76), 175)
        # Intense orange tunnel fire light source inside arch
        cv.add_glow(tx, ty - 6, 22, (255, 110, 24), 0.85)
        cv.fill_circle_aa(tx, ty - 6, 8.5, (255, 132, 28), 245)
        cv.fill_circle_aa(tx, ty - 5, 4.8, (255, 228, 135), 255)
        # Truck/bus silhouette inside tunnel
        cv.fill_rect(tx - 8, ty - 9, tx + 2, ty, (28, 22, 24))
        # Foreground expressway asphalt + fire reflection + barrier shadow
        cv.fill_poly_aa([(x0, y1), (tx - 18, yr), (tx + 18, yr), (x1, y1)], (36, 40, 48))
        cv.fill_poly_aa([(tx - 6, yr), (tx + 6, yr), (tx + 12, y1), (tx - 12, y1)], (245, 122, 38), 115)
        cv.draw_line_aa(tx, yr + 3, tx, y1 - 2, (240, 220, 170), 1.2, 180)

    elif card_num == 7:
        # #7 Schumer won't run in 2028: twilight sky + illuminated US Capitol dome + foreground podium & shadow
        yg = y0 + int(h * 0.74)
        cv.fill_vgrad(x0, y0, x1, yg, [(0.0, (22, 38, 74)), (0.65, (58, 88, 134)), (1.0, (196, 136, 96))])
        # Far trees/wings
        cv.fill_rect(x0 + 4, yg - 14, x1 - 4, yg, (42, 54, 78))
        cx_c = x0 + w * 0.5
        cv.add_glow(cx_c, yg - 22, 28, (255, 220, 155), 0.55)
        # Illuminated white Capitol dome (Midground)
        cv.fill_circle_aa(cx_c, yg - 20, 15, (238, 234, 224))
        cv.fill_rect(cx_c - 18, yg - 20, cx_c + 18, yg, (226, 220, 208))
        cv.fill_rect(cx_c - 2, yg - 39, cx_c + 2, yg - 33, (238, 234, 224))
        for kx in range(int(cx_c) - 14, int(cx_c) + 15, 5):
            cv.fill_rect(kx, yg - 17, kx + 2, yg - 3, (140, 136, 146))
        # Foreground terrace + dark podium silhouette + cast shadow
        cv.fill_rect(x0, yg, x1, y1, (26, 32, 48))
        cv.fill_poly_aa([(cx_c - 7, y1), (cx_c - 5, yg - 4), (cx_c + 5, yg - 4), (cx_c + 7, y1)], (14, 18, 28))
        cv.fill_poly_aa([(cx_c + 5, y1 - 2), (cx_c + 22, y1 - 2), (cx_c + 14, yg + 6), (cx_c + 4, yg + 6)], (10, 12, 20), 170)

    elif card_num == 8:
        # #8 US lost 6,000 jobs in Nov: evening skyline + 3D lit chart bars with glowing red plunge bar + reflection
        yg = y0 + int(h * 0.70)
        cv.fill_vgrad(x0, y0, x1, yg, [(0.0, (24, 36, 58)), (1.0, (56, 76, 106))])
        for rx, rh in [(4, 22), (16, 30), (30, 18), (44, 26), (56, 20)]:
            cv.fill_rect(x0 + rx, yg - rh, x0 + rx + 10, yg, (34, 48, 72))
        cv.fill_rect(x0, yg, x1, y1, (22, 28, 40))
        cv.draw_line_aa(x0 + 5, yg - 8, x1 - 5, yg - 8, (180, 194, 212), 1.0, 180)
        # Positive blue bars + glowing red -6,000 drop bar
        bars = [(9, -24, hex_rgb("#2E6BB0")), (22, -16, hex_rgb("#2E6BB0")), (35, -20, hex_rgb("#2E6BB0")), (49, 14, hex_rgb("#D63229"))]
        cv.add_glow(x0 + 54, yg - 1, 18, (255, 70, 55), 0.55)
        for bx_o, bh, bcol in bars:
            bx_l = x0 + bx_o
            base_y = yg - 8
            if bh < 0:
                cv.fill_rect(bx_l, base_y + bh, bx_l + 9, base_y, bcol)
                cv.fill_rect(bx_l, yg + 2, bx_l + 9, yg + 7, bcol, 65)
            else:
                cv.fill_rect(bx_l, base_y, bx_l + 9, base_y + bh, bcol)
                cv.fill_rect(bx_l, yg + 7, bx_l + 9, yg + 14, bcol, 110)

    elif card_num == 9:
        # #9 AI models find encryption flaws: deep cyber sky + far network horizon + glowing cracked padlock + ground shadow
        yg = y0 + int(h * 0.74)
        cv.fill_vgrad(x0, y0, x1, yg, [(0.0, (10, 19, 42)), (1.0, (26, 52, 92))])
        for gx in range(8, int(w), 12):
            cv.draw_line_aa(x0 + gx, yg - 16, x0 + gx, yg, (52, 92, 145), 0.8, 95)
        cv.fill_vgrad(x0, yg, x1, y1, [(0.0, (18, 34, 62)), (1.0, (10, 18, 34))])
        px, py = x0 + w * 0.5, yg - 14
        cv.add_glow(px, py - 4, 26, (255, 165, 55), 0.65)
        # Cast shadow on ground plane
        cv.fill_poly_aa([(px - 14, yg + 4), (px + 18, yg + 4), (px + 24, yg + 11), (px - 8, yg + 11)], (6, 10, 20), 185)
        # Open/cracked shackle
        cv.stroke_circle_aa(px - 2, py - 14, 10.5, 3.2, (195, 210, 228))
        cv.fill_rect(px + 3, py - 16, px + 14, py - 6, (22, 44, 78))  # gap showing open shackle
        # Golden padlock body with glowing fissure
        cv.fill_rrect_aa(px - 14, py - 8, px + 14, py + 14, 3.0, (218, 166, 62))
        cv.draw_line_aa(px - 4, py - 7, px + 2, py + 2, (255, 245, 200), 1.8)
        cv.draw_line_aa(px + 2, py + 2, px - 2, py + 12, (255, 90, 45), 1.8)

    elif card_num == 10:
        # #10 Gambia marble-vote count: warm sunny sky + far trees + metal ballot drum & gleaming marble + table shadow
        yg = y0 + int(h * 0.68)
        cv.fill_vgrad(x0, y0, x1, yg, [(0.0, (46, 98, 146)), (0.65, (136, 182, 212)), (1.0, (242, 214, 156))])
        cv.fill_circle_aa(x0 + 56, y0 + 14, 7.5, (255, 244, 185), 240)
        cv.add_glow(x0 + 56, y0 + 14, 18, (255, 225, 130), 0.50)
        # Far Banjul foliage silhouette
        cv.fill_poly_aa([(x0, yg), (x0, yg - 12), (x0 + 22, yg - 16), (x0 + 48, yg - 11), (x1, yg - 15), (x1, yg)], (58, 92, 68))
        # Counting table + drum cast shadow
        cv.fill_vgrad(x0, yg, x1, y1, [(0.0, (196, 148, 92)), (1.0, (142, 98, 54))])
        dx_c = x0 + w * 0.46
        cv.fill_poly_aa([(dx_c - 14, yg + 10), (dx_c + 14, yg + 10), (dx_c + 4, yg + 18), (dx_c - 26, yg + 18)], (92, 60, 30), 175)
        # Cylindrical ballot drum + spout + marble
        cv.fill_rrect_aa(dx_c - 14, yg - 22, dx_c + 14, yg + 11, 4.0, (208, 142, 46))
        cv.fill_rrect_aa(dx_c - 14, yg - 24, dx_c + 14, yg - 17, 3.0, (82, 88, 98))
        cv.fill_rect(dx_c - 2.5, yg - 31, dx_c + 2.5, yg - 22, (60, 66, 76))
        cv.fill_circle_aa(dx_c, yg - 36, 4.2, (46, 132, 168))
        cv.fill_circle_aa(dx_c - 1.2, yg - 37.2, 1.4, (235, 250, 255))

    elif card_num == 11:
        # #11 Australia under-16 social media ban: warm Aussie sunset + coastal ridge + smartphone & glowing 16 ban + ground shadow
        yg = y0 + int(h * 0.72)
        cv.fill_vgrad(x0, y0, x1, yg, [(0.0, (32, 74, 118)), (0.55, (214, 118, 58)), (1.0, (246, 192, 102))])
        cv.fill_poly_aa([(x0, yg), (x0 + 20, yg - 9), (x0 + 48, yg - 6), (x1, yg - 11), (x1, yg)], (76, 52, 58))
        cv.fill_vgrad(x0, yg, x1, y1, [(0.0, (186, 132, 78)), (1.0, (120, 78, 44))])
        sx_p = x0 + 26
        # Cast shadow on ground
        cv.fill_poly_aa([(sx_p - 10, yg + 8), (sx_p + 12, yg + 8), (sx_p + 28, yg + 16), (sx_p + 4, yg + 16)], (68, 42, 24), 175)
        # Smartphone upright
        cv.fill_rrect_aa(sx_p - 12, y0 + 14, sx_p + 12, yg + 9, 3.5, (24, 30, 44))
        cv.fill_rect(sx_p - 9, y0 + 19, sx_p + 9, yg + 4, (38, 62, 98))
        for ay in range(int(y0) + 22, int(yg), 7):
            for ax in (sx_p - 7, sx_p - 1, sx_p + 4):
                cv.fill_rect(ax, ay, ax + 4, ay + 4, (92, 168, 232))
        # Red prohibition circle light source
        bx_b, by_b = sx_p + 16, yg - 6
        cv.add_glow(bx_b, by_b, 16, (255, 75, 65), 0.55)
        cv.fill_circle_aa(bx_b, by_b, 10.5, hex_rgb("#C92A2A"))
        cv.fill_circle_aa(bx_b, by_b, 7.5, (250, 246, 240))
        cv.draw_line_aa(bx_b - 6.5, by_b - 6.5, bx_b + 6.5, by_b + 6.5, hex_rgb("#C92A2A"), 2.2)

    elif card_num == 12:
        # #12 Gaia 2 billion stars map: deep cosmos + Milky Way star band + sun-lit ESA Gaia spacecraft + dark planetary limb
        cv.fill_vgrad(x0, y0, x1, y1, [(0.0, (6, 10, 24)), (0.6, (18, 32, 64)), (1.0, (34, 52, 90))])
        # Glowing Milky Way diagonal nebula + star field
        cv.draw_line_aa(x0 + 4, y0 + 14, x1 - 4, y1 - 18, (110, 145, 215), 14.0, 55)
        for i in range(48):
            sx = x0 + ((i * 37 + 11) % int(w - 4)) + 2
            sy = y0 + ((i * 53 + 7) % int(h - 14)) + 2
            sr = 1.1 if (i % 7 == 0) else 0.7
            cv.fill_circle_aa(sx, sy, sr, (235, 242, 255), 160 + (i % 90))
        # Bright solar glint + Gaia golden sunshield spacecraft (Midground)
        gx, gy = x0 + w * 0.5, y0 + h * 0.54
        cv.add_glow(gx, gy - 4, 22, (255, 210, 110), 0.65)
        cv.fill_poly_aa([(gx - 22, gy + 3), (gx + 22, gy + 3), (gx + 16, gy + 8), (gx - 16, gy + 8)], (218, 174, 72))
        cv.fill_rrect_aa(gx - 7, gy - 9, gx + 7, gy + 4, 2.0, (236, 206, 122))
        cv.fill_rect(gx + 1, gy - 9, gx + 7, gy + 4, (148, 118, 54))  # shadowed cylinder half
        # Foreground dark curved Earth/planet shadow limb
        cv.fill_circle_aa(x0 + w * 0.5, y1 + 38, 48, (8, 12, 24))

    elif card_num == 13:
        # #13 Machado convoy attacked in Venezuela: dramatic dusk + Andean hills + SUV convoy headlights & stones + road shadow
        yg = y0 + int(h * 0.64)
        cv.fill_vgrad(x0, y0, x1, yg, [(0.0, (44, 30, 62)), (0.6, (128, 62, 72)), (1.0, (218, 136, 76))])
        cv.fill_poly_aa([(x0, yg), (x0 + 18, yg - 15), (x0 + 44, yg - 9), (x1, yg - 17), (x1, yg)], (56, 38, 54))
        # Asphalt road + long car shadow + bright headlight cone
        cv.fill_vgrad(x0, yg, x1, y1, [(0.0, (58, 60, 70)), (1.0, (28, 30, 38))])
        cx_v, cy_v = x0 + 38, yg + 7
        cv.fill_poly_aa([(cx_v - 14, cy_v), (x0, cy_v + 4), (x0, cy_v + 16), (cx_v - 14, cy_v + 5)], (255, 232, 160), 135)
        cv.fill_poly_aa([(cx_v - 12, cy_v + 7), (cx_v + 18, cy_v + 7), (cx_v + 24, cy_v + 13), (cx_v - 6, cy_v + 13)], (14, 15, 22), 190)
        # White SUV silhouette
        cv.fill_rrect_aa(cx_v - 14, cy_v - 4, cx_v + 15, cy_v + 6, 2.0, (236, 238, 242))
        cv.fill_poly_aa([(cx_v - 8, cy_v - 9), (cx_v + 9, cy_v - 9), (cx_v + 12, cy_v - 4), (cx_v - 11, cy_v - 4)], (220, 226, 234))
        cv.fill_poly_aa([(cx_v - 7, cy_v - 8), (cx_v + 7, cy_v - 8), (cx_v + 9, cy_v - 4), (cx_v - 9, cy_v - 4)], (48, 64, 88))
        cv.fill_circle_aa(cx_v - 8, cy_v + 6, 3.5, (20, 22, 28))
        cv.fill_circle_aa(cx_v + 9, cy_v + 6, 3.5, (20, 22, 28))
        cv.add_glow(cx_v - 14, cy_v + 1, 10, (255, 225, 130), 0.70)
        # Thrown stones & impact burst
        for rx_s, ry_s in [(14, yg - 12), (22, yg - 16), (31, yg - 14), (48, yg - 15)]:
            cv.fill_circle_aa(x0 + rx_s, ry_s, 1.7, (38, 30, 36))
            cv.draw_line_aa(x0 + rx_s - 4, ry_s - 3, x0 + rx_s, ry_s, (225, 180, 140), 0.9, 160)

    cv.stroke_rect(x0, y0, x1, y1, hex_rgb("#BFB7A8"), 1)
    cv.reset_clip()


# =============================================================================
# 6. WORLD MAP + MIDDLE EAST ZOOM INSET + 2x7 COLORED-CIRCLE LEGEND
# =============================================================================

CONTINENT_POLYS = [
    # North America
    [(-162, 64), (-140, 69), (-110, 71), (-82, 67), (-62, 52), (-75, 38), (-81, 26), (-96, 19), (-84, 9), (-105, 20), (-118, 33), (-124, 48), (-148, 60)],
    # Greenland
    [(-52, 60), (-42, 60), (-22, 72), (-32, 81), (-56, 76)],
    # South America
    [(-80, 10), (-62, 10), (-35, -6), (-42, -23), (-58, -38), (-68, -54), (-74, -46), (-71, -18), (-81, -4)],
    # Europe
    [(-9, 37), (-9, 43), (-4, 48), (2, 51), (10, 58), (18, 68), (32, 69), (48, 62), (46, 46), (30, 45), (24, 37), (14, 38), (3, 42)],
    # UK / Ireland
    [(-8, 51), (-5, 58), (1, 53), (-3, 50)],
    # Africa
    [(-17, 15), (-6, 35), (11, 37), (32, 31), (43, 12), (51, 11), (40, -14), (28, -33), (18, -34), (12, -16), (9, 4), (-8, 5)],
    # Middle East & Asia
    [(27, 41), (36, 37), (35, 31), (44, 13), (56, 23), (49, 29), (57, 26), (68, 24), (77, 8), (88, 22), (98, 16), (104, 2), (109, 14), (122, 25), (122, 38), (132, 43), (142, 54), (168, 65), (140, 72), (90, 73), (52, 66), (45, 45)],
    # Japan
    [(131, 32), (138, 36), (142, 43), (140, 35)],
    # Indonesia / Maritime SE Asia
    [(96, 5), (106, -6), (118, -8), (126, -7), (114, 2)],
    [(131, -2), (141, -3), (149, -7), (140, -9), (133, -6)],
    # Australia
    [(114, -22), (130, -13), (142, -12), (153, -27), (148, -38), (132, -33), (115, -34)],
]


def draw_pin(cv, font_bold, x, y, num_str, color, bounds=None, label="pin"):
    """16px diameter colored pin (r=8.0) with crisp white halo and 10px bold number."""
    cv.fill_circle_aa(x, y, 8.8, (255, 255, 255), 240)
    cv.fill_circle_aa(x, y, 8.0, color, 255)
    sz = 10.0 if len(num_str) <= 2 else 9.0
    cv.draw_text(font_bold, num_str, x, y - sz * 0.48, sz, (255, 255, 255), align="center", bounds=bounds, label=label)


def draw_world_map_card(cv, font_bold, font_reg, x0, y0, x1, y1):
    cv.fill_rrect_aa(x0, y0, x1, y1, 3.0, BG_CARD)
    cv.stroke_rect(x0, y0, x1, y1, BORDER_CARD, 1)
    card_bounds = (x0, y0, x1, y1)

    cv.draw_text(font_bold, "WHERE IT HAPPENED", x0 + 7, y0 + 5, 11.0, RED_ACCENT, bounds=card_bounds, label="map_title")

    mx0, my0, mx1, my1 = x0 + 6, y0 + 21, x1 - 6, y0 + 169
    mw = mx1 - mx0
    mh = my1 - my0

    cv.set_clip(mx0, my0, mx1, my1)
    # Ocean gradient + graticule
    cv.fill_vgrad(mx0, my0, mx1, my1, [(0.0, (214, 226, 238)), (1.0, (196, 212, 228))])
    for lat in (-30, 0, 30, 60):
        gy = my0 + (78.0 - lat) / 136.0 * mh
        cv.draw_line_aa(mx0, gy, mx1, gy, (176, 194, 212), 0.7, 130)
    for lon in (-120, -60, 0, 60, 120):
        gx = mx0 + (lon + 165.0) / 335.0 * mw
        cv.draw_line_aa(gx, my0, gx, my1, (176, 194, 212), 0.7, 130)

    def proj(lon, lat):
        return (
            mx0 + (lon + 165.0) / 335.0 * mw,
            my0 + (78.0 - lat) / 136.0 * mh,
        )

    for poly in CONTINENT_POLYS:
        p2d = [proj(lon, lat) for lon, lat in poly]
        cv.fill_poly_aa(p2d, hex_rgb("#CEC5B4"))
        for i in range(len(p2d)):
            a = p2d[i]
            b = p2d[(i + 1) % len(p2d)]
            cv.draw_line_aa(a[0], a[1], b[0], b[1], hex_rgb("#9E9482"), 0.7, 180)

    # Small colored dots on main map for ALSO stories so geographic spread is visible
    also_dots = [
        (-94, 30, "N. AMERICA"),   # Texas
        (-94, 36, "N. AMERICA"),   # Arkansas
        (-78, -1, "LATIN AMERICA"),# Ecuador
        (-48, -16, "LATIN AMERICA"),# Brazil
        (-17, 14.7, "AFRICA"),     # Senegal
        (-0.1, 51.5, "EUROPE"),    # London
        (2.3, 48.8, "EUROPE"),     # France
        (138, -4, "SE ASIA"),      # Papua
        (151, -33, "OCEANIA"),     # NSW Australia
    ]
    for lon, lat, reg in also_dots:
        dx, dy = proj(lon, lat)
        cv.fill_circle_aa(dx, dy, 2.6, REGION_COLORS[reg], 210)

    # Middle East highlight rectangle on world map + leader lines to Indian Ocean Zoom Inset
    me_x0, me_y0 = proj(31, 36)
    me_x1, me_y1 = proj(58, 12)
    cv.stroke_rect(me_x0, me_y0, me_x1, me_y1, RED_ACCENT, 1)

    # MIDDLE EAST ZOOM inset placed cleanly in Indian Ocean blank water (~106x54 px)
    zx0, zy0, zx1, zy1 = mx0 + 116, my1 - 55, mx0 + 222, my1 - 2
    cv.draw_line_aa(me_x0, me_y1, zx0, zy0, RED_ACCENT, 0.9, 195)
    cv.draw_line_aa(me_x1, me_y1, zx1, zy0, RED_ACCENT, 0.9, 195)

    # Non-Middle-East numbered 16px pins on main map (all pairwise >17px apart!)
    main_pins = [
        ("12", mx0 + 15, my0 + 16, REGION_COLORS["WORLD"]),         # Space / Gaia
        ("9",  mx0 + 34, my0 + 44, REGION_COLORS["WORLD"]),         # Online / AI (US West)
        ("7",  mx0 + 62, my0 + 39, REGION_COLORS["N. AMERICA"]),    # Washington Schumer
        ("8",  mx0 + 80, my0 + 45, REGION_COLORS["N. AMERICA"]),    # US Economy
        ("13", mx0 + 72, my0 + 73, REGION_COLORS["LATIN AMERICA"]), # Venezuela
        ("10", mx0 + 109, my0 + 71, REGION_COLORS["AFRICA"]),       # Banjul Gambia
        ("2",  mx0 + 144, my0 + 29, REGION_COLORS["EUROPE"]),       # Kyiv / Kaniv
        ("4",  mx0 + 170, my0 + 51, REGION_COLORS["S. ASIA"]),      # Reko Diq Pakistan
        ("6",  mx0 + 212, my0 + 55, REGION_COLORS["E. ASIA"]),      # Fujian China
        ("11", mx0 + 232, my0 + 112, REGION_COLORS["OCEANIA"]),     # Australia (East Coast)
    ]
    for nstr, px, py, pcol in main_pins:
        draw_pin(cv, font_bold, px, py, nstr, pcol, bounds=(mx0, my0, mx1, my1), label=f"mpin_{nstr}")

    # Draw MIDDLE EAST ZOOM box
    cv.fill_rect(zx0, zy0, zx1, zy1, (218, 230, 240))
    # Simplified E. Med + Red Sea + Arabian Peninsula + Persian Gulf landmass inside zoom
    cv.fill_poly_aa([
        (zx0 + 12, zy0 + 12), (zx1 - 4, zy0 + 12), (zx1 - 4, zy0 + 24),
        (zx0 + 82, zy0 + 28), (zx0 + 90, zy0 + 38), (zx0 + 66, zy1 - 2),
        (zx0 + 26, zy1 - 2), (zx0 + 16, zy0 + 34),
    ], hex_rgb("#D6CCB8"))
    cv.fill_rect(zx0, zy0, zx1, zy0 + 12, hex_rgb("#321B22"), 230)
    cv.stroke_rect(zx0, zy0, zx1, zy1, RED_ACCENT, 1)
    cv.draw_text(font_bold, "MIDDLE EAST ZOOM", (zx0 + zx1) * 0.5, zy0 + 1.5, 9.0, (255, 242, 232), align="center", bounds=(zx0, zy0, zx1, zy1), label="me_zoom_hdr")

    # 5 well-separated 16px Middle East pins (1 Gaza, 3 Jerusalem, 5 Hormuz, 24 Yemen, 25 Lebanon)
    me_pins = [
        ("25", zx0 + 20, zy0 + 22, REGION_COLORS["MIDDLE EAST"]),
        ("3",  zx0 + 39, zy0 + 29, REGION_COLORS["MIDDLE EAST"]),
        ("1",  zx0 + 16, zy0 + 40, REGION_COLORS["MIDDLE EAST"]),
        ("24", zx0 + 57, zy0 + 43, REGION_COLORS["MIDDLE EAST"]),
        ("5",  zx0 + 84, zy0 + 30, REGION_COLORS["MIDDLE EAST"]),
    ]
    for nstr, px, py, pcol in me_pins:
        draw_pin(cv, font_bold, px, py, nstr, pcol, bounds=(zx0, zy0, zx1, zy1), label=f"mepin_{nstr}")

    cv.stroke_rect(mx0, my0, mx1, my1, hex_rgb("#BFB7A8"), 1)
    cv.reset_clip()

    # 2 columns x 7 rows legend with colored circles matching map pins!
    leg_left = [
        ("1", "Gaza City", "MIDDLE EAST"),
        ("2", "Kyiv / Kaniv", "EUROPE"),
        ("3", "Jerusalem", "MIDDLE EAST"),
        ("4", "Reko Diq", "S. ASIA"),
        ("5", "Hormuz", "MIDDLE EAST"),
        ("6", "Fujian", "E. ASIA"),
        ("7", "Washington", "N. AMERICA"),
    ]
    leg_right = [
        ("8", "US economy", "N. AMERICA"),
        ("9", "Online (AI)", "WORLD"),
        ("10", "Banjul", "AFRICA"),
        ("11", "Australia", "OCEANIA"),
        ("12", "Space (Gaia)", "WORLD"),
        ("13", "Venezuela", "LATIN AMERICA"),
        ("24", "Yemen / Leb.", "MIDDLE EAST"),
    ]
    ly0 = my1 + 6
    row_h = 13.6
    for col_idx, items in enumerate((leg_left, leg_right)):
        cx_base = mx0 + col_idx * 123
        for r_idx, (num_s, name_s, reg_s) in enumerate(items):
            ry = ly0 + r_idx * row_h
            ccx, ccy = cx_base + 6.5, ry + 5.5
            cv.fill_circle_aa(ccx, ccy, 6.2, REGION_COLORS[reg_s])
            cv.draw_text(font_bold, num_s, ccx, ccy - 4.4, 9.0, (255, 255, 255), align="center", bounds=card_bounds, label=f"leg_n_{num_s}")
            cv.draw_text(font_reg, name_s, cx_base + 15.5, ry + 1.0, 9.2, TEXT_BODY, bounds=card_bounds, label=f"leg_t_{num_s}")

    cv.draw_text(
        font_reg,
        "Pins = card nos. · dots = ALSO stories",
        mx0,
        y1 - 13,
        9.0,
        TEXT_MUTED,
        bounds=card_bounds,
        label="map_foot",
    )


# =============================================================================
# 7. FULL FRONT PAGE COMPOSITION (SUNDAY 6 DECEMBER 2026)
# =============================================================================

def render_front_page():
    font_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
    f_serif_bold = TTFFont(os.path.join(font_dir, "DejaVuSerif-Bold.ttf"))
    f_sans_bold = TTFFont(os.path.join(font_dir, "DejaVuSans-Bold.ttf"))
    f_sans = TTFFont(os.path.join(font_dir, "DejaVuSans.ttf"))

    cv = Canvas(1024, 1024, BG_PAPER)
    cv.add_paper_grain(0, 0, 1024, 1024, 1)

    # -------------------------------------------------------------------------
    # A. TOP DARK BANNER (y = 0..20)
    # -------------------------------------------------------------------------
    cv.fill_rect(0, 0, 1024, 20, NAVY_DARK)
    cv.draw_text(f_sans_bold, "THE WORLD IN ONE DAY", 10, 5.0, 10.0, (255, 255, 255), bounds=(0, 0, 300, 20), label="top_left")
    strap = "33 STORIES · 10 REGIONS · EACH HAPPENED, WAS REPORTED, OR IS SCHEDULED ON SUN 6 DEC"
    strap_sz = cv.fit_size_1line(f_sans_bold, strap, 750, 9.8, 9.0)
    cv.draw_text(f_sans_bold, strap, 1014, 5.2, strap_sz, GOLD_LIGHT, align="right", bounds=(240, 0, 1024, 20), label="top_strap")

    # -------------------------------------------------------------------------
    # B. MASTHEAD + RED SUBHEAD + 10 REGION COUNT PILLS (y = 20..130)
    # -------------------------------------------------------------------------
    title_str = "Sunday 6 December 2026"
    title_sz = cv.fit_size_1line(f_serif_bold, title_str, 996, 65.0, 40.0)
    cv.draw_text(f_serif_bold, title_str, 512, 23.0, title_sz, NAVY_DARK, align="center", bounds=(8, 20, 1016, 92), label="masthead_date")

    sub_str = "Israel says it killed Hamas’s military chief · Russian strikes kill 12 in Ukraine · Eisenkot faces midnight deadline"
    sub_sz = cv.fit_size_1line(f_serif_bold, sub_str, 996, 14.5, 9.0)
    cv.draw_text(f_serif_bold, sub_str, 512, 88.5, sub_sz, RED_ACCENT, shear=0.18, align="center", bounds=(8, 84, 1016, 107), label="masthead_sub")

    region_pills = [
        ("MIDDLE EAST", 6), ("EUROPE", 5), ("E. ASIA", 1), ("S. ASIA", 1), ("SE ASIA", 1),
        ("AFRICA", 2), ("OCEANIA", 2), ("N. AMERICA", 8), ("LATIN AMERICA", 3), ("WORLD", 4),
    ]
    pill_texts = [f"{r} {c}" for r, c in region_pills]
    pill_sz = 9.2
    pill_pad = 6.5
    pill_gap = 5.0
    pill_widths = [f_sans_bold.measure_width(pt, pill_sz) + pill_pad * 2 for pt in pill_texts]
    total_pw = sum(pill_widths) + pill_gap * (len(region_pills) - 1)
    px_cur = (1024.0 - total_pw) * 0.5
    py_pill = 109.0
    for (reg, _), pt, pw in zip(region_pills, pill_texts, pill_widths):
        cv.fill_rrect_aa(px_cur, py_pill, px_cur + pw, py_pill + 15.5, 7.5, REGION_COLORS[reg])
        cv.draw_text(f_sans_bold, pt, px_cur + pw * 0.5, py_pill + 3.2, pill_sz, (255, 255, 255), align="center", bounds=(px_cur, py_pill, px_cur + pw, py_pill + 16), label=f"rpill_{reg}")
        px_cur += pw + pill_gap

    cv.fill_rect(8, 129, 1016, 130, RULE_LIGHT)

    # -------------------------------------------------------------------------
    # C. NUMBERS BAR — 6 SUNDAY NUMBERS (y = 130..186)
    # -------------------------------------------------------------------------
    sunday_nums = [
        ("5th", "Hamas military chief killed since Oct 2023"),
        ("12", "killed by Russian strikes in Ukraine"),
        ("8", "hostages killed (final toll)"),
        ("5", "tankers ablaze (Iran claim)"),
        ("1.5m", "under-16 accounts hit"),
        ("5 days", "to US shutdown deadline"),
    ]
    num_y0, num_y1 = 131, 186
    cell_w = 1008.0 / 6.0
    for idx, (big_n, desc) in enumerate(sunday_nums):
        cx0 = 8.0 + idx * cell_w
        cx1 = cx0 + cell_w
        if idx > 0:
            cv.fill_rect(cx0, num_y0 + 5, cx0 + 1, num_y1 - 5, RULE_LIGHT)
        cbounds = (cx0 + 4, num_y0, cx1 - 3, num_y1)
        cv.draw_text(f_serif_bold, big_n, cx0 + 7, num_y0 + 3, 21.0, RED_ACCENT, bounds=cbounds, label=f"num_val_{idx}")
        cv.draw_paragraph(
            f_sans, desc, cx0 + 7, num_y0 + 28, cell_w - 12, 25, 9.5, 1.16, TEXT_BODY,
            bounds=cbounds, label=f"num_desc_{idx}",
        )

    # -------------------------------------------------------------------------
    # D. TIMELINE BAR WITH REAL UTC TIMES (y = 187..209)
    # -------------------------------------------------------------------------
    tl_y0, tl_y1 = 187, 209
    cv.fill_rect(0, tl_y0, 1024, tl_y1, NAVY_BAR)
    tl_items = [
        ("Overnight", "Gaza City strike"),
        ("Overnight", "missiles on Kyiv, Kaniv"),
        ("13:00", "Abu Dhabi GP start (sched.)"),
        ("22:00", "Eisenkot deadline (midnight Israel)"),
        ("Sun", "Gambia count"),
    ]
    tx = 10.0
    ty_tl = tl_y0 + 6.0
    b_hdr = cv.draw_text(f_sans_bold, "SUNDAY · UTC", tx, ty_tl, 9.5, GOLD_LIGHT, bounds=(0, tl_y0, 140, tl_y1), label="tl_hdr")
    tx = b_hdr[2] + 13.0
    arrow_str = "→"
    for idx, (t_bold, t_ev) in enumerate(tl_items):
        b1 = cv.draw_text(f_sans_bold, t_bold, tx, ty_tl, 9.4, GOLD_LIGHT, bounds=(0, tl_y0, 1024, tl_y1), label=f"tl_t_{idx}")
        tx = b1[2] + 4.5
        b2 = cv.draw_text(f_sans, t_ev, tx, ty_tl, 9.4, (238, 242, 248), bounds=(0, tl_y0, 1024, tl_y1), label=f"tl_e_{idx}")
        tx = b2[2] + 8.5
        if idx < len(tl_items) - 1:
            ba = cv.draw_text(f_sans_bold, arrow_str, tx, ty_tl, 9.4, hex_rgb("#7F95B8"), bounds=(0, tl_y0, 1024, tl_y1), label=f"tl_arr_{idx}")
            tx = ba[2] + 8.5

    # -------------------------------------------------------------------------
    # E. ROW 1: 3 LARGE LEAD STORIES + WORLD MAP CARD (y = 214..502)
    # -------------------------------------------------------------------------
    lead_y0, lead_y1 = 214, 502
    lead_w = 244
    lead_gap = 6
    leads = [
        {
            "num": 1,
            "region": "GAZA CITY · ISRAEL-HAMAS",
            "reg_key": "MIDDLE EAST",
            "badge": "CLAIM",
            "headline": ["Israel says Hamas", "military chief killed"],
            "body": "Army says Nafez Sabih died in an overnight Gaza City strike, the fifth Hamas military commander killed since Oct 2023.",
            "why": "Hamas loses its armed wing’s top commander again.",
            "source": "Israeli military · Reuters",
            "draw_fn": draw_lead1_gaza,
        },
        {
            "num": 2,
            "region": "KYIV · KANIV · UKRAINE",
            "reg_key": "EUROPE",
            "badge": "CONFIRMED",
            "headline": ["Russian strikes kill", "12 in Ukraine"],
            "body": "Overnight missiles hit Kyiv and the Kaniv hydroelectric dam on the Dnipro river, officials and rescuers confirm.",
            "why": "A major dam on Ukraine’s main river took direct fire.",
            "source": "Ukrainian officials · Reuters",
            "draw_fn": draw_lead2_kaniv,
        },
        {
            "num": 3,
            "region": "JERUSALEM · ISRAEL",
            "reg_key": "MIDDLE EAST",
            "badge": "SCHEDULED",
            "headline": ["Eisenkot faces midnight", "deadline to form government"],
            "body": "Must announce a coalition by Sunday midnight (22:00 UTC) to replace Netanyahu, or seek a 14-day extension from the president.",
            "why": "A coalition deal could end Netanyahu’s long rule.",
            "source": "President’s office · Reuters",
            "draw_fn": draw_lead3_knesset,
        },
    ]

    # Compute ONE uniform font size across ALL 3 lead 2-line headlines!
    inner_lead_w = lead_w - 14
    uniform_lead_sz = 16.0
    for ld in leads:
        for hline in ld["headline"]:
            uniform_lead_sz = min(uniform_lead_sz, cv.fit_size_1line(f_serif_bold, hline, inner_lead_w, uniform_lead_sz, 9.0))

    for idx, ld in enumerate(leads):
        lx0 = 8 + idx * (lead_w + lead_gap)
        lx1 = lx0 + lead_w
        cbounds = (lx0, lead_y0, lx1, lead_y1)
        cv.fill_rrect_aa(lx0, lead_y0, lx1, lead_y1, 3.0, BG_CARD)
        cv.stroke_rect(lx0, lead_y0, lx1, lead_y1, BORDER_CARD, 1)

        # Scene illustration (124px tall)
        ill_y1 = lead_y0 + 124
        ld["draw_fn"](cv, lx0 + 1, lead_y0 + 1, lx1 - 1, ill_y1, f_sans_bold)
        cv.fill_rect(lx0 + 1, ill_y1, lx1 - 1, ill_y1 + 1, BORDER_CARD)

        # Region + uniform-height verification badge
        ry_reg = ill_y1 + 5
        bx0_b, _, _, _ = draw_badge(cv, f_sans_bold, ld["badge"], lx1 - 6, ry_reg, align="right", height=14, bounds=cbounds, label=f"lead_bdg_{ld['num']}")
        reg_sz = cv.fit_size_1line(f_sans_bold, ld["region"], bx0_b - (lx0 + 7) - 4, 9.5, 9.0)
        cv.draw_text(f_sans_bold, ld["region"], lx0 + 7, ry_reg + 2.5, reg_sz, REGION_COLORS[ld["reg_key"]], bounds=cbounds, label=f"lead_reg_{ld['num']}")

        # Uniform 2-line headline
        hy0 = ry_reg + 19
        cv.draw_text(f_serif_bold, ld["headline"][0], lx0 + 7, hy0, uniform_lead_sz, TEXT_INK, bounds=cbounds, label=f"lead_h1_{ld['num']}")
        cv.draw_text(f_serif_bold, ld["headline"][1], lx0 + 7, hy0 + uniform_lead_sz * 1.18, uniform_lead_sz, TEXT_INK, bounds=cbounds, label=f"lead_h2_{ld['num']}")

        # Body text
        by_body = hy0 + uniform_lead_sz * 2.42 + 2
        cv.draw_paragraph(
            f_sans, ld["body"], lx0 + 7, by_body, inner_lead_w, 52, 9.8, 1.22, TEXT_BODY,
            bounds=cbounds, label=f"lead_body_{ld['num']}",
        )

        # WHY IT MATTERS + >=6px gap above >=9px source line
        why_y = lead_y1 - 40
        cv.fill_rect(lx0 + 7, why_y, lx0 + 9, why_y + 21, RED_ACCENT)
        wb = cv.draw_text(f_sans_bold, "WHY IT MATTERS", lx0 + 13, why_y + 0.5, 9.2, RED_ACCENT, bounds=cbounds, label=f"lead_why_k_{ld['num']}")
        # Wrap why text onto line 1 remainder + line 2, or clean 2 lines
        rem_w = (lx1 - 7) - (wb[2] + 5)
        words = ld["why"].split(" ")
        line1_w = ""
        rest_idx = 0
        for wi, wd in enumerate(words):
            cand = wd if not line1_w else (line1_w + " " + wd)
            if f_sans.measure_width(cand, 9.2) <= rem_w:
                line1_w = cand
                rest_idx = wi + 1
            else:
                break
        if line1_w:
            cv.draw_text(f_sans, line1_w, wb[2] + 5, why_y + 0.5, 9.2, TEXT_INK, bounds=cbounds, label=f"lead_why_1_{ld['num']}")
        line2_w = " ".join(words[rest_idx:])
        if line2_w:
            sz_w2 = cv.fit_size_1line(f_sans, line2_w, inner_lead_w - 6, 9.2, 9.0)
            cv.draw_text(f_sans, line2_w, lx0 + 13, why_y + 11.5, sz_w2, TEXT_INK, bounds=cbounds, label=f"lead_why_2_{ld['num']}")

        # Source line (>=9.2px, >=6px clear below WHY IT MATTERS!)
        src_y = lead_y1 - 12.5
        cv.draw_text(f_sans, ld["source"], lx0 + 7, src_y, 9.2, TEXT_MUTED, bounds=cbounds, label=f"lead_src_{ld['num']}")

    # World Map Card on right of Row 1 (aligned exact top=214 & bottom=502)
    map_x0 = 8 + 3 * (lead_w + lead_gap)
    draw_world_map_card(cv, f_sans_bold, f_sans, map_x0, lead_y0, 1016, lead_y1)

    # -------------------------------------------------------------------------
    # F. ROWS 2 & 3: 2x5 SMALL STORY CARDS WITH LEFT 70x78 THUMBNAILS
    # -------------------------------------------------------------------------
    small_cards = [
        # Row 2 (#4..#8)
        {
            "num": 4, "region": "PAKISTAN", "reg_key": "S. ASIA", "badge": "OFFICIAL",
            "headline": "Final toll: 8 hostages killed at Reko Diq mine",
            "body": "3 foreign workers and 5 Pakistanis killed; Barrick halts the mine.",
            "source": "govt final count · Xinhua",
        },
        {
            "num": 5, "region": "HORMUZ · IRAN-US", "reg_key": "MIDDLE EAST", "badge": "CLAIM",
            "headline": "Iran says 5 tankers ablaze; US probes F-16 loss",
            "body": "US checks friendly-fire jet loss; Iran claims it seized rescue drone boat.",
            "source": "IRGC · Pentagon · Reuters",
        },
        {
            "num": 6, "region": "FUJIAN · CHINA", "reg_key": "E. ASIA", "badge": "OFFICIAL",
            "headline": "Fujian tunnel fire: toll 26",
            "body": "CCTV: semi-trailer fire in Jikeng tunnel on the Shenyang–Haikou expressway; most dead were bus passengers.",
            "source": "CCTV · Fire Fri 4 Dec · toll reported Sun",
        },
        {
            "num": 7, "region": "US POLITICS", "reg_key": "N. AMERICA", "badge": "OFFICIAL",
            "headline": "Schumer won’t run again in 2028",
            "body": "Senate Democratic leader ends a nearly 50-year career in Congress.",
            "source": "Sen. Schumer · NYT",
        },
        {
            "num": 8, "region": "US ECONOMY", "reg_key": "N. AMERICA", "badge": "OFFICIAL",
            "headline": "US lost 6,000 jobs in November",
            "body": "Forecasts +90,000; 2nd drop in 5 months (report released Fri; reaction Sun).",
            "source": "Labor Dept · AP",
        },
        # Row 3 (#9..#13)
        {
            "num": 9, "region": "ONLINE · AI", "reg_key": "WORLD", "badge": "CONFIRMED",
            "headline": "AI models find flaws in web encryption",
            "body": "OpenAI and Anthropic say unreleased models found holes in encryption maths.",
            "source": "OpenAI · Anthropic · NYT",
        },
        {
            "num": 10, "region": "BANJUL · GAMBIA", "reg_key": "AFRICA", "badge": "SCHEDULED",
            "headline": "Barrow leads Gambia’s marble-vote count",
            "body": "About 49% in partial count, with ~1/5 of polling stations reporting Sunday.",
            "source": "IEC Gambia · Reuters",
        },
        {
            "num": 11, "region": "AUSTRALIA · TECH", "reg_key": "OCEANIA", "badge": "CONFIRMED",
            "headline": "Under-16 social media ban hits 1.5m accounts",
            "body": "Australia’s landmark under-16 ban has deactivated 1.5m accounts.",
            "source": "eSafety · ABC AU",
        },
        {
            "num": 12, "region": "SPACE · SCIENCE", "reg_key": "WORLD", "badge": "OFFICIAL",
            "headline": "Gaia releases a map of 2 billion stars",
            "body": "Europe’s Gaia mission publishes a rich star catalogue of two billion stars.",
            "source": "ESA Gaia · Reuters",
        },
        {
            "num": 13, "region": "VENEZUELA", "reg_key": "LATIN AMERICA", "badge": "REPORTED",
            "headline": "Machado’s convoy attacked",
            "body": "Protesters threw stones and bottles at the Nobel Peace laureate’s motorcade.",
            "source": "Machado team · AP",
        },
    ]

    sc_gap = 6
    sc_w = 196.8  # 5 * 196.8 + 4 * 6 = 1008px (x=8..1016)
    sc_h = 119
    row_ys = [508, 633]  # Row 2: 508..627, Row 3: 633..752

    for i, sc in enumerate(small_cards):
        r_idx = i // 5
        c_idx = i % 5
        sx0 = int(round(8 + c_idx * (sc_w + sc_gap)))
        sx1 = int(round(8 + c_idx * (sc_w + sc_gap) + sc_w))
        sy0 = row_ys[r_idx]
        sy1 = sy0 + sc_h
        cbounds = (sx0, sy0, sx1, sy1)

        cv.fill_rrect_aa(sx0, sy0, sx1, sy1, 2.5, BG_CARD)
        cv.stroke_rect(sx0, sy0, sx1, sy1, BORDER_CARD, 1)

        # Top header bar inside card: colored number circle + region + verification badge
        ccx, ccy = sx0 + 11.5, sy0 + 11.0
        cv.fill_circle_aa(ccx, ccy, 7.2, REGION_COLORS[sc["reg_key"]])
        cv.draw_text(f_sans_bold, str(sc["num"]), ccx, ccy - 4.5, 9.0, (255, 255, 255), align="center", bounds=cbounds, label=f"sc_num_{sc['num']}")

        bx0_b, _, _, _ = draw_badge(cv, f_sans_bold, sc["badge"], sx1 - 5, sy0 + 4.0, align="right", height=14, bounds=cbounds, label=f"sc_bdg_{sc['num']}")
        reg_max = bx0_b - (sx0 + 22) - 3
        rsz = cv.fit_size_1line(f_sans_bold, sc["region"], reg_max, 9.0, 9.0)
        cv.draw_text(f_sans_bold, sc["region"], sx0 + 22, sy0 + 6.5, rsz, REGION_COLORS[sc["reg_key"]], bounds=cbounds, label=f"sc_reg_{sc['num']}")

        # Exact 70x78 square-ish left illustration + right text column!
        th_x0 = sx0 + 5
        th_y0 = sy0 + 22
        th_x1 = th_x0 + 70
        th_y1 = th_y0 + 78
        draw_small_thumb(cv, sc["num"], th_x0, th_y0, th_x1, th_y1)

        tx0 = th_x1 + 6
        tx_w = (sx1 - 5) - tx0  # ~111px
        hy_end = cv.draw_paragraph(
            f_serif_bold, sc["headline"], tx0, th_y0, tx_w, 37, 10.2, 1.15, TEXT_INK,
            bounds=cbounds, label=f"sc_h_{sc['num']}",
        )
        by_start = hy_end + 3.0
        avail_body_h = max(22.0, (sy1 - 17.5) - by_start)
        cv.draw_paragraph(
            f_sans, sc["body"], tx0, by_start, tx_w, avail_body_h, 9.0, 1.13, TEXT_BODY,
            bounds=cbounds, label=f"sc_b_{sc['num']}",
        )

        # Full-width >=9px source line cleanly along card bottom
        src_sz = cv.fit_size_1line(f_sans, sc["source"], (sx1 - sx0) - 12, 9.0, 9.0)
        cv.draw_text(f_sans, sc["source"], sx0 + 5, sy1 - 12.5, src_sz, TEXT_MUTED, bounds=cbounds, label=f"sc_src_{sc['num']}")

    # -------------------------------------------------------------------------
    # G. ALSO ON SUNDAY 6 DECEMBER — 20 STORIES, EACH 1 LINE WITH SOURCE & 14px CIRCLE
    # -------------------------------------------------------------------------
    also_y0 = 758
    cv.fill_rect(8, also_y0 - 2, 1016, also_y0 - 1, RULE_LIGHT)
    cv.draw_text(f_sans_bold, "ALSO ON SUNDAY 6 DECEMBER", 8, also_y0 + 2, 11.5, RED_ACCENT, bounds=(8, also_y0, 400, also_y0 + 18), label="also_hdr")
    cv.draw_text(f_sans, "20 more stories, each with its own source", 1016, also_y0 + 3.5, 9.5, TEXT_MUTED, align="right", bounds=(600, also_y0, 1016, also_y0 + 18), label="also_sub")

    # (num, region_key, place, headline_1line, optional_badge, source)
    also_items = [
        # Col 1 (#14..#20)
        (14, "N. AMERICA", "Washington", "Nvidia’s Huang grilled in Congress on China", None, "NYT"),
        (15, "EUROPE", "CIA", "Putin unlikely to seek peace before spring 2027", None, "NYT"),
        (16, "N. AMERICA", "Texas", "Port Neches plant emits carcinogens after waiver", None, "NYT"),
        (17, "SE ASIA", "Indonesia", "Papua death toll rises to 62", None, "AP"),
        (18, "LATIN AMERICA", "Ecuador", "Floods and landslides: at least 1 dead, 3 missing", None, "AP"),
        (19, "EUROPE", "Channel", "Three migrants die crossing in two days", None, "AFP"),
        (20, "OCEANIA", "Australia", "Surfer killed by shark in New South Wales", None, "ABC AU"),
        # Col 2 (#21..#27)
        (21, "LATIN AMERICA", "Brazil", "President Lula’s surgery a success", None, "Reuters"),
        (22, "AFRICA", "Senegal", "President visits Bargny victims’ families", None, "AFP"),
        (23, "WORLD", "Climate", "El Niño weakens natural buffer to warming", None, "NYT"),
        (24, "MIDDLE EAST", "Yemen", "Houthis threaten Riyadh, Aramco HQ", "CLAIM", "AJ"),
        (25, "MIDDLE EAST", "Lebanon", "Hezbollah launches bid to defend itself", None, "Reuters"),
        (26, "EUROPE", "London", "MI6 chief: global conflicts are merging", None, "BBC"),
        (27, "EUROPE", "France", "Halves tourist visas issued to Russians", None, "AFP"),
        # Col 3 (#28..#33)
        (28, "MIDDLE EAST", "F1", "Hadjar starts season finale from first pole, ahead of Verstappen", "SCHEDULED", "AP"),
        (29, "WORLD", "Markets", "Bitcoin near $45,000, still ~24% down on week", None, "Reuters"),
        (30, "N. AMERICA", "Arkansas", "Siloam Springs tornado: 9,000+ without power", None, "AP"),
        (31, "N. AMERICA", "Washington", "Trump posthumously pardons Billie Holiday", "OFFICIAL", "AP"),
        (32, "N. AMERICA", "US", "5 days to Dec 11 shutdown deadline; talks go on", "SCHEDULED", "AP"),
        (33, "N. AMERICA", "USA", "Warren Buffett laid to rest in Omaha (died Tue 1 Dec)", None, "AP"),
    ]

    col_specs = [
        (8, 312, also_items[0:7]),
        (317, 600, also_items[7:14]),
        (605, 1016, also_items[14:20]),
    ]
    also_row_y0 = also_y0 + 20
    also_row_h = 18.8

    for col_i, (cx0, cx1, c_items) in enumerate(col_specs):
        for r_i, (num, reg_k, place, story_txt, bdg, src) in enumerate(c_items):
            ry = also_row_y0 + r_i * also_row_h
            rbounds = (cx0, ry - 1, cx1, ry + also_row_h)

            # 14px diameter solid region-colored circle
            ccx, ccy = cx0 + 7.0, ry + 6.5
            cv.fill_circle_aa(ccx, ccy, 7.0, REGION_COLORS[reg_k])
            cv.draw_text(f_sans_bold, str(num), ccx, ccy - 4.4, 9.0, (255, 255, 255), align="center", bounds=rbounds, label=f"also_n_{num}")

            # Measure total line width to fit cleanly on 1 single line >=9.0px
            tx_start = cx0 + 18.0
            avail_w = (cx1 - 2) - tx_start
            bdg_w = (f_sans_bold.measure_width(bdg, 9.0) + 11.0) if bdg else 0.0
            sz = 9.4
            while sz > 9.0:
                needed = (
                    f_sans_bold.measure_width(place + " ", sz)
                    + f_sans.measure_width(story_txt + " ", sz)
                    + bdg_w
                    + f_sans.measure_width(src, 9.0)
                )
                if needed <= avail_w:
                    break
                sz = max(9.0, round(sz - 0.2, 2))

            bp = cv.draw_text(f_sans_bold, place, tx_start, ry + 2.0, sz, REGION_COLORS[reg_k], bounds=rbounds, label=f"also_p_{num}")
            bs = cv.draw_text(f_sans, story_txt, bp[2] + 3.5, ry + 2.0, sz, TEXT_INK, bounds=rbounds, label=f"also_t_{num}")
            cur_x = bs[2] + 4.0
            if bdg:
                _, _, bx1_b, _ = draw_badge(cv, f_sans_bold, bdg, cur_x, ry + 0.5, align="left", height=13, bounds=rbounds, label=f"also_b_{num}")
                cur_x = bx1_b + 4.0
            cv.draw_text(f_sans, src, cur_x, ry + 2.3, 9.0, TEXT_MUTED, bounds=rbounds, label=f"also_s_{num}")

    # -------------------------------------------------------------------------
    # H. DATE CHECK BOX (y = 916..976)
    # -------------------------------------------------------------------------
    dc_y0, dc_y1 = 916, 976
    cv.stroke_rrect_aa(8, dc_y0, 1016, dc_y1, 3.0, 1.5, RED_ACCENT, hex_rgb("#FBF5EE"))
    dc_bounds = (8, dc_y0, 1016, dc_y1)

    cv.fill_rrect_aa(15, dc_y0 + 7, 92, dc_y0 + 23, 2.5, RED_ACCENT)
    cv.draw_text(f_sans_bold, "DATE CHECK", 53.5, dc_y0 + 10.2, 9.5, (255, 255, 255), align="center", bounds=dc_bounds, label="dc_badge")

    dc_lines = [
        "Every story above happened, was first reported, or is scheduled on Sunday 6 December 2026 (any time zone). Some tolls (Fujian, Reko Diq) are final counts",
        "first published Sunday; the incidents began earlier. Left out as earlier days’ news: Fort Hood gunman Nidal Hasan executed (Sat 5 Dec) · US Nov jobs report",
        "released Fri 4 Dec (Sunday reaction in #8) · Congo Ebola deaths >6,000 (3–4 Dec) · Canada’s Carney on 2030 climate goal (3–4 Dec). Upcoming: US shutdown Fri 11 Dec.",
    ]
    for li, dln in enumerate(dc_lines):
        dsz = cv.fit_size_1line(f_sans, dln, 910, 9.3, 9.0)
        cv.draw_text(f_sans, dln, 100, dc_y0 + 8.0 + li * 16.0, dsz, TEXT_BODY, bounds=dc_bounds, label=f"dc_L{li + 1}")

    # -------------------------------------------------------------------------
    # I. FOOTER: HOW SURE LEGEND (ALL 5 BADGES) + DRAWN ILLUSTRATIONS CREDIT
    # -------------------------------------------------------------------------
    ft_y0 = 981
    ft_bounds = (0, 978, 1024, 1024)
    bh = cv.draw_text(f_sans_bold, "HOW SURE:", 8, ft_y0 + 2.5, 9.2, TEXT_INK, bounds=ft_bounds, label="ft_hdr")

    row1_badges = [
        ("OFFICIAL", "authority’s own word or count"),
        ("CONFIRMED", "verified across multiple outlets"),
        ("REPORTED", "carried by a named outlet"),
    ]
    fx = bh[2] + 8.0
    for bk, bdesc in row1_badges:
        _, _, bx1_f, _ = draw_badge(cv, f_sans_bold, bk, fx, ft_y0 + 0.5, align="left", height=14, bounds=ft_bounds, label=f"ft_b_{bk}")
        bt = cv.draw_text(f_sans, bdesc, bx1_f + 4.5, ft_y0 + 2.5, 9.2, TEXT_MUTED, bounds=ft_bounds, label=f"ft_d_{bk}")
        fx = bt[2] + 14.0

    ft_y2 = 1002
    row2_badges = [
        ("CLAIM", "one side’s word, unverified"),
        ("SCHEDULED", "set to happen on Sunday 6 Dec"),
    ]
    fx2 = bh[2] + 8.0
    for bk, bdesc in row2_badges:
        _, _, bx1_f, _ = draw_badge(cv, f_sans_bold, bk, fx2, ft_y2 + 0.5, align="left", height=14, bounds=ft_bounds, label=f"ft_b_{bk}")
        bt = cv.draw_text(f_sans, bdesc, bx1_f + 4.5, ft_y2 + 2.5, 9.2, TEXT_MUTED, bounds=ft_bounds, label=f"ft_d_{bk}")
        fx2 = bt[2] + 16.0

    cv.draw_text(
        f_sans,
        "All scenes are drawn illustrations, not photographs.",
        1016,
        ft_y2 + 2.5,
        9.2,
        TEXT_MUTED,
        align="right",
        bounds=ft_bounds,
        label="ft_credit",
    )

    return cv


def main():
    cv = render_front_page()
    overlaps, overflows = cv.verify_layout()
    print(f"Registered text boxes: {len(cv.text_boxes)}")
    print(f"Overlap count: {len(overlaps)}")
    print(f"Overflow count: {len(overflows)}")
    if overlaps:
        for ov in overlaps[:10]:
            print("  OVERLAP:", ov)
        raise SystemExit("Layout verification failed: text overlap detected.")
    if overflows:
        for of in overflows[:10]:
            print("  OVERFLOW:", of)
        raise SystemExit("Layout verification failed: card bounds overflow detected.")

    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "entry.png")
    write_png(out_path, cv.w, cv.h, cv.buf)
    print(f"Saved {out_path} ({cv.w}x{cv.h})")


if __name__ == "__main__":
    main()
