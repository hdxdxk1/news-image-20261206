"""Sunday 6 December 2026 — News Image 20261206.

Pure Python 3.13 standard library only, deterministic, zero network calls.
Rasterises bundled DejaVu TrueType outlines with 4x4 supersampling, draws
13 custom vector-illustrated scenes with lighting/gradients/perspective plus
an equirectangular world map, verifies strict layout/text invariants, and
writes a 1024x1024 RGB PNG to $MAKEFUN_OUTPUT_DIR/entry.png (or /output/entry.png).
"""

import math
import os
import struct
import zlib

# ============================================================================
# 1. PALETTE & DATA (strictly from claude-1206-spec.md & news-1206.md)
# ============================================================================

W, H = 1024, 1024


def hx(code):
    c = code.lstrip("#")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


BG = hx("#F6F1E6")
CARD_BG = hx("#FFFDF8")
CARD_BORDER = hx("#D8D0BF")
INK = hx("#151B2B")
NAVY = hx("#14233F")
RED = hx("#B3261E")
GOLD = hx("#E9B44C")
GREY_TEXT = hx("#6B6B6B")
WHITE = (255, 255, 255)

BADGE_COLORS = {
    "OFFICIAL": hx("#1F6F43"),
    "REPORTED": hx("#B7791F"),
    "CLAIM": hx("#6B3FA0"),
}

REGIONS = [
    ("ME", "MIDDLE EAST", hx("#B3261E")),
    ("EU", "EUROPE", hx("#2F5DA8")),
    ("E.ASIA", "E. ASIA", hx("#0E7C86")),
    ("S.ASIA", "S. ASIA", hx("#C2410C")),
    ("SE.ASIA", "SE ASIA", hx("#15803D")),
    ("AFRICA", "AFRICA", hx("#B7791F")),
    ("OCEANIA", "OCEANIA", hx("#0369A1")),
    ("N.AM", "N. AMERICA", hx("#1E3A8A")),
    ("LATAM", "LATIN AMERICA", hx("#9D174D")),
    ("WORLD", "WORLD", hx("#4B5563")),
]
REGION_COLOR = {k: col for k, _label, col in REGIONS}

ALLOWED_FIELDS = {
    "war", "conflict", "disaster", "politics", "election", "economy",
    "markets", "tech", "science", "climate", "weather", "migration",
    "health", "sport", "culture", "security", "environment",
}

LEAD_CARDS = [
    {
        "num": 1,
        "region": "ME",
        "field": "war",
        "region_line": "GAZA CITY \u00b7 ISRAEL\u2013HAMAS",
        "headline": "Israel says Hamas military chief killed",
        "dek": "Army says Nafez Sabih died in an overnight Gaza City strike, the fifth Hamas military commander killed since Oct 2023.",
        "why": "Hamas loses its armed wing\u2019s chief again",
        "source": "Israeli military \u00b7 Reuters",
        "badge": "CLAIM",
        "banner": "5TH COMMANDER",
    },
    {
        "num": 2,
        "region": "EU",
        "field": "war",
        "region_line": "KYIV \u00b7 KANIV \u00b7 UKRAINE",
        "headline": "Russian strikes kill 12 in Ukraine",
        "dek": "Missiles hit Kyiv and the Kaniv hydroelectric plant on the Dnipro river.",
        "why": "A dam on Ukraine\u2019s main river was hit",
        "source": "Reuters",
        "badge": "REPORTED",
        "banner": "12 KILLED",
    },
    {
        "num": 3,
        "region": "E.ASIA",
        "field": "disaster",
        "region_line": "FUJIAN \u00b7 CHINA",
        "headline": "Truck fire in Fujian tunnel kills 26",
        "dek": "A semi-trailer burned in the Jikeng tunnel on the Shenyang\u2013Haikou expressway; most dead were trapped bus passengers.",
        "why": "Deadly fire on a main coastal expressway",
        "source": "CCTV",
        "badge": "OFFICIAL",
        "banner": "26 DEAD",
    },
]

SMALL_CARDS = [
    {
        "num": 4,
        "region": "S.ASIA",
        "field": "conflict",
        "region_line": "BALOCHISTAN \u00b7 PAKISTAN",
        "headline": "8 hostages killed in Reko Diq mine attack",
        "dek": "3 foreign workers (1 Australian, 2 South Africans) and 5 Pakistanis; Barrick halts the mine.",
        "source": "Xinhua \u00b7 govt count",
        "badge": "OFFICIAL",
        "banner": "8 KILLED",
    },
    {
        "num": 5,
        "region": "ME",
        "field": "conflict",
        "region_line": "HORMUZ \u00b7 IRAN\u2013US",
        "headline": "Iran says 5 tankers ablaze; US F-16 crashes",
        "dek": "Friendly fire under investigation. Iran says it seized the US drone boat that picked up the pilot; US has not confirmed.",
        "source": "Iran \u00b7 US military",
        "badge": "CLAIM",
        "banner": "F-16 DOWN",
    },
    {
        "num": 6,
        "region": "ME",
        "field": "politics",
        "region_line": "JERUSALEM \u00b7 ISRAEL",
        "headline": "Eisenkot\u2019s deadline to form a government",
        "dek": "Must announce a coalition by Sunday midnight to replace Netanyahu, or ask the president for 14 more days.",
        "source": "Israeli politics",
        "badge": "REPORTED",
        "banner": "MIDNIGHT",
    },
    {
        "num": 7,
        "region": "N.AM",
        "field": "politics",
        "region_line": "WASHINGTON \u00b7 US POLITICS",
        "headline": "Schumer won\u2019t run again in 2028",
        "dek": "Senate Democratic leader ends a nearly 50-year career in Congress.",
        "source": "Schumer",
        "badge": "OFFICIAL",
        "banner": "NOT RUNNING",
    },
    {
        "num": 8,
        "region": "N.AM",
        "field": "economy",
        "region_line": "WASHINGTON \u00b7 ECONOMY",
        "headline": "US lost 6,000 jobs in November",
        "dek": "Forecasts were +90,000; second monthly drop in five months.",
        "source": "Labor Dept \u00b7 AP",
        "badge": "OFFICIAL",
        "banner": "\u22126,000",
    },
    {
        "num": 9,
        "region": "WORLD",
        "field": "tech",
        "region_line": "ONLINE \u00b7 AI",
        "headline": "AI models find flaws in web encryption",
        "dek": "OpenAI and Anthropic say their unreleased models each found holes in the maths behind internet encryption.",
        "source": "OpenAI \u00b7 Anthropic",
        "badge": "CLAIM",
        "banner": "WARNING",
    },
    {
        "num": 10,
        "region": "AFRICA",
        "field": "election",
        "region_line": "BANJUL \u00b7 GAMBIA",
        "headline": "Barrow leads Gambia\u2019s marble-vote count",
        "dek": "About 49% in partial results, with about a fifth of polling stations in.",
        "source": "partial results",
        "badge": "REPORTED",
        "banner": "\u224849%",
    },
    {
        "num": 11,
        "region": "OCEANIA",
        "field": "tech",
        "region_line": "AUSTRALIA \u00b7 TECH",
        "headline": "Under-16 social media ban hits 1.5m accounts",
        "dek": "Australia\u2019s ban on under-16s has affected 1.5 million accounts.",
        "source": "",
        "badge": "REPORTED",
        "banner": "1.5M",
    },
    {
        "num": 12,
        "region": "WORLD",
        "field": "science",
        "region_line": "SPACE \u00b7 SCIENCE",
        "headline": "Gaia releases a map of 2 billion stars",
        "dek": "Europe\u2019s Gaia mission publishes a star map of two billion stars.",
        "source": "Gaia mission",
        "badge": "OFFICIAL",
        "banner": "2BN STARS",
    },
    {
        "num": 13,
        "region": "LATAM",
        "field": "politics",
        "region_line": "VENEZUELA \u00b7 POLITICS",
        "headline": "Machado\u2019s convoy attacked",
        "dek": "Protesters threw stones and bottles at the Nobel Peace laureate\u2019s motorcade.",
        "source": "",
        "badge": "REPORTED",
        "banner": "ATTACKED",
    },
]

ALSO_STORIES = [
    {"num": 14, "region": "N.AM", "field": "tech", "place": "Washington", "text": "Nvidia\u2019s Huang grilled in Congress on China", "badge": "REPORTED", "source": ""},
    {"num": 15, "region": "EU", "field": "war", "place": "Ukraine", "text": "CIA: Putin unlikely to seek peace before spring 2027", "badge": "OFFICIAL", "source": ""},
    {"num": 16, "region": "N.AM", "field": "environment", "place": "Texas", "text": "Port Neches plant emits carcinogens after waiver", "badge": "", "source": "NYT"},
    {"num": 17, "region": "SE.ASIA", "field": "disaster", "place": "Indonesia", "text": "Papua death toll rises to 62", "badge": "", "source": ""},
    {"num": 18, "region": "LATAM", "field": "disaster", "place": "Ecuador", "text": "Floods, landslides: at least 1 dead, 3 missing", "badge": "", "source": ""},
    {"num": 19, "region": "EU", "field": "migration", "place": "Channel", "text": "3 migrants die in two days", "badge": "", "source": ""},
    {"num": 20, "region": "OCEANIA", "field": "disaster", "place": "Australia", "text": "Surfer killed by shark in New South Wales", "badge": "", "source": ""},
    {"num": 21, "region": "LATAM", "field": "health", "place": "Brazil", "text": "President Lula\u2019s surgery a success", "badge": "", "source": ""},
    {"num": 22, "region": "AFRICA", "field": "disaster", "place": "Senegal", "text": "President visits Bargny victims\u2019 families", "badge": "", "source": ""},
    {"num": 23, "region": "WORLD", "field": "climate", "place": "Climate", "text": "El Ni\u00f1o weakening a key natural buffer against warming", "badge": "", "source": ""},
    {"num": 24, "region": "ME", "field": "conflict", "place": "Yemen", "text": "Houthis threaten Riyadh tower, Aramco HQ", "badge": "CLAIM", "source": ""},
    {"num": 25, "region": "ME", "field": "politics", "place": "Lebanon", "text": "Hezbollah starts political campaign to defend itself", "badge": "", "source": ""},
    {"num": 26, "region": "EU", "field": "security", "place": "London", "text": "MI6 chief: global conflicts are merging", "badge": "", "source": ""},
    {"num": 27, "region": "EU", "field": "politics", "place": "France", "text": "Halves tourist visas for Russians", "badge": "", "source": ""},
    {"num": 28, "region": "ME", "field": "sport", "place": "Abu Dhabi", "text": "Hadjar\u2019s first F1 pole, ahead of Verstappen", "badge": "", "source": ""},
    {"num": 29, "region": "WORLD", "field": "markets", "place": "Markets", "text": "Bitcoin near $45,000, still ~24% down on the week", "badge": "", "source": ""},
    {"num": 30, "region": "N.AM", "field": "weather", "place": "Arkansas", "text": "Siloam Springs tornado: 9,000+ without power", "badge": "", "source": ""},
    {"num": 31, "region": "N.AM", "field": "culture", "place": "Washington", "text": "Trump posthumously pardons Billie Holiday", "badge": "", "source": ""},
    {"num": 32, "region": "N.AM", "field": "politics", "place": "Washington", "text": "5 days to Dec 11 shutdown deadline; talks go on", "badge": "", "source": ""},
    {"num": 33, "region": "N.AM", "field": "economy", "place": "USA", "text": "Warren Buffett laid to rest (died Tue 1 Dec)", "badge": "", "source": ""},
]

ALL_STORIES = LEAD_CARDS + SMALL_CARDS + ALSO_STORIES

NUMBERS_BAR = [
    ("26", "dead in Fujian tunnel fire"),
    ("12", "killed by Russian strikes in Ukraine"),
    ("8", "hostages killed at Reko Diq mine"),
    ("\u22126,000", "US jobs in Nov (+90,000 expected)"),
    ("1.5m", "Australian under-16 accounts hit"),
    ("2bn", "stars in Gaia\u2019s new map"),
]

TIMELINE_EVENTS = [
    ("Overnight", "Gaza City strike"),
    ("Overnight", "Missiles on Kyiv, Kaniv"),
    ("Sunday", "Gambia count"),
    ("Sunday", "Abu Dhabi F1 finale"),
    ("22:00 UTC", "Eisenkot deadline (midnight Israel)"),
]


# ============================================================================
# 2. TRUETYPE PARSER & 4x4 SUPERSAMPLED RASTERISER (fresh stdlib implementation)
# ============================================================================

SS = 4


def _rd_u16(buf, pos):
    return struct.unpack_from(">H", buf, pos)[0]


def _rd_i16(buf, pos):
    return struct.unpack_from(">h", buf, pos)[0]


def _rd_u32(buf, pos):
    return struct.unpack_from(">I", buf, pos)[0]


