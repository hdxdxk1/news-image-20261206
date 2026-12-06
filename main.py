#!/usr/bin/env python3
"""News Image 20261206 - Sunday 6 December 2026 world news, one image.

Pure stdlib (zlib, struct, binascii, math, os, sys): a PNG encoder, a
TrueType outline rasteriser, and the newspaper layout from the build spec
(claude-1206-spec.md) using only the verified news list (news-1206.md).
No network, no clock, no randomness: two runs write identical bytes.
"""
import binascii
import math
import os
import struct
import sys
import zlib

W, H = 1024, 1024


# ---------- byte helpers ----------
def u16(b, o):
    return (b[o] << 8) | b[o + 1]


def i16(b, o):
    v = (b[o] << 8) | b[o + 1]
    return v - 65536 if v >= 32768 else v


def u32(b, o):
    return (b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]


def i8(b, o):
    v = b[o]
    return v - 256 if v >= 128 else v


def f2dot14(b, o):
    return i16(b, o) / 16384.0


def hx(s):
    s = s.lstrip('#')
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


# ---------- PNG ----------
def write_png(path, canvas):
    w, h = canvas.w, canvas.h
    raw = bytearray()
    stride = w * 3
    for yy in range(h):
        raw.append(0)
        raw += canvas.pix[yy * stride:(yy + 1) * stride]
    comp = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        out = struct.pack('>I', len(data)) + tag + data
        out += struct.pack('>I', binascii.crc32(tag + data) & 0xffffffff)
        return out

    ihdr = struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) + chunk(b'IDAT', comp) + chunk(b'IEND', b'')
    with open(path, 'wb') as f:
        f.write(png)
    return len(png)


