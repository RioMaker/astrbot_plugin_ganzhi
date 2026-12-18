"""Song-style rice-paper & mineral-pigment high-DPI rendering toolkit (2x supersampling).

All public coordinates and sizes use 1x logical units based on WIDTH = 1080.
Drawing occurs internally on a 2x RGBA canvas (2160px wide) and downsamples via LANCZOS.
"""

from __future__ import annotations

import math
import random
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

WIDTH = 1080
SCALE = 2

ROOT_DIR = Path(__file__).resolve().parent
ASSETS_FONTS_DIR = ROOT_DIR / "assets" / "fonts"
BUILTIN_SERIF = ASSETS_FONTS_DIR / "BaziSerif.ttf"
BUILTIN_SANS = ASSETS_FONTS_DIR / "BaziSans.ttf"
FALLBACK_GANZHI = ASSETS_FONTS_DIR / "GanzhiSans.otf"

SYSTEM_SERIF_CANDIDATES = (
    Path(r"C:\Windows\Fonts\NotoSerifSC-VF.ttf"),
    Path(r"C:\Windows\Fonts\NotoSerifCJKsc-Regular.otf"),
    Path(r"C:\Windows\Fonts\simsun.ttc"),
    Path("/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc"),
    Path("/usr/share/fonts/opentype/noto/NotoSerifCJKsc-Regular.otf"),
    Path("/usr/share/fonts/noto-cjk/NotoSerifCJK-Regular.ttc"),
    Path("/usr/share/fonts/truetype/noto/NotoSerifSC-VF.ttf"),
    Path("/System/Library/Fonts/Songti.ttc"),
)