class TrueTypeFont:
    """Minimal TrueType outline reader supporting cmap fmt 4, loca/glyf, hmtx, head, hhea."""

    def __init__(self, path, shear=0.0):
        with open(path, "rb") as fp:
            self.raw = fp.read()
        self.shear = float(shear)
        num_tables = _rd_u16(self.raw, 4)
        self.dir = {}
        for i in range(num_tables):
            base = 12 + i * 16
            tag = self.raw[base:base + 4].decode("ascii", "replace")
            self.dir[tag] = (_rd_u32(self.raw, base + 8), _rd_u32(self.raw, base + 12))

        head_off = self.dir["head"][0]
        self.upm = _rd_u16(self.raw, head_off + 18)
        self.loc_fmt = _rd_i16(self.raw, head_off + 50)

        maxp_off = self.dir["maxp"][0]
        self.num_glyphs = _rd_u16(self.raw, maxp_off + 4)

        hhea_off = self.dir["hhea"][0]
        self.ascender = _rd_i16(self.raw, hhea_off + 4)
        self.descender = _rd_i16(self.raw, hhea_off + 6)
        self.num_hmtx = _rd_u16(self.raw, hhea_off + 34)

        self.hmtx_off = self.dir["hmtx"][0]
        self.loca_off = self.dir["loca"][0]
        self.glyf_off = self.dir["glyf"][0]

        self.cmap = self._read_cmap_fmt4()
        self.kern = self._read_kern()
        self._contours_memo = {}
        self._bitmap_memo = {}

    def _read_cmap_fmt4(self):
        cmap_off = self.dir["cmap"][0]
        n_sub = _rd_u16(self.raw, cmap_off + 2)
        chosen = None
        for i in range(n_sub):
            rec = cmap_off + 4 + i * 8
            plat = _rd_u16(self.raw, rec)
            enc = _rd_u16(self.raw, rec + 2)
            sub = cmap_off + _rd_u32(self.raw, rec + 4)
            if _rd_u16(self.raw, sub) == 4 and (plat, enc) in ((3, 1), (0, 3), (0, 1)):
                chosen = sub
                if (plat, enc) == (3, 1):
                    break
        if chosen is None:
            raise RuntimeError("No Unicode cmap format 4 table found")

        seg_count = _rd_u16(self.raw, chosen + 6) // 2
        end_pos = chosen + 14
        start_pos = end_pos + 2 * seg_count + 2
        delta_pos = start_pos + 2 * seg_count
        range_pos = delta_pos + 2 * seg_count

        code_map = {}
        for s in range(seg_count):
            end_c = _rd_u16(self.raw, end_pos + 2 * s)
            start_c = _rd_u16(self.raw, start_pos + 2 * s)
            delta = _rd_i16(self.raw, delta_pos + 2 * s)
            roff = _rd_u16(self.raw, range_pos + 2 * s)
            if start_c == 0xFFFF and end_c == 0xFFFF:
                continue
            for cp in range(start_c, end_c + 1):
                if roff == 0:
                    gid = (cp + delta) & 0xFFFF
                else:
                    idx_pos = range_pos + 2 * s + roff + 2 * (cp - start_c)
                    gid = _rd_u16(self.raw, idx_pos)
                    if gid != 0:
                        gid = (gid + delta) & 0xFFFF
                if gid != 0:
                    code_map[cp] = gid
        return code_map

    def _read_kern(self):
        if "kern" not in self.dir:
            return {}
        off, length = self.dir["kern"]
        if length < 4:
            return {}
        version = _rd_u16(self.raw, off)
        if version != 0:
            return {}
        n_tables = _rd_u16(self.raw, off + 2)
        pos = off + 4
        pairs = {}
        for _ in range(n_tables):
            if pos + 6 > off + length:
                break
            sub_len = _rd_u16(self.raw, pos + 2)
            coverage = _rd_u16(self.raw, pos + 4)
            if (coverage >> 8) == 0 and (coverage & 0x01) == 1:
                n_pairs = _rd_u16(self.raw, pos + 6)
                p = pos + 14
                for _k in range(n_pairs):
                    left = _rd_u16(self.raw, p)
                    right = _rd_u16(self.raw, p + 2)
                    val = _rd_i16(self.raw, p + 4)
                    pairs[(left, right)] = val
                    p += 6
            pos += max(6, sub_len)
        return pairs

    def require_glyph(self, ch):
        cp = ord(ch)
        gid = self.cmap.get(cp, 0)
        if gid == 0:
            raise ValueError(f"Character {ch!r} (U+{cp:04X}) missing from font cmap")
        return gid

    def advance_units(self, gid):
        idx = gid if gid < self.num_hmtx else (self.num_hmtx - 1)
        return _rd_u16(self.raw, self.hmtx_off + idx * 4)

    def _loca_span(self, gid):
        if self.loc_fmt == 0:
            a = _rd_u16(self.raw, self.loca_off + gid * 2) * 2
            b = _rd_u16(self.raw, self.loca_off + (gid + 1) * 2) * 2
        else:
            a = _rd_u32(self.raw, self.loca_off + gid * 4)
            b = _rd_u32(self.raw, self.loca_off + (gid + 1) * 4)
        return a, b

    def glyph_contours(self, gid, depth=0):
        if gid in self._contours_memo:
            return self._contours_memo[gid]
        if gid < 0 or gid >= self.num_glyphs or depth > 4:
            return []
        a, b = self._loca_span(gid)
        if b <= a:
            self._contours_memo[gid] = []
            return []
        pos = self.glyf_off + a
        n_cont = _rd_i16(self.raw, pos)
        if n_cont >= 0:
            res = self._decode_simple(pos, n_cont)
        else:
            res = self._decode_composite(pos, depth)
        self._contours_memo[gid] = res
        return res

    def _decode_simple(self, pos, n_cont):
        if n_cont == 0:
            return []
        ends = [_rd_u16(self.raw, pos + 10 + 2 * i) for i in range(n_cont)]
        total_pts = ends[-1] + 1
        instr_len = _rd_u16(self.raw, pos + 10 + 2 * n_cont)
        cur = pos + 12 + 2 * n_cont + instr_len

        flags = []
        while len(flags) < total_pts:
            fl = self.raw[cur]
            cur += 1
            flags.append(fl)
            if fl & 0x08:
                count = self.raw[cur]
                cur += 1
                flags.extend([fl] * count)

        xs = [0] * total_pts
        x_val = 0
        for i, fl in enumerate(flags):
            if fl & 0x02:
                d = self.raw[cur]
                cur += 1
                x_val += d if (fl & 0x10) else -d
            elif not (fl & 0x10):
                x_val += _rd_i16(self.raw, cur)
                cur += 2
            xs[i] = x_val

        ys = [0] * total_pts
        y_val = 0
        for i, fl in enumerate(flags):
            if fl & 0x04:
                d = self.raw[cur]
                cur += 1
                y_val += d if (fl & 0x20) else -d
            elif not (fl & 0x20):
                y_val += _rd_i16(self.raw, cur)
                cur += 2
            ys[i] = y_val

        out = []
        start = 0
        for end_i in ends:
            ring = [(float(xs[k]), float(ys[k]), bool(flags[k] & 0x01)) for k in range(start, end_i + 1)]
            out.append(ring)
            start = end_i + 1
        return out

    def _decode_composite(self, pos, depth):
        cur = pos + 10
        out = []
        while True:
            fl = _rd_u16(self.raw, cur)
            sub_gid = _rd_u16(self.raw, cur + 2)
            cur += 4
            if fl & 0x0001:
                arg1 = _rd_i16(self.raw, cur)
                arg2 = _rd_i16(self.raw, cur + 2)
                cur += 4
            else:
                arg1 = struct.unpack_from(">b", self.raw, cur)[0]
                arg2 = struct.unpack_from(">b", self.raw, cur + 1)[0]
                cur += 2

            dx = float(arg1) if (fl & 0x0002) else 0.0
            dy = float(arg2) if (fl & 0x0002) else 0.0
            m00, m01, m10, m11 = 1.0, 0.0, 0.0, 1.0
            if fl & 0x0008:
                s = _rd_i16(self.raw, cur) / 16384.0
                m00 = m11 = s
                cur += 2
            elif fl & 0x0040:
                m00 = _rd_i16(self.raw, cur) / 16384.0
                m11 = _rd_i16(self.raw, cur + 2) / 16384.0
                cur += 4
            elif fl & 0x0080:
                m00 = _rd_i16(self.raw, cur) / 16384.0
                m01 = _rd_i16(self.raw, cur + 2) / 16384.0
                m10 = _rd_i16(self.raw, cur + 4) / 16384.0
                m11 = _rd_i16(self.raw, cur + 6) / 16384.0
                cur += 8

            for ring in self.glyph_contours(sub_gid, depth + 1):
                transformed = [
                    (m00 * px + m10 * py + dx, m01 * px + m11 * py + dy, on)
                    for (px, py, on) in ring
                ]
                out.append(transformed)
            if not (fl & 0x0020):
                break
        return out

    def measure(self, text, size, tracking=0.0):
        if not text:
            return 0.0
        scale = size / self.upm
        total = 0.0
        prev_gid = None
        for ch in text:
            gid = self.require_glyph(ch)
            if prev_gid is not None and self.kern:
                total += self.kern.get((prev_gid, gid), 0) * scale
            total += self.advance_units(gid) * scale
            prev_gid = gid
        if len(text) > 1:
            total += tracking * (len(text) - 1)
        return total

    def rasterise_glyph(self, gid, size, sub_x):
        key = (gid, round(size * 2), sub_x)
        cached = self._bitmap_memo.get(key)
        if cached is not None:
            return cached

        scale = (size / self.upm) * SS
        contours = self.glyph_contours(gid)
        if not contours:
            res = (b"", 0, 0, 0, 0)
            self._bitmap_memo[key] = res
            return res

        edges = []
        xmin, ymin, xmax, ymax = 1e9, 1e9, -1e9, -1e9
        sh = self.shear
        for ring in contours:
            pts = [((px + sh * py) * scale, -py * scale, on) for (px, py, on) in ring]
            poly = _flatten_ttf_ring(pts)
            n = len(poly)
            for i in range(n):
                x0, y0 = poly[i]
                x1, y1 = poly[(i + 1) % n]
                if x0 < xmin:
                    xmin = x0
                if x1 < xmin:
                    xmin = x1
                if x0 > xmax:
                    xmax = x0
                if x1 > xmax:
                    xmax = x1
                if y0 < ymin:
                    ymin = y0
                if y1 < ymin:
                    ymin = y1
                if y0 > ymax:
                    ymax = y0
                if y1 > ymax:
                    ymax = y1
                if y0 != y1:
                    edges.append((x0, y0, x1, y1))

        if not edges:
            res = (b"", 0, 0, 0, 0)
            self._bitmap_memo[key] = res
            return res

        gx0 = math.floor((xmin + sub_x) / SS)
        gy0 = math.floor(ymin / SS)
        gx1 = math.ceil((xmax + sub_x) / SS)
        gy1 = math.ceil(ymax / SS)
        bw = max(1, gx1 - gx0)
        bh = max(1, gy1 - gy0)
        sw = bw * SS
        sh_px = bh * SS
        off_x = sub_x - gx0 * SS
        off_y = -gy0 * SS

        shifted = [(x0 + off_x, y0 + off_y, x1 + off_x, y1 + off_y) for (x0, y0, x1, y1) in edges]
        alpha = _raster_nonzero_ss(shifted, bw, bh, sw, sh_px)
        res = (alpha, bw, bh, gx0, gy0)
        self._bitmap_memo[key] = res
        return res


def _flatten_ttf_ring(pts):
    """Expand TrueType quadratic B-spline contour into an explicit polygon."""
    n = len(pts)
    if n == 0:
        return []
    expanded = []
    for i in range(n):
        p_cur = pts[i]
        p_nxt = pts[(i + 1) % n]
        expanded.append(p_cur)
        if (not p_cur[2]) and (not p_nxt[2]):
            expanded.append(((p_cur[0] + p_nxt[0]) * 0.5, (p_cur[1] + p_nxt[1]) * 0.5, True))

    start_idx = 0
    for idx, pt in enumerate(expanded):
        if pt[2]:
            start_idx = idx
            break
    ordered = expanded[start_idx:] + expanded[:start_idx]

    poly = [(ordered[0][0], ordered[0][1])]
    i = 1
    m = len(ordered)
    while i < m:
        x, y, on = ordered[i]
        if on:
            poly.append((x, y))
            i += 1
        else:
            cx, cy = x, y
            ex, ey, _ = ordered[(i + 1) % m]
            sx, sy = poly[-1]
            steps = 6
            for s in range(1, steps + 1):
                t = s / steps
                mt = 1.0 - t
                poly.append((
                    mt * mt * sx + 2.0 * mt * t * cx + t * t * ex,
                    mt * mt * sy + 2.0 * mt * t * cy + t * t * ey,
                ))
            i += 2
    return poly