# ---------- canvas ----------
class Canvas:
    def __init__(self, w, h, bg):
        self.w = w
        self.h = h
        self.pix = bytearray(bytes(bg) * (w * h))

    def _clip(self, x, y, w, h):
        x0 = max(0, int(x))
        y0 = max(0, int(y))
        x1 = min(self.w, int(x + w))
        y1 = min(self.h, int(y + h))
        return x0, y0, x1, y1

    def fill_rect(self, x, y, w, h, color):
        x0, y0, x1, y1 = self._clip(x, y, w, h)
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes(color) * (x1 - x0)
        w3 = self.w * 3
        for yy in range(y0, y1):
            o = yy * w3 + x0 * 3
            self.pix[o:o + (x1 - x0) * 3] = row

    def rect(self, x, y, w, h, color, t=1):
        self.fill_rect(x, y, w, t, color)
        self.fill_rect(x, y + h - t, w, t, color)
        self.fill_rect(x, y, t, h, color)
        self.fill_rect(x + w - t, y, t, h, color)

    def vgrad(self, x, y, w, h, c0, c1, noise=False):
        x0, y0, x1, y1 = self._clip(x, y, w, h)
        if x1 <= x0 or y1 <= y0:
            return
        w3 = self.w * 3
        hh = max(1, h - 1)
        for yy in range(y0, y1):
            t = (yy - y) / hh
            r = round(c0[0] + (c1[0] - c0[0]) * t)
            g = round(c0[1] + (c1[1] - c0[1]) * t)
            b = round(c0[2] + (c1[2] - c0[2]) * t)
            if noise:
                row = bytearray()
                for xx in range(x0, x1):
                    n = ((xx * 374761393 + yy * 668265263) & 0x7fffffff) % 7 - 3
                    row += bytes((max(0, min(255, r + n)),
                                  max(0, min(255, g + n)),
                                  max(0, min(255, b + n))))
                self.pix[yy * w3 + x0 * 3:yy * w3 + x1 * 3] = row
            else:
                row = bytes((r, g, b)) * (x1 - x0)
                self.pix[yy * w3 + x0 * 3:yy * w3 + x1 * 3] = row

    def hgrad(self, x, y, w, h, c0, c1):
        x0, y0, x1, y1 = self._clip(x, y, w, h)
        if x1 <= x0 or y1 <= y0:
            return
        w3 = self.w * 3
        ww = max(1, w - 1)
        for xx in range(x0, x1):
            t = (xx - x) / ww
            col = bytes((round(c0[0] + (c1[0] - c0[0]) * t),
                         round(c0[1] + (c1[1] - c0[1]) * t),
                         round(c0[2] + (c1[2] - c0[2]) * t)))
            for yy in range(y0, y1):
                o = yy * w3 + xx * 3
                self.pix[o:o + 3] = col

    def blend_px(self, x, y, color, a):
        if a <= 0:
            return
        if x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        o = (y * self.w + x) * 3
        p = self.pix
        if a >= 1:
            p[o] = color[0]
            p[o + 1] = color[1]
            p[o + 2] = color[2]
        else:
            ia = 1.0 - a
            p[o] = int(color[0] * a + p[o] * ia)
            p[o + 1] = int(color[1] * a + p[o + 1] * ia)
            p[o + 2] = int(color[2] * a + p[o + 2] * ia)

    def poly(self, pts, color, alpha=1.0):
        """Scanline fill, non-zero winding. pts: list of (x, y) float."""
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h, int(math.ceil(max(ys))))
        edges = []
        n = len(pts)
        for i in range(n):
            ax, ay = pts[i]
            bx, by = pts[(i + 1) % n]
            if ay == by:
                continue
            edges.append((ax, ay, bx, by))
        w3 = self.w * 3
        for yy in range(y0, y1):
            yc = yy + 0.5
            cross = []
            for (ax, ay, bx, by) in edges:
                if (ay <= yc < by) or (by <= yc < ay):
                    t = (yc - ay) / (by - ay)
                    cross.append((ax + t * (bx - ax), 1 if by > ay else -1))
            if not cross:
                continue
            cross.sort()
            wind = 0
            for i in range(len(cross) - 1):
                wind += cross[i][1]
                if wind:
                    xa = cross[i][0]
                    xb = cross[i + 1][0]
                    ix0 = max(0, int(math.ceil(xa - 0.5)))
                    ix1 = min(self.w, int(math.ceil(xb - 0.5)))
                    if ix1 <= ix0:
                        continue
                    if alpha >= 1.0:
                        row = bytes(color) * (ix1 - ix0)
                        o = yy * w3 + ix0 * 3
                        self.pix[o:o + (ix1 - ix0) * 3] = row
                    else:
                        for xx in range(ix0, ix1):
                            self.blend_px(xx, yy, color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        r2 = r * r
        y0 = max(0, int(math.floor(cy - r)))
        y1 = min(self.h, int(math.ceil(cy + r)))
        w3 = self.w * 3
        for yy in range(y0, y1):
            dy = yy + 0.5 - cy
            dx = math.sqrt(max(0.0, r2 - dy * dy))
            ix0 = max(0, int(math.ceil(cx - dx - 0.5)))
            ix1 = min(self.w, int(math.ceil(cx + dx - 0.5)))
            if ix1 <= ix0:
                continue
            if alpha >= 1.0:
                row = bytes(color) * (ix1 - ix0)
                o = yy * w3 + ix0 * 3
                self.pix[o:o + (ix1 - ix0) * 3] = row
            else:
                for xx in range(ix0, ix1):
                    self.blend_px(xx, yy, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0):
        y0 = max(0, int(math.floor(cy - ry)))
        y1 = min(self.h, int(math.ceil(cy + ry)))
        w3 = self.w * 3
        for yy in range(y0, y1):
            dy = (yy + 0.5 - cy) / ry
            if abs(dy) >= 1:
                continue
            dx = rx * math.sqrt(max(0.0, 1.0 - dy * dy))
            ix0 = max(0, int(math.ceil(cx - dx - 0.5)))
            ix1 = min(self.w, int(math.ceil(cx + dx - 0.5)))
            if ix1 <= ix0:
                continue
            if alpha >= 1.0:
                row = bytes(color) * (ix1 - ix0)
                o = yy * w3 + ix0 * 3
                self.pix[o:o + (ix1 - ix0) * 3] = row
            else:
                for xx in range(ix0, ix1):
                    self.blend_px(xx, yy, color, alpha)

    def line(self, x0, y0, x1, y1, color, wd=1):
        dx = x1 - x0
        dy = y1 - y0
        steps = int(max(abs(dx), abs(dy), 1))
        ln = math.hypot(dx, dy) or 1.0
        px, py = -dy / ln, dx / ln
        if wd <= 1:
            offs = [(0.0, 0.0)]
        else:
            half = (wd - 1) / 2.0
            offs = []
            k = -half
            while k <= half + 1e-9:
                offs.append((px * k, py * k))
                k += 1.0
        for (ox, oy) in offs:
            for i in range(steps + 1):
                t = i / steps
                self.blend_px(round(x0 + dx * t + ox), round(y0 + dy * t + oy), color, 1.0)

    def glow(self, cx, cy, r, color, peak=0.8):
        y0 = max(0, int(cy - r))
        y1 = min(self.h, int(cy + r))
        x0 = max(0, int(cx - r))
        x1 = min(self.w, int(cx + r))
        for yy in range(y0, y1):
            for xx in range(x0, x1):
                d = math.hypot(xx + 0.5 - cx, yy + 0.5 - cy) / r
                if d >= 1:
                    continue
                a = peak * (1 - d) * (1 - d)
                self.blend_px(xx, yy, color, a)

    def downsample_blit(self, src, dx, dy):
        """src is a Canvas exactly 2x the target size; average 2x2, opaque."""
        tw = src.w // 2
        th = src.h // 2
        sp = src.pix
        dp = self.pix
        w3 = self.w * 3
        sw3 = src.w * 3
        for oy in range(th):
            ty = dy + oy
            if ty < 0 or ty >= self.h:
                continue
            for ox in range(tw):
                tx = dx + ox
                if tx < 0 or tx >= self.w:
                    continue
                o0 = ((2 * oy) * src.w + 2 * ox) * 3
                o2 = o0 + sw3
                do = ty * w3 + tx * 3
                dp[do] = (sp[o0] + sp[o0 + 3] + sp[o2] + sp[o2 + 3] + 2) // 4
                dp[do + 1] = (sp[o0 + 1] + sp[o0 + 4] + sp[o2 + 1] + sp[o2 + 4] + 2) // 4
                dp[do + 2] = (sp[o0 + 2] + sp[o0 + 5] + sp[o2 + 2] + sp[o2 + 5] + 2) // 4


# ---------- TrueType font ----------
class Font:
    def __init__(self, path):
        self.data = open(path, 'rb').read()
        d = self.data
        nt = u16(d, 4)
        self.tab = {}
        for i in range(nt):
            o = 12 + i * 16
            tag = d[o:o + 4].decode('latin1')
            self.tab[tag] = (u32(d, o + 8), u32(d, o + 12))
        head = self.tab['head'][0]
        self.upem = u16(d, head + 18)
        self.loc_fmt = i16(d, head + 50)
        maxp = self.tab['maxp'][0]
        self.nglyphs = u16(d, maxp + 4)
        hhea = self.tab['hhea'][0]
        self.nhmtx = u16(d, hhea + 34)
        self.ascent = i16(d, hhea + 4)
        self.descent = i16(d, hhea + 6)
        self.hmtx = self.tab['hmtx'][0]
        self.loca = self.tab['loca'][0]
        self.glyf = self.tab['glyf'][0]
        self.cmap = {}
        co = self.tab['cmap'][0]
        nsub = u16(d, co + 2)
        for i in range(nsub):
            so = co + u32(d, co + 8 + i * 8)
            fmt = u16(d, so)
            if fmt == 4:
                self._cmap4(so)
            elif fmt == 12:
                self._cmap12(so)
        self._pts_cache = {}
        self._glyph_cache = {}

    def _cmap4(self, o):
        d = self.data
        seg = u16(d, o + 6) // 2
        end_base = o + 14
        start_base = end_base + 2 * seg + 2
        delta_base = start_base + 2 * seg
        range_base = delta_base + 2 * seg
        for i in range(seg):
            end = u16(d, end_base + 2 * i)
            start = u16(d, start_base + 2 * i)
            delta = i16(d, delta_base + 2 * i)
            ro = u16(d, range_base + 2 * i)
            if start == 0xffff and end == 0xffff:
                continue
            for c in range(start, end + 1):
                if ro == 0:
                    g = (c + delta) % 65536
                else:
                    addr = range_base + 2 * i + ro + 2 * (c - start)
                    g = u16(d, addr)
                    if g:
                        g = (g + delta) % 65536
                if g:
                    self.cmap[c] = g

    def _cmap12(self, o):
        d = self.data
        n = u32(d, o + 12)
        p = o + 16
        for i in range(n):
            s = u32(d, p)
            e = u32(d, p + 4)
            g = u32(d, p + 8)
            p += 12
            for c in range(s, e + 1):
                self.cmap[c] = g + (c - s)

    def gid(self, ch):
        c = ord(ch)
        g = self.cmap.get(c)
        if g is None:
            raise ValueError('missing glyph for %r (U+%04X)' % (ch, c))
        return g

    def advance(self, gid):
        d = self.data
        if gid < self.nhmtx:
            return u16(d, self.hmtx + 4 * gid)
        return u16(d, self.hmtx + 4 * (self.nhmtx - 1))

    def _glyph_span(self, gid):
        d = self.data
        if self.loc_fmt == 0:
            o1 = u16(d, self.loca + 2 * gid) * 2
            o2 = u16(d, self.loca + 2 * (gid + 1)) * 2
        else:
            o1 = u32(d, self.loca + 4 * gid)
            o2 = u32(d, self.loca + 4 * (gid + 1))
        return o1, o2

    def points(self, gid):
        """List of contours; each contour is [(x, y, on_curve)] in font units."""
        if gid in self._pts_cache:
            return self._pts_cache[gid]
        d = self.data
        o1, o2 = self._glyph_span(gid)
        res = []
        if o1 != o2:
            g = self.glyf + o1
            nc = i16(d, g)
            if nc >= 0:
                res = self._simple(g, nc)
            else:
                res = self._composite(g)
        self._pts_cache[gid] = res
        return res

    def _simple(self, g, nc):
        d = self.data
        ends = [u16(d, g + 10 + 2 * i) for i in range(nc)]
        npts = (ends[-1] + 1) if nc else 0
        ins = u16(d, g + 10 + 2 * nc)
        p = g + 10 + 2 * nc + 2 + ins
        flags = []
        while len(flags) < npts:
            f = d[p]
            p += 1
            flags.append(f)
            if f & 8:
                r = d[p]
                p += 1
                flags.extend([f] * r)
        xs = []
        x = 0
        for f in flags:
            if f & 2:
                dx = d[p]
                p += 1
                if not (f & 16):
                    dx = -dx
                x += dx
            elif not (f & 16):
                x += i16(d, p)
                p += 2
            xs.append(x)
        ys = []
        y = 0
        for f in flags:
            if f & 4:
                dy = d[p]
                p += 1
                if not (f & 32):
                    dy = -dy
                y += dy
            elif not (f & 32):
                y += i16(d, p)
                p += 2
            ys.append(y)
        pts = [(xs[i], ys[i], bool(flags[i] & 1)) for i in range(npts)]
        out = []
        s = 0
        for e in ends:
            out.append(pts[s:e + 1])
            s = e + 1
        return out

    def _composite(self, g):
        d = self.data
        p = g + 10
        out = []
        while True:
            fl = u16(d, p)
            cg = u16(d, p + 2)
            p += 4
            if fl & 1:
                dx = i16(d, p)
                dy = i16(d, p + 2)
                p += 4
            else:
                dx = i8(d, p)
                dy = i8(d, p + 1)
                p += 2
            sx = sy = 1.0
            s01 = s10 = 0.0
            if fl & 8:
                s = f2dot14(d, p)
                p += 2
                sx = sy = s
            elif fl & 0x40:
                sx = f2dot14(d, p)
                sy = f2dot14(d, p + 2)
                p += 4
            elif fl & 0x80:
                sx = f2dot14(d, p)
                s01 = f2dot14(d, p + 2)
                s10 = f2dot14(d, p + 4)
                sy = f2dot14(d, p + 6)
                p += 8
            sub = self.points(cg)
            for cont in sub:
                out.append([(x * sx + y * s10 + dx, x * s01 + y * sy + dy, on)
                            for (x, y, on) in cont])
            if not (fl & 0x20):
                break
        return out


# ---------- glyph outline -> coverage ----------
SS = 4


def _flatten_contour(cont, scale, shear):
    """Contour [(x, y, on)] in font units (y up) -> polyline [(px, py)], y down."""
    n = len(cont)
    if n == 0:
        return []
    exp = []
    for i in range(n):
        p = cont[i]
        q = cont[(i + 1) % n]
        exp.append(p)
        if not p[2] and not q[2]:
            exp.append(((p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0, True))
    si = 0
    for i, p in enumerate(exp):
        if p[2]:
            si = i
            break
    else:
        return []
    exp = exp[si:] + exp[:si]

    def P(pt):
        x, y = pt[0], pt[1]
        xs = x + shear * y
        return (xs * scale, -y * scale)

    out = [P(exp[0])]
    i = 1
    m = len(exp)
    while i < m:
        p = exp[i]
        if p[2]:
            out.append(P(p))
            i += 1
        else:
            q = exp[(i + 1) % m]
            x0, y0 = out[-1]
            cx, cy = P(p)
            x2, y2 = P(q)
            ext = max(abs(cx - x0), abs(cy - y0), abs(x2 - cx), abs(y2 - cy))
            ns = max(2, min(16, int(ext / 2.0) + 1))
            for k in range(1, ns + 1):
                t = k / ns
                mt = 1 - t
                out.append((mt * mt * x0 + 2 * mt * t * cx + t * t * x2,
                            mt * mt * y0 + 2 * mt * t * cy + t * t * y2))
            i += 2
    return out


def _rasterize(font, gid, size, shear):
    """Returns (blits, w, h, ox, oy, advance_px).
    blits: list of (dx, dy, alpha) with dx,dy relative to the glyph bitmap
    top-left; ox,oy is that top-left relative to the pen position (baseline)."""
    key = (id(font), gid, size, shear)
    got = font._glyph_cache.get(key)
    if got is not None:
        return got
    scale = size / font.upem
    polys = []
    for cont in font.points(gid):
        pl = _flatten_contour(cont, scale, shear)
        if len(pl) >= 3:
            polys.append(pl)
    if not polys:
        ent = (None, 0, 0, 0, 0, font.advance(gid) * scale)
        font._glyph_cache[key] = ent
        return ent
    xs = [p[0] for pl in polys for p in pl]
    ys = [p[1] for pl in polys for p in pl]
    x0 = math.floor(min(xs))
    x1 = math.ceil(max(xs))
    y0 = math.floor(min(ys))
    y1 = math.ceil(max(ys))
    w = max(1, x1 - x0)
    h = max(1, y1 - y0)
    W = w * SS
    Hh = h * SS
    edges = []
    for pl in polys:
        for i in range(len(pl)):
            ax, ay = pl[i]
            bx, by = pl[(i + 1) % len(pl)]
            if ay == by:
                continue
            edges.append(((ax - x0) * SS, (ay - y0) * SS,
                          (bx - x0) * SS, (by - y0) * SS))
    ss = bytearray(W * Hh)
    for row in range(Hh):
        yc = row + 0.5
        cross = []
        for (ax, ay, bx, by) in edges:
            if (ay <= yc < by) or (by <= yc < ay):
                t = (yc - ay) / (by - ay)
                cross.append((ax + t * (bx - ax), 1 if by > ay else -1))
        if not cross:
            continue
        cross.sort()
        wind = 0
        for i in range(len(cross) - 1):
            wind += cross[i][1]
            if wind:
                xa = cross[i][0]
                xb = cross[i + 1][0]
                j0 = max(0, int(math.ceil(xa - 0.5)))
                j1 = min(W, int(math.ceil(xb - 0.5)))
                if j1 > j0:
                    ss[row * W + j0:row * W + j1] = b'\x01' * (j1 - j0)
    blits = []
    for py in range(h):
        for px in range(w):
            s = 0
            for r in range(SS):
                base = (py * SS + r) * W + px * SS
                s += ss[base] + ss[base + 1] + ss[base + 2] + ss[base + 3]
            if s:
                blits.append((px, py, s / 16.0))
    ent = (blits, w, h, x0, y0, font.advance(gid) * scale)
    font._glyph_cache[key] = ent
    return ent


# ---------- text ----------
BOXES = []


def note_box(x0, y0, x1, y1, label):
    BOXES.append((x0, y0, x1, y1, label))


def check_boxes():
    bad = []
    for i in range(len(BOXES)):
        for j in range(i + 1, len(BOXES)):
            a = BOXES[i]
            b = BOXES[j]
            if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                bad.append((a[4], b[4]))
    if bad:
        raise ValueError('overlapping text boxes: %r' % (bad[:12],))
    return len(BOXES)


def text_width(font, size, text, tracking=0.0):
    sc = size / font.upem
    w = 0.0
    for ch in text:
        w += font.advance(font.gid(ch)) * sc + tracking
    return w


def wrap_text(font, size, text, max_w, tracking=0.0):
    words = text.split(' ')
    lines = []
    cur = ''
    for wd in words:
        trial = wd if not cur else cur + ' ' + wd
        if text_width(font, size, trial, tracking) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def fit(font, size, text, max_w, max_lines, min_size):
    """Wrap; shrink 0.5px at a time down to min_size; else raise. Never clips."""
    s = size
    while s >= min_size - 1e-9:
        lines = wrap_text(font, s, text, max_w)
        if len(lines) <= max_lines:
            return lines, s
        s = round(s - 0.5, 1)
    raise ValueError('fit failed for %r size=%s max_w=%s max_lines=%d'
                     % (text, size, max_w, max_lines))


def _blit(c, gx, gy, blits, color):
    pix = c.pix
    W = c.w
    H = c.h
    r, g, b = color
    for (dx, dy, a) in blits:
        tx = gx + dx
        ty = gy + dy
        if tx < 0 or ty < 0 or tx >= W or ty >= H:
            continue
        o = (ty * W + tx) * 3
        if a >= 0.999:
            pix[o] = r
            pix[o + 1] = g
            pix[o + 2] = b
        else:
            ia = 1.0 - a
            pix[o] = int(r * a + pix[o] * ia)
            pix[o + 1] = int(g * a + pix[o + 1] * ia)
            pix[o + 2] = int(b * a + pix[o + 2] * ia)


def draw_text(c, x, y, font, size, color, text, tracking=0.0, shear=0.0,
              align='left', box_label=None):
    """Draw one line; x,y is the baseline start (or centre/right per align)."""
    w = text_width(font, size, text, tracking)
    if align == 'center':
        x = x - w / 2.0
    elif align == 'right':
        x = x - w
    pen = x
    if box_label:
        note_box(pen, y - size * 0.70, pen + w, y + size * 0.20, box_label)
    for ch in text:
        g = font.gid(ch)
        blits, gw, gh, ox, oy, adv = _rasterize(font, g, size, shear)
        if blits:
            _blit(c, int(round(pen + ox)), int(round(y + oy)), blits, color)
        pen += adv + tracking
    return w


def draw_para(c, x, y, font, size, color, text, max_w, max_lines, leading,
              tracking=0.0, shear=0.0, label=''):
    """fit() then draw; returns (used_size, line_count)."""
    lines, used = fit(font, size, text, max_w, max_lines, size - 2.0)
    for i, ln in enumerate(lines):
        draw_text(c, x, y + i * leading, font, used, color, ln, tracking,
                  shear, box_label=('%s:%d' % (label, i)) if label else None)
    return used, len(lines)


def fit_fewest(font, size, text, max_w, max_lines, min_size):
    """Fewest lines first, then largest size: try 1 line at size..min_size,
    then 2 lines, and so on up to max_lines. Never clips."""
    for n in range(1, max_lines + 1):
        s = size
        while s >= min_size - 1e-9:
            lines = wrap_text(font, s, text, max_w)
            if len(lines) <= n:
                return lines, s
            s = round(s - 0.5, 1)
    raise ValueError('fit_fewest failed for %r size=%s max_w=%s max_lines=%d'
                     % (text, size, max_w, max_lines))


def fit_size(font, text, max_w, size):
    w = text_width(font, size, text)
    if w <= max_w:
        return size
    return size * max_w / w


# ---------- palette ----------
BG = hx('F6F1E6')
CARD = hx('FFFDF8')
BORDER = hx('D8D0BF')
INK = hx('151B2B')
NAVY = hx('14233F')
RED = hx('B3261E')
GOLD = hx('E9B44C')
GREY = hx('6B6B6B')
BADGE = {'OFFICIAL': hx('1F6F43'), 'REPORTED': hx('B7791F'), 'CLAIM': hx('6B3FA0'),
         'SCHEDULED': hx('6B5B7A'), 'CONFIRMED': hx('14532D')}
REGION = {'ME': hx('B3261E'), 'EU': hx('2F5DA8'), 'EASIA': hx('0E7C86'),
          'SASIA': hx('C2410C'), 'SEASIA': hx('15803D'), 'AFRICA': hx('B7791F'),
          'OCEANIA': hx('0369A1'), 'NAM': hx('1E3A8A'), 'LATAM': hx('9D174D'),
          'WORLD': hx('4B5563')}


def rrect(c, x, y, w, h, r, color):
    x = int(round(x))
    y = int(round(y))
    w = int(round(w))
    h = int(round(h))
    r = int(round(r))
    c.fill_rect(x + r, y, w - 2 * r, h, color)
    c.fill_rect(x, y + r, w, h - 2 * r, color)
    c.circle(x + r, y + r, r, color)
    c.circle(x + w - r, y + r, r, color)
    c.circle(x + r, y + h - r, r, color)
    c.circle(x + w - r, y + h - r, r, color)


class Scaled:
    """Wraps a Canvas, scaling all coordinates by k (for 2x scene buffers)."""

    def __init__(self, c, k):
        self.c = c
        self.k = k

    def fill_rect(self, x, y, w, h, color):
        self.c.fill_rect(x * self.k, y * self.k, w * self.k, h * self.k, color)

    def rect(self, x, y, w, h, color, t=1):
        self.c.rect(x * self.k, y * self.k, w * self.k, h * self.k, color,
                    max(1, t * self.k))

    def vgrad(self, x, y, w, h, c0, c1, noise=False):
        self.c.vgrad(x * self.k, y * self.k, w * self.k, h * self.k, c0, c1, noise)

    def hgrad(self, x, y, w, h, c0, c1):
        self.c.hgrad(x * self.k, y * self.k, w * self.k, h * self.k, c0, c1)

    def poly(self, pts, color, alpha=1.0):
        self.c.poly([(x * self.k, y * self.k) for (x, y) in pts], color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.c.circle(cx * self.k, cy * self.k, r * self.k, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0):
        self.c.ellipse(cx * self.k, cy * self.k, rx * self.k, ry * self.k, color, alpha)

    def line(self, x0, y0, x1, y1, color, wd=1):
        self.c.line(x0 * self.k, y0 * self.k, x1 * self.k, y1 * self.k, color,
                    max(1, wd * self.k))

    def glow(self, cx, cy, r, color, peak=0.8):
        self.c.glow(cx * self.k, cy * self.k, r * self.k, color, peak)


def render_scene(w, h, fn, fonts):
    tmp = Canvas(w * 2, h * 2, (0, 0, 0))
    fn(Scaled(tmp, 2), tmp, fonts)
    return tmp


# ---------- scenes (drawn, never photos) ----------
def scene_gaza(s, tmp, fonts):
    s.vgrad(0, 0, 248, 100, hx('0B1430'), hx('3A2347'), noise=True)
    for (sx, sy) in [(12, 8), (30, 15), (52, 6), (70, 12), (95, 5), (118, 10),
                     (140, 7), (160, 14), (185, 6), (205, 11), (225, 8), (240, 13),
                     (18, 22), (45, 20), (88, 18), (130, 22), (170, 20), (210, 19),
                     (235, 22), (60, 26)]:
        s.fill_rect(sx, sy, 1, 1, (255, 255, 255))
    for (bx, bw, bh) in [(0, 30, 34), (32, 26, 44), (60, 34, 30), (96, 28, 48),
                         (126, 30, 36), (158, 26, 42), (186, 30, 32), (218, 30, 40)]:
        s.fill_rect(bx, 100 - bh, bw, bh, hx('2A2F45'))
    for (bx, bw, bh) in [(0, 40, 52), (42, 34, 66), (78, 36, 48), (116, 32, 60),
                         (150, 38, 70), (190, 30, 54), (222, 26, 62)]:
        s.fill_rect(bx, 100 - bh, bw, bh, hx('1C2033'))
    for (wx, wy) in [(8, 60), (20, 72), (50, 50), (90, 62), (122, 58), (160, 48),
                     (200, 64), (228, 58), (14, 84), (70, 78), (140, 66), (205, 80)]:
        s.fill_rect(wx, wy, 2, 3, hx('C9A24A'))
    s.glow(150, 52, 45, hx('FF8A3D'), 0.85)
    s.poly([(138, 30), (146, 24), (150, 30), (156, 22), (162, 30), (150, 32)],
           hx('1C2033'))
    for (cx, cy, r, col) in [(152, 40, 7, hx('5B5B66')), (158, 30, 9, hx('6B6B74')),
                             (166, 20, 11, hx('7A7A84')), (176, 12, 12, hx('8A8A95')),
                             (188, 6, 10, hx('8A8A95')), (148, 48, 6, hx('5B5B66'))]:
        s.circle(cx, cy, r, col, 0.55)
    s.fill_rect(0, 94, 248, 6, hx('101018'))
    s.line(116, 40, 150, 30, hx('FF8A3D'), 1)
    s.line(150, 30, 188, 46, hx('FF8A3D'), 1)


def scene_kaniv(s, tmp, fonts):
    s.vgrad(0, 0, 248, 48, hx('5C7FA3'), hx('E9C9A0'))
    for (bx, bw, bh) in [(8, 6, 10), (16, 4, 14), (22, 6, 8), (30, 4, 12)]:
        s.fill_rect(bx, 48 - bh, bw, bh, hx('7B8BA0'))
    s.vgrad(0, 48, 248, 52, hx('2E5E86'), hx('1E3F5E'))
    s.fill_rect(0, 50, 248, 4, hx('C9D6E2'))
    for (rx, ry, rl) in [(20, 66, 14), (60, 74, 18), (100, 68, 12), (140, 78, 16),
                         (180, 70, 14), (210, 80, 12), (40, 86, 16), (90, 90, 14),
                         (150, 88, 18), (200, 92, 12)]:
        s.line(rx, ry, rx + rl, ry, hx('9AB4CC'), 1)
    s.poly([(0, 62), (0, 40), (248, 50), (248, 64)], hx('B8B8B0'))
    s.poly([(0, 42), (0, 40), (248, 50), (248, 52)], hx('8A8A82'))
    for i in range(8):
        gx = 12 + i * 29
        gw = max(3, 10 - i)
        s.fill_rect(gx, 46 + i, gw, 13, hx('3A3A38'))
    for (fx, fy) in [(18, 66), (48, 67), (78, 68), (108, 69), (138, 70),
                     (168, 70), (198, 71), (228, 71)]:
        s.ellipse(fx, fy, 7, 2, hx('FFFFFF'), 0.85)
    s.fill_rect(0, 34, 26, 28, hx('9A9A92'))
    s.fill_rect(0, 34, 26, 4, hx('6A6A62'))
    s.line(248, 6, 210, 30, hx('FFFFFF'), 2)
    s.line(210, 30, 196, 44, hx('FFFFFF'), 2)
    s.line(240, 16, 214, 38, hx('FFFFFF'), 1)
    s.circle(196, 44, 3, hx('FF8A3D'))
    s.circle(214, 38, 2, hx('FF8A3D'))
    s.glow(232, 56, 20, hx('FF8A3D'), 0.9)
    s.circle(232, 52, 6, hx('8A8A95'), 0.6)
    s.circle(238, 46, 8, hx('8A8A95'), 0.5)


def scene_fujian(s, tmp, fonts):
    s.vgrad(0, 0, 248, 36, hx('9AA8B5'), hx('C7CFD6'))
    s.vgrad(0, 36, 248, 64, hx('6E8B5E'), hx('3F5A3A'), noise=True)
    for (tx, ty, tr) in [(20, 52, 10), (45, 60, 12), (80, 50, 9), (170, 55, 11),
                         (205, 62, 10), (225, 50, 8), (110, 58, 9)]:
        s.circle(tx, ty, tr, hx('33502F'), 0.8)
    s.ellipse(124, 92, 55, 62, hx('C9C3B5'))
    s.ellipse(124, 92, 46, 54, hx('141414'))
    s.glow(124, 70, 28, hx('FF9A2A'), 0.9)
    s.glow(124, 74, 14, hx('FFD23D'), 0.9)
    s.fill_rect(108, 66, 32, 12, hx('0A0A0A'))
    s.fill_rect(112, 60, 24, 6, hx('0A0A0A'))
    s.line(60, 100, 118, 76, hx('E8E8E8'), 1)
    s.line(188, 100, 130, 76, hx('E8E8E8'), 1)
    s.poly([(40, 100), (104, 92), (144, 92), (208, 100)], hx('3A3A3A'))
    s.line(104, 100, 120, 92, hx('FFFFFF'), 1)
    s.line(144, 100, 128, 92, hx('FFFFFF'), 1)
    for (cx, cy, r) in [(124, 26, 10), (118, 16, 12), (128, 8, 13),
                        (110, 6, 9), (136, 2, 10)]:
        s.circle(cx, cy, r, hx('2A2A2A'), 0.7)
    s.ellipse(208, 94, 22, 3, hx('000000'), 0.35)
    s.fill_rect(188, 76, 40, 16, hx('C22A1E'))
    s.fill_rect(188, 76, 40, 4, hx('FFFFFF'))
    s.fill_rect(196, 70, 24, 6, hx('C22A1E'))
    s.circle(226, 72, 2, hx('2A6BFF'))
    s.circle(194, 94, 3, hx('111111'))
    s.circle(222, 94, 3, hx('111111'))
    s.ellipse(38, 94, 20, 3, hx('000000'), 0.35)
    s.fill_rect(18, 72, 40, 20, hx('2A5A9A'))
    s.fill_rect(22, 76, 32, 8, hx('101418'))
    s.fill_rect(20, 90, 6, 2, hx('FF2A1E'))
    s.fill_rect(50, 90, 6, 2, hx('FF2A1E'))


def scene_reko(s, tmp, fonts):
    s.vgrad(0, 0, 195, 58, hx('E8A56B'), hx('7A4A2B'))
    s.poly([(0, 58), (0, 40), (50, 30), (100, 38), (150, 28), (195, 36), (195, 58)],
           hx('8A5A34'))
    s.poly([(0, 58), (0, 48), (80, 42), (195, 46), (195, 58)], hx('6B4423'))
    s.circle(170, 10, 6, hx('FFE9B0'))
    s.line(140, 46, 140, 20, hx('2A1A10'), 2)
    s.line(140, 20, 128, 46, hx('2A1A10'), 2)
    s.line(140, 20, 152, 46, hx('2A1A10'), 2)
    s.line(128, 34, 152, 34, hx('2A1A10'), 1)
    s.line(140, 30, 180, 44, hx('2A1A10'), 2)
    s.fill_rect(30, 44, 26, 10, hx('D8A03A'))
    s.fill_rect(48, 38, 10, 6, hx('D8A03A'))
    s.circle(36, 55, 3, hx('111111'))
    s.circle(50, 55, 3, hx('111111'))


def scene_hormuz(s, tmp, fonts):
    s.vgrad(0, 0, 195, 30, hx('4A3A5C'), hx('1E2A44'))
    s.vgrad(0, 30, 195, 28, hx('2E4A6B'), hx('1E2A44'))
    for (tx, tw) in [(10, 44), (70, 54), (140, 40)]:
        s.fill_rect(tx, 36, tw, 8, hx('14181F'))
        s.fill_rect(tx + tw - 12, 28, 10, 8, hx('14181F'))
        s.fill_rect(tx + 4, 44, tw - 8, 3, hx('0A0E14'))
    s.glow(30, 32, 12, hx('FF8A3D'), 0.9)
    s.circle(30, 30, 4, hx('FFD23D'))
    s.circle(34, 24, 5, hx('5B5B66'), 0.6)
    s.glow(160, 34, 10, hx('FF8A3D'), 0.9)
    s.circle(160, 32, 3, hx('FFD23D'))
    s.line(120, 6, 100, 22, hx('8A8A95'), 1)
    s.poly([(100, 22), (108, 20), (104, 26)], hx('1A1A1A'))


def scene_knesset(s, tmp, fonts):
    s.vgrad(0, 0, 195, 58, hx('D8CDB2'), hx('B8A98A'))
    s.fill_rect(0, 14, 195, 8, hx('E8DFC8'))
    for cx in range(8, 195, 24):
        s.fill_rect(cx, 22, 8, 28, hx('E8DFC8'))
        s.fill_rect(cx - 2, 20, 12, 3, hx('E8DFC8'))
        s.fill_rect(cx - 2, 50, 12, 3, hx('E8DFC8'))
    s.fill_rect(0, 53, 195, 5, hx('C9BFA5'))
    s.circle(97, 28, 14, hx('2A2A2A'))
    s.circle(97, 28, 12, hx('FFFDF8'))
    s.line(97, 28, 97, 20, hx('2A2A2A'), 1)
    s.line(97, 28, 89, 21, hx('2A2A2A'), 1)


def scene_capitol(s, tmp, fonts):
    s.vgrad(0, 0, 195, 58, hx('2A3A5C'), hx('6B7FA3'))
    s.ellipse(97, 44, 34, 22, hx('E8E8E8'))
    s.fill_rect(63, 44, 68, 10, hx('E8E8E8'))
    s.fill_rect(93, 18, 8, 8, hx('E8E8E8'))
    s.circle(97, 16, 3, hx('E8E8E8'))
    for cx in range(68, 128, 10):
        s.fill_rect(cx, 54, 4, 4, hx('D0D0D0'))
    s.fill_rect(40, 54, 114, 4, hx('C9C9C9'))
    s.fill_rect(88, 46, 18, 8, hx('3A3A3A'))


def scene_jobs(s, tmp, fonts):
    s.fill_rect(0, 0, 195, 58, hx('F6F1E6'))
    s.line(10, 34, 185, 34, hx('6B6B6B'), 1)
    for (bx, bh) in [(20, 18), (55, 12), (90, 20), (125, 8)]:
        s.fill_rect(bx, 34 - bh, 12, bh, hx('2F5DA8'))
    s.fill_rect(160, 34, 12, 14, hx('B3261E'))
    s.line(160, 34, 172, 34, hx('B3261E'), 2)


def scene_crypto(s, tmp, fonts):
    s.vgrad(0, 0, 195, 58, hx('16233F'), hx('0E1830'))
    for gx in range(0, 195, 18):
        s.line(gx, 0, gx, 58, hx('2A4A7A'), 1)
    for gy in range(0, 58, 14):
        s.line(0, gy, 195, gy, hx('2A4A7A'), 1)
    for (nx, ny) in [(20, 14), (60, 10), (120, 16), (160, 12),
                     (40, 44), (100, 46), (150, 44), (180, 40)]:
        s.circle(nx, ny, 2, hx('4A7AB8'))
    s.circle(97, 22, 12, hx('2A2A2A'))
    s.circle(97, 22, 9, hx('16233F'))
    s.fill_rect(80, 24, 34, 6, hx('16233F'))
    rrect(s, 78, 28, 38, 24, 4, hx('E9B44C'))
    s.line(97, 30, 93, 36, hx('2A2A2A'), 2)
    s.line(93, 36, 99, 40, hx('2A2A2A'), 2)
    s.line(99, 40, 94, 46, hx('2A2A2A'), 2)
    s.line(94, 46, 98, 50, hx('2A2A2A'), 2)


def scene_gambia(s, tmp, fonts):
    s.vgrad(0, 0, 195, 58, hx('E8DCC0'), hx('C9B98A'))
    s.fill_rect(0, 48, 195, 10, hx('8A6A3A'))
    s.ellipse(97, 40, 26, 8, hx('A06A2A'))
    s.fill_rect(71, 26, 52, 16, hx('A06A2A'))
    s.ellipse(97, 26, 26, 8, hx('C98A3A'))
    s.fill_rect(88, 25, 18, 2, hx('2A1A10'))
    s.circle(97, 12, 5, hx('8A8A8A'))
    s.circle(97, 12, 4, hx('FFFDF8'))
    s.line(97, 2, 97, 6, hx('8A8A8A'), 1)


def scene_phone(s, tmp, fonts):
    s.vgrad(0, 0, 195, 58, hx('E8E8E8'), hx('C9C9C9'))
    rrect(s, 70, 6, 55, 46, 6, hx('1A1A1A'))
    rrect(s, 74, 10, 47, 38, 3, hx('2A4A6B'))
    cols = [hx('E9B44C'), hx('2F5DA8'), hx('1F6F43'), hx('B3261E'), hx('6B3FA0'),
            hx('0E7C86'), hx('C2410C'), hx('15803D'), hx('B7791F')]
    for ix in range(3):
        for iy in range(3):
            s.fill_rect(78 + ix * 14, 14 + iy * 11, 10, 8, cols[iy * 3 + ix])
    s.circle(150, 29, 16, hx('B3261E'))
    s.circle(150, 29, 12, hx('FFFDF8'))
    draw_text(tmp, 150 * 2, 29 * 2 + 9, fonts['sans_bold'], 26, RED, '16',
              align='center')
    s.line(140, 39, 160, 19, hx('B3261E'), 3)


def scene_gaia(s, tmp, fonts):
    s.vgrad(0, 0, 195, 58, hx('0B1430'), hx('1E2A4A'))
    for (sx, sy) in [(10, 8), (30, 15), (55, 6), (80, 12), (110, 8), (140, 14),
                     (170, 6), (185, 12), (20, 25), (60, 28), (130, 24), (160, 28),
                     (40, 40), (90, 44), (150, 42), (175, 48), (15, 50), (120, 50)]:
        s.fill_rect(sx, sy, 1, 1, (255, 255, 255))
    s.ellipse(97, 30, 26, 8, hx('E9B44C'))
    s.poly([(71, 30), (123, 30), (112, 44), (82, 44)], hx('C9962A'))
    s.fill_rect(93, 22, 8, 8, hx('E9B44C'))
    s.circle(97, 20, 3, hx('FFF3C9'))


def scene_convoy(s, tmp, fonts):
    s.vgrad(0, 0, 195, 58, hx('C9CFD6'), hx('9AA8B5'))
    s.poly([(0, 58), (60, 34), (135, 34), (195, 58)], hx('5A5A5A'))
    s.line(97, 58, 97, 36, hx('FFFFFF'), 1)
    for (sx, sy) in [(60, 30), (90, 28), (120, 30)]:
        s.fill_rect(sx, sy, 22, 10, hx('2A2A2A'))
        s.fill_rect(sx + 3, sy - 5, 14, 5, hx('2A2A2A'))
        s.fill_rect(sx + 4, sy - 4, 5, 4, hx('9AB4CC'))
        s.circle(sx + 5, sy + 10, 2, hx('111111'))
        s.circle(sx + 17, sy + 10, 2, hx('111111'))
    for (px, py) in [(70, 18), (80, 14), (100, 12), (130, 16)]:
        s.circle(px, py, 1, hx('3A3A3A'))
    s.fill_rect(112, 8, 3, 6, hx('2F5D1F'))


def scene_knesset_lead(s, tmp, fonts):
    # navy night sky
    s.vgrad(0, 0, 248, 100, hx('0B1430'), hx('1E2A4A'), noise=True)
    for (sx, sy) in [(12, 8), (30, 15), (52, 6), (70, 12), (95, 5), (118, 10),
                     (140, 7), (160, 14), (185, 6), (205, 11), (225, 8), (240, 13),
                     (18, 22), (45, 20), (88, 18), (130, 22), (170, 20), (210, 19),
                     (235, 22), (60, 26)]:
        s.fill_rect(sx, sy, 1, 1, (255, 255, 255))
    # parliament building (beige), main block
    s.fill_rect(0, 56, 168, 36, hx('D8CDB2'))
    # pediment (triangular roof) over the centre
    s.poly([(54, 56), (84, 32), (114, 56)], hx('E8DFC8'))
    s.fill_rect(0, 54, 168, 3, hx('C9BFA5'))
    # columns
    for cx in range(10, 166, 20):
        s.fill_rect(cx, 60, 7, 28, hx('E8DFC8'))
        s.fill_rect(cx - 1, 58, 9, 3, hx('E8DFC8'))
        s.fill_rect(cx - 1, 88, 9, 3, hx('E8DFC8'))
    # lit windows between columns
    for wx in [22, 42, 62, 102, 122, 142]:
        s.fill_rect(wx, 66, 6, 10, hx('C9A24A'))
    # door
    s.fill_rect(79, 76, 10, 16, hx('3A2A1A'))
    # ground
    s.fill_rect(0, 92, 248, 8, hx('101018'))
    # big clock at (212, 48) r 34: halo, face, ticks, hands near midnight
    s.glow(212, 48, 40, hx('FFF3C9'), 0.35)
    s.circle(212, 48, 34, hx('2A2A2A'))
    s.circle(212, 48, 31, hx('FFFDF8'))
    for k in range(12):
        ang = math.radians(k * 30 - 90)
        x0 = 212 + 27 * math.cos(ang)
        y0 = 48 + 27 * math.sin(ang)
        x1 = 212 + 30 * math.cos(ang)
        y1 = 48 + 30 * math.sin(ang)
        s.line(x0, y0, x1, y1, hx('2A2A2A'), 1)
    s.line(212, 48, 208, 28, hx('2A2A2A'), 2)
    s.line(212, 48, 212, 34, hx('2A2A2A'), 2)
    s.circle(212, 48, 3, hx('2A2A2A'))


# ---------- thumb scenes (70 x 78, portrait) ----------
def t_reko(s, tmp, fonts):
    s.vgrad(0, 0, 70, 78, hx('E8A56B'), hx('7A4A2B'))
    s.circle(52, 12, 5, hx('FFE9B0'))
    s.poly([(0, 78), (0, 48), (25, 38), (50, 46), (70, 40), (70, 78)],
           hx('8A5A34'))
    s.poly([(0, 78), (0, 60), (35, 54), (70, 58), (70, 78)], hx('6B4423'))
    s.line(35, 62, 35, 26, hx('2A1A10'), 2)
    s.line(35, 26, 24, 62, hx('2A1A10'), 2)
    s.line(35, 26, 46, 62, hx('2A1A10'), 2)
    s.line(27, 48, 43, 48, hx('2A1A10'), 1)
    s.line(35, 40, 52, 56, hx('2A1A10'), 2)
    s.fill_rect(8, 64, 16, 7, hx('D8A03A'))
    s.fill_rect(20, 60, 6, 5, hx('D8A03A'))
    s.circle(12, 71, 2, hx('111111'))
    s.circle(21, 71, 2, hx('111111'))
    s.ellipse(35, 74, 24, 3, hx('000000'), 0.35)


def t_hormuz(s, tmp, fonts):
    s.vgrad(0, 0, 70, 40, hx('4A3A5C'), hx('1E2A44'))
    s.vgrad(0, 40, 70, 38, hx('2E4A6B'), hx('1E2A44'))
    for (tx, tw) in [(6, 28), (38, 26)]:
        s.fill_rect(tx, 46, tw, 9, hx('14181F'))
        s.fill_rect(tx + tw - 8, 40, 7, 6, hx('14181F'))
        s.fill_rect(tx + 3, 55, tw - 6, 3, hx('0A0E14'))
    s.glow(18, 42, 12, hx('FF8A3D'), 0.9)
    s.circle(18, 40, 4, hx('FFD23D'))
    s.circle(22, 34, 4, hx('5B5B66'), 0.6)
    s.glow(52, 44, 10, hx('FF8A3D'), 0.9)
    s.circle(52, 42, 3, hx('FFD23D'))
    s.line(48, 8, 38, 20, hx('8A8A95'), 1)
    s.poly([(38, 20), (44, 18), (41, 24)], hx('1A1A1A'))
    for (wx, wy) in [(10, 64), (30, 68), (50, 64), (20, 72), (45, 72)]:
        s.line(wx, wy, wx + 10, wy, hx('9AB4CC'), 1)


def t_fujian(s, tmp, fonts):
    s.vgrad(0, 0, 70, 30, hx('9AA8B5'), hx('C7CFD6'))
    s.vgrad(0, 30, 70, 48, hx('6E8B5E'), hx('3F5A3A'), noise=True)
    for (tx, ty, tr) in [(8, 44, 7), (20, 48, 8), (58, 46, 7), (64, 52, 6)]:
        s.circle(tx, ty, tr, hx('33502F'), 0.8)
    s.ellipse(35, 66, 22, 26, hx('C9C3B5'))
    s.ellipse(35, 66, 18, 22, hx('141414'))
    s.glow(35, 56, 12, hx('FF9A2A'), 0.9)
    s.glow(35, 58, 6, hx('FFD23D'), 0.9)
    s.fill_rect(28, 54, 14, 6, hx('0A0A0A'))
    for (cx, cy, r) in [(35, 22, 7), (30, 14, 8), (40, 8, 9), (28, 6, 6)]:
        s.circle(cx, cy, r, hx('2A2A2A'), 0.7)
    s.poly([(10, 78), (28, 72), (42, 72), (60, 78)], hx('3A3A3A'))
    s.fill_rect(46, 66, 18, 8, hx('C22A1E'))
    s.fill_rect(46, 66, 18, 2, hx('FFFFFF'))
    s.circle(50, 74, 2, hx('111111'))
    s.circle(60, 74, 2, hx('111111'))
    s.ellipse(35, 76, 18, 2, hx('000000'), 0.35)


def t_capitol(s, tmp, fonts):
    s.vgrad(0, 0, 70, 78, hx('2A3A5C'), hx('6B7FA3'))
    s.circle(55, 12, 5, hx('FFE9B0'))
    s.ellipse(35, 52, 22, 14, hx('E8E8E8'))
    s.fill_rect(14, 52, 42, 8, hx('E8E8E8'))
    s.fill_rect(31, 32, 8, 6, hx('E8E8E8'))
    s.circle(35, 30, 3, hx('E8E8E8'))
    for cx in range(18, 54, 8):
        s.fill_rect(cx, 60, 3, 4, hx('D0D0D0'))
    s.fill_rect(8, 60, 54, 3, hx('C9C9C9'))
    s.fill_rect(28, 54, 14, 6, hx('3A3A3A'))
    s.fill_rect(0, 70, 70, 8, hx('1E2A44'))
    s.ellipse(35, 74, 20, 2, hx('000000'), 0.35)


def t_jobs(s, tmp, fonts):
    s.fill_rect(0, 0, 70, 78, hx('F6F1E6'))
    s.vgrad(0, 0, 70, 20, hx('F6F1E6'), hx('E8DFC8'))
    s.line(8, 46, 62, 46, hx('6B6B6B'), 1)
    for (bx, bh) in [(12, 22), (26, 14), (40, 26), (52, 10)]:
        s.fill_rect(bx, 46 - bh, 8, bh, hx('2F5DA8'))
    s.fill_rect(52, 46, 8, 16, hx('B3261E'))
    s.line(52, 46, 60, 46, hx('B3261E'), 2)
    s.fill_rect(0, 66, 70, 12, hx('E8DFC8'))
    s.ellipse(35, 74, 18, 2, hx('000000'), 0.25)


def t_crypto(s, tmp, fonts):
    s.vgrad(0, 0, 70, 78, hx('16233F'), hx('0E1830'))
    for gx in range(0, 70, 12):
        s.line(gx, 0, gx, 78, hx('2A4A7A'), 1)
    for gy in range(0, 78, 12):
        s.line(0, gy, 70, gy, hx('2A4A7A'), 1)
    for (nx, ny) in [(12, 14), (30, 10), (52, 16), (58, 12), (16, 58),
                     (44, 62), (60, 56)]:
        s.circle(nx, ny, 2, hx('4A7AB8'))
    s.glow(35, 36, 16, hx('E9B44C'), 0.8)
    s.circle(35, 36, 13, hx('2A2A2A'))
    s.circle(35, 36, 10, hx('16233F'))
    s.fill_rect(24, 38, 22, 5, hx('16233F'))
    rrect(s, 22, 42, 26, 18, 4, hx('E9B44C'))
    s.line(35, 44, 32, 48, hx('2A2A2A'), 2)
    s.line(32, 48, 37, 52, hx('2A2A2A'), 2)
    s.line(37, 52, 33, 56, hx('2A2A2A'), 2)


def t_gambia(s, tmp, fonts):
    s.vgrad(0, 0, 70, 78, hx('E8DCC0'), hx('C9B98A'))
    s.circle(55, 12, 5, hx('FFE9B0'))
    s.fill_rect(0, 62, 70, 16, hx('8A6A3A'))
    s.ellipse(35, 52, 18, 6, hx('A06A2A'))
    s.fill_rect(18, 40, 34, 14, hx('A06A2A'))
    s.ellipse(35, 40, 18, 6, hx('C98A3A'))
    s.fill_rect(30, 39, 10, 2, hx('2A1A10'))
    s.circle(35, 22, 5, hx('8A8A8A'))
    s.circle(35, 22, 4, hx('FFFDF8'))
    s.line(35, 12, 35, 16, hx('8A8A8A'), 1)
    s.ellipse(35, 70, 16, 2, hx('000000'), 0.3)


def t_phone(s, tmp, fonts):
    s.vgrad(0, 0, 70, 78, hx('E8E8E8'), hx('C9C9C9'))
    rrect(s, 14, 8, 32, 54, 5, hx('1A1A1A'))
    rrect(s, 17, 12, 26, 46, 3, hx('2A4A6B'))
    cols = [hx('E9B44C'), hx('2F5DA8'), hx('1F6F43'), hx('B3261E'), hx('6B3FA0'),
            hx('0E7C86'), hx('C2410C'), hx('15803D'), hx('B7791F')]
    for ix in range(3):
        for iy in range(3):
            s.fill_rect(20 + ix * 8, 15 + iy * 13, 6, 10, cols[iy * 3 + ix])
    s.circle(52, 52, 13, hx('B3261E'))
    s.circle(52, 52, 10, hx('FFFDF8'))
    draw_text(tmp, 52 * 2, 52 * 2 + 8, fonts['sans_bold'], 22, RED, '16',
              align='center')
    s.line(44, 60, 60, 44, hx('B3261E'), 3)
    s.ellipse(30, 72, 18, 2, hx('000000'), 0.3)


def t_gaia(s, tmp, fonts):
    s.vgrad(0, 0, 70, 78, hx('0B1430'), hx('1E2A4A'))
    for (sx, sy) in [(8, 8), (20, 14), (35, 6), (50, 12), (62, 8), (15, 24),
                     (30, 28), (48, 24), (60, 30), (10, 40), (25, 44), (45, 42),
                     (58, 48), (12, 56), (35, 54), (55, 60), (20, 66), (48, 68)]:
        s.fill_rect(sx, sy, 1, 1, (255, 255, 255))
    s.circle(55, 12, 4, hx('FFE9B0'))
    s.glow(35, 40, 14, hx('E9B44C'), 0.6)
    s.ellipse(35, 40, 18, 6, hx('E9B44C'))
    s.poly([(17, 40), (53, 40), (46, 52), (24, 52)], hx('C9962A'))
    s.fill_rect(31, 34, 8, 8, hx('E9B44C'))
    s.circle(35, 32, 3, hx('FFF3C9'))
    s.ellipse(35, 70, 16, 2, hx('000000'), 0.3)


def t_convoy(s, tmp, fonts):
    s.vgrad(0, 0, 70, 78, hx('C9CFD6'), hx('9AA8B5'))
    s.poly([(0, 78), (22, 48), (48, 48), (70, 78)], hx('5A5A5A'))
    s.line(35, 78, 35, 50, hx('FFFFFF'), 1)
    for (sx, sy) in [(14, 44), (30, 40), (46, 44)]:
        s.fill_rect(sx, sy, 16, 8, hx('2A2A2A'))
        s.fill_rect(sx + 2, sy - 4, 10, 4, hx('2A2A2A'))
        s.fill_rect(sx + 3, sy - 3, 4, 3, hx('9AB4CC'))
        s.circle(sx + 4, sy + 8, 2, hx('111111'))
        s.circle(sx + 12, sy + 8, 2, hx('111111'))
    for (px, py) in [(20, 30), (28, 26), (42, 24), (52, 28)]:
        s.circle(px, py, 1, hx('3A3A3A'))
    s.fill_rect(46, 12, 3, 5, hx('2F5D1F'))
    s.ellipse(35, 72, 18, 2, hx('000000'), 0.3)


SCENES = {1: scene_gaza, 2: scene_kaniv, 3: scene_knesset_lead, 4: scene_reko,
          5: scene_hormuz, 6: scene_knesset, 7: scene_capitol, 8: scene_jobs,
          9: scene_crypto, 10: scene_gambia, 11: scene_phone, 12: scene_gaia,
          13: scene_convoy}

THUMB_SCENES = {4: t_reko, 5: t_hormuz, 6: t_fujian, 7: t_capitol, 8: t_jobs,
                9: t_crypto, 10: t_gambia, 11: t_phone, 12: t_gaia,
                13: t_convoy}


# ---------- map ----------
CONTINENTS = [
    [(-168, 66), (-150, 70), (-135, 69), (-125, 71), (-115, 73), (-100, 73),
     (-95, 80), (-88, 76), (-82, 72), (-75, 68), (-68, 62), (-60, 55), (-55, 50),
     (-60, 46), (-68, 44), (-74, 39), (-76, 34), (-81, 30), (-84, 30), (-90, 29),
     (-97, 26), (-100, 22), (-105, 20), (-100, 17), (-95, 16), (-90, 14),
     (-85, 12), (-80, 9), (-78, 8), (-82, 10), (-87, 13), (-92, 15), (-97, 16),
     (-102, 18), (-108, 22), (-112, 28), (-117, 33), (-122, 38), (-124, 44),
     (-126, 50), (-132, 56), (-140, 60), (-150, 60), (-158, 58), (-165, 60),
     (-168, 66)],
    [(-58, 64), (-52, 70), (-45, 74), (-35, 76), (-25, 78), (-20, 74),
     (-25, 70), (-32, 68), (-40, 65), (-50, 62), (-58, 64)],
    [(-78, 8), (-72, 11), (-64, 11), (-59, 8), (-53, 5), (-50, 0), (-47, -5),
     (-40, -8), (-35, -10), (-38, -16), (-42, -23), (-48, -27), (-53, -33),
     (-58, -38), (-64, -41), (-68, -50), (-70, -55), (-73, -50), (-74, -40),
     (-73, -30), (-71, -20), (-70, -18), (-76, -13), (-80, -5), (-81, 0),
     (-79, 4), (-78, 8)],
    [(-17, 15), (-16, 21), (-12, 26), (-8, 31), (-5, 35), (0, 36), (10, 37),
     (20, 32), (30, 31), (33, 31), (36, 28), (39, 22), (41, 18), (44, 12),
     (48, 11), (51, 10), (46, 5), (42, 0), (40, -5), (37, -10), (35, -17),
     (32, -25), (28, -33), (20, -35), (16, -30), (13, -20), (12, -12), (9, -2),
     (4, 6), (-8, 5), (-13, 8), (-17, 12), (-17, 15)],
    [(-10, 36), (-9, 43), (-2, 44), (-1, 46), (-4, 48), (-1, 49), (2, 51),
     (5, 53), (8, 55), (11, 57), (14, 56), (18, 56), (21, 55), (24, 58),
     (28, 59), (30, 60), (32, 61), (35, 63), (38, 65), (40, 67), (42, 66),
     (44, 62), (43, 58), (41, 54), (40, 50), (38, 47), (36, 45), (33, 44),
     (30, 43), (28, 41), (27, 38), (26, 39), (23, 36), (20, 38), (17, 40),
     (14, 38), (11, 37), (8, 38), (5, 39), (2, 37), (-1, 36), (-5, 36),
     (-10, 36)],
    [(-5, 50), (-3, 53), (-5, 56), (-3, 58), (-1, 57), (0, 54), (1, 52),
     (1, 51), (0, 50), (-2, 51), (-5, 50)],
    [(40, 50), (55, 58), (70, 65), (85, 72), (100, 75), (115, 72), (130, 68),
     (142, 60), (140, 50), (135, 42), (128, 33), (122, 28), (116, 22),
     (110, 19), (104, 14), (100, 10), (96, 12), (92, 16), (88, 21), (84, 20),
     (80, 15), (76, 10), (72, 12), (68, 16), (64, 20), (60, 25), (56, 26),
     (52, 25), (48, 22), (44, 18), (42, 14), (39, 16), (37, 21), (35, 27),
     (34, 29), (33, 31), (35, 36), (38, 40), (40, 44), (40, 50)],
    [(130, 31), (132, 33), (135, 34), (137, 35), (139, 37), (141, 39),
     (142, 42), (144, 44), (142, 44), (140, 41), (138, 38), (136, 36),
     (134, 34), (131, 32), (130, 31)],
    [(95, 5), (100, 2), (105, -2), (110, -5), (115, -8), (120, -10),
     (125, -9), (130, -6), (128, -2), (124, 1), (120, 2), (115, 1), (110, 0),
     (105, 2), (100, 4), (95, 5)],
    [(113, -22), (114, -30), (115, -35), (118, -35), (124, -33), (129, -32),
     (132, -32), (135, -35), (138, -35), (140, -38), (145, -38), (150, -37),
     (153, -32), (153, -27), (150, -23), (146, -19), (142, -15), (142, -11),
     (137, -12), (135, -15), (132, -12), (130, -13), (126, -14), (122, -17),
     (118, -20), (113, -22)],
    [(167, -45), (170, -42), (173, -40), (175, -38), (177, -38), (175, -40),
     (172, -43), (168, -46), (167, -45)],
    [(44, -16), (47, -15), (50, -16), (50, -20), (47, -25), (44, -25),
     (43, -20), (44, -16)],
]

# (label, lat, lon) numbered pins; 9 online and 12 space are legend-only
PINS = [(1, 31.5, 34.47), (2, 49.75, 31.46), (3, 31.78, 35.22), (4, 29.1, 62.0),
        (5, 26.6, 56.3), (6, 25.9, 118.3), ('7\u00b78', 38.9, -77.0),
        (10, 13.45, -16.58), (11, -33.9, 151.2), (13, 8.0, -66.0)]
DOTS = [(-4, 138), (-1.8, -78.2), (50.9, 1.4), (-15.8, -47.9), (14.7, -17.2),
        (15.4, 44.2), (33.9, 35.5), (51.5, -0.1), (48.86, 2.35), (24.47, 54.37),
        (30.0, -94.0), (36.2, -94.5)]
LEGEND = [('1', 'Gaza City', 'ME'), ('2', 'Kyiv/Kaniv', 'EU'),
          ('3', 'Jerusalem', 'ME'), ('4', 'Reko Diq', 'SASIA'),
          ('5', 'Hormuz', 'ME'), ('6', 'Fujian', 'EASIA'),
          ('7\u00b78', 'Washington', 'NAM'), ('9', 'Online (AI)', 'WORLD'),
          ('10', 'Banjul', 'AFRICA'), ('11', 'Australia', 'OCEANIA'),
          ('12', 'Space (Gaia)', 'WORLD'), ('13', 'Venezuela', 'LATAM'),
          ('24', 'Yemen', 'ME'), ('25', 'Lebanon', 'ME')]


def _project(lon, lat, mx, my, mw, mh):
    return (mx + (lon + 130) / 290.0 * mw,
            my + (65 - lat) / 110.0 * mh)


# Middle East pins shown enlarged in the zoom box, not on the main map.
ZOOM_PINS = [(1, 31.5, 34.47), (3, 31.78, 35.22), (5, 26.6, 56.3),
             (24, 24.6, 46.7), (25, 33.9, 35.5)]
# hand-placed centres inside the zoom box (box is 85 x 50)
ZOOM_XY = {25: (15, 12), 3: (45, 10), 5: (68, 28), 1: (18, 36), 24: (45, 38)}


def draw_map(c, mx, my, mw, mh, fonts):
    tmp = Canvas(mw * 2, mh * 2, hx('DCE7EF'))
    st = Scaled(tmp, 2)
    land = hx('E8DCC0')
    for poly_ll in CONTINENTS:
        pts = [_project(lon, lat, 0, 0, mw, mh) for (lon, lat) in poly_ll]
        st.poly(pts, land)
    for poly_ll in CONTINENTS:
        pts = [_project(lon, lat, 0, 0, mw, mh) for (lon, lat) in poly_ll]
        for i in range(len(pts)):
            ax, ay = pts[i]
            bx, by = pts[(i + 1) % len(pts)]
            st.line(ax, ay, bx, by, hx('B9A98A'), 1)
    pin_xy = {}
    for (lab, lat, lon) in PINS:
        pin_xy[lab] = _project(lon, lat, 0, 0, mw, mh)
    for (lat, lon) in DOTS:
        dx, dy = _project(lon, lat, 0, 0, mw, mh)
        st.circle(dx, dy, 2.5, hx('6B6B6B'))
    # Middle East cluster pins live in the zoom box, not on the main map.
    for (lab, lat, lon) in PINS:
        if lab in ZOOM_XY:
            continue
        if lab == '7\u00b78':
            continue
        px, py = pin_xy[lab]
        st.circle(px, py, 8, RED)
    c.downsample_blit(tmp, mx, my)
    # numerals on the main canvas
    for (lab, lat, lon) in PINS:
        if lab in ZOOM_XY:
            continue
        px, py = pin_xy[lab]
        px += mx
        py += my
        if lab == '7\u00b78':
            rrect(c, px - 13, py - 7, 26, 14, 6, RED)
            draw_text(c, px, py + 4, fonts['sans_bold'], 10, (255, 255, 255),
                      '7\u00b78', align='center', box_label='pin78')
            continue
        draw_text(c, px, py + 4, fonts['sans_bold'], 10, (255, 255, 255),
                  str(lab), align='center', box_label='pin%d' % lab)
    # red outline around the Middle East cluster + zoom box (Indian Ocean)
    zx, zy, zw, zh = mx + 116, my + 65, 85, 50
    c.rect(mx + 118, my + 28, 34, 22, RED, 1)
    c.line(mx + 135, my + 50, mx + 140, zy, RED, 1)
    draw_text(c, zx + zw / 2, zy - 4, fonts['sans_bold'], 9, RED,
              'MIDDLE EAST ZOOM', 0.3, align='center',
              box_label='map-zoom-title')
    c.fill_rect(zx, zy, zw, zh, CARD)
    c.rect(zx, zy, zw, zh, RED, 1)
    for lab, (dx, dy) in ZOOM_XY.items():
        cx, cy = zx + dx, zy + dy
        c.circle(cx, cy, 8, RED)
        draw_text(c, cx, cy + 4, fonts['sans_bold'], 10, (255, 255, 255),
                  str(lab), align='center', box_label='zoomp%d' % lab)


# ---------- card furniture ----------
def badge_chip(c, right_x, y, badge, fonts):
    """Badge chip right-aligned so its right edge is at right_x; y is its top."""
    f = fonts['sans_bold']
    txt = badge
    w = text_width(f, 9, txt, 0.3) + 6
    bx = right_x - w
    rrect(c, bx, y, w, 13, 3, BADGE[badge])
    draw_text(c, bx + w / 2, y + 10, f, 9, (255, 255, 255), txt, 0.3,
              align='center', box_label='badge-' + badge)
    return bx


def banner(c, sx, sy, sw, text, fonts):
    f = fonts['sans_bold']
    w = text_width(f, 9, text, 0.3) + 10
    bx = sx + sw - w - 4
    by = sy + 4
    c.fill_rect(bx, by, w, 14, RED)
    draw_text(c, bx + w / 2, by + 11, f, 9, (255, 255, 255), text, 0.3,
              align='center', box_label='banner-' + text)
    return bx


def num_disc(c, sx, sy, num, r, fonts):
    cx = sx + r + 4
    cy = sy + r + 4
    c.circle(cx, cy, r, NAVY)
    sz = 12 if r >= 11 else 10
    draw_text(c, cx, cy + sz * 0.35, fonts['sans_bold'], sz, (255, 255, 255),
              str(num), align='center', box_label='disc%d' % num)


def draw_why(c, x, y, why, max_w, fonts, num):
    """WHY IT MATTERS label (red) + text (ink), wrapped to at most 2 lines."""
    fb = fonts['sans_bold']
    f = fonts['sans']
    lab = 'WHY IT MATTERS '
    lw = text_width(fb, 10, lab, 0.3)
    lines, used = fit(f, 10, why, max_w - lw, 2, 8.0)
    draw_text(c, x, y, fb, 10, RED, lab, 0.3, box_label='lead%d-whyL' % num)
    for i, ln in enumerate(lines):
        xx = x + lw if i == 0 else x
        draw_text(c, xx, y + i * 12, f, used, INK, ln,
                  box_label='lead%d-why%d' % (num, i))
    return len(lines)


def lead_card(c, x, y, st, fonts):
    w, h = 248, 240
    rc = REGION[st['region']]
    c.fill_rect(x, y, w, h, CARD)
    c.rect(x, y, w, h, BORDER, 1)
    c.fill_rect(x, y, w, 4, rc)
    tmp = render_scene(248, 100, SCENES[st['num']], fonts)
    c.downsample_blit(tmp, x, y + 4)
    num_disc(c, x, y + 4, st['num'], 11, fonts)
    banner(c, x, y + 4, 248, st['banner'], fonts)
    if st.get('caption'):
        f = fonts['sans_bold']
        tw = text_width(f, 9, st['caption'], 0.3) + 12
        c.fill_rect(x, y + 88, tw, 16, hx('101018'))
        draw_text(c, x + 6, y + 99, f, 9, (255, 255, 255), st['caption'], 0.3,
                  box_label='lead%d-cap' % st['num'])
    ix = x + 8
    iw = w - 16
    draw_text(c, ix, y + 114, fonts['sans_bold'], 9.5, rc, st['region_line'], 0.3,
              box_label='lead%d-region' % st['num'])
    badge_chip(c, x + w - 8, y + 105, st['badge'], fonts)
    draw_para(c, ix, y + 131, fonts['serif_bold'], 20, INK, st['headline'],
              iw, 2, 22, label='lead%d-head' % st['num'])
    draw_para(c, ix, y + 176, fonts['sans'], 11.5, INK, st['dek'],
              iw, 3, 13, label='lead%d-dek' % st['num'])
    draw_why(c, ix, y + 212, st['why'], iw, fonts, st['num'])
    draw_text(c, ix, y + 238, fonts['sans'], 9.5, GREY, st['source'],
              box_label='lead%d-src' % st['num'])


def small_card(c, x, y, st, fonts):
    w, h = 195, 148
    rc = REGION[st['region']]
    c.fill_rect(x, y, w, h, CARD)
    c.rect(x, y, w, h, BORDER, 1)
    c.fill_rect(x, y, w, 4, rc)
    # left thumbnail 70 x 78, banner strip across its bottom
    tmp = render_scene(70, 78, THUMB_SCENES[st['num']], fonts)
    c.downsample_blit(tmp, x, y + 4)
    num_disc(c, x, y + 4, st['num'], 9, fonts)
    c.fill_rect(x, y + 68, 70, 14, NAVY)
    draw_text(c, x + 35, y + 79, fonts['sans_bold'], 9, (255, 255, 255),
              st['banner'], 0.3, align='center',
              box_label='sm%d-banner' % st['num'])
    # right column: region line, headline, dek
    tx = x + 76
    tw = w - 8 - 76
    fb = fonts['sans_bold']
    rlines, rsize = fit_fewest(fb, 9.5, st['region_line'], tw, 2, 9)
    for i, ln in enumerate(rlines):
        draw_text(c, tx, y + 16 + i * 12, fb, rsize, rc, ln, 0.3,
                  box_label='sm%d-region%d' % (st['num'], i))
    hstart = 16 + (len(rlines) - 1) * 12 + 13
    _hs, hlines = draw_para(c, tx, y + hstart, fonts['serif_bold'], 11, INK,
                            st['headline'], tw, 3, 12,
                            label='sm%d-head' % st['num'])
    dstart = hstart + (hlines - 1) * 12 + 11
    dmax = max(1, int((130 - dstart) // 13) + 1)
    dlines, dused = fit(fonts['sans'], 10, st['dek'], tw, dmax, 9.0)
    for i, ln in enumerate(dlines):
        draw_text(c, tx, y + dstart + i * 13, fonts['sans'], dused, INK, ln,
                  box_label='sm%d-dek%d' % (st['num'], i))
    if st['source']:
        draw_text(c, x + 8, y + 144, fonts['sans'], 9, GREY, st['source'],
                  box_label='sm%d-src' % st['num'])
    badge_chip(c, x + w - 8, y + 133, st['badge'], fonts)


# ---------- page furniture ----------
def top_bar(c, nstories, nregions, nfields, fonts):
    c.fill_rect(0, 0, W, 22, NAVY)
    draw_text(c, 10, 15, fonts['sans_bold'], 11, (255, 255, 255),
              'THE WORLD IN ONE DAY', 0.3, box_label='topbar-left')
    right = ('%d STORIES \u00b7 %d REGIONS \u00b7 EACH HAPPENED, WAS REPORTED, OR IS '
             'SCHEDULED ON SUN 6 DEC' % (nstories, nregions))
    draw_text(c, W - 10, 15, fonts['sans_bold'], 11, GOLD, right, 0.3,
              align='right', box_label='topbar-right')


def masthead(c, fonts):
    f = fonts['serif_bold']
    size = fit_size(f, 'Sunday 6 December 2026', 980, 66)
    draw_text(c, W // 2, 84, f, size, INK, 'Sunday 6 December 2026',
              align='center', box_label='masthead')


def deck(c, fonts):
    f = fonts['serif_bold']
    txt = ('Israel says it killed Hamas\u2019s military chief \u00b7 Russian strikes '
           'kill 12 in Ukraine \u00b7 Tunnel fire kills 26 in Fujian')
    size = fit_size(f, txt, 990, 16)
    draw_text(c, W // 2, 112, f, size, RED, txt, shear=0.2, align='center',
              box_label='deck')


def pills(c, items, fonts):
    f = fonts['sans_bold']
    widths = []
    total = 0
    for (txt, key) in items:
        w = text_width(f, 10, txt, 0.3) + 16
        widths.append(w)
        total += w
    total += 6 * (len(items) - 1)
    x = (W - total) / 2.0
    for (txt, key), w in zip(items, widths):
        rrect(c, x, 122, w, 16, 8, REGION[key])
        draw_text(c, x + w / 2, 134, f, 10, (255, 255, 255), txt, 0.3,
                  align='center', box_label='pill-' + key)
        x += w + 6


NUMBERS = [
    ('5th', 'Hamas military chief killed since Oct 2023'),
    ('12', 'killed by Russian strikes'),
    ('8', 'hostages killed (final toll)'),
    ('5', 'tankers ablaze (Iran claim)'),
    ('1.5m', 'under-16 accounts hit'),
    ('5 days', 'to US shutdown deadline'),
]


def numbers_bar(c, fonts):
    y0, y1 = 142, 192
    cw = (W - 20) / 6.0
    for i in range(6):
        x = 10 + i * cw
        if i:
            c.fill_rect(x, y0 + 4, 1, y1 - y0 - 8, BORDER)
        num, cap = NUMBERS[i]
        draw_text(c, x + 6, 165, fonts['serif_bold'], 24, RED, num,
                  box_label='num%d' % i)
        draw_para(c, x + 6, 178, fonts['sans'], 10, INK, cap, cw - 12, 2, 12,
                  label='numcap%d' % i)


TIMELINE = [('Overnight', 'Gaza City strike'),
            ('Overnight', 'Missiles on Kyiv, Kaniv'),
            ('13:00', 'Abu Dhabi GP start (sched.)'),
            ('22:00', 'Eisenkot deadline (midnight Israel)'),
            ('Sun', 'Gambia count')]


def timeline(c, fonts):
    c.fill_rect(0, 196, W, 20, NAVY)
    fb = fonts['sans_bold']
    f = fonts['sans']

    def total_w(sz):
        w = text_width(fb, sz, 'SUNDAY \u00b7 UTC', 0.3) + 14
        for (when, what) in TIMELINE:
            w += text_width(fb, sz, when, 0.3) + 5
            w += text_width(f, sz, what) + 12
            w += text_width(fb, sz, '\u00b7', 0.3) + 12
        return w - 12

    size = 11
    while total_w(size) > 1004 and size > 9:
        size = round(size - 0.5, 1)
    x = 10
    draw_text(c, x, 209, fb, size, GOLD, 'SUNDAY \u00b7 UTC', 0.3,
              box_label='tl-label')
    x += text_width(fb, size, 'SUNDAY \u00b7 UTC', 0.3) + 14
    for k, (when, what) in enumerate(TIMELINE):
        draw_text(c, x, 209, fb, size, GOLD, when, 0.3, box_label='tl-when%d' % k)
        x += text_width(fb, size, when, 0.3) + 5
        draw_text(c, x, 209, f, size, (255, 255, 255), what,
                  box_label='tl-what%d' % k)
        x += text_width(f, size, what) + 12
        if k < len(TIMELINE) - 1:
            draw_text(c, x, 209, fb, size, GOLD, '\u00b7', 0.3,
                      box_label='tl-dot%d' % k)
            x += text_width(fb, size, '\u00b7', 0.3) + 12


def also_line(c, x, y, st, fonts, colw):
    f = fonts['sans']
    fb = fonts['sans_bold']
    rc = REGION[st['region']]
    num = str(st['num'])
    # region-coloured number disc, r=7 (14px), matching the map pins
    c.circle(x + 7, y + 7, 7, rc)
    draw_text(c, x + 7, y + 10, fb, 9, (255, 255, 255), num, 0.3,
              align='center', box_label='also%d-num' % st['num'])
    tx = x + 18
    place = st['place']
    pw = text_width(fb, 11.5, place)
    badge = st.get('badge')
    src = st.get('source')
    # text uses the full inner width (no badge/source reservation)
    inner = colw - (tx - x) - pw - 5
    lines, used = fit(f, 11.5, st['text'], inner, 2, 9.5)
    draw_text(c, tx, y, fb, used, REGION[st['region']], place,
              box_label='also%d-place' % st['num'])
    lx = tx + pw + 5
    for i, ln in enumerate(lines):
        draw_text(c, lx if i == 0 else tx, y + i * 13, f, used, INK, ln,
                  box_label='also%d-t%d' % (st['num'], i))
    last = lines[-1]
    lw = text_width(f, used, last)
    bx = (lx if len(lines) == 1 else tx) + lw + 4
    by = y + (len(lines) - 1) * 13 - 8
    if badge:
        w = text_width(fb, 8.5, badge, 0.3) + 8
        rrect(c, bx, by, w, 12, 3, BADGE[badge])
        draw_text(c, bx + w / 2, by + 9, fb, 8.5, (255, 255, 255), badge, 0.3,
                  align='center', box_label='also%d-badge' % st['num'])
        bx += w + 3
    if src:
        draw_text(c, bx, y + (len(lines) - 1) * 13, f, 10, GREY,
                  '\u00b7 ' + src, box_label='also%d-src' % st['num'])


def also_section(c, also, fonts):
    draw_text(c, 10, 778, fonts['sans_bold'], 13, RED, 'ALSO ON SUNDAY 6 DECEMBER',
              0.3, box_label='also-head')
    draw_text(c, W - 10, 778, fonts['sans'], 10, GREY,
              '20 more stories', align='right',
              box_label='also-note')
    cols = [10, 352, 694]
    colw = 320
    for idx, st in enumerate(also):
        col = idx // 7
        row = idx % 7
        also_line(c, cols[col], 790 + row * 25, st, fonts, colw)


def date_check(c, fonts):
    c.rect(10, 952, 1004, 42, RED, 1)
    f = fonts['sans_bold']
    lab = 'DATE CHECK'
    lw = text_width(f, 10, lab, 0.3) + 12
    c.fill_rect(16, 960, lw, 16, RED)
    draw_text(c, 16 + lw / 2, 971, f, 10, (255, 255, 255), lab, 0.3,
              align='center', box_label='datecheck-label')
    txt = ('Every story above happened or was first reported on Sunday 6 December 2026 '
           '(any time zone). Some tolls (Fujian, Reko Diq) are final counts first '
           'published Sunday; the incidents began earlier. Left out as other days\u2019 news: '
           'Fort Hood gunman Nidal Hasan executed (Sat 5) \u00b7 Congo Ebola deaths pass '
           '6,000 (3\u20134 Dec) \u00b7 Carney: Canada to miss 2030 climate goal (3\u20134 Dec). '
           'Still to come: Eisenkot\u2019s midnight deadline \u00b7 US shutdown deadline Fri 11 Dec.')
    draw_para(c, 16 + lw + 10, 966, fonts['sans'], 9.5, INK, txt,
              1014 - (16 + lw + 10) - 10, 3, 11.5, label='datecheck')


def footer(c, fonts):
    x = 10
    draw_text(c, x, 1008, fonts['sans_bold'], 9.5, INK, 'HOW SURE:', 0.3,
              box_label='foot-label')
    x += text_width(fonts['sans_bold'], 9.5, 'HOW SURE:', 0.3) + 6
    for (badge, meaning) in [('OFFICIAL', 'an authority\u2019s own word or count'),
                             ('CONFIRMED', 'confirmed by several sources'),
                             ('REPORTED', 'carried by a named outlet')]:
        f = fonts['sans_bold']
        w = text_width(f, 9, badge, 0.3) + 8
        rrect(c, x, 999, w, 12, 3, BADGE[badge])
        draw_text(c, x + w / 2, 1008, f, 9, (255, 255, 255), badge, 0.3,
                  align='center', box_label='foot-' + badge)
        x += w + 4
        draw_text(c, x, 1008, fonts['sans'], 9, GREY, meaning,
                  box_label='foot-m-' + badge)
        x += text_width(fonts['sans'], 9, meaning) + 10
    draw_text(c, W - 10, 1008, fonts['sans'], 9, GREY,
              'All scenes are drawn illustrations, not photographs.',
              align='right', box_label='foot-note')
    x = 10
    for (badge, meaning) in [('CLAIM', 'one side\u2019s word, unverified'),
                             ('SCHEDULED', 'due that day, not yet happened')]:
        f = fonts['sans_bold']
        w = text_width(f, 9, badge, 0.3) + 8
        rrect(c, x, 1012, w, 12, 3, BADGE[badge])
        draw_text(c, x + w / 2, 1021, f, 9, (255, 255, 255), badge, 0.3,
                  align='center', box_label='foot-' + badge)
        x += w + 4
        draw_text(c, x, 1021, fonts['sans'], 9, GREY, meaning,
                  box_label='foot-m-' + badge)
        x += text_width(fonts['sans'], 9, meaning) + 10


# ---------- stories (from the spec; facts only from news-1206.md) ----------
LEADS = [
    dict(num=1, region='ME', region_line='GAZA CITY \u00b7 ISRAEL\u2013HAMAS',
         headline='Israel says Hamas military chief killed',
         dek='Army says Nafez Sabih died in an overnight Gaza City strike, the fifth Hamas military commander killed since Oct 2023.',
         why='Hamas loses its armed wing\u2019s chief again',
         source='Israeli military \u00b7 Reuters', badge='CLAIM',
         banner='5TH COMMANDER', field='war',
         caption='GAZA CITY \u00b7 OVERNIGHT'),
    dict(num=2, region='EU', region_line='KYIV \u00b7 KANIV \u00b7 UKRAINE',
         headline='Russian strikes kill 12 in Ukraine',
         dek='Missiles hit Kyiv and the Kaniv hydroelectric plant on the Dnipro river.',
         why='A dam on Ukraine\u2019s main river was hit',
         source='Reuters', badge='CONFIRMED', banner='12 KILLED', field='war',
         caption='KANIV HPP \u00b7 DNIPRO'),
    dict(num=3, region='ME', region_line='JERUSALEM \u00b7 ISRAEL',
         headline='Eisenkot faces midnight deadline',
         dek='Must announce a coalition by Sunday midnight to replace Netanyahu, or ask the president for 14 more days.',
         why='A coalition deal would replace Netanyahu',
         source='Israeli politics', badge='SCHEDULED', banner='DEADLINE',
         field='politics', caption='MIDNIGHT \u00b7 22:00 UTC'),
]

SMALLS = [
    dict(num=4, region='SASIA', region_line='BALOCHISTAN \u00b7 PAKISTAN',
         headline='Final toll: 8 hostages killed at Reko Diq mine',
         dek='3 foreign workers (1 Australian, 2 South Africans) and 5 Pakistanis; Barrick halts the mine.',
         source='govt final count \u00b7 Xinhua', badge='OFFICIAL', banner='8 KILLED',
         field='conflict'),
    dict(num=5, region='ME', region_line='HORMUZ \u00b7 IRAN\u2013US',
         headline='Iran says 5 tankers ablaze; US probes F-16 loss',
         dek='Friendly fire under investigation; Iran says it seized the US drone boat that picked up the pilot (unconfirmed).',
         source='Iran \u00b7 US military', badge='CLAIM', banner='F-16 PROBE',
         field='conflict'),
    dict(num=6, region='EASIA', region_line='FUJIAN \u00b7 CHINA',
         headline='Fujian tunnel fire: toll 26',
         dek='CCTV: semi-trailer fire in Jikeng tunnel on the Shenyang\u2013Haikou expressway; most dead were bus passengers.',
         source='CCTV \u00b7 toll reported Sun', badge='OFFICIAL', banner='TOLL 26',
         field='disaster'),
    dict(num=7, region='NAM', region_line='WASHINGTON \u00b7 US POLITICS',
         headline='Schumer won\u2019t run again in 2028',
         dek='Senate Democratic leader ends a nearly 50-year career in Congress.',
         source='Schumer', badge='OFFICIAL', banner='NOT RUNNING', field='politics'),
    dict(num=8, region='NAM', region_line='WASHINGTON \u00b7 ECONOMY',
         headline='US lost 6,000 jobs in November',
         dek='Forecasts were +90,000; second monthly drop in five months.',
         source='Labor Dept \u00b7 AP', badge='OFFICIAL', banner='\u22126,000',
         field='economy'),
    dict(num=9, region='WORLD', region_line='ONLINE \u00b7 AI',
         headline='AI models find flaws in web encryption',
         dek='OpenAI and Anthropic say their unreleased models each found holes in the maths behind internet encryption.',
         source='OpenAI \u00b7 Anthropic', badge='CONFIRMED', banner='WARNING',
         field='tech'),
    dict(num=10, region='AFRICA', region_line='BANJUL \u00b7 GAMBIA',
         headline='Barrow leads Gambia\u2019s marble-vote count',
         dek='About 49% in partial results, with about a fifth of polling stations in.',
         source='partial results', badge='SCHEDULED', banner='\u224849%',
         field='election'),
    dict(num=11, region='OCEANIA', region_line='AUSTRALIA \u00b7 TECH',
         headline='Under-16 social media ban hits 1.5m accounts',
         dek='Australia\u2019s ban on under-16s has affected 1.5 million accounts.',
         source='', badge='REPORTED', banner='1.5M', field='tech'),
    dict(num=12, region='WORLD', region_line='SPACE \u00b7 SCIENCE',
         headline='Gaia releases a map of 2 billion stars',
         dek='Europe\u2019s Gaia mission publishes a star map of two billion stars.',
         source='Gaia mission', badge='OFFICIAL', banner='2BN STARS', field='science'),
    dict(num=13, region='LATAM', region_line='VENEZUELA \u00b7 POLITICS',
         headline='Machado\u2019s convoy attacked',
         dek='Protesters threw stones and bottles at the Nobel Peace laureate\u2019s motorcade.',
         source='', badge='REPORTED', banner='ATTACKED', field='politics'),
]

ALSO = [
    dict(num=14, region='NAM', place='US',
         text='Nvidia\u2019s Huang grilled in Congress on China', badge='REPORTED',
         field='tech'),
    dict(num=15, region='EU', place='Ukraine',
         text='CIA: Putin unlikely to seek peace before spring 2027', badge='OFFICIAL',
         source='CIA', field='security'),
    dict(num=16, region='NAM', place='Texas',
         text='Port Neches plant emits carcinogens after waiver', source='NYT',
         field='environment'),
    dict(num=17, region='SEASIA', place='Indonesia',
         text='Papua death toll rises to 62', field='disaster'),
    dict(num=18, region='LATAM', place='Ecuador',
         text='Floods, landslides: at least 1 dead, 3 missing', field='disaster'),
    dict(num=19, region='EU', place='Channel',
         text='3 migrants die in two days', field='migration'),
    dict(num=20, region='OCEANIA', place='Australia',
         text='Shark kills surfer in New South Wales', field='weather'),
    dict(num=21, region='LATAM', place='Brazil',
         text='President Lula\u2019s surgery a success', field='health'),
    dict(num=22, region='AFRICA', place='Senegal',
         text='President visits Bargny victims\u2019 families', field='disaster'),
    dict(num=23, region='WORLD', place='Climate',
         text='El Ni\u00f1o weakening key natural buffer against warming', field='climate'),
    dict(num=24, region='ME', place='Yemen',
         text='Houthis threaten Riyadh tower, Aramco HQ', badge='CLAIM',
         field='conflict'),
    dict(num=25, region='ME', place='Lebanon',
         text='Hezbollah starts political campaign to defend itself', field='politics'),
    dict(num=26, region='EU', place='London',
         text='MI6 chief: global conflicts are merging', source='MI6',
         field='security'),
    dict(num=27, region='EU', place='France',
         text='Halves tourist visas for Russians', field='politics'),
    dict(num=28, region='ME', place='Abu Dhabi',
         text='Hadjar starts season finale from first pole, ahead of Verstappen',
         badge='SCHEDULED', field='sport'),
    dict(num=29, region='WORLD', place='Markets',
         text='Bitcoin near $45,000, still ~24% down on the week', field='markets'),
    dict(num=30, region='NAM', place='Arkansas',
         text='Siloam Springs tornado: 9,000+ without power', field='weather'),
    dict(num=31, region='NAM', place='US',
         text='Trump posthumously pardons Billie Holiday', field='culture'),
    dict(num=32, region='NAM', place='US',
         text='5 days to Dec 11 shutdown deadline; talks go on', badge='SCHEDULED',
         field='politics'),
    dict(num=33, region='NAM', place='USA',
         text='Warren Buffett laid to rest (died Tue 1 Dec)', field='culture'),
]


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    fonts = {
        'serif_bold': Font(os.path.join(here, 'fonts', 'DejaVuSerif-Bold.ttf')),
        'sans_bold': Font(os.path.join(here, 'fonts', 'DejaVuSans-Bold.ttf')),
        'sans': Font(os.path.join(here, 'fonts', 'DejaVuSans.ttf')),
    }
    stories = LEADS + SMALLS + ALSO
    assert len(stories) == 33, len(stories)
    regions = sorted(set(s['region'] for s in stories))
    fields = sorted(set(s['field'] for s in stories))
    assert len(regions) == 10, regions
    assert len(fields) == 17, fields
    pill_order = [('MIDDLE EAST', 'ME'), ('EUROPE', 'EU'), ('E. ASIA', 'EASIA'),
                  ('S. ASIA', 'SASIA'), ('SE ASIA', 'SEASIA'), ('AFRICA', 'AFRICA'),
                  ('OCEANIA', 'OCEANIA'), ('N. AMERICA', 'NAM'),
                  ('LATIN AMERICA', 'LATAM'), ('WORLD', 'WORLD')]
    counts = {}
    for s in stories:
        counts[s['region']] = counts.get(s['region'], 0) + 1
    assert sum(counts.values()) == 33, counts
    assert counts == {'ME': 6, 'EU': 5, 'EASIA': 1, 'SASIA': 1, 'SEASIA': 1,
                      'AFRICA': 2, 'OCEANIA': 2, 'NAM': 8, 'LATAM': 3,
                      'WORLD': 4}, counts
    c = Canvas(W, H, BG)
    top_bar(c, 33, len(regions), len(fields), fonts)
    masthead(c, fonts)
    deck(c, fonts)
    pills(c, [(lab + ' ' + str(counts[key]), key) for (lab, key) in pill_order],
          fonts)
    numbers_bar(c, fonts)
    timeline(c, fonts)
    for st, x in zip(LEADS, [10, 266, 522]):
        lead_card(c, x, 218, st, fonts)
    mx, my, mw, mh = 778, 218, 236, 240
    c.fill_rect(mx, my, mw, mh, CARD)
    c.rect(mx, my, mw, mh, BORDER, 1)
    draw_text(c, mx + 8, my + 16, fonts['sans_bold'], 11, RED, 'WHERE IT HAPPENED',
              0.3, box_label='map-title')
    draw_map(c, mx + 6, my + 22, mw - 12, 120, fonts)
    lx1, lx2 = mx + 8, mx + 122
    for i, (lab, place, reg) in enumerate(LEGEND):
        col = lx1 if i < 7 else lx2
        row = i if i < 7 else i - 7
        yy = my + 148 + row * 12
        rc = REGION[reg]
        if '×' in lab:
            pw = text_width(fonts['sans_bold'], 9, lab, 0.3) + 10
            rrect(c, col, yy - 10, pw, 14, 7, rc)
            draw_text(c, col + pw / 2, yy, fonts['sans_bold'], 9,
                      (255, 255, 255), lab, 0.3, align='center',
                      box_label='leg%d-%s' % (i, lab))
            tx = col + pw + 4
        else:
            c.circle(col + 7, yy - 3, 7, rc)
            draw_text(c, col + 7, yy, fonts['sans_bold'], 9, (255, 255, 255),
                      lab, 0.3, align='center',
                      box_label='leg%d-%s' % (i, lab))
            tx = col + 18
        draw_text(c, tx, yy, fonts['sans'], 9, INK, place,
                  box_label='legp%d' % i)
    draw_text(c, mx + 8, my + 232, fonts['sans'], 9, GREY,
              'Pins = story nos. \u00b7 dots = other Sunday stories',
              box_label='map-foot')
    xs5 = [10, 211, 412, 613, 814]
    for st, x in zip(SMALLS[:5], xs5):
        small_card(c, x, 464, st, fonts)
    for st, x in zip(SMALLS[5:], xs5):
        small_card(c, x, 618, st, fonts)
    also_section(c, ALSO, fonts)
    date_check(c, fonts)
    footer(c, fonts)
    n = check_boxes()
    outdir = os.environ.get('MAKEFUN_OUTPUT_DIR') or '/output'
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, 'entry.png')
    nbytes = write_png(path, c)
    assert nbytes <= 1048576, nbytes
    print('wrote %s (%d bytes, %d text boxes checked)' % (path, nbytes, n))


if __name__ == '__main__':
    main()