SYSTEM_SANS_CANDIDATES = (
    Path(r"C:\Windows\Fonts\NotoSansSC-VF.ttf"),
    Path(r"C:\Windows\Fonts\msyh.ttc"),
    Path(r"C:\Windows\Fonts\NotoSansCJKsc-Regular.otf"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf"),
    Path("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"),
    Path("/usr/share/fonts/truetype/noto/NotoSansSC-VF.ttf"),
    Path("/System/Library/Fonts/PingFang.ttc"),
)

# Mineral & ink palette (Song-dynasty scroll aesthetic)
PAPER_CENTER = "#F6F2E8"
PAPER_EDGE = "#ECE5D6"
PANEL_BG = "#FBF8F1"
PANEL_SUBTLE = "#F2EDE1"
PANEL_TINT_GREEN = "#EBF0E8"

INK = "#232B26"
INK_SUB = "#5A635C"
INK_MUTED = "#8A8F84"

BORDER_OUTER = "#CFC7B6"
BORDER_INNER = "#E2DBCC"
BORDER_CARD = "#DDD6C5"

JADE = "#2E5E4E"
CINNABAR = "#A63A2E"
GOLD = "#9A7642"
ASH = "#7C8078"

RELATION_COLORS = {"生": JADE, "克": CINNABAR, "同气": "#777D75"}
ELEMENT_COLORS = {
    "木": JADE,
    "火": CINNABAR,
    "土": "#8F6A38",
    "金": "#636764",
    "水": "#3B5D73",
}


def level_color(level: str) -> str:
    if level in ("吉", "上佳", "良好"):
        return JADE
    if level in ("凶", "需防"):
        return CINNABAR
    return GOLD


def score_color(score: int) -> str:
    if score >= 75:
        return JADE
    if score >= 58:
        return GOLD
    return CINNABAR


def score_to_level(score: int) -> str:
    if score >= 82:
        return "上佳"
    if score >= 68:
        return "良好"
    if score >= 52:
        return "平稳"
    return "需防"


def rgb(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    r, g, b = ImageColor.getrgb(hex_color)
    return (r, g, b, alpha)


def mix(hex_a: str, hex_b: str, t: float, alpha: int = 255) -> tuple[int, int, int, int]:
    ra, ga, ba = ImageColor.getrgb(hex_a)
    rb, gb, bb = ImageColor.getrgb(hex_b)
    return (
        round(ra * (1 - t) + rb * t),
        round(ga * (1 - t) + gb * t),
        round(ba * (1 - t) + bb * t),
        alpha,
    )


def _first_existing(candidates: tuple[Path, ...]) -> Path | None:
    for p in candidates:
        if p.is_file():
            return p
    return None


def _resolve_font_paths(font_path: str = "") -> tuple[Path, Path]:
    """Resolve (serif_path, sans_path) across custom, bundled, and OS font locations."""
    if font_path:
        custom = Path(font_path)
        if custom.is_file():
            return custom, custom

    serif = BUILTIN_SERIF if BUILTIN_SERIF.is_file() else _first_existing(SYSTEM_SERIF_CANDIDATES)
    sans = BUILTIN_SANS if BUILTIN_SANS.is_file() else _first_existing(SYSTEM_SANS_CANDIDATES)

    if serif is None:
        serif = sans if sans is not None else FALLBACK_GANZHI
    if sans is None:
        sans = FALLBACK_GANZHI if FALLBACK_GANZHI.is_file() else serif

    if not serif.is_file() or not sans.is_file():
        raise FileNotFoundError(
            f"No usable CJK font found (checked {BUILTIN_SERIF}, {BUILTIN_SANS}, {FALLBACK_GANZHI}, and OS fonts)."
        )
    return serif, sans


class FontRack:
    """Cross-platform variable-weight & static-font safe cache."""

    def __init__(self, font_path: str = ""):
        self.font_path = font_path
        self.serif_path, self.sans_path = _resolve_font_paths(font_path)
        self._cache: dict[tuple[str, int, int], ImageFont.FreeTypeFont] = {}
        self.get("serif", 24, 600)
        self.get("sans", 18, 400)

    def get(self, family: str, logical_size: int, weight: int = 400) -> ImageFont.FreeTypeFont:
        px = max(12, round(logical_size * SCALE))
        key = (family, px, weight)
        if key not in self._cache:
            path = self.serif_path if family == "serif" else self.sans_path
            f = ImageFont.truetype(str(path), px)
            if hasattr(f, "get_variation_axes"):
                try:
                    axes = f.get_variation_axes()
                    if axes:
                        axis = axes[0]
                        min_w = axis.get("minimum", 100)
                        max_w = axis.get("maximum", 900)
                        clamped = max(min_w, min(max_w, weight))
                        f.set_variation_by_axes([clamped])
                except (OSError, AttributeError, ValueError):
                    pass
            self._cache[key] = f
        return self._cache[key]


class ArtCanvas:
    """2x supersampled Song-style rice-paper canvas with mineral ink primitives."""

    def __init__(self, logical_height: int, fonts: FontRack | None = None):
        self.w = WIDTH
        self.h = logical_height
        self.pw = WIDTH * SCALE
        self.ph = logical_height * SCALE
        self.fonts = fonts or FontRack()
        self.img = self._build_paper_base()
        self.draw = ImageDraw.Draw(self.img, "RGBA")

    def _build_paper_base(self) -> Image.Image:
        base = Image.new("RGBA", (self.pw, self.ph), rgb(PAPER_CENTER))
        ov = Image.new("RGBA", (self.pw, self.ph), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov, "RGBA")
        steps = 22
        edge_rgb = ImageColor.getrgb(PAPER_EDGE)
        for i in range(steps):
            t = 1.0 - i / steps
            alpha = round(14 * (t**1.8))
            pad_x = round(i * (self.pw * 0.022))
            pad_y = round(i * (self.ph * 0.022))
            d.rectangle(
                (pad_x, pad_y, self.pw - pad_x, self.ph - pad_y),
                outline=(*edge_rgb, alpha),
                width=max(2, round(self.pw * 0.025)),
            )
        base = Image.alpha_composite(base, ov)

        tile_sz = 256
        rng = random.Random(42)
        tile = Image.new("RGBA", (tile_sz, tile_sz), (0, 0, 0, 0))
        td = ImageDraw.Draw(tile, "RGBA")
        for _ in range(420):
            x = rng.randrange(0, tile_sz)
            y = rng.randrange(0, tile_sz)
            tone = rng.choice([(145, 134, 114, 10), (255, 252, 244, 14), (120, 114, 100, 8)])
            td.point((x, y), fill=tone)
        for _ in range(38):
            x1 = rng.randrange(0, tile_sz)
            y1 = rng.randrange(0, tile_sz)
            ang = rng.uniform(0, math.pi * 2)
            ln = rng.uniform(8, 22)
            x2 = x1 + math.cos(ang) * ln
            y2 = y1 + math.sin(ang) * ln
            td.line((x1, y1, x2, y2), fill=(158, 147, 126, 9), width=1)

        tex = Image.new("RGBA", (self.pw, self.ph), (0, 0, 0, 0))
        for ty in range(0, self.ph, tile_sz):
            for tx in range(0, self.pw, tile_sz):
                tex.paste(tile, (tx, ty))
        return Image.alpha_composite(base, tex)

    def f(self, family: str, size: int, weight: int = 400) -> ImageFont.FreeTypeFont:
        return self.fonts.get(family, size, weight)

    def text_width(
        self, value: str, family: str = "sans", size: int = 18, weight: int = 400
    ) -> float:
        return self.draw.textlength(value, font=self.f(family, size, weight)) / SCALE

    def text(
        self,
        value: str,
        x: float,
        y: float,
        size: int = 20,
        color: str | tuple = INK,
        align: str = "left",
        family: str = "sans",
        weight: int = 400,
        max_width: float | None = None,
        anchor: str | None = None,
    ):
        cur_size = size
        while (
            max_width
            and self.text_width(value, family, cur_size, weight) > max_width
            and cur_size > 11
        ):
            cur_size -= 1
        if anchor is None:
            anchor = {"left": "lt", "center": "mt", "right": "rt"}[align]
        fill = rgb(color) if isinstance(color, str) else color
        self.draw.text(
            (x * SCALE, y * SCALE),
            value,
            font=self.f(family, cur_size, weight),
            fill=fill,
            anchor=anchor,
        )

    def line(
        self, x1: float, y1: float, x2: float, y2: float, color: str | tuple, width: float = 1.0
    ):
        fill = rgb(color) if isinstance(color, str) else color
        self.draw.line(
            (x1 * SCALE, y1 * SCALE, x2 * SCALE, y2 * SCALE),
            fill=fill,
            width=max(1, round(width * SCALE)),
        )

    def rect(
        self,
        box: tuple[float, float, float, float],
        fill=None,
        outline=None,
        width: float = 1.0,
        radius: float = 0,
    ):
        x1, y1, x2, y2 = (v * SCALE for v in box)
        f_col = rgb(fill) if isinstance(fill, str) else fill
        o_col = rgb(outline) if isinstance(outline, str) else outline
        w = max(1, round(width * SCALE))
        if radius > 0:
            self.draw.rounded_rectangle(
                (x1, y1, x2, y2), radius=radius * SCALE, fill=f_col, outline=o_col, width=w
            )
        else:
            self.draw.rectangle((x1, y1, x2, y2), fill=f_col, outline=o_col, width=w)

    def card(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        fill: str = PANEL_BG,
        outline: str = BORDER_CARD,
        radius: float = 8,
        accent_top: str | None = None,
        accent_width: float = 88,
    ):
        sx1, sy1, sx2, sy2 = x1 * SCALE, (y1 + 3) * SCALE, x2 * SCALE, (y2 + 4) * SCALE
        self.draw.rounded_rectangle(
            (sx1, sy1, sx2, sy2), radius=radius * SCALE, fill=(38, 42, 35, 13)
        )
        self.rect((x1, y1, x2, y2), fill=fill, outline=outline, width=1.0, radius=radius)
        if accent_top:
            self.line(x1 + 22, y1, x1 + 22 + accent_width, y1, accent_top, width=2.4)

    def draw_song_frame(self):
        """Draw Song-edition double hairline border with restrained corner brackets."""
        self.rect((18, 18, self.w - 18, self.h - 18), fill=None, outline=BORDER_OUTER, width=1.4)
        self.rect((24, 24, self.w - 24, self.h - 24), fill=None, outline=BORDER_INNER, width=0.9)
        m = 24
        seg = 18
        for cx, cy, dx, dy in (
            (m, m, 1, 1),
            (self.w - m, m, -1, 1),
            (m, self.h - m, 1, -1),
            (self.w - m, self.h - m, -1, -1),
        ):
            self.line(cx + dx * 5, cy + dy * 5, cx + dx * (5 + seg), cy + dy * 5, GOLD, width=1.2)
            self.line(cx + dx * 5, cy + dy * 5, cx + dx * 5, cy + dy * (5 + seg), GOLD, width=1.2)

    def draw_ink_mountains(self, y_base: float = 236):
        """Paint 3-layer ink-wash blue-green mountains & warm solar halo at header right."""
        ov = Image.new("RGBA", (self.pw, self.ph), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov, "RGBA")

        sun_cx, sun_cy = 670 * SCALE, (y_base - 96) * SCALE
        for r, a in ((46, 18), (34, 34), (25, 92)):
            rr = r * SCALE
            od.ellipse(
                (sun_cx - rr, sun_cy - rr, sun_cx + rr, sun_cy + rr), fill=(214, 178, 126, a)
            )

        od.line(
            (490 * SCALE, (y_base - 72) * SCALE, 620 * SCALE, (y_base - 72) * SCALE),
            fill=(252, 249, 242, 110),
            width=3 * SCALE,
        )
        od.line(
            (690 * SCALE, (y_base - 52) * SCALE, 810 * SCALE, (y_base - 52) * SCALE),
            fill=(252, 249, 242, 95),
            width=2 * SCALE,
        )

        layers = [
            (460, 860, 74, 0.015, 0.6, 0.031, (196, 207, 193, 95)),
            (440, 880, 52, 0.019, 1.9, 0.042, (169, 188, 174, 115)),
            (425, 900, 34, 0.024, 3.1, 0.055, (132, 160, 146, 115)),
        ]
        yb = y_base * SCALE
        for lx1, lx2, amp, f1, ph, f2, col in layers:
            pts = []
            span = lx2 - lx1
            for step in range(0, span + 1, 4):
                x = lx1 + step
                env = math.sin(math.pi * (step / span)) ** 1.15
                h = (
                    amp
                    * env
                    * (0.62 + 0.28 * math.sin(step * f1 + ph) + 0.14 * math.cos(step * f2))
                )
                pts.append((x * SCALE, (y_base - max(2.0, h)) * SCALE))
            pts.append((lx2 * SCALE, yb))
            pts.append((lx1 * SCALE, yb))
            od.polygon(pts, fill=col)

        self.img = Image.alpha_composite(self.img, ov)
        self.draw = ImageDraw.Draw(self.img, "RGBA")

    def draw_header_chrome(
        self,
        badge: str,
        title_main: str,
        title_pill: str,
        title_color: str,
        subtitle: str,
        right_top: str,
        right_mid: str,
        right_bot: str,
        right_calendar_box: tuple[str, str, str] | None = None,
    ):
        self.draw_song_frame()
        self.draw_ink_mountains(238)

        self.rect((54, 46, 98, 90), fill=CINNABAR, radius=3)
        self.rect((57, 49, 95, 87), fill=None, outline="#F6E9DE", width=0.8, radius=2)
        self.text("八", 76, 58, 16, PANEL_BG, family="serif", weight=700, anchor="mm")
        self.text("字", 76, 77, 16, PANEL_BG, family="serif", weight=700, anchor="mm")

        self.line(112, 53, 112, 83, GOLD, width=1.2)
        self.text("BAZI · 子平八字", 124, 58, 16, JADE, family="sans", weight=600)
        self.text(badge, 1026, 58, 16, INK_MUTED, align="right", family="sans", weight=500)

        self.text(title_main, 54, 112, 58, title_color, family="serif", weight=700)
        main_w = self.text_width(title_main, "serif", 58, 700)
        if title_pill:
            self.pill(title_pill, 54 + main_w + 16, 129, title_color, size=16, height=30, bold=True)
        self.text(subtitle, 56, 194, 18, INK_SUB, family="sans", weight=400, max_width=560)

        if right_calendar_box:
            day_num, ym_str, lunar_str = right_calendar_box
            bx1, by1, bx2, by2 = 824, 102, 1026, 214
            self.rect((bx1, by1, bx2, by2), fill=PANEL_BG, outline=CINNABAR, width=1.3, radius=4)
            self.rect(
                (bx1 + 4, by1 + 4, bx2 - 4, by2 - 4),
                fill=None,
                outline=mix(CINNABAR, PAPER_CENTER, 0.55),
                width=0.8,
                radius=3,
            )
            self.text(ym_str, 840, 120, 15, INK_SUB, family="sans", weight=500)
            self.text(lunar_str, 840, 144, 16, CINNABAR, family="serif", weight=600, max_width=100)
            self.text("宜参考 · 忌盲从", 840, 180, 13, INK_MUTED, family="sans", weight=400)
            self.line(946, 114, 946, 202, BORDER_INNER, width=1.0)
            self.text(day_num, 986, 158, 46, CINNABAR, family="serif", weight=800, anchor="mm")
        else:
            self.text(
                right_top,
                1026,
                120,
                25,
                INK,
                align="right",
                family="serif",
                weight=700,
                max_width=400,
            )
            self.text(
                right_mid,
                1026,
                158,
                17,
                INK_SUB,
                align="right",
                family="sans",
                weight=400,
                max_width=400,
            )
            self.text(
                right_bot,
                1026,
                192,
                17,
                JADE,
                align="right",
                family="sans",
                weight=500,
                max_width=400,
            )

        self.line(54, 238, 1026, 238, BORDER_OUTER, width=1.0)
        self.line(54, 238, 146, 238, CINNABAR, width=2.4)

    def section_heading(
        self, num: str, title: str, right_hint: str, x: float, y: float, x_right: float
    ):
        self.text(num, x, y + 3, 18, CINNABAR, family="serif", weight=700)
        self.text(title, x + 36, y, 22, INK, family="serif", weight=700)
        if right_hint:
            self.text(
                right_hint, x_right, y + 5, 15, INK_MUTED, align="right", family="sans", weight=400
            )

    def pill(
        self,
        value: str,
        x: float,
        y: float,
        color: str = JADE,
        size: int = 16,
        height: int = 30,
        bold: bool = False,
        solid: bool = False,
    ) -> float:
        w = self.text_width(value, "sans", size, 600 if bold else 400) + 24
        if solid:
            self.rect((x, y, x + w, y + height), fill=color, outline=color, width=1.0, radius=4)
            txt_col = PANEL_BG
        else:
            self.rect(
                (x, y, x + w, y + height),
                fill=mix(color, PANEL_BG, 0.88),
                outline=mix(color, PANEL_BG, 0.68),
                width=1.0,
                radius=4,
            )
            txt_col = color
        self.text(
            value,
            x + w / 2,
            y + height / 2,
            size,
            txt_col,
            family="sans",
            weight=600 if bold else 500,
            anchor="mm",
        )
        return w

    def draw_score_ring(
        self,
        cx: float,
        cy: float,
        radius: float,
        score: int,
        level: str,
        sub_label: str = "/100",
        ring_width: float = 11,
    ):
        """Draw a Song-compass style radial score ring with outer dashed tick ring."""
        col = score_color(score)
        outer_r = (radius + 10) * SCALE
        pcx, pcy = cx * SCALE, cy * SCALE
        for deg in range(0, 360, 10):
            rad = math.radians(deg)
            r1 = outer_r
            r2 = outer_r + (5 if deg % 30 == 0 else 2.5) * SCALE
            self.draw.line(
                (
                    pcx + r1 * math.cos(rad),
                    pcy + r1 * math.sin(rad),
                    pcx + r2 * math.cos(rad),
                    pcy + r2 * math.sin(rad),
                ),
                fill=rgb(BORDER_OUTER if deg % 30 != 0 else GOLD, 210),
                width=max(1, round((1.4 if deg % 30 == 0 else 0.9) * SCALE)),
            )

        pr = radius * SCALE
        pw = round(ring_width * SCALE)
        bbox = (pcx - pr, pcy - pr, pcx + pr, pcy + pr)
        self.draw.arc(bbox, start=0, end=360, fill=rgb("#E4DED0"), width=pw)

        sweep = max(8, 360.0 * (score / 100.0))
        start_deg = -90
        end_deg = start_deg + sweep
        self.draw.arc(bbox, start=start_deg, end=end_deg, fill=rgb(col), width=pw)

        end_rad = math.radians(end_deg)
        ex = pcx + pr * math.cos(end_rad)
        ey = pcy + pr * math.sin(end_rad)
        dot_r = (ring_width * 0.56) * SCALE
        self.draw.ellipse(
            (ex - dot_r, ey - dot_r, ex + dot_r, ey + dot_r),
            fill=rgb(PANEL_BG),
            outline=rgb(col),
            width=round(2.5 * SCALE),
        )

        self.text(
            str(score),
            cx,
            cy - 10,
            round(radius * 0.64),
            col,
            family="serif",
            weight=800,
            anchor="mm",
        )
        self.text(
            sub_label,
            cx,
            cy + round(radius * 0.28),
            14,
            INK_MUTED,
            family="sans",
            weight=500,
            anchor="mm",
        )
        if level:
            pw_pill = self.text_width(level, "sans", 14, 600) + 20
            px = cx - pw_pill / 2
            py = cy + radius - 6
            self.rect((px, py, px + pw_pill, py + 24), fill=col, outline=col, width=1.0, radius=4)
            self.text(level, cx, py + 12, 14, PANEL_BG, family="sans", weight=600, anchor="mm")

    def draw_radar_chart(
        self,
        cx: float,
        cy: float,
        radius: float,
        dims: list[tuple[str, str]],
        scores: dict[str, int],
    ):
        """Draw a 6-axis Song-style hexagonal radar chart with mineral jade fill."""
        n = len(dims)
        pcx, pcy = cx * SCALE, cy * SCALE
        pr = radius * SCALE
        angles = [(-math.pi / 2) + (i * 2 * math.pi / n) for i in range(n)]

        for ratio, col, w in (
            (1.0, BORDER_OUTER, 1.2),
            (0.66, BORDER_INNER, 0.9),
            (0.33, BORDER_INNER, 0.8),
        ):
            pts = [(pcx + pr * ratio * math.cos(a), pcy + pr * ratio * math.sin(a)) for a in angles]
            self.draw.polygon(pts, fill=None, outline=rgb(col), width=max(1, round(w * SCALE)))

        for a in angles:
            self.draw.line(
                (pcx, pcy, pcx + pr * math.cos(a), pcy + pr * math.sin(a)),
                fill=rgb(BORDER_INNER),
                width=SCALE,
            )

        poly_pts = []
        for (k, _), a in zip(dims, angles):
            r = pr * (scores[k] / 100.0)
            poly_pts.append((pcx + r * math.cos(a), pcy + r * math.sin(a)))
        self.draw.polygon(
            poly_pts, fill=rgb(JADE, 48), outline=rgb(JADE, 225), width=round(2.2 * SCALE)
        )

        for idx, ((k, label), a) in enumerate(zip(dims, angles)):
            vx, vy = poly_pts[idx]
            vr = 4.2 * SCALE
            self.draw.ellipse(
                (vx - vr, vy - vr, vx + vr, vy + vr),
                fill=rgb(PANEL_BG),
                outline=rgb(JADE),
                width=round(2 * SCALE),
            )

            lx = cx + (radius + 26) * math.cos(a)
            ly = cy + (radius + 22) * math.sin(a)
            anchor = "mm"
            if abs(math.cos(a)) > 0.35:
                anchor = "lm" if math.cos(a) > 0 else "rm"
                lx = cx + (radius + 14) * math.cos(a)
            sc = scores[k]
            self.text(
                f"{label} {sc}", lx, ly, 14, INK_SUB, family="sans", weight=500, anchor=anchor
            )

    def draw_gradient_bar(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        score: int,
        color: str | None = None,
        track_color: str = "#E6E0D2",
    ):
        """Draw a pill-shaped horizontal progress bar with smooth mineral gradient."""
        h = y2 - y1
        rad = h / 2
        self.rect((x1, y1, x2, y2), fill=track_color, radius=rad)
        c = color or score_color(score)
        fill_w = max(h + 2, (x2 - x1) * (score / 100.0))
        px1, py1 = round(x1 * SCALE), round(y1 * SCALE)
        px2, py2 = round((x1 + fill_w) * SCALE), round(y2 * SCALE)
        bw = max(4, px2 - px1)
        bh = max(4, py2 - py1)

        grad = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        gd = ImageDraw.Draw(grad, "RGBA")
        light_col = mix(c, "#FFFFFF", 0.38)
        dark_col = ImageColor.getrgb(c)
        for ix in range(bw):
            t = ix / max(1, bw - 1)
            r = round(light_col[0] * (1 - t) + dark_col[0] * t)
            g = round(light_col[1] * (1 - t) + dark_col[1] * t)
            b = round(light_col[2] * (1 - t) + dark_col[2] * t)
            gd.line((ix, 0, ix, bh), fill=(r, g, b, 255))

        mask = Image.new("L", (bw, bh), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, bw - 1, bh - 1), radius=round(rad * SCALE), fill=255
        )
        grad.putalpha(mask)
        self.img.alpha_composite(grad, (px1, py1))

    def measure_badges(
        self, badges: list[dict], start_x: float = 78, max_x: float = 1002
    ) -> tuple[float, list[dict]]:
        """Compute wrapped positions for stratified seal badges."""
        x = start_x
        y = 0.0
        row_h = 34.0
        gap_x = 10.0
        gap_y = 10.0
        placed = []
        for b in badges:
            prefix = b.get("prefix", "")
            name = b["name"]
            pw = (self.text_width(prefix, "sans", 13, 600) + 16) if prefix else 0
            nw = self.text_width(name, "sans", 15, 500) + (28 if not prefix else 22)
            total_w = pw + nw
            if x + total_w > max_x and x > start_x:
                x = start_x
                y += row_h + gap_y
            placed.append({**b, "x": x, "y": y, "w": total_w, "pw": pw})
            x += total_w + gap_x
        return (y + row_h if placed else 0.0), placed

    def draw_badges_panel(
        self,
        y_top: float,
        num: str,
        title: str,
        right_hint: str,
        badges: list[dict],
        extra_note: str = "",
    ) -> float:
        content_h, placed = self.measure_badges(badges)
        extra_h = 42 if extra_note else 0
        panel_h = 74 + max(34, content_h) + extra_h
        y_bot = y_top + panel_h
        self.card(54, y_top, 1026, y_bot, fill=PANEL_BG, outline=BORDER_CARD, radius=8)
        self.section_heading(num, title, right_hint, 78, y_top + 18, 1002)

        base_y = y_top + 56
        for item in placed:
            ix = item["x"]
            iy = base_y + item["y"]
            iw = item["w"]
            pw = item["pw"]
            c = level_color(item.get("level", "平"))
            is_primary = item.get("primary", False)

            if is_primary:
                self.rect((ix, iy, ix + iw, iy + 34), fill=c, outline=c, width=1.0, radius=4)
                if pw:
                    self.text(
                        item["prefix"],
                        ix + pw / 2,
                        iy + 17,
                        13,
                        "#F5EFE4",
                        family="sans",
                        weight=600,
                        anchor="mm",
                    )
                    self.line(ix + pw, iy + 6, ix + pw, iy + 28, mix(PANEL_BG, c, 0.35), width=1.0)
                self.text(
                    item["name"],
                    ix + pw + (iw - pw) / 2,
                    iy + 17,
                    15,
                    PANEL_BG,
                    family="sans",
                    weight=600,
                    anchor="mm",
                )
            else:
                bg = mix(c, PANEL_BG, 0.89)
                bd = mix(c, PANEL_BG, 0.65)
                self.rect((ix, iy, ix + iw, iy + 34), fill=bg, outline=bd, width=1.0, radius=4)
                if pw:
                    self.rect(
                        (ix, iy, ix + pw, iy + 34),
                        fill=mix(c, PANEL_BG, 0.72),
                        outline=bd,
                        width=1.0,
                        radius=4,
                    )
                    self.text(
                        item["prefix"],
                        ix + pw / 2,
                        iy + 17,
                        13,
                        c,
                        family="sans",
                        weight=600,
                        anchor="mm",
                    )
                    self.text(
                        item["name"],
                        ix + pw + (iw - pw) / 2,
                        iy + 17,
                        15,
                        INK,
                        family="sans",
                        weight=500,
                        anchor="mm",
                    )
                else:
                    dr = 3.2 * SCALE
                    dcx, dcy = (ix + 13) * SCALE, (iy + 17) * SCALE
                    self.draw.ellipse((dcx - dr, dcy - dr, dcx + dr, dcy + dr), fill=rgb(c))
                    self.text(
                        item["name"],
                        ix + 22,
                        iy + 17,
                        15,
                        INK,
                        family="sans",
                        weight=500,
                        anchor="lm",
                    )

        if extra_note:
            ny = base_y + max(34, content_h) + 12
            self.line(78, ny - 4, 1002, ny - 4, BORDER_INNER, width=1.0)
            self.text(extra_note, 78, ny + 8, 16, INK_SUB, family="sans", weight=400, max_width=924)

        return y_bot

    def draw_footer(self, left_text: str, right_text: str):
        self.text(left_text, 54, self.h - 46, 14, INK_MUTED, family="sans", weight=400)
        self.text(
            right_text, 1026, self.h - 46, 14, INK_MUTED, align="right", family="sans", weight=400
        )

    def to_png_bytes(self) -> bytes:
        down = self.img.resize((self.w, self.h), Image.Resampling.LANCZOS).convert("RGB")
        buf = BytesIO()
        down.save(buf, "PNG", optimize=True)
        return buf.getvalue()