def _raster_nonzero_ss(edges, bw, bh, sw, sh_px):
    """4x4 supersampled non-zero winding scanline rasteriser -> downsampled 0..255 alpha."""
    scan = [[] for _ in range(sh_px)]
    for (x0, y0, x1, y1) in edges:
        if y0 < y1:
            ya, yb, xa, xb, d = y0, y1, x0, x1, 1
        else:
            ya, yb, xa, xb, d = y1, y0, x1, x0, -1
        r0 = max(0, int(ya))
        r1 = min(sh_px, int(yb) + 1)
        dy = yb - ya
        slope = (xb - xa) / dy
        for ry in range(r0, r1):
            yc = ry + 0.5
            if ya <= yc < yb:
                scan[ry].append((xa + (yc - ya) * slope, d))

    cov = [0] * (bw * bh)
    for ry in range(sh_px):
        row_x = scan[ry]
        if not row_x:
            continue
        row_x.sort()
        wind = 0
        prev_x = 0.0
        out_row_base = (ry // SS) * bw
        for (xc, d) in row_x:
            if wind != 0:
                xa = max(0, int(prev_x + 0.5))
                xb = min(sw, int(xc + 0.5))
                for sx in range(xa, xb):
                    cov[out_row_base + (sx // SS)] += 1
            wind += d
            prev_x = xc

    out = bytearray(bw * bh)
    for i, c in enumerate(cov):
        if c:
            out[i] = (c * 255 + 8) // 16
    return bytes(out)


# ============================================================================
# 3. VECTOR GRAPHICS & SCENE BUFFER (clipped 4x4 AA shapes, gradients, noise)
# ============================================================================

_LIN = tuple(round(255.0 * ((i / 255.0) ** 2.2)) for i in range(256))
_SRGB = tuple(round(255.0 * ((i / 255.0) ** (1.0 / 2.2))) for i in range(256))


def _noise_delta(x, y):
    """Deterministic hash of (x, y) -> integer brightness offset in -3..+3."""
    h = ((x * 374761393) + (y * 668265263)) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    h = h ^ (h >> 16)
    return (h % 7) - 3


def _clamp8(v):
    return 0 if v < 0 else (255 if v > 255 else v)


class Surface:
    """RGB pixel buffer with 4x4 supersampled polygons, gradients, glows, and PNG encoding."""

    def __init__(self, width, height, fill=(255, 255, 255)):
        self.w = width
        self.h = height
        self.buf = bytearray(bytes(fill) * (width * height))

    def blit(self, src, dx, dy):
        sw, sh = src.w, src.h
        buf = self.buf
        sbuf = src.buf
        w = self.w
        for sy in range(sh):
            ty = dy + sy
            if not (0 <= ty < self.h):
                continue
            x0 = max(0, -dx)
            x1 = min(sw, w - dx)
            if x0 >= x1:
                continue
            di = (ty * w + dx + x0) * 3
            si = (sy * sw + x0) * 3
            span = (x1 - x0) * 3
            buf[di:di + span] = sbuf[si:si + span]

    def put_px(self, x, y, col):
        if 0 <= x < self.w and 0 <= y < self.h:
            idx = (y * self.w + x) * 3
            self.buf[idx] = col[0]
            self.buf[idx + 1] = col[1]
            self.buf[idx + 2] = col[2]

    def blend_px(self, x, y, col, alpha):
        if alpha <= 0 or not (0 <= x < self.w and 0 <= y < self.h):
            return
        idx = (y * self.w + x) * 3
        if alpha >= 255:
            self.buf[idx] = col[0]
            self.buf[idx + 1] = col[1]
            self.buf[idx + 2] = col[2]
            return
        inv = 255 - alpha
        b = self.buf
        b[idx] = (col[0] * alpha + b[idx] * inv) // 255
        b[idx + 1] = (col[1] * alpha + b[idx + 1] * inv) // 255
        b[idx + 2] = (col[2] * alpha + b[idx + 2] * inv) // 255

    def fill_rect(self, x, y, rw, rh, col, alpha=255):
        x0 = max(0, int(x))
        y0 = max(0, int(y))
        x1 = min(self.w, int(x + rw))
        y1 = min(self.h, int(y + rh))
        if x0 >= x1 or y0 >= y1:
            return
        if alpha >= 255:
            row_bytes = bytes(col) * (x1 - x0)
            span = len(row_bytes)
            w3 = self.w * 3
            b = self.buf
            for yy in range(y0, y1):
                idx = yy * w3 + x0 * 3
                b[idx:idx + span] = row_bytes
        else:
            for yy in range(y0, y1):
                for xx in range(x0, x1):
                    self.blend_px(xx, yy, col, alpha)

    def stroke_rect(self, x, y, rw, rh, col, thickness=1):
        self.fill_rect(x, y, rw, thickness, col)
        self.fill_rect(x, y + rh - thickness, rw, thickness, col)
        self.fill_rect(x, y, thickness, rh, col)
        self.fill_rect(x + rw - thickness, y, thickness, rh, col)

    def vgrad(self, x, y, rw, rh, c_top, c_bot, noise=False):
        x0 = max(0, int(x))
        y0 = max(0, int(y))
        x1 = min(self.w, int(x + rw))
        y1 = min(self.h, int(y + rh))
        if x0 >= x1 or y0 >= y1:
            return
        denom = max(1.0, float(rh - 1))
        b = self.buf
        w = self.w
        for yy in range(y0, y1):
            t = max(0.0, min(1.0, (yy - y) / denom))
            cr = int(c_top[0] + (c_bot[0] - c_top[0]) * t)
            cg = int(c_top[1] + (c_bot[1] - c_top[1]) * t)
            cb = int(c_top[2] + (c_bot[2] - c_top[2]) * t)
            if not noise:
                row_bytes = bytes((cr, cg, cb)) * (x1 - x0)
                idx = (yy * w + x0) * 3
                b[idx:idx + len(row_bytes)] = row_bytes
            else:
                idx = (yy * w + x0) * 3
                for xx in range(x0, x1):
                    nd = _noise_delta(xx, yy)
                    b[idx] = _clamp8(cr + nd)
                    b[idx + 1] = _clamp8(cg + nd)
                    b[idx + 2] = _clamp8(cb + nd)
                    idx += 3

    def hgrad(self, x, y, rw, rh, c_left, c_right):
        x0 = max(0, int(x))
        y0 = max(0, int(y))
        x1 = min(self.w, int(x + rw))
        y1 = min(self.h, int(y + rh))
        if x0 >= x1 or y0 >= y1:
            return
        denom = max(1.0, float(rw - 1))
        row = bytearray((x1 - x0) * 3)
        for i, xx in enumerate(range(x0, x1)):
            t = max(0.0, min(1.0, (xx - x) / denom))
            row[i * 3] = int(c_left[0] + (c_right[0] - c_left[0]) * t)
            row[i * 3 + 1] = int(c_left[1] + (c_right[1] - c_left[1]) * t)
            row[i * 3 + 2] = int(c_left[2] + (c_right[2] - c_left[2]) * t)
        row_b = bytes(row)
        w3 = self.w * 3
        for yy in range(y0, y1):
            idx = yy * w3 + x0 * 3
            self.buf[idx:idx + len(row_b)] = row_b

    def radial_glow(self, cx, cy, radius, col, max_alpha=220):
        if radius <= 0:
            return
        x0 = max(0, int(cx - radius))
        y0 = max(0, int(cy - radius))
        x1 = min(self.w, int(cx + radius) + 1)
        y1 = min(self.h, int(cy + radius) + 1)
        r2 = float(radius * radius)
        for yy in range(y0, y1):
            dy2 = (yy - cy) * (yy - cy)
            for xx in range(x0, x1):
                d2 = (xx - cx) * (xx - cx) + dy2
                if d2 < r2:
                    q = 1.0 - math.sqrt(d2 / r2)
                    a = int(max_alpha * (q * q))
                    if a > 0:
                        self.blend_px(xx, yy, col, a)

    def soft_shadow(self, cx, cy, rx, ry, max_alpha=95):
        if rx <= 0 or ry <= 0:
            return
        x0 = max(0, int(cx - rx))
        y0 = max(0, int(cy - ry))
        x1 = min(self.w, int(cx + rx) + 1)
        y1 = min(self.h, int(cy + ry) + 1)
        for yy in range(y0, y1):
            ny = (yy - cy) / float(ry)
            ny2 = ny * ny
            for xx in range(x0, x1):
                nx = (xx - cx) / float(rx)
                d2 = nx * nx + ny2
                if d2 < 1.0:
                    a = int(max_alpha * ((1.0 - d2) ** 1.5))
                    if a > 0:
                        self.blend_px(xx, yy, (10, 14, 24), a)

    def aa_poly(self, pts, col, alpha=255, noise=False):
        """4x4 supersampled anti-aliased polygon fill (non-zero winding)."""
        if len(pts) < 3:
            return
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        gx0 = max(0, int(math.floor(min(xs))))
        gy0 = max(0, int(math.floor(min(ys))))
        gx1 = min(self.w, int(math.ceil(max(xs))) + 1)
        gy1 = min(self.h, int(math.ceil(max(ys))) + 1)
        bw = gx1 - gx0
        bh = gy1 - gy0
        if bw <= 0 or bh <= 0:
            return

        edges = []
        n = len(pts)
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            if y0 != y1:
                edges.append((
                    (x0 - gx0) * SS, (y0 - gy0) * SS,
                    (x1 - gx0) * SS, (y1 - gy0) * SS,
                ))
        if not edges:
            return

        mask = _raster_nonzero_ss(edges, bw, bh, bw * SS, bh * SS)
        for my in range(bh):
            row_off = my * bw
            yy = gy0 + my
            for mx in range(bw):
                m = mask[row_off + mx]
                if m:
                    eff = (m * alpha) // 255
                    if noise:
                        nd = _noise_delta(gx0 + mx, yy)
                        ncol = (_clamp8(col[0] + nd), _clamp8(col[1] + nd), _clamp8(col[2] + nd))
                        self.blend_px(gx0 + mx, yy, ncol, eff)
                    else:
                        self.blend_px(gx0 + mx, yy, col, eff)

    def aa_ellipse(self, cx, cy, rx, ry, col, alpha=255, steps=36):
        pts = [
            (cx + rx * math.cos(2.0 * math.pi * i / steps),
             cy + ry * math.sin(2.0 * math.pi * i / steps))
            for i in range(steps)
        ]
        self.aa_poly(pts, col, alpha)

    def aa_circle(self, cx, cy, r, col, alpha=255):
        steps = max(20, int(r * 3.5))
        self.aa_ellipse(cx, cy, r, r, col, alpha, steps=steps)

    def aa_round_rect(self, x, y, rw, rh, r, col, alpha=255):
        r = max(0.0, min(float(r), rw * 0.5, rh * 0.5))
        if r <= 0.5:
            self.fill_rect(x, y, rw, rh, col, alpha)
            return
        pts = []
        corners = [
            (x + rw - r, y + r, -math.pi * 0.5, 0.0),
            (x + rw - r, y + rh - r, 0.0, math.pi * 0.5),
            (x + r, y + rh - r, math.pi * 0.5, math.pi),
            (x + r, y + r, math.pi, math.pi * 1.5),
        ]
        for ccx, ccy, a0, a1 in corners:
            for s in range(7):
                ang = a0 + (a1 - a0) * (s / 6.0)
                pts.append((ccx + r * math.cos(ang), ccy + r * math.sin(ang)))
        self.aa_poly(pts, col, alpha)

    def aa_line(self, x0, y0, x1, y1, width, col, alpha=255):
        dx = x1 - x0
        dy = y1 - y0
        length = math.hypot(dx, dy)
        if length < 1e-4:
            self.aa_circle(x0, y0, width * 0.5, col, alpha)
            return
        nx = -dy / length * (width * 0.5)
        ny = dx / length * (width * 0.5)
        self.aa_poly([
            (x0 + nx, y0 + ny),
            (x1 + nx, y1 + ny),
            (x1 - nx, y1 - ny),
            (x0 - nx, y0 - ny),
        ], col, alpha)

    def aa_polyline(self, pts, width, col, alpha=255, closed=False):
        n = len(pts)
        limit = n if closed else (n - 1)
        for i in range(limit):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            self.aa_line(x0, y0, x1, y1, width, col, alpha)
            if width >= 2.0:
                self.aa_circle(x0, y0, width * 0.45, col, alpha)

    def bezier_quad(self, p0, p1, p2, steps=16):
        out = []
        for i in range(steps + 1):
            t = i / steps
            mt = 1.0 - t
            out.append((
                mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
                mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1],
            ))
        return out

    def encode_png(self):
        """Deterministic PNG RGB encoder using zlib level 9 and Sub filter (1)."""
        raw = bytearray()
        stride = self.w * 3
        b = self.buf
        for yy in range(self.h):
            row = b[yy * stride:(yy + 1) * stride]
            # PNG filter type 1 (Sub): deterministic and compresses crisp UI + gradients well.
            raw.append(1)
            raw.append(row[0])
            raw.append(row[1])
            raw.append(row[2])
            for i in range(3, stride):
                raw.append((row[i] - row[i - 3]) & 0xFF)

        compressed = zlib.compress(bytes(raw), 9)

        def make_chunk(tag, payload):
            crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
            return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

        ihdr = struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        return (
            b"\x89PNG\r\n\x1a\n"
            + make_chunk(b"IHDR", ihdr)
            + make_chunk(b"IDAT", compressed)
            + make_chunk(b"IEND", b"")
        )


# ============================================================================
# 4. TEXT ENGINE WITH STRICT FIT(), CONTRAST & OVERLAP VERIFICATION
# ============================================================================

def _rel_lum(rgb):
    vals = []
    for c in rgb:
        s = c / 255.0
        vals.append(s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def contrast_ratio(c1, c2):
    l1, l2 = _rel_lum(c1), _rel_lum(c2)
    hi, lo = (l1, l2) if l1 >= l2 else (l2, l1)
    return (hi + 0.05) / (lo + 0.05)


class Typesetter:
    """Manages text fitting, rendering, minimum-size rules, and global bbox collision checks."""

    def __init__(self, surface):
        self.surf = surface
        self.boxes = []

    def fit(self, text, font, size, max_w, max_lines, min_size, tracking=0.0):
        """Wrap on spaces; shrink by 0.5px down to min_size (>=9px); raise if still over."""
        if size < 9.0 or min_size < 9.0:
            raise ValueError(f"Font size below 9px minimum: size={size}, min_size={min_size}")
        for ch in text:
            font.require_glyph(ch)

        words = text.split(" ")
        cur = float(size)
        while cur >= min_size - 1e-6:
            lines = []
            valid = True
            line = ""
            for w in words:
                if font.measure(w, cur, tracking) > max_w + 0.01:
                    valid = False
                    break
                cand = w if not line else (line + " " + w)
                if font.measure(cand, cur, tracking) <= max_w + 0.01:
                    line = cand
                else:
                    lines.append(line)
                    line = w
                    if len(lines) >= max_lines:
                        valid = False
                        break
            if valid and line:
                lines.append(line)
            if valid and len(lines) <= max_lines:
                return cur, lines
            cur = round((cur - 0.5) * 10.0) / 10.0

        raise ValueError(
            f"Text failed to fit: {text!r} in max_w={max_w}, max_lines={max_lines}, min_size={min_size}"
        )

    def draw_line(self, font, size, x, baseline_y, text, col, tracking=0.0,
                  label="", card_bounds=None, record_box=True):
        if size < 9.0 - 1e-6:
            raise ValueError(f"Refusing to draw text <9px ({size}px): {text!r}")
        if not text:
            return float(x)

        base_y = int(round(baseline_y))
        pen_x = float(x)
        scale = size / font.upm
        prev_gid = None
        b = self.surf.buf
        sw, sh = self.surf.w, self.surf.h

        n = len(text)
        for idx, ch in enumerate(text):
            gid = font.require_glyph(ch)
            if prev_gid is not None and font.kern:
                pen_x += font.kern.get((prev_gid, gid), 0) * scale
            ix = math.floor(pen_x)
            sub_x = int(round((pen_x - ix) * SS))
            if sub_x == SS:
                ix += 1
                sub_x = 0
            alpha_map, bw, bh, gx0, gy0 = font.rasterise_glyph(gid, size, sub_x)
            if bw and bh:
                px0 = ix + gx0
                py0 = base_y + gy0
                cr_l, cg_l, cb_l = _LIN[col[0]], _LIN[col[1]], _LIN[col[2]]
                for my in range(bh):
                    ty = py0 + my
                    if not (0 <= ty < sh):
                        continue
                    row_m = my * bw
                    row_b = ty * sw
                    for mx in range(bw):
                        a = alpha_map[row_m + mx]
                        if not a:
                            continue
                        tx = px0 + mx
                        if not (0 <= tx < sw):
                            continue
                        bi = (row_b + tx) * 3
                        if a >= 255:
                            b[bi] = col[0]
                            b[bi + 1] = col[1]
                            b[bi + 2] = col[2]
                        else:
                            inv = 255 - a
                            b[bi] = _SRGB[(_LIN[b[bi]] * inv + cr_l * a) // 255]
                            b[bi + 1] = _SRGB[(_LIN[b[bi + 1]] * inv + cg_l * a) // 255]
                            b[bi + 2] = _SRGB[(_LIN[b[bi + 2]] * inv + cb_l * a) // 255]

            pen_x += font.advance_units(gid) * scale
            if idx < n - 1:
                pen_x += tracking
            prev_gid = gid

        width = pen_x - float(x)
        bx0 = float(x)
        by0 = base_y - 0.76 * size
        bx1 = float(x) + width
        by1 = base_y + 0.19 * size

        if card_bounds is not None:
            cx0, cy0, cx1, cy1 = card_bounds
            if bx0 < cx0 - 0.5 or bx1 > cx1 + 1.0 or by0 < cy0 - 0.5 or by1 > cy1 + 0.8:
                raise AssertionError(
                    f"Text {text!r} ({label}) bbox {(bx0, by0, bx1, by1)} crosses card {card_bounds}"
                )

        if record_box:
            self.boxes.append((bx0, by0, bx1, by1, label or text[:28]))
        return pen_x

    def draw_fitted_block(self, text, font, size, min_size, x, baseline_y, max_w, max_lines,
                          col, leading=None, tracking=0.0, align="left", label="", card_bounds=None):
        used_sz, lines = self.fit(text, font, size, max_w, max_lines, min_size, tracking=tracking)
        min_pitch = 1.15 * used_sz
        pitch = max(min_pitch, leading if leading is not None else min_pitch)
        cur_y = float(baseline_y)
        for i, ln in enumerate(lines):
            lw = font.measure(ln, used_sz, tracking)
            if align == "center":
                lx = x + (max_w - lw) * 0.5
            elif align == "right":
                lx = x + max_w - lw
            else:
                lx = x
            self.draw_line(
                font, used_sz, lx, cur_y, ln, col,
                tracking=tracking, label=f"{label}[{i}]", card_bounds=card_bounds
            )
            cur_y += pitch
        return used_sz, len(lines), pitch

    def assert_no_overlaps(self):
        n = len(self.boxes)
        for i in range(n):
            ax0, ay0, ax1, ay1, alab = self.boxes[i]
            if ax0 < 0 or ay0 < 0 or ax1 > W + 0.5 or ay1 > H + 0.5:
                raise AssertionError(f"Text box out of canvas bounds: {alab} {(ax0, ay0, ax1, ay1)}")
            for j in range(i + 1, n):
                bx0, by0, bx1, by1, blab = self.boxes[j]
                # Allow sub-pixel 0.6px touch tolerance only; any real overlap fails.
                if (ax0 + 0.6 < bx1 and ax1 - 0.6 > bx0 and
                        ay0 + 0.6 < by1 and ay1 - 0.6 > by0):
                    raise AssertionError(
                        f"Overlapping text boxes: {alab!r} {(round(ax0,1), round(ay0,1), round(ax1,1), round(ay1,1))} "
                        f"vs {blab!r} {(round(bx0,1), round(by0,1), round(bx1,1), round(by1,1))}"
                    )


# ============================================================================
# 5. VECTOR SCENES (13 drawn illustrations, strictly clipped to scene rect)
# ============================================================================

def scene_lead_1_gaza(sw, sh):
    """Lead 1: Gaza City night strike — dark starry sky, concrete blocks, broken roof, glow & smoke."""
    s = Surface(sw, sh, hx("#0B1430"))
    s.vgrad(0, 0, sw, 82, hx("#0B1430"), hx("#3A2347"), noise=True)
    s.fill_rect(0, 82, sw, sh - 82, hx("#121524"))

    stars = [
        (14, 11), (29, 24), (43, 8), (58, 19), (74, 12), (91, 27), (104, 9),
        (118, 21), (133, 14), (149, 7), (163, 18), (177, 10), (194, 25),
        (209, 13), (226, 20), (239, 9), (21, 34), (52, 31), (83, 36),
        (112, 30), (141, 28), (171, 33), (202, 35), (231, 29), (66, 15),
    ]
    for sx, sy in stars:
        s.blend_px(sx, sy, (235, 240, 255), 210)

    # Radial glow behind/around strike point (x=150, y=48)
    s.radial_glow(150, 48, 52, hx("#FF8A3D"), 215)
    s.radial_glow(150, 48, 24, hx("#FFD07B"), 235)

    # Back row concrete blocks (#2A2F45, heights 30-50px above y=88)
    back_blocks = [
        (4, 48, 28, 42), (35, 42, 32, 48), (70, 52, 26, 38),
        (99, 40, 30, 50), (132, 50, 25, 40), (162, 44, 30, 46),
        (195, 49, 26, 41), (223, 55, 22, 35),
    ]
    for bx, by, bw, bh in back_blocks:
        s.fill_rect(bx, by, bw, bh, hx("#2A2F45"))
        s.fill_rect(bx + 4, by - 3, 7, 3, hx("#23283C"))

    # Front row concrete blocks (#1C2033, heights 40-70px)
    front_blocks = [
        (0, 46, 26, 46),
        (28, 34, 34, 58),
        (65, 48, 28, 44),
        (96, 28, 34, 64),
        # Struck building at x=133..168 drawn with jagged broken roof polygon below
        (171, 36, 34, 56),
        (208, 44, 38, 48),
    ]
    for bx, by, bw, bh in front_blocks:
        s.fill_rect(bx, by, bw, bh, hx("#1C2033"))

    # Rim light on edges facing x=150 glow
    s.fill_rect(128, 28, 2, 62, hx("#E8823E"), alpha=165)
    s.fill_rect(171, 36, 2, 54, hx("#E8823E"), alpha=165)
    s.fill_rect(91, 48, 1, 42, hx("#E8823E"), alpha=90)

    # Struck front building at x=133..168 with jagged broken roof outline
    struck_poly = [
        (133, 92), (133, 43), (139, 43), (143, 51), (147, 46),
        (151, 55), (156, 47), (161, 52), (164, 42), (168, 42), (168, 92),
    ]
    s.aa_poly(struck_poly, hx("#1C2033"))
    s.aa_polyline([
        (139, 43), (143, 51), (147, 46), (151, 55), (156, 47), (161, 52), (164, 42)
    ], 1.6, hx("#FF9A4A"), alpha=220)
    s.radial_glow(151, 50, 14, hx("#FFB35C"), 225)

    # Dim warm windows (#C9A24A at 60% alpha, 2x3px)
    win_col = hx("#C9A24A")
    windows = [
        (34, 42), (42, 42), (34, 52), (50, 58), (38, 66),
        (72, 56), (80, 64),
        (103, 36), (112, 36), (103, 48), (118, 54), (108, 64),
        (179, 46), (190, 46), (184, 58), (193, 68),
        (216, 54), (228, 54), (222, 66),
    ]
    for wx, wy in windows:
        s.fill_rect(wx, wy, 2, 3, win_col, alpha=153)

    # Smoke plume: 8 overlapping grey circles rising and drifting right
    smoke = [
        (151, 45, 8, hx("#5B5B66"), 155),
        (156, 38, 10, hx("#63636E"), 150),
        (163, 31, 11, hx("#6C6C78"), 142),
        (171, 25, 12, hx("#747480"), 132),
        (180, 19, 13, hx("#7C7C88"), 118),
        (190, 14, 13, hx("#83838F"), 102),
        (201, 10, 12, hx("#8A8A95"), 82),
        (212, 7, 10, hx("#8A8A95"), 60),
    ]
    for cx, cy, r, sc, sa in smoke:
        s.aa_circle(cx, cy, r, sc, alpha=sa)

    # Dark ground strip with faint orange reflection
    s.fill_rect(0, 89, sw, sh - 89, hx("#101320"))
    s.radial_glow(150, 92, 38, hx("#FF8A3D"), 75)
    return s


def scene_lead_2_kaniv(sw, sh):
    """Lead 2: Kaniv hydro plant on the Dnipro — dawn sky, dam in perspective, sluices, missiles."""
    s = Surface(sw, sh, hx("#5C7FA3"))
    s.vgrad(0, 0, sw, 48, hx("#5C7FA3"), hx("#E9C9A0"), noise=True)

    # Distant Kyiv skyline on far left horizon (#7B8BA0)
    kyiv = [
        (10, 41, 5, 7), (17, 38, 6, 10), (25, 42, 5, 6),
        (32, 35, 3, 13), (36, 40, 7, 8), (45, 39, 5, 9), (52, 43, 6, 5),
    ]
    for kx, ky, kw, kh in kyiv:
        s.fill_rect(kx, ky, kw, kh, hx("#7B8BA0"), alpha=190)
    s.aa_line(33.5, 31, 33.5, 36, 1.0, hx("#7B8BA0"), alpha=190)

    # Far wooded riverbank
    s.aa_poly([(58, 48), (95, 44), (155, 45), (246, 46), (246, 49), (58, 49)], hx("#6D7D75"))

    # Dnipro river gradient + pale dawn reflection band
    s.vgrad(0, 48, sw, sh - 48, hx("#2E5E86"), hx("#1E3F5E"), noise=True)
    s.aa_poly([(95, 49), (140, 49), (195, 96), (120, 96)], hx("#E9C9A0"), alpha=48)

    # Powerhouse block at left end of dam with roof shadow
    s.aa_poly([(0, 34), (44, 36), (44, 65), (0, 68)], hx("#C4C3BB"))
    s.aa_poly([(0, 31), (46, 33), (44, 37), (0, 35)], hx("#7F807A"))
    s.aa_poly([(0, 35), (44, 37), (44, 40), (0, 38)], hx("#595A55"), alpha=160)
    for wx in range(6, 40, 7):
        s.fill_rect(wx, 42, 4, 12, hx("#4A5563"))

    # Long concrete dam wall in perspective from x=44 (y 38..64) to x=216 (y 45..56)
    s.aa_poly([(44, 38), (216, 45), (216, 56), (44, 64)], hx("#B8B8B0"))
    # Darker top lip / roadway
    s.aa_poly([(44, 36), (216, 43.5), (216, 45.5), (44, 38.5)], hx("#7A7B75"))
    # Right earth embankment
    s.aa_poly([(214, 45), (246, 45), (246, 56), (214, 56)], hx("#5B6B57"))

    # 8 sluice gates narrowing in perspective + white foam ellipses below
    gate_t = [0.07, 0.19, 0.30, 0.41, 0.51, 0.61, 0.70, 0.79]
    for idx, t in enumerate(gate_t):
        gx = 44 + t * (216 - 44)
        gw = max(2.2, 7.5 * (1.0 - 0.52 * t))
        gy_top = 41.0 + t * 5.2
        gy_bot = 63.0 - t * 7.2
        s.aa_poly([
            (gx, gy_top), (gx + gw, gy_top + 0.2),
            (gx + gw, gy_bot - 0.2), (gx, gy_bot),
        ], hx("#3C4652"))
        # White water spillway & churning foam at gate base
        s.aa_poly([
            (gx + 0.5, gy_bot - 3), (gx + gw - 0.5, gy_bot - 3),
            (gx + gw + 1.5, gy_bot + 3), (gx - 1.5, gy_bot + 3),
        ], (230, 240, 248), alpha=185)
        s.aa_ellipse(gx + gw * 0.5, gy_bot + 2.5, gw * 0.95 + (idx % 2), 2.4, WHITE, alpha=220)

    # 10 short pale ripple lines on river
    ripples = [
        (16, 76, 18), (48, 72, 22), (82, 80, 20), (118, 74, 24), (156, 83, 19),
        (26, 88, 25), (70, 91, 17), (108, 86, 23), (148, 92, 21), (192, 79, 22),
    ]
    for rx, ry, rw in ripples:
        s.aa_line(rx, ry, rx + rw, ry, 1.2, hx("#B9D6EC"), alpha=155)

    # Impact flash + grey smoke puff at right end of dam (x=192, y=47)
    s.radial_glow(192, 47, 22, hx("#FF8C2B"), 235)
    s.aa_circle(192, 47, 5.5, hx("#FFF0A6"), alpha=245)
    for scx, scy, sr, sa in [(194, 40, 7, 165), (200, 34, 8.5, 145), (207, 28, 9.5, 115), (187, 36, 6, 130)]:
        s.aa_circle(scx, scy, sr, hx("#6D727A"), alpha=sa)

    # Two missile trails from upper right curving down-left with orange heads
    trail1 = s.bezier_quad((232, 7), (212, 20), (193, 45), steps=18)
    trail2 = s.bezier_quad((242, 16), (204, 24), (160, 41), steps=18)
    for trail in (trail1, trail2):
        m = len(trail)
        for i in range(m - 1):
            a = int(45 + 190 * (i / (m - 1)))
            s.aa_line(trail[i][0], trail[i][1], trail[i + 1][0], trail[i + 1][1], 1.9, WHITE, alpha=a)
        hx_end, hy_end = trail[-1]
        s.aa_circle(hx_end, hy_end, 2.4, hx("#FF7B24"), alpha=250)
        s.aa_circle(hx_end, hy_end, 1.2, hx("#FFF2B2"), alpha=255)

    return s


def scene_lead_3_fujian(sw, sh):
    """Lead 3: Jikeng tunnel fire, Fujian — green hill, concrete arch, interior fire, smoke, bus & fire engine."""
    s = Surface(sw, sh, hx("#9FB2C2"))
    # Hazy grey-blue sky
    s.vgrad(0, 0, sw, 32, hx("#8FA4B5"), hx("#C2CDD6"), noise=True)

    # Green-grey hillside
    s.vgrad(0, 7, sw, 62, hx("#6E8B5E"), hx("#3F5A3A"), noise=True)
    # Re-paint sky above hill contour
    sky_mask = [(0, 0), (246, 0), (246, 25), (208, 16), (154, 8), (98, 7), (42, 13), (0, 22)]
    s.aa_poly(sky_mask, hx("#A8B9C7"))

    # Darker tree blobs on hillside
    trees = [
        (18, 34, 14, 9), (38, 26, 16, 10), (58, 21, 15, 9), (26, 48, 18, 10),
        (188, 24, 15, 9), (210, 32, 17, 10), (228, 44, 16, 11), (196, 46, 15, 9),
    ]
    for tx, ty, trx, try_ in trees:
        s.aa_ellipse(tx, ty, trx, try_, hx("#2F472B"), alpha=185)

    # Foreground 4-lane expressway in perspective
    s.vgrad(0, 66, sw, sh - 66, hx("#53575E"), hx("#383B42"), noise=True)
    s.aa_poly([(0, 66), (72, 66), (16, 96), (0, 96)], hx("#495944"))
    s.aa_poly([(174, 66), (246, 66), (246, 96), (230, 96)], hx("#495944"))
    # Guardrails
    s.aa_line(70, 66, 14, 96, 2.0, hx("#CBD2D9"))
    s.aa_line(176, 66, 232, 96, 2.0, hx("#CBD2D9"))

    # Tunnel portal concrete wing walls + semi-ellipse arch (110 wide x 62 tall around cx=123, base=67)
    cx, base_y = 123.0, 67.0
    arch_outer = []
    for i in range(33):
        ang = math.pi * (1.0 - i / 32.0)
        arch_outer.append((cx + 56.0 * math.cos(ang), base_y - 60.0 * math.sin(ang)))
    s.aa_poly([(58, 67), (67, 40)] + arch_outer + [(179, 40), (188, 67)], hx("#C9C3B5"))
    # Darker inner concrete rim
    arch_rim = [(cx + 46.0 * math.cos(math.pi * (1.0 - i / 30.0)),
                 base_y - 50.0 * math.sin(math.pi * (1.0 - i / 30.0))) for i in range(31)]
    s.aa_poly(arch_rim, hx("#787368"))
    # Tunnel interior (#141414)
    arch_in = [(cx + 42.0 * math.cos(math.pi * (1.0 - i / 30.0)),
                base_y - 46.0 * math.sin(math.pi * (1.0 - i / 30.0))) for i in range(31)]
    s.aa_poly(arch_in, hx("#141414"))

    # Interior fire glow deep inside tunnel + converging lane lines + semi-trailer silhouette
    s.radial_glow(123, 52, 34, hx("#FF6A14"), 235)
    s.radial_glow(123, 53, 18, hx("#FFD45A"), 245)
    s.aa_line(92, 67, 117, 56, 1.2, hx("#E8C896"), alpha=165)
    s.aa_line(154, 67, 129, 56, 1.2, hx("#E8C896"), alpha=165)
    s.aa_line(123, 67, 123, 57, 1.0, hx("#FFE0A3"), alpha=170)
    # Burning semi-trailer rear silhouette inside tunnel glow
    s.fill_rect(116, 43, 13, 14, hx("#1B1918"))
    s.stroke_rect(116, 43, 13, 14, hx("#FF9E3D"), thickness=1)
    s.fill_rect(117, 57, 3, 3, hx("#111111"))
    s.fill_rect(125, 57, 3, 3, hx("#111111"))

    # Thick black-grey smoke pouring from top of portal and rolling up hill
    plume = [
        (123, 24, 11, hx("#222326"), 205),
        (117, 19, 13, hx("#2B2C30"), 195),
        (130, 17, 14, hx("#32343A"), 190),
        (122, 11, 16, hx("#3B3D44"), 182),
        (138, 10, 15, hx("#454850"), 172),
        (107, 12, 13, hx("#3E4047"), 168),
        (152, 7, 14, hx("#50535C"), 148),
    ]
    for px, py, pr, pcol, pa in plume:
        s.aa_circle(px, py, pr, pcol, alpha=pa)

    # 4-lane road markings in perspective
    s.aa_line(123, 67, 123, 96, 1.5, hx("#E6C84F"), alpha=220)
    for k in range(3):
        t0 = k * 0.34
        t1 = t0 + 0.19
        # Left lane divider
        s.aa_line(98 - t0 * 36, 68 + t0 * 27, 98 - t1 * 36, 68 + t1 * 27, 1.4, WHITE, alpha=210)
        # Right lane divider
        s.aa_line(148 + t0 * 36, 68 + t0 * 27, 148 + t1 * 36, 68 + t1 * 27, 1.4, WHITE, alpha=210)

    # Stopped bus rear at left (blue body, rear window, tail-lights, drop shadow)
    s.soft_shadow(56, 89, 22, 5, max_alpha=120)
    s.aa_round_rect(38, 60, 34, 27, 3, hx("#24598F"))
    s.fill_rect(41, 63, 28, 10, hx("#182636"))
    s.fill_rect(39, 76, 32, 3, hx("#DCE6F2"))
    s.fill_rect(40, 80, 5, 4, hx("#EF3B2D"))
    s.fill_rect(65, 80, 5, 4, hx("#EF3B2D"))
    s.fill_rect(41, 86, 6, 4, hx("#181A1F"))
    s.fill_rect(63, 86, 6, 4, hx("#181A1F"))

    # Red-and-white fire engine parked at right with ladder lines & blue light dot
    s.soft_shadow(189, 90, 29, 5, max_alpha=125)
    s.aa_poly([(162, 64), (214, 62), (218, 86), (160, 87)], hx("#C62828"))
    s.aa_poly([(161, 74), (216, 73), (217, 78), (161, 79)], hx("#F5F5F5"))
    s.aa_poly([(164, 66), (176, 66), (176, 73), (163, 73)], hx("#1D2B3A"))
    # Roof ladder rails & rungs
    s.aa_line(168, 60, 211, 59, 1.5, hx("#D8DEE6"))
    s.aa_line(168, 63, 211, 62, 1.5, hx("#D8DEE6"))
    for rx in range(172, 210, 6):
        s.aa_line(rx, 59.5, rx, 62.5, 1.0, hx("#D8DEE6"))
    # Wheels
    s.aa_circle(171, 87, 4.5, hx("#17191E"))
    s.aa_circle(204, 86, 4.5, hx("#17191E"))
    # Blue strobe light + glow
    s.radial_glow(169, 59, 9, hx("#29B6F6"), 195)
    s.aa_circle(169, 59, 2.3, hx("#81D4FA"))

    return s


def scene_small_4_rekodiq(sw, sh):
    """Card 4: Brown desert hills, mine headframe & conveyor, stopped haul truck, dusk sky."""
    s = Surface(sw, sh, hx("#6B4E71"))
    s.vgrad(0, 0, sw, 32, hx("#4B3F66"), hx("#D98B55"), noise=True)
    # Balochistan desert hills
    s.aa_poly([(0, 32), (34, 21), (78, 27), (126, 18), (168, 25), (194, 20), (194, 50), (0, 50)],
              hx("#8F5D38"), noise=True)
    s.aa_poly([(0, 38), (52, 29), (110, 35), (162, 28), (194, 33), (194, 50), (0, 50)],
              hx("#6E4526"), noise=True)
    s.fill_rect(0, 41, sw, 9, hx("#4F321C"))

    # Mine headframe & conveyor at x=76..138
    s.aa_line(86, 42, 92, 14, 2.0, hx("#262930"))
    s.aa_line(104, 42, 96, 14, 2.0, hx("#262930"))
    s.aa_line(108, 42, 96, 16, 1.6, hx("#262930"))
    s.aa_line(88, 28, 101, 28, 1.4, hx("#262930"))
    s.aa_circle(94, 13, 3.8, hx("#353942"))
    # Inclined conveyor + processing shed
    s.aa_line(96, 20, 142, 35, 2.6, hx("#3B3F48"))
    s.fill_rect(138, 33, 22, 10, hx("#7D7870"))

    # Stopped yellow mining haul truck with shadow
    s.soft_shadow(50, 46, 15, 3, max_alpha=110)
    s.aa_poly([(35, 34), (58, 32), (61, 40), (37, 40)], hx("#D99B26"))
    s.fill_rect(56, 35, 7, 6, hx("#C98A1E"))
    s.aa_circle(42, 43, 4.2, hx("#1D1E22"))
    s.aa_circle(57, 43, 4.2, hx("#1D1E22"))
    return s


def scene_small_5_hormuz(sw, sh):
    """Card 5: Dusk sea, 4 tanker silhouettes, flames/smoke on two, falling F-16 with smoke trail."""
    s = Surface(sw, sh, hx("#2B3D63"))
    s.vgrad(0, 0, sw, 28, hx("#243457"), hx("#C96B4B"), noise=True)
    s.vgrad(0, 28, sw, sh - 28, hx("#1B3352"), hx("#0E1D31"), noise=True)

    # Tanker silhouettes along horizon/mid-sea
    tankers = [
        (18, 27, 26, True),
        (56, 25, 22, False),
        (88, 28, 30, True),
        (130, 26, 20, False),
    ]
    for tx, ty, tw, burning in tankers:
        s.aa_poly([(tx, ty), (tx + tw, ty), (tx + tw - 2, ty + 4), (tx + 2, ty + 4)], hx("#141B29"))
        s.fill_rect(tx + tw - 6, ty - 4, 4, 4, hx("#141B29"))
        if burning:
            cx = tx + tw * 0.45
            s.radial_glow(cx, ty - 2, 13, hx("#FF7724"), 215)
            s.radial_glow(cx, ty + 8, 10, hx("#FF7724"), 95)
            s.aa_poly([(cx - 4, ty), (cx - 1, ty - 7), (cx + 2, ty - 3), (cx + 4, ty - 8), (cx + 5, ty)],
                      hx("#FFB636"))
            for k in range(4):
                s.aa_circle(cx + k * 3, ty - 8 - k * 4, 4.2 + k * 0.8, hx("#434650"), alpha=155 - k * 22)

    # Falling F-16 jet silhouette + curved smoke trail on right
    trail = s.bezier_quad((142, 6), (158, 12), (171, 24), steps=14)
    for i in range(len(trail) - 1):
        s.aa_line(trail[i][0], trail[i][1], trail[i + 1][0], trail[i + 1][1], 2.2, hx("#CFD6DE"), alpha=70 + i * 10)
    # Steeply banked jet silhouette at (173, 26)
    jet = [(178, 31), (171, 22), (165, 25), (170, 26), (168, 30), (173, 28)]
    s.aa_poly(jet, hx("#101522"))
    s.aa_circle(171, 24, 2.0, hx("#FF882E"))
    return s


def scene_small_6_knesset_clock(sw, sh):
    """Card 6: Stone Knesset-style colonnade with a large clock at 11:55."""
    s = Surface(sw, sh, hx("#1E2942"))
    s.vgrad(0, 0, sw, sh, hx("#1B2640"), hx("#324260"), noise=True)

    # Stone colonnade on left/centre
    s.fill_rect(12, 12, 114, 5, hx("#DFC9A6"))
    s.fill_rect(10, 17, 118, 3, hx("#B69E7B"))
    s.fill_rect(14, 20, 110, 26, hx("#4A3F37"))
    for cx in range(16, 122, 15):
        s.fill_rect(cx, 20, 7, 26, hx("#E5D2B2"))
        s.fill_rect(cx + 5, 20, 2, 26, hx("#B8A17E"))
        # Warm light between columns
        if cx + 10 < 120:
            s.fill_rect(cx + 8, 24, 5, 20, hx("#E9B44C"), alpha=120)
    s.fill_rect(8, 45, 122, 5, hx("#CBB492"))

    # Large clock at 11:55 (centred at x=148, y=28, r=16)
    ccx, ccy, cr = 146, 28, 16.5
    s.soft_shadow(ccx + 1, ccy + 2, cr + 1, cr + 1, max_alpha=105)
    s.aa_circle(ccx, ccy, cr + 2.2, hx("#C99B3B"))
    s.aa_circle(ccx, ccy, cr, hx("#FFFDF7"))
    for hr in range(12):
        ang = hr * math.pi / 6.0 - math.pi * 0.5
        r_in = cr - (3.5 if hr % 3 == 0 else 2.2)
        s.aa_line(ccx + r_in * math.cos(ang), ccy + r_in * math.sin(ang),
                  ccx + (cr - 1.0) * math.cos(ang), ccy + (cr - 1.0) * math.sin(ang),
                  1.5 if hr % 3 == 0 else 1.0, INK)
    # 11:55 -> hour hand nearly at 12 (-92.5 deg), minute hand at 11 (-120 deg)
    ang_h = math.radians(-93.0)
    ang_m = math.radians(-120.0)
    s.aa_line(ccx, ccy, ccx + 9.0 * math.cos(ang_h), ccy + 9.0 * math.sin(ang_h), 2.2, INK)
    s.aa_line(ccx, ccy, ccx + 12.8 * math.cos(ang_m), ccy + 12.8 * math.sin(ang_m), 1.6, RED)
    s.aa_circle(ccx, ccy, 2.0, INK)
    return s


def scene_small_7_capitol(sw, sh):
    """Card 7: US Capitol dome at blue hour with a podium in front."""
    s = Surface(sw, sh, hx("#182C57"))
    s.vgrad(0, 0, sw, sh, hx("#132347"), hx("#3A6299"), noise=True)
    s.radial_glow(97, 34, 46, hx("#F3D58D"), 90)

    # Capitol wings + tiered dome
    s.fill_rect(34, 37, 126, 13, hx("#DDD8CC"))
    for wx in range(40, 156, 8):
        s.fill_rect(wx, 40, 3, 7, hx("#5A687D"))
    s.fill_rect(68, 29, 58, 9, hx("#EAE5DA"))
    for cx in range(72, 124, 5):
        s.fill_rect(cx, 30, 2, 7, hx("#9E9A90"))
    s.fill_rect(76, 23, 42, 6, hx("#F2EFE7"))
    # Dome hemisphere
    dome = [(97 + 20 * math.cos(math.pi * (1.0 - i / 24.0)),
             23 - 15 * math.sin(math.pi * (1.0 - i / 24.0))) for i in range(25)]
    s.aa_poly(dome, hx("#F7F5EE"))
    # Lantern spire
    s.fill_rect(95, 5, 4, 4, hx("#F7F5EE"))
    s.aa_line(97, 2, 97, 6, 1.4, hx("#F7F5EE"))

    # Foreground dark wood podium + microphones
    s.aa_poly([(81, 36), (113, 36), (110, 50), (84, 50)], hx("#4A2E1B"))
    s.fill_rect(79, 35, 36, 3, hx("#694329"))
    s.aa_circle(97, 43, 4.0, hx("#1E3A8A"))
    s.aa_line(92, 35, 90, 30, 1.2, hx("#C8CFD8"))
    s.aa_line(102, 35, 104, 30, 1.2, hx("#C8CFD8"))
    return s


def scene_small_8_jobs(sw, sh):
    """Card 8: Bar chart with the last bar below zero in red."""
    s = Surface(sw, sh, hx("#182236"))
    s.vgrad(0, 0, sw, sh, hx("#172236"), hx("#24344F"), noise=True)

    # Grid lines & zero axis at y=33
    for gy in (13, 23, 33, 43):
        col = hx("#9FB3C8") if gy == 33 else hx("#334766")
        s.fill_rect(22, gy, 148, 1, col)

    # Prior months bars (including one earlier dip so Nov is 2nd drop in 5 months!)
    bars = [
        (34, 17, 16, hx("#4E8FD9")),   # Jul +
        (58, 33, 5, hx("#C75C52")),    # Aug - (1st drop)
        (82, 15, 18, hx("#4E8FD9")),   # Sep +
        (106, 20, 13, hx("#4E8FD9")),  # Oct +
    ]
    for bx, by, bh, bcol in bars:
        s.aa_round_rect(bx, by, 15, bh, 1.5, bcol)

    # Dashed forecast outline (+90,000 expected) at Nov x=132 + actual red bar below zero!
    s.stroke_rect(132, 18, 16, 15, hx("#7FA6CC"), thickness=1)
    s.radial_glow(140, 39, 15, hx("#EF4444"), 150)
    s.aa_round_rect(132, 33, 16, 12, 1.5, hx("#E03126"))
    return s


def scene_small_9_encryption(sw, sh):
    """Card 9: Padlock split by a crack over a blue circuit grid."""
    s = Surface(sw, sh, hx("#0D1F3C"))
    s.vgrad(0, 0, sw, sh, hx("#0B1A33"), hx("#163863"), noise=True)

    # Blue circuit grid traces & nodes
    traces = [
        [(8, 16), (48, 16), (58, 26), (82, 26)],
        [(14, 38), (52, 38), (64, 30), (82, 30)],
        [(186, 18), (146, 18), (134, 28), (112, 28)],
        [(180, 40), (140, 40), (128, 34), (112, 34)],
    ]
    for tr in traces:
        s.aa_polyline(tr, 1.4, hx("#2E86C1"), alpha=185)
        s.aa_circle(tr[0][0], tr[0][1], 2.3, hx("#5DADE2"), alpha=210)

    s.radial_glow(97, 29, 26, hx("#38BDF8"), 120)

    # Shackle
    shackle_o = [(97 + 11 * math.cos(math.pi * (1.0 - i / 20.0)),
                  23 - 12 * math.sin(math.pi * (1.0 - i / 20.0))) for i in range(21)]
    shackle_i = [(97 + 7 * math.cos(math.pi * (i / 20.0)),
                  23 - 8 * math.sin(math.pi * (i / 20.0))) for i in range(21)]
    s.aa_poly([(86, 25)] + shackle_o + [(108, 25), (104, 25)] + shackle_i + [(90, 25)], hx("#CBD5E1"))

    # Padlock body split slightly left/right by jagged crack
    s.aa_round_rect(81, 23, 15, 21, 2.5, hx("#EAB308"))
    s.aa_round_rect(98, 24, 15, 21, 2.5, hx("#CA8A04"))
    crack = [(98, 10), (95, 19), (99, 26), (94, 34), (98, 41), (95, 47)]
    s.aa_polyline(crack, 3.2, hx("#EF4444"), alpha=190)
    s.aa_polyline(crack, 1.5, hx("#FEF08A"), alpha=255)
    return s


def scene_small_10_gambia(sw, sh):
    """Card 10: Wooden/painted drum ballot box with a marble dropping into it."""
    s = Surface(sw, sh, hx("#DEC9A4"))
    s.vgrad(0, 0, sw, sh, hx("#E8D8BA"), hx("#C4AC84"), noise=True)
    s.fill_rect(0, 42, sw, 8, hx("#8C6D46"))

    # Gambian drum ballot box (warm timber/ochre stave drum with dark hoops & drop pipe)
    s.soft_shadow(98, 46, 24, 4, max_alpha=110)
    s.aa_round_rect(77, 20, 42, 26, 3, hx("#A8602A"))
    for vx in range(83, 116, 6):
        s.fill_rect(vx, 21, 1, 24, hx("#7A431B"), alpha=160)
    # Metal hoops
    s.fill_rect(76, 25, 44, 3, hx("#2B3038"))
    s.fill_rect(76, 38, 44, 3, hx("#2B3038"))
    # Top lid ellipse + angled marble drop tube
    s.aa_ellipse(98, 20, 21, 4.0, hx("#C47A3D"))
    s.aa_poly([(94, 12), (102, 12), (101, 21), (95, 21)], hx("#374151"))
    s.aa_ellipse(98, 12, 4.2, 1.6, hx("#111827"))

    # Dropping glass marble + motion trail
    s.aa_line(88, 3, 95, 7, 1.3, WHITE, alpha=170)
    s.aa_circle(98, 7.5, 4.0, hx("#0284C7"))
    s.aa_circle(96.7, 6.2, 1.3, WHITE, alpha=230)
    return s


def scene_small_11_aus_ban(sw, sh):
    """Card 11: Phone with app grid crossed by a red 16 no-entry sign."""
    s = Surface(sw, sh, hx("#1E293B"))
    s.vgrad(0, 0, sw, sh, hx("#1E293B"), hx("#334155"), noise=True)

    # Smartphone body & lit screen
    s.soft_shadow(97, 47, 22, 3, max_alpha=110)
    s.aa_round_rect(72, 4, 50, 43, 5, hx("#0F172A"))
    s.aa_round_rect(75, 8, 44, 35, 2.5, hx("#E2E8F0"))

    # 3x3 colourful social app grid
    app_cols = [
        hx("#3B82F6"), hx("#EC4899"), hx("#10B981"),
        hx("#F59E0B"), hx("#6366F1"), hx("#EF4444"),
        hx("#06B6D4"), hx("#8B5CF6"), hx("#14B8A6"),
    ]
    for idx, acol in enumerate(app_cols):
        r, c = divmod(idx, 3)
        s.aa_round_rect(80 + c * 12, 12 + r * 10, 9, 8, 2, acol)

    # Red prohibition circle + pale interior disc (numeral "16" drawn in text pass + slash)
    s.aa_circle(97, 26, 15.5, hx("#DC2626"))
    s.aa_circle(97, 26, 11.8, WHITE, alpha=235)
    s.aa_line(87, 36, 107, 16, 3.0, hx("#DC2626"), alpha=210)
    return s


def scene_small_12_gaia(sw, sh):
    """Card 12: Dark-blue sky full of star dots with gold Gaia spacecraft sunshield disc."""
    s = Surface(sw, sh, hx("#060C1D"))
    s.vgrad(0, 0, sw, sh, hx("#050A19"), hx("#132347"), noise=True)

    # Milky Way luminous band
    s.aa_poly([(0, 38), (60, 22), (135, 10), (194, 4), (194, 18), (130, 28), (55, 44), (0, 50)],
              hx("#3B5998"), alpha=75)
    s.radial_glow(105, 24, 42, hx("#93C5FD"), 65)

    # 95 deterministic star dots across the field
    for i in range(95):
        sx = (i * 53 + 17) % (sw - 4) + 2
        sy = (i * 31 + (i // 7) * 13 + 5) % (sh - 4) + 2
        bright = 120 + ((i * 79) % 135)
        col = (255, 244, 214) if (i % 5 == 0) else (225, 236, 255)
        s.blend_px(sx, sy, col, bright)
        if i % 11 == 0:
            s.blend_px(sx + 1, sy, col, bright // 2)

    # Gold Gaia spacecraft: wide angled sunshield skirt + cylindrical payload hat
    cx, cy = 100, 30
    s.radial_glow(cx, cy, 20, hx("#F59E0B"), 95)
    s.aa_ellipse(cx, cy + 3, 24, 7.5, hx("#D99B26"))
    s.aa_ellipse(cx, cy + 2, 22, 6.5, hx("#F3C35A"))
    # Cylindrical payload module sitting on the sunshield
    s.aa_poly([(cx - 7, cy + 1), (cx - 5, cy - 10), (cx + 5, cy - 10), (cx + 7, cy + 1)], hx("#C48A22"))
    s.aa_ellipse(cx, cy - 10, 5.2, 2.0, hx("#FDE68A"))
    return s


def scene_small_13_machado(sw, sh):
    """Card 13: Road with a convoy of 3 SUVs, thrown stones and a bottle arcing toward them."""
    s = Surface(sw, sh, hx("#8FA3B8"))
    s.vgrad(0, 0, sw, 24, hx("#7B93AC"), hx("#D5C7AE"), noise=True)
    # Dry hills & road shoulders
    s.aa_poly([(0, 24), (48, 17), (108, 21), (160, 16), (194, 21), (194, 50), (0, 50)], hx("#A69272"), noise=True)
    # Perspective road
    s.aa_poly([(0, 44), (156, 22), (194, 24), (194, 50), (0, 50)], hx("#464A54"), noise=True)
    s.aa_line(18, 47, 165, 25, 1.2, hx("#E5C858"), alpha=180)

    # Convoy of 3 SUVs (back, middle laureate SUV, lead SUV)
    suvs = [
        (122, 24, 0.72, hx("#232933")),
        (84, 28, 0.90, hx("#E2E8F0")),
        (40, 32, 1.05, hx("#1F242D")),
    ]
    for ux, uy, sc, ucol in suvs:
        bw, bh = 28 * sc, 11 * sc
        s.soft_shadow(ux + bw * 0.5, uy + bh + 1.5, bw * 0.55, 2.5, max_alpha=105)
        s.aa_round_rect(ux, uy + 3 * sc, bw, bh - 3 * sc, 2, ucol)
        s.aa_poly([
            (ux + 5 * sc, uy + 4 * sc), (ux + 9 * sc, uy),
            (ux + 22 * sc, uy), (ux + 25 * sc, uy + 4 * sc),
        ], ucol)
        s.aa_poly([
            (ux + 9.5 * sc, uy + 1.2 * sc), (ux + 21 * sc, uy + 1.2 * sc),
            (ux + 23 * sc, uy + 4 * sc), (ux + 7 * sc, uy + 4 * sc),
        ], hx("#334155"))
        s.aa_circle(ux + 6 * sc, uy + bh, 3.0 * sc, hx("#111318"))
        s.aa_circle(ux + 22 * sc, uy + bh, 3.0 * sc, hx("#111318"))
        # Headlight
        s.aa_circle(ux + 1.5 * sc, uy + 6 * sc, 1.6 * sc, hx("#FEF08A"))

    # Thrown stones + arcing green bottle toward middle SUV
    arc1 = s.bezier_quad((28, 12), (62, 4), (92, 25), steps=12)
    arc2 = s.bezier_quad((148, 9), (124, 4), (102, 24), steps=12)
    for k in range(0, len(arc1) - 2, 2):
        s.aa_line(arc1[k][0], arc1[k][1], arc1[k + 1][0], arc1[k + 1][1], 1.0, WHITE, alpha=145)
    for k in range(0, len(arc2) - 2, 2):
        s.aa_line(arc2[k][0], arc2[k][1], arc2[k + 1][0], arc2[k + 1][1], 1.0, WHITE, alpha=145)
    # Stones
    for sx, sy in [(66, 11), (79, 16), (118, 13)]:
        s.aa_circle(sx, sy, 2.1, hx("#6B665E"))
    # Tilted green bottle along arc1
    s.aa_line(52, 9, 58, 12, 3.2, hx("#15803D"))
    s.aa_line(58, 12, 61, 13.5, 1.5, hx("#166534"))
    return s


# ============================================================================
# 6. WORLD MAP PANEL (equirectangular, coarse polygons, land-verified pins)
# ============================================================================

# Coarse recognisable continent & island polygons in (lon, lat) degrees
MAP_POLYGONS = [
    # North & Central America
    [
        (-130, 56), (-125, 49), (-124, 40), (-117, 32), (-110, 24), (-104, 19),
        (-92, 15), (-84, 10), (-78, 8), (-82, 14), (-88, 21), (-90, 29),
        (-97, 27), (-95, 30), (-83, 30), (-81, 25), (-76, 35), (-74, 40),
        (-67, 45), (-60, 47), (-55, 52), (-64, 60), (-78, 62), (-95, 64), (-130, 64),
    ],
    # Greenland tip
    [(-52, 60), (-43, 60), (-38, 65), (-55, 65)],
    # Cuba / Hispaniola
    [(-84, 22), (-74, 20), (-74, 18), (-84, 20)],
    # South America
    [
        (-78, 9), (-72, 12), (-62, 10), (-50, 2), (-35, -6), (-38, -15),
        (-42, -23), (-53, -33), (-62, -40), (-67, -45), (-74, -45), (-72, -33),
        (-71, -18), (-78, -10), (-81, -4), (-80, 2),
    ],
    # Great Britain (covers London 51.5, -0.1)
    [(-5.5, 50.0), (1.6, 51.2), (1.5, 53.5), (-1.8, 56.5), (-5.0, 58.2), (-5.5, 54.0)],
    # Ireland
    [(-10.2, 51.5), (-6.0, 52.0), (-6.0, 55.0), (-10.0, 54.5)],
    # Continental Europe + Eurasia (covers Paris, Ukraine/Kaniv, Middle East, Reko Diq, China/Fujian)
    [
        (-9.5, 37.0), (-9.0, 43.0), (-4.5, 48.0), (1.8, 50.6), (5.0, 53.5),
        (10.0, 55.0), (12.0, 60.0), (20.0, 64.5), (42.0, 65.0), (95.0, 65.0),
        (142.0, 62.0), (140.0, 52.0), (132.0, 43.0), (128.0, 36.0), (122.0, 31.0),
        (118.0, 24.0), (109.0, 20.0), (108.0, 12.0), (103.0, 2.0), (99.0, 8.0),
        (96.0, 16.0), (90.0, 22.0), (80.0, 8.0), (76.0, 9.0), (72.0, 20.0),
        (67.0, 24.5), (60.0, 25.5), (56.6, 26.9), (51.0, 29.5), (48.5, 29.5),
        (51.5, 25.5), (55.5, 24.8), (59.5, 22.5), (53.0, 16.5), (44.0, 12.6),
        (41.0, 18.0), (35.5, 28.5), (34.2, 31.2), (35.8, 36.0), (27.0, 37.0),
        (23.0, 38.0), (16.0, 40.0), (13.0, 44.0), (8.0, 44.0), (3.0, 42.5), (-5.5, 36.2),
    ],
    # Africa (covers Banjul, Bargny, etc.)
    [
        (-17.8, 15.5), (-17.2, 21.0), (-13.0, 28.0), (-6.0, 35.5), (10.5, 37.0),
        (20.0, 32.5), (32.5, 31.2), (39.0, 20.0), (43.5, 11.8), (51.2, 11.8),
        (41.0, -2.0), (39.5, -11.0), (35.0, -20.0), (28.0, -33.5), (18.5, -34.5),
        (14.0, -22.0), (12.0, -6.0), (9.0, 4.0), (2.0, 6.2), (-8.0, 4.8),
        (-14.0, 9.5), (-17.5, 13.0),
    ],
    # Madagascar
    [(44.0, -25.0), (49.5, -13.0), (50.0, -19.0), (46.5, -25.5)],
    # Japan
    [(130.0, 32.0), (136.0, 34.5), (141.5, 41.5), (140.0, 44.0), (135.0, 36.5), (129.5, 33.5)],
    # Sumatra & Java
    [(96.0, 5.0), (105.5, -5.5), (114.0, -8.2), (105.0, -7.2), (95.5, 3.0)],
    # Borneo
    [(109.5, -3.5), (117.5, -3.5), (118.5, 5.5), (112.0, 3.5)],
    # New Guinea (covers Papua -4, 138)
    [(131.0, -1.5), (141.0, -2.5), (150.0, -9.5), (143.0, -8.5), (134.5, -5.5)],
    # Australia (covers NSW -33.9, 151.2)
    [
        (114.0, -22.0), (122.0, -17.0), (131.0, -12.0), (136.5, -12.5),
        (142.5, -11.0), (146.5, -18.5), (153.5, -27.5), (151.8, -34.8),
        (147.0, -38.8), (139.0, -36.0), (131.0, -32.0), (122.0, -34.0), (115.0, -34.0),
    ],
]


def _proj_map(lat, lon, mw, mh):
    px = (lon - (-130.0)) / 290.0 * mw
    py = (65.0 - lat) / 110.0 * mh
    return px, py


def _point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _assert_on_land(name, lat, lon):
    for poly in MAP_POLYGONS:
        if _point_in_poly(lon, lat, poly):
            return
    raise AssertionError(f"Map land check failed: {name} ({lat}, {lon}) does not sit on any land polygon")


def render_world_map(mw, mh):
    m = Surface(mw, mh, hx("#DCE7EF"))
    # Faint graticule lines
    for lon in (-90, -45, 0, 45, 90, 135):
        gx, _ = _proj_map(0, lon, mw, mh)
        m.fill_rect(int(gx), 0, 1, mh, hx("#CEDCE7"))
    for lat in (-30, 0, 30, 60):
        _, gy = _proj_map(lat, 0, mw, mh)
        m.fill_rect(0, int(gy), mw, 1, hx("#CEDCE7"))

    land_fill = hx("#E8DCC0")
    land_edge = hx("#B9A98A")
    for poly in MAP_POLYGONS:
        pts = [_proj_map(lat, lon, mw, mh) for (lon, lat) in poly]
        m.aa_poly(pts, land_fill)
        m.aa_polyline(pts, 1.0, land_edge, closed=True)

    m.stroke_rect(0, 0, mw, mh, land_edge, thickness=1)
    return m


# ============================================================================
# 7. FULL PAGE BUILDER (1024x1024)
# ============================================================================

def locate_fonts():
    # Repo-local fonts only: the entry must be self-contained, so there is
    # deliberately no fallback to any other directory.
    here = os.path.dirname(os.path.abspath(__file__))
    d = os.path.join(here, "fonts")
    if os.path.isfile(os.path.join(d, "DejaVuSerif-Bold.ttf")):
        return d
    raise FileNotFoundError("Bundled DejaVu fonts not found in ./fonts/")


def draw_badge_chip(surf, ts, font_sbold, badge, right_x, baseline_y, card_bounds=None):
    bcol = BADGE_COLORS[badge]
    if contrast_ratio(WHITE, bcol) < 3.0:
        raise AssertionError(f"Low badge contrast for {badge}")
    sz = 9.0
    tw = font_sbold.measure(badge, sz, tracking=0.3)
    pad_x = 4.5
    cw = tw + pad_x * 2
    ch = 12.5
    cx = right_x - cw
    cy = baseline_y - 9.5
    surf.aa_round_rect(cx, cy, cw, ch, 2.5, bcol)
    ts.draw_line(
        font_sbold, sz, cx + pad_x, baseline_y, badge, WHITE,
        tracking=0.3, label=f"badge:{badge}", card_bounds=card_bounds
    )
    return cx


def build_page():
    # --- Data invariant checks (§1 & §5) ---
    assert len(ALL_STORIES) == 33, f"Expected 33 stories, got {len(ALL_STORIES)}"
    for s in ALL_STORIES:
        assert s["field"] in ALLOWED_FIELDS, f"Invalid field {s['field']}"
        assert s["region"] in REGION_COLOR, f"Invalid region {s['region']}"

    region_counts = {k: 0 for k, _, _ in REGIONS}
    for s in ALL_STORIES:
        region_counts[s["region"]] += 1
    assert sum(region_counts.values()) == 33
    assert region_counts == {
        "ME": 6, "EU": 5, "E.ASIA": 1, "S.ASIA": 1, "SE.ASIA": 1,
        "AFRICA": 2, "OCEANIA": 2, "N.AM": 8, "LATAM": 3, "WORLD": 4,
    }, f"Region count mismatch: {region_counts}"

    n_regions = sum(1 for v in region_counts.values() if v > 0)
    n_fields = len({s["field"] for s in ALL_STORIES})
    assert n_regions == 10

    # --- Load DejaVu TTFs ---
    fdir = locate_fonts()
    serif_bold = TrueTypeFont(os.path.join(fdir, "DejaVuSerif-Bold.ttf"))
    serif_slant = TrueTypeFont(os.path.join(fdir, "DejaVuSerif-Bold.ttf"), shear=0.2)
    sans_bold = TrueTypeFont(os.path.join(fdir, "DejaVuSans-Bold.ttf"))
    sans = TrueTypeFont(os.path.join(fdir, "DejaVuSans.ttf"))

    # --- Verify contrast on core text pairs (§4) ---
    assert contrast_ratio(INK, BG) >= 4.5
    assert contrast_ratio(INK, CARD_BG) >= 4.5
    assert contrast_ratio(RED, BG) >= 4.5
    assert contrast_ratio(RED, CARD_BG) >= 4.5
    assert contrast_ratio(GREY_TEXT, BG) >= 4.5
    assert contrast_ratio(GREY_TEXT, CARD_BG) >= 4.5
    assert contrast_ratio(WHITE, NAVY) >= 4.5
    assert contrast_ratio(GOLD, NAVY) >= 4.5

    page = Surface(W, H, BG)
    ts = Typesetter(page)

    # ========================================================================
    # PASS 1: ALL BACKGROUND STRIPS, CARDS, BORDERS, AND SCENES FIRST (§4)
    # ========================================================================

    # 1. Top bar (y 0..22, navy)
    page.fill_rect(0, 0, W, 22, NAVY)

    # 2. Rules around region pills & numbers bar
    page.fill_rect(10, 120, 1004, 1, CARD_BORDER)
    # Numbers bar (y 141..187, 6 equal cells)
    page.fill_rect(10, 141, 1004, 46, CARD_BG)
    page.fill_rect(10, 141, 1004, 1, INK)
    page.fill_rect(10, 186, 1004, 1, CARD_BORDER)
    cell_w = 1004.0 / 6.0
    for ci in range(1, 6):
        vx = int(round(10 + ci * cell_w))
        page.fill_rect(vx, 145, 1, 38, CARD_BORDER)

    # 3. Timeline strip (y 190..210, navy)
    page.aa_round_rect(10, 190, 1004, 20, 2, NAVY)

    # 4. Row 1: 3 Lead cards (248x240 at y=214..454) + Map panel (236x240)
    lead_xs = [10, 266, 522]
    lead_scenes = [
        scene_lead_1_gaza(246, 96),
        scene_lead_2_kaniv(246, 96),
        scene_lead_3_fujian(246, 96),
    ]
    for idx, card in enumerate(LEAD_CARDS):
        cx, cy, cw, ch = lead_xs[idx], 214, 248, 240
        rcol = REGION_COLOR[card["region"]]
        page.fill_rect(cx, cy, cw, ch, CARD_BG)
        page.stroke_rect(cx, cy, cw, ch, CARD_BORDER, 1)
        page.fill_rect(cx, cy, cw, 4, rcol)
        page.blit(lead_scenes[idx], cx + 1, cy + 4)
        page.fill_rect(cx + 1, cy + 100, cw - 2, 1, CARD_BORDER)
        # Number disc (22px circle) & red banner bg on scene
        page.aa_circle(cx + 16, cy + 19, 11.0, NAVY)
        bw = sans_bold.measure(card["banner"], 9.5, tracking=0.3) + 12.0
        page.aa_round_rect(cx + cw - bw - 6, cy + 9, bw, 16, 2.5, RED)

    # Map panel (x=778..1014, y=214..454, 236x240)
    mx_card, my_card, mw_card, mh_card = 778, 214, 236, 240
    page.fill_rect(mx_card, my_card, mw_card, mh_card, CARD_BG)
    page.stroke_rect(mx_card, my_card, mw_card, mh_card, CARD_BORDER, 1)
    page.fill_rect(mx_card, my_card, mw_card, 4, RED)
    map_x, map_y, map_w, map_h = 784, 234, 224, 118
    map_surf = render_world_map(map_w, map_h)

    # Verify land coordinates sit on land polygons (§2 line 138)
    land_pins_check = [
        ("Gaza City", 31.5, 34.47),
        ("Kaniv", 49.75, 31.46),
        ("Fujian", 25.9, 118.3),
        ("Reko Diq", 29.1, 62.0),
        ("Jerusalem", 31.78, 35.22),
        ("Washington", 38.9, -77.0),
        ("Banjul", 13.45, -16.58),
        ("NSW", -33.9, 151.2),
        ("Venezuela", 8.0, -66.0),
    ]
    for nm, la, lo in land_pins_check:
        _assert_on_land(nm, la, lo)

    also_dots = [
        ("Papua", -4.0, 138.0, True),
        ("Ecuador", -1.8, -78.2, True),
        ("Channel", 50.9, 1.4, False),
        ("Brazil", -15.8, -47.9, True),
        ("Bargny", 14.7, -17.2, True),
        ("Yemen", 15.4, 44.2, True),
        ("Lebanon", 33.9, 35.5, True),
        ("London", 51.5, -0.1, True),
        ("Paris", 48.86, 2.35, True),
        ("Abu Dhabi", 24.47, 54.37, True),
        ("Port Neches", 30.0, -94.0, True),
        ("Siloam Springs", 36.2, -94.5, True),
    ]
    for nm, la, lo, must_land in also_dots:
        if must_land:
            _assert_on_land(nm, la, lo)
        dpx, dpy = _proj_map(la, lo, map_w, map_h)
        map_surf.aa_circle(dpx, dpy, 2.5, hx("#525866"))

    # Pin specs: (label, lat, lon, offset_dx, offset_dy)
    map_pins = [
        ("1", 31.5, 34.47, -12.0, 9.5),       # Gaza City (offset down-left)
        ("6", 31.78, 35.22, 10.5, -7.5),      # Jerusalem (offset up-right)
        ("2", 49.75, 31.46, 0.0, 0.0),        # Kaniv
        ("3", 25.9, 118.3, 0.0, 0.0),         # Fujian
        ("4", 29.1, 62.0, 10.0, -6.5),        # Reko Diq (offset up-right)
        ("5", 26.6, 56.3, -4.5, 9.5),         # Hormuz (offset down-left)
        ("7\u00b78", 38.9, -77.0, 0.0, 0.0),  # Washington
        ("10", 13.45, -16.58, 0.0, 0.0),      # Banjul
        ("11", -33.9, 151.2, 0.0, 0.0),       # NSW Australia
        ("13", 8.0, -66.0, 0.0, 0.0),         # Venezuela
    ]
    pin_screen_centers = []
    # Draw leader lines & anchor dots first
    for plab, la, lo, odx, ody in map_pins:
        ax, ay = _proj_map(la, lo, map_w, map_h)
        if odx != 0.0 or ody != 0.0:
            map_surf.aa_circle(ax, ay, 2.0, INK)
            map_surf.aa_line(ax, ay, ax + odx, ay + ody, 1.0, INK)
    # Draw red pin discs/pills
    for plab, la, lo, odx, ody in map_pins:
        ax, ay = _proj_map(la, lo, map_w, map_h)
        px, py = ax + odx, ay + ody
        if len(plab) == 1:
            map_surf.aa_circle(px, py, 6.3, WHITE)
            map_surf.aa_circle(px, py, 5.6, RED)
        elif plab == "7\u00b78":
            map_surf.aa_round_rect(px - 10.5, py - 6.3, 21.0, 12.6, 6.0, WHITE)
            map_surf.aa_round_rect(px - 9.8, py - 5.6, 19.6, 11.2, 5.5, RED)
        else:
            map_surf.aa_round_rect(px - 8.2, py - 6.3, 16.4, 12.6, 6.0, WHITE)
            map_surf.aa_round_rect(px - 7.5, py - 5.6, 15.0, 11.2, 5.5, RED)
        pin_screen_centers.append((plab, map_x + px, map_y + py))

    page.blit(map_surf, map_x, map_y)

    # 5. Rows 2 & 3: 10 Small cards (196x152, 6px gutters, y=458..610 and y=614..766)
    small_scene_fns = [
        scene_small_4_rekodiq,
        scene_small_5_hormuz,
        scene_small_6_knesset_clock,
        scene_small_7_capitol,
        scene_small_8_jobs,
        scene_small_9_encryption,
        scene_small_10_gambia,
        scene_small_11_aus_ban,
        scene_small_12_gaia,
        scene_small_13_machado,
    ]
    small_positions = []
    for idx, card in enumerate(SMALL_CARDS):
        row = idx // 5
        col = idx % 5
        cx = 10 + col * (196 + 6)
        cy = 458 if row == 0 else 614
        cw, ch = 196, 152
        small_positions.append((cx, cy, cw, ch))
        rcol = REGION_COLOR[card["region"]]
        page.fill_rect(cx, cy, cw, ch, CARD_BG)
        page.stroke_rect(cx, cy, cw, ch, CARD_BORDER, 1)
        page.fill_rect(cx, cy, cw, 3, rcol)
        sc_surf = small_scene_fns[idx](194, 47)
        page.blit(sc_surf, cx + 1, cy + 3)
        page.fill_rect(cx + 1, cy + 50, cw - 2, 1, CARD_BORDER)
        # Number disc (18px circle) & red banner bg
        page.aa_circle(cx + 13, cy + 15, 9.0, NAVY)
        bw = sans_bold.measure(card["banner"], 9.0, tracking=0.3) + 10.0
        page.aa_round_rect(cx + cw - bw - 5, cy + 7, bw, 14.5, 2.5, RED)

    # 6. ALSO ON band rules & subtle column dividers (y 770..958)
    page.fill_rect(10, 770, 1004, 1.5, INK)
    page.fill_rect(343, 790, 1, 166, CARD_BORDER)
    page.fill_rect(681, 790, 1, 166, CARD_BORDER)

    # 7. DATE CHECK red-bordered box (y 962..1000)
    page.fill_rect(10, 962, 1004, 38, CARD_BG)
    page.stroke_rect(10, 962, 1004, 38, RED, 1)
    dc_tag_w = sans_bold.measure("DATE CHECK", 9.5, tracking=0.3) + 12
    page.aa_round_rect(16, 967, dc_tag_w, 14, 2, RED)

    # 8. Region pills backgrounds (y 123..138, 10 rounded pills centred)
    pill_specs = []
    total_pill_w = 0.0
    pill_gap = 6.0
    for rkey, rlabel, rcol in REGIONS:
        ptxt = f"{rlabel} {region_counts[rkey]}"
        pw = sans_bold.measure(ptxt, 10.0, tracking=0.3) + 13.0
        pill_specs.append((ptxt, pw, rcol))
        total_pill_w += pw
    total_pill_w += pill_gap * (len(pill_specs) - 1)
    pill_x = (W - total_pill_w) * 0.5
    pill_positions = []
    for ptxt, pw, rcol in pill_specs:
        page.aa_round_rect(pill_x, 123, pw, 15, 7.5, rcol)
        pill_positions.append((ptxt, pill_x, pw))
        pill_x += pw + pill_gap

    # ========================================================================
    # PASS 2: ALL TEXT DRAWN AFTER SCENES, REGISTERED FOR ZERO OVERLAP (§4)
    # ========================================================================

    # 1. Top bar text (size 11)
    ts.draw_line(sans_bold, 11.0, 10, 15, "THE WORLD IN ONE DAY", WHITE, label="topbar_left")
    topbar_right = (
        f"{len(ALL_STORIES)} STORIES \u00b7 {n_regions} REGIONS \u00b7 {n_fields} FIELDS "
        f"\u00b7 ALL HAPPENED OR FIRST REPORTED ON SUN 6 DEC 2026"
    )
    ts.draw_fitted_block(
        topbar_right, sans_bold, 11.0, 9.0, 180, 15, 834, 1, GOLD,
        align="right", label="topbar_right"
    )

    # 2. Masthead (Sunday 6 December 2026, serif bold ≈66px, centred within 980px)
    ts.draw_fitted_block(
        "Sunday 6 December 2026", serif_bold, 66.0, 60.0, 22, 81, 980, 1, INK,
        align="center", label="masthead"
    )

    # 3. Slanted red deck (16px)
    deck_txt = (
        "Israel says it killed Hamas\u2019s military chief \u00b7 "
        "Russian strikes kill 12 in Ukraine \u00b7 "
        "Tunnel fire kills 26 in Fujian"
    )
    ts.draw_fitted_block(
        deck_txt, serif_slant, 16.0, 14.0, 15, 113, 994, 1, RED,
        align="center", label="deck"
    )

    # 4. Region pills text (10px bold caps, +0.3px tracking)
    for ptxt, px, pw in pill_positions:
        tw = sans_bold.measure(ptxt, 10.0, tracking=0.3)
        ts.draw_line(sans_bold, 10.0, px + (pw - tw) * 0.5, 134, ptxt, WHITE,
                     tracking=0.3, label=f"pill:{ptxt}")

    # 5. Numbers bar (24px big red serif number, 10px 2-line caption below)
    for ci, (num_str, cap_str) in enumerate(NUMBERS_BAR):
        cx = 10 + ci * cell_w + 7
        cw_in = cell_w - 14
        ts.draw_fitted_block(num_str, serif_bold, 24.0, 22.0, cx, 160, cw_in, 1, RED,
                             label=f"num_val:{ci}")
        ts.draw_fitted_block(cap_str, sans, 10.0, 9.0, cx, 172, cw_in, 2, INK,
                             leading=11.5, label=f"num_cap:{ci}")

    # 6. Timeline (y 190..210, size 11 -> min 9.5)
    cur_tx = ts.draw_line(sans_bold, 10.0, 18, 204, "SUNDAY \u00b7 UTC", GOLD,
                          tracking=0.3, label="tl_hdr") + 14.0
    for idx, (when_s, what_s) in enumerate(TIMELINE_EVENTS):
        if idx > 0:
            cur_tx = ts.draw_line(sans_bold, 10.0, cur_tx + 6.0, 204, "\u00b7", GOLD,
                                  label=f"tl_dot:{idx}") + 6.0
        cur_tx = ts.draw_line(sans_bold, 10.0, cur_tx, 204, when_s, GOLD,
                              label=f"tl_when:{idx}") + 5.0
        cur_tx = ts.draw_line(sans, 10.0, cur_tx, 204, what_s, WHITE,
                              label=f"tl_what:{idx}")

    # 7. Row 1 Lead cards text
    for idx, card in enumerate(LEAD_CARDS):
        cx, cy, cw, ch = lead_xs[idx], 214, 248, 240
        cbounds = (cx + 1, cy + 1, cx + cw - 1, cy + ch - 1)
        rcol = REGION_COLOR[card["region"]]

        # Scene number & banner text
        n_str = str(card["num"])
        nw = sans_bold.measure(n_str, 11.0)
        ts.draw_line(sans_bold, 11.0, cx + 16 - nw * 0.5, cy + 23, n_str, WHITE,
                     label=f"L{card['num']}_num", card_bounds=cbounds)
        bw = sans_bold.measure(card["banner"], 9.5, tracking=0.3) + 12.0
        ts.draw_line(sans_bold, 9.5, cx + cw - bw, cy + 20.5, card["banner"], WHITE,
                     tracking=0.3, label=f"L{card['num']}_banner", card_bounds=cbounds)

        # Region line + right-aligned badge chip
        pad = 7
        badge_left = draw_badge_chip(page, ts, sans_bold, card["badge"],
                                     cx + cw - pad, cy + 112, card_bounds=cbounds)
        ts.draw_fitted_block(
            card["region_line"], sans_bold, 9.5, 9.0, cx + pad, cy + 112,
            badge_left - (cx + pad) - 4, 1, rcol, tracking=0.3,
            label=f"L{card['num']}_reg", card_bounds=cbounds
        )

        # Equal headline size across all 3 lead cards: 20px serif bold, 23px leading
        _, h_lines, h_pitch = ts.draw_fitted_block(
            card["headline"], serif_bold, 20.0, 20.0, cx + pad, cy + 131,
            cw - 2 * pad, 2, INK, leading=23.0,
            label=f"L{card['num']}_head", card_bounds=cbounds
        )

        dek_y = cy + 131 + h_lines * h_pitch - 6.5
        _, d_lines, d_pitch = ts.draw_fitted_block(
            card["dek"], sans, 11.5, 9.5, cx + pad, dek_y,
            cw - 2 * pad, 3, INK, leading=13.0,
            label=f"L{card['num']}_dek", card_bounds=cbounds
        )

        # WHY IT MATTERS line: small red caps label + text (10px -> min 9.0px)
        why_y = dek_y + d_lines * d_pitch + 0.5
        w_end = ts.draw_line(
            sans_bold, 9.0, cx + pad, why_y, "WHY IT MATTERS", RED,
            tracking=0.3, label=f"L{card['num']}_whylbl", card_bounds=cbounds
        )
        ts.draw_fitted_block(
            card["why"], sans, 9.5, 9.0, w_end + 5.0, why_y,
            (cx + cw - pad) - (w_end + 5.0), 2, INK, leading=10.8,
            label=f"L{card['num']}_whytxt", card_bounds=cbounds
        )

        # Source line pinned to bottom (9.5px grey)
        ts.draw_fitted_block(
            card["source"], sans, 9.5, 9.0, cx + pad, cy + ch - 5,
            cw - 2 * pad, 1, GREY_TEXT, label=f"L{card['num']}_src", card_bounds=cbounds
        )

    # 8. Map panel title, pin numerals, 2-column legend & footnote
    map_bounds = (mx_card + 1, my_card + 1, mx_card + mw_card - 1, my_card + mh_card - 1)
    ts.draw_line(sans_bold, 10.0, 784, 229, "WHERE IT HAPPENED", RED,
                 tracking=0.3, label="map_title", card_bounds=map_bounds)

    for plab, scx, scy in pin_screen_centers:
        pw = sans_bold.measure(plab, 9.0)
        ts.draw_line(sans_bold, 9.0, scx - pw * 0.5, scy + 3.2, plab, WHITE,
                     label=f"pin:{plab}", card_bounds=map_bounds)

    map_legend = [
        ("1", "Gaza City"), ("2", "Kyiv/Kaniv"), ("3", "Fujian"),
        ("4", "Reko Diq"), ("5", "Hormuz"), ("6", "Jerusalem"),
        ("7\u00b78", "Washington"), ("9", "online"), ("10", "Banjul"),
        ("11", "Australia"), ("12", "space"), ("13", "Venezuela"),
    ]
    for i, (lnum, lplace) in enumerate(map_legend):
        col = i // 6
        row = i % 6
        lx = 784 if col == 0 else 896
        ly = 365 + row * 12
        nx_end = ts.draw_line(sans_bold, 9.5, lx, ly, lnum, RED,
                              label=f"mleg_n:{lnum}", card_bounds=map_bounds)
        ts.draw_line(sans, 9.5, nx_end + 4.0, ly, lplace, INK,
                     label=f"mleg_p:{lnum}", card_bounds=map_bounds)

    ts.draw_line(sans, 9.0, 784, 446, "Numbers = cards above \u00b7 dots = also on Sunday",
                 GREY_TEXT, label="map_foot", card_bounds=map_bounds)

    # 9. Small cards text (cards 4..13) + optional scene numeral overlays
    # Scene 8 label "−6,000" and Scene 11 "16" inside scene area (>=9px, registered)
    s8x, s8y, _, _ = small_positions[4]
    ts.draw_line(sans_bold, 9.0, s8x + 150, s8y + 44, "\u22126,000", hx("#FCA5A5"),
                 label="s8_bar_lbl", card_bounds=(s8x + 1, s8y + 1, s8x + 195, s8y + 151))
    s11x, s11y, _, _ = small_positions[7]
    w16 = sans_bold.measure("16", 12.0)
    ts.draw_line(sans_bold, 12.0, s11x + 98 - w16 * 0.5, s11y + 31, "16", INK,
                 label="s11_16_lbl", card_bounds=(s11x + 1, s11y + 1, s11x + 195, s11y + 151))

    for idx, card in enumerate(SMALL_CARDS):
        cx, cy, cw, ch = small_positions[idx]
        cbounds = (cx + 1, cy + 1, cx + cw - 1, cy + ch - 1)
        rcol = REGION_COLOR[card["region"]]

        # Number disc numeral & banner text
        n_str = str(card["num"])
        nw = sans_bold.measure(n_str, 9.5)
        ts.draw_line(sans_bold, 9.5, cx + 13 - nw * 0.5, cy + 18.5, n_str, WHITE,
                     label=f"S{card['num']}_num", card_bounds=cbounds)
        bw = sans_bold.measure(card["banner"], 9.0, tracking=0.3) + 10.0
        ts.draw_line(sans_bold, 9.0, cx + cw - bw, cy + 17.5, card["banner"], WHITE,
                     tracking=0.3, label=f"S{card['num']}_banner", card_bounds=cbounds)

        pad = 5
        badge_left = draw_badge_chip(page, ts, sans_bold, card["badge"],
                                     cx + cw - pad, cy + 61, card_bounds=cbounds)
        reg_max_w = badge_left - (cx + pad) - 3.5
        try:
            ts.fit(card["region_line"], sans_bold, 9.5, reg_max_w, 1, 9.0, tracking=0.3)
            reg_max_lines = 1
        except ValueError:
            reg_max_lines = 2
        _, reg_lines, reg_pitch = ts.draw_fitted_block(
            card["region_line"], sans_bold, 9.5, 9.0, cx + pad, cy + 61,
            reg_max_w, reg_max_lines, rcol, leading=10.5, tracking=0.3,
            label=f"S{card['num']}_reg", card_bounds=cbounds
        )

        head_y = cy + 61 + (reg_lines - 1) * reg_pitch + 13.5
        _, h_lines, h_pitch = ts.draw_fitted_block(
            card["headline"], serif_bold, 14.0, 12.0, cx + pad, head_y,
            cw - 2 * pad, 2, INK, leading=16.1,
            label=f"S{card['num']}_head", card_bounds=cbounds
        )

        dek_y = head_y + h_lines * h_pitch - 4.8
        dek_max_w = cw - 2 * pad
        try:
            ts.fit(card["dek"], sans, 10.5, dek_max_w, 3, 9.0)
            dek_max_lines = 3
            dek_lead = None  # uses max(1.15 * used_sz, ...)
        except ValueError:
            dek_max_lines = 4
            dek_lead = 10.4
        ts.draw_fitted_block(
            card["dek"], sans, 10.5, 9.0, cx + pad, dek_y,
            dek_max_w, dek_max_lines, INK, leading=dek_lead,
            label=f"S{card['num']}_dek", card_bounds=cbounds
        )

        if card["source"]:
            ts.draw_fitted_block(
                card["source"], sans, 9.0, 9.0, cx + pad, cy + ch - 4,
                cw - 2 * pad, 1, GREY_TEXT,
                label=f"S{card['num']}_src", card_bounds=cbounds
            )

    # 10. ALSO ON SUNDAY 6 DECEMBER (items 14..33, 3 cols x 7 rows)
    ts.draw_line(sans_bold, 10.5, 10, 784, "ALSO ON SUNDAY 6 DECEMBER", RED,
                 tracking=0.3, label="also_hdr_l")
    also_sub = "20 more stories, each with its source"
    asw = sans.measure(also_sub, 9.5)
    ts.draw_line(sans, 9.5, 1014 - asw, 784, also_sub, GREY_TEXT, label="also_hdr_r")

    col_xs = [10, 348, 686]
    col_w = 328.0
    for idx, item in enumerate(ALSO_STORIES):
        col = idx // 7
        row = idx % 7
        ax = col_xs[col]
        ay = 801 + row * 24
        rcol = REGION_COLOR[item["region"]]

        # Reserve right side if badge chip or source exists
        right_edge = ax + col_w
        if item["badge"]:
            right_edge = draw_badge_chip(page, ts, sans_bold, item["badge"],
                                         right_edge, ay) - 4.0
        elif item["source"]:
            src_txt = f"\u00b7 {item['source']}"
            sw_txt = sans.measure(src_txt, 9.0)
            ts.draw_line(sans, 9.0, right_edge - sw_txt, ay, src_txt, GREY_TEXT,
                         label=f"also_src:{item['num']}")
            right_edge -= (sw_txt + 4.0)

        # Number + bold coloured place + body text (shrinks 11.5 -> 9.5 or wraps to 2 tight lines in 24px slot)
        num_s = str(item["num"])
        nx_end = ts.draw_line(sans_bold, 9.5, ax, ay, num_s, RED,
                              label=f"also_num:{item['num']}") + 4.5

        # Choose size from 11.5 down to 9.5 so Place + text fits on 1 line if possible, else 2 lines at 9.5px
        chosen_sz = 9.5
        one_line_ok = False
        for try_sz in (11.5, 11.0, 10.5, 10.0, 9.5):
            pw = sans_bold.measure(item["place"], try_sz)
            tw = sans.measure(item["text"], try_sz)
            if nx_end + pw + 4.5 + tw <= right_edge + 0.1:
                chosen_sz = try_sz
                one_line_ok = True
                break

        if one_line_ok:
            px_end = ts.draw_line(sans_bold, chosen_sz, nx_end, ay, item["place"], rcol,
                                  label=f"also_pl:{item['num']}")
            ts.draw_line(sans, chosen_sz, px_end + 4.5, ay, item["text"], INK,
                         label=f"also_tx:{item['num']}")
        else:
            # 2-line layout inside the 24px row slot (baselines ay-3 and ay+8, >=11px = 1.158*9.5 pitch)
            px_end = ts.draw_line(sans_bold, 9.5, nx_end, ay - 3, item["place"], rcol,
                                  label=f"also_pl:{item['num']}")
            avail1 = right_edge - (px_end + 4.5)
            words = item["text"].split(" ")
            l1 = ""
            rest_idx = 0
            for wi, w in enumerate(words):
                cand = w if not l1 else (l1 + " " + w)
                if sans.measure(cand, 9.5) <= avail1:
                    l1 = cand
                    rest_idx = wi + 1
                else:
                    break
            l2 = " ".join(words[rest_idx:])
            if not l1 or not l2:
                raise ValueError(f"ALSO item {item['num']} failed 2-line split")
            ts.draw_line(sans, 9.5, px_end + 4.5, ay - 3, l1, INK,
                         label=f"also_tx1:{item['num']}")
            ts.draw_fitted_block(l2, sans, 9.5, 9.5, nx_end, ay + 8.0,
                                 (ax + col_w) - nx_end, 1, INK,
                                 label=f"also_tx2:{item['num']}")

    # 11. DATE CHECK text (y 962..1000)
    dc_bounds = (11, 963, 1013, 999)
    ts.draw_line(sans_bold, 9.5, 22, 977.5, "DATE CHECK", WHITE,
                 tracking=0.3, label="dc_tag", card_bounds=dc_bounds)
    dc_line1 = (
        "Every story above happened or was first reported on Sunday 6 December 2026 (any time zone). "
        "Left out as other days\u2019 news: Fort Hood gunman Nidal Hasan"
    )
    dc_line2 = (
        "executed (Sat 5) \u00b7 Congo Ebola deaths pass 6,000 (3\u20134 Dec) \u00b7 "
        "Carney: Canada to miss 2030 climate goal (3\u20134 Dec). "
        "Still to come: Eisenkot\u2019s midnight deadline \u00b7 US shutdown deadline Fri 11 Dec."
    )
    ts.draw_fitted_block(dc_line1, sans, 9.5, 9.0, 16 + dc_tag_w + 8, 977.5,
                         1008 - (16 + dc_tag_w + 8), 1, INK,
                         label="dc_l1", card_bounds=dc_bounds)
    ts.draw_fitted_block(dc_line2, sans, 9.5, 9.0, 16, 991.5,
                         992, 1, INK,
                         label="dc_l2", card_bounds=dc_bounds)

    # 12. Footer: HOW SURE legend on left; illustration note on right (y 1004..1020)
    fy = 1015.5
    fx = ts.draw_line(sans_bold, 9.0, 10, fy, "HOW SURE:", INK,
                      tracking=0.3, label="ft_hdr") + 6.0
    legend_items = [
        ("OFFICIAL", "an authority\u2019s own word or count"),
        ("REPORTED", "carried by a named outlet"),
        ("CLAIM", "one side\u2019s word, unverified"),
    ]
    for bkey, bdesc in legend_items:
        bcol = BADGE_COLORS[bkey]
        tw = sans_bold.measure(bkey, 9.0, tracking=0.3)
        cw = tw + 8.0
        page.aa_round_rect(fx, fy - 9.2, cw, 12.0, 2.5, bcol)
        ts.draw_line(sans_bold, 9.0, fx + 4.0, fy, bkey, WHITE,
                     tracking=0.3, label=f"ft_b:{bkey}")
        fx += cw + 4.0
        fx = ts.draw_line(sans, 9.0, fx, fy, bdesc, GREY_TEXT,
                          label=f"ft_d:{bkey}") + 10.0

    note_r = "All scenes are drawn illustrations, not photographs."
    nw_r = sans.measure(note_r, 9.0)
    ts.draw_line(sans, 9.0, 1014 - nw_r, fy, note_r, GREY_TEXT, label="ft_right")

    # --- Final pairwise text non-overlap assertion (§4 line 256) ---
    ts.assert_no_overlaps()

    return page


def main():
    page = build_page()
    png_data = page.encode_png()
    if len(png_data) > 1048576:
        raise RuntimeError(f"PNG exceeds 1 MiB cap: {len(png_data)} bytes")

    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "entry.png")
    with open(out_path, "wb") as fp:
        fp.write(png_data)


if __name__ == "__main__":
    main()
