"""Song-style rice-paper Bazi card renderer suite.

Exports:
    BaziRenderer(font_path: str = "")
        - render_bind_natal_flow(bundle: dict) -> bytes
        - render_score_overall(bundle: dict) -> bytes
        - render_year_compare(bundle: dict) -> bytes
        - render_today_score(bundle: dict) -> bytes
"""

from __future__ import annotations

import math

try:
    from .bazi_art import (
        ASH,
        BORDER_CARD,
        BORDER_INNER,
        BORDER_OUTER,
        CINNABAR,
        ELEMENT_COLORS,
        GOLD,
        INK,
        INK_MUTED,
        INK_SUB,
        JADE,
        PANEL_BG,
        PANEL_SUBTLE,
        PANEL_TINT_GREEN,
        RELATION_COLORS,
        SCALE,
        ArtCanvas,
        FontRack,
        mix,
        rgb,
        score_color,
        score_to_level,
    )
except ImportError:
    from bazi_art import (  # type: ignore[no-redef]
        ASH,
        BORDER_CARD,
        BORDER_INNER,
        BORDER_OUTER,
        CINNABAR,
        ELEMENT_COLORS,
        GOLD,
        INK,
        INK_MUTED,
        INK_SUB,
        JADE,
        PANEL_BG,
        PANEL_SUBTLE,
        PANEL_TINT_GREEN,
        RELATION_COLORS,
        SCALE,
        ArtCanvas,
        FontRack,
        mix,
        rgb,
        score_color,
        score_to_level,
    )

DIM_DEFS = [
    ("pattern", "格局层次"),
    ("career", "事业官运"),
    ("wealth", "财富运势"),
    ("love", "婚姻感情"),
    ("personality", "才智心性"),
    ("stability", "岁运安稳"),
]

_STEM_ELEMENT_MAP = {
    "甲": "木",
    "乙": "木",
    "丙": "火",
    "丁": "火",
    "戊": "土",
    "己": "土",
    "庚": "金",
    "辛": "金",
    "壬": "水",
    "癸": "水",
}


def PRIMITIVES_STEM_WX(stem: str) -> str:
    return _STEM_ELEMENT_MAP.get(stem, "土")


def _wrap_text(
    c: ArtCanvas,
    text: str,
    max_width: float,
    family: str,
    size: int,
    weight: int,
    max_lines: int | None = None,
) -> list[str]:
    """Greedy character-level wrap for CJK/mixed text within max_width."""
    if not text:
        return []
    if c.text_width(text, family, size, weight) <= max_width:
        return [text]
    lines: list[str] = []
    cur = ""
    for ch in text:
        cand = cur + ch
        if c.text_width(cand, family, size, weight) <= max_width:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines[:max_lines] if max_lines else lines


def _draw_dashed_line(
    c: ArtCanvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    color: str | tuple,
    width: float = 1.0,
    dash: float = 6.0,
    gap: float = 4.0,
):
    length = math.hypot(x2 - x1, y2 - y1)
    if length <= 0:
        return
    dx, dy = x2 - x1, y2 - y1
    pos = 0.0
    while pos < length:
        a = pos / length
        b = min(pos + dash, length) / length
        c.line(x1 + a * dx, y1 + a * dy, x1 + b * dx, y1 + b * dy, color, width=width)
        pos += dash + gap


def _draw_dashed_circle(
    c: ArtCanvas,
    cx: float,
    cy: float,
    radius: float,
    color: str | tuple,
    width: float = 1.0,
    segments: int = 18,
):
    step = 360.0 / segments
    for i in range(segments):
        a1 = math.radians(i * step)
        a2 = math.radians(i * step + step * 0.56)
        c.line(
            cx + radius * math.cos(a1),
            cy + radius * math.sin(a1),
            cx + radius * math.cos(a2),
            cy + radius * math.sin(a2),
            color,
            width=width,
        )


def _draw_swallowtail_arrow(
    c: ArtCanvas,
    start: tuple[float, float],
    end: tuple[float, float],
    relation: dict,
    *,
    show_badge: bool = True,
    annotation: str = "",
):
    """Draw a fine mineral-ink arrow with swallowtail head(s) and centered micro-capsule."""
    kind = relation["kind"]
    direction = relation.get("direction", 1)
    color = RELATION_COLORS.get(kind, INK_SUB)

    if direction == -1:
        start, end = end, start

    sx, sy = start
    ex, ey = end
    dx, dy = ex - sx, ey - sy
    length = max(1.0, math.hypot(dx, dy))

    if direction == 0:
        step_len = 8.0
        gap_len = 5.0
        pos = 6.0
        end_pos = length - 6.0
        while pos < end_pos:
            a = pos / length
            b = min(pos + step_len, end_pos) / length
            c.line(sx + a * dx, sy + a * dy, sx + b * dx, sy + b * dy, color, width=1.4)
            pos += step_len + gap_len
    else:
        ux, uy = dx / length, dy / length
        c.line(sx, sy, ex - ux * 4.5, ey - uy * 4.5, color, width=1.5)

    def draw_head(tail_pt: tuple[float, float], tip_pt: tuple[float, float]):
        tx, ty = tip_pt
        ang = math.atan2(ty - tail_pt[1], tx - tail_pt[0])
        wing_len = 10.5
        notch_len = 6.0
        spread = 0.44
        pts = [
            (tx * SCALE, ty * SCALE),
            (
                (tx - wing_len * math.cos(ang - spread)) * SCALE,
                (ty - wing_len * math.sin(ang - spread)) * SCALE,
            ),
            ((tx - notch_len * math.cos(ang)) * SCALE, (ty - notch_len * math.sin(ang)) * SCALE),
            (
                (tx - wing_len * math.cos(ang + spread)) * SCALE,
                (ty - wing_len * math.sin(ang + spread)) * SCALE,
            ),
        ]
        c.draw.polygon(pts, fill=rgb(color))

    draw_head(start, end)
    if direction == 0:
        draw_head(end, start)

    mid_x = (sx + ex) / 2
    mid_y = (sy + ey) / 2

    if show_badge:
        bw = c.text_width(kind, "sans", 12, 600) + 16
        bh = 22
        c.rect(
            (mid_x - bw / 2, mid_y - bh / 2, mid_x + bw / 2, mid_y + bh / 2),
            fill=mix(color, PANEL_BG, 0.90),
            outline=mix(color, PANEL_BG, 0.45),
            width=1.0,
            radius=bh / 2,
        )
        c.text(kind, mid_x, mid_y, 12, color, family="sans", weight=600, anchor="mm")

    if annotation and abs(dx) > abs(dy):
        c.text(annotation, mid_x, mid_y + 24, 13, GOLD, family="sans", weight=500, anchor="mm")


def _draw_glyph_medallion(
    c: ArtCanvas,
    cx: float,
    cy: float,
    glyph: str,
    element: str,
    *,
    is_day: bool = False,
):
    """Draw a soft rice-paper halo + five-element micro-ring behind a 700-weight serif glyph."""
    el_col = ELEMENT_COLORS.get(element, INK)
    outer_r = 39
    inner_r = 33
    pcx, pcy = cx * SCALE, cy * SCALE
    halo_fill = mix(el_col, PANEL_BG, 0.88 if is_day else 0.92)
    halo_outline = mix(el_col, PANEL_BG, 0.42 if is_day else 0.56)
    c.draw.ellipse(
        (
            pcx - outer_r * SCALE,
            pcy - outer_r * SCALE,
            pcx + outer_r * SCALE,
            pcy + outer_r * SCALE,
        ),
        fill=halo_fill,
        outline=halo_outline,
        width=max(1, round((1.5 if is_day else 1.2) * SCALE)),
    )
    c.draw.ellipse(
        (
            pcx - inner_r * SCALE,
            pcy - inner_r * SCALE,
            pcx + inner_r * SCALE,
            pcy + inner_r * SCALE,
        ),
        fill=None,
        outline=mix(el_col, PANEL_BG, 0.72),
        width=max(1, round(0.8 * SCALE)),
    )
    c.text(glyph, cx, cy - 2, 52, el_col, family="serif", weight=700, anchor="mm")


def _solar_time_badge(chart: dict) -> str:
    st = chart.get("solarTimeInfo") or {}
    if not st.get("applied"):
        return ""
    loc = (
        st.get("location")
        or f"{abs(st.get('longitude', 120.0)):.1f}°{'E' if st.get('longitude', 120.0) >= 0 else 'W'}"
    )
    delta = round(st.get("correctionMinutes", 0.0))
    return f"真太阳时 · {loc} {delta:+d}分"


def _draw_missing_hour_pillar(c: ArtCanvas, cx: float, stem_y: float, branch_y: float):
    """Draw a restrained dashed placeholder column when birth hour is unknown."""
    x1, y1, x2, y2 = cx - 78, 322, cx + 78, 698
    c.rect((x1, y1, x2, y2), fill=PANEL_SUBTLE, outline=None, radius=8)
    for lx1, ly1, lx2, ly2 in (
        (x1 + 6, y1, x2 - 6, y1),
        (x1 + 6, y2, x2 - 6, y2),
        (x1, y1 + 6, x1, y2 - 6),
        (x2, y1 + 6, x2, y2 - 6),
    ):
        _draw_dashed_line(c, lx1, ly1, lx2, ly2, BORDER_OUTER, width=1.1, dash=6, gap=4)

    c.text("时柱 · 未知", cx, 339, 16, INK_MUTED, family="sans", weight=500, anchor="mm")

    for py, placeholder in ((stem_y, "时"), (branch_y, "辰")):
        _draw_dashed_circle(c, cx, py, 36, BORDER_OUTER, width=1.1, segments=16)
        c.text(
            placeholder,
            cx,
            py - 1,
            34,
            mix(INK_MUTED, PANEL_BG, 0.35),
            family="serif",
            weight=600,
            anchor="mm",
        )

    c.text("藏干 · 暂缺", cx, 608, 13, INK_MUTED, family="sans", weight=500, anchor="mm")
    c.text("补充时刻可看", cx, 642, 13, INK_SUB, family="sans", weight=400, anchor="mm")
    c.text("完整四柱流转", cx, 666, 13, INK_SUB, family="sans", weight=400, anchor="mm")


def _draw_dim_grid_overall(
    c: ArtCanvas, y_top: float, scores: dict, matched_rules: list[dict]
) -> float:
    """Render 2x3 Song-style warm-white cards with gradient bars and key technique weights."""
    card_w = 310.0
    card_h = 148.0
    gap_x = 21.0
    gap_y = 20.0

    for idx, (key, label) in enumerate(DIM_DEFS):
        col = idx % 3
        row = idx // 3
        cx = 54.0 + col * (card_w + gap_x)
        cy = y_top + row * (card_h + gap_y)

        sc = scores[key]
        sc_col = score_color(sc)
        lvl = score_to_level(sc)

        c.card(
            cx,
            cy,
            cx + card_w,
            cy + card_h,
            fill=PANEL_BG,
            outline=BORDER_CARD,
            radius=8,
            accent_top=sc_col,
            accent_width=84,
        )

        c.text(label, cx + 20, cy + 33, 20, INK, family="serif", weight=700, anchor="lm")
        lvl_w = c.text_width(lvl, "sans", 13, 600) + 20
        pill_x = cx + card_w - 20 - lvl_w
        c.rect(
            (pill_x, cy + 21, pill_x + lvl_w, cy + 45),
            fill=mix(sc_col, PANEL_BG, 0.88),
            outline=mix(sc_col, PANEL_BG, 0.65),
            width=1.0,
            radius=4,
        )
        c.text(lvl, pill_x + lvl_w / 2, cy + 33, 13, sc_col, family="sans", weight=600, anchor="mm")
        c.text(str(sc), pill_x - 10, cy + 31, 32, sc_col, family="serif", weight=800, anchor="rm")

        c.draw_gradient_bar(cx + 20, cy + 72, cx + card_w - 20, cy + 83, sc, color=sc_col)

        rel_tags = []
        for r in sorted(
            matched_rules, key=lambda x: abs(x.get("impact", {}).get(key, 0)), reverse=True
        ):
            v = r.get("impact", {}).get(key, 0)
            if v != 0:
                rel_tags.append((f"{r['shortName']}({'+' if v > 0 else ''}{v})", v > 0))

        c.line(cx + 20, cy + 100, cx + card_w - 20, cy + 100, BORDER_INNER, width=0.8)
        if rel_tags:
            shown = rel_tags[:2]
            tx = cx + 20
            ty = cy + 122
            for t_idx, (tag_txt, is_pos) in enumerate(shown):
                if t_idx > 0:
                    sep = " · "
                    c.text(sep, tx, ty, 14, INK_MUTED, family="sans", weight=400, anchor="lm")
                    tx += c.text_width(sep, "sans", 14, 400)
                t_col = JADE if is_pos else CINNABAR
                max_rem = max(60.0, cx + card_w - 20 - tx)
                c.text(
                    tag_txt,
                    tx,
                    ty,
                    14,
                    t_col,
                    family="sans",
                    weight=500,
                    anchor="lm",
                    max_width=max_rem,
                )
                tx += min(max_rem, c.text_width(tag_txt, "sans", 14, 500))
        else:
            c.text(
                "命局基本盘平稳",
                cx + 20,
                cy + 122,
                14,
                INK_MUTED,
                family="sans",
                weight=400,
                anchor="lm",
            )

    return y_top + 2 * card_h + gap_y


def _format_delta(delta: int, prefix: str = "") -> str:
    if delta > 0:
        core = f"▲+{delta}"
    elif delta < 0:
        core = f"▼{delta}"
    else:
        core = "持平"
    return f"{prefix} {core}".strip() if prefix else core


def _delta_color(delta: int) -> str:
    if delta > 0:
        return JADE
    if delta < 0:
        return CINNABAR
    return ASH


def _trend_word(delta: int) -> str:
    if delta >= 5:
        return "跃升"
    if delta > 0:
        return "稳升"
    if delta == 0:
        return "持平"
    if delta <= -5:
        return "承压"
    return "回落"


def _draw_transition_medallion(canvas: ArtCanvas, cx: float, cy: float, delta: int):
    """Draw a gold-rimmed Song-seal circular medallion connecting Dayun and Year cards."""
    col = _delta_color(delta)
    trend = _trend_word(delta)
    delta_txt = _format_delta(delta)

    canvas.line(498, cy, 580, cy, mix(GOLD, PANEL_BG, 0.45), width=1.4)
    px, py = 582 * SCALE, cy * SCALE
    ah = 5 * SCALE
    canvas.draw.polygon(
        [(px, py), (px - ah * 1.4, py - ah), (px - ah * 1.4, py + ah)],
        fill=rgb(GOLD, 210),
    )

    pcx, pcy = cx * SCALE, cy * SCALE
    r_outer = 37.0
    pr = r_outer * SCALE
    canvas.draw.ellipse(
        (pcx - pr, pcy - pr + 2 * SCALE, pcx + pr, pcy + pr + 2 * SCALE),
        fill=(38, 42, 35, 18),
    )
    canvas.draw.ellipse(
        (pcx - pr, pcy - pr, pcx + pr, pcy + pr),
        fill=rgb(PANEL_BG),
        outline=rgb(GOLD),
        width=max(2, round(1.8 * SCALE)),
    )
    pr_in = (r_outer - 4.5) * SCALE
    canvas.draw.ellipse(
        (pcx - pr_in, pcy - pr_in, pcx + pr_in, pcy + pr_in),
        fill=None,
        outline=mix(GOLD, PANEL_BG, 0.55),
        width=max(1, round(0.9 * SCALE)),
    )

    canvas.text(
        delta_txt if delta != 0 else "±0",
        cx,
        cy - 11,
        17,
        col,
        family="serif",
        weight=800,
        anchor="mm",
    )
    canvas.line(cx - 18, cy + 2, cx + 18, cy + 2, BORDER_INNER, width=0.9)
    canvas.text(trend, cx, cy + 14, 13, GOLD, family="sans", weight=600, anchor="mm")


def _draw_comparison_card(
    canvas: ArtCanvas,
    *,
    x1: float,
    x2: float,
    y1: float,
    y2: float,
    tag_label: str,
    tag_color: str,
    title: str,
    sub: str,
    score: int,
    level: str,
    score_label: str,
    delta: int,
    delta_base: str,
    detail_lines: list[tuple[str, str]],
    highlight: bool,
):
    sc_col = score_color(score)
    fill = mix(JADE, PANEL_BG, 0.93) if highlight else PANEL_BG
    outline = mix(JADE, BORDER_CARD, 0.45) if highlight else BORDER_CARD
    accent = sc_col if highlight else GOLD

    canvas.card(
        x1, y1, x2, y2, fill=fill, outline=outline, radius=8, accent_top=accent, accent_width=104
    )

    tag_w = canvas.pill(
        tag_label, x1 + 22, y1 + 17, color=tag_color, size=12, height=24, bold=True, solid=highlight
    )
    canvas.text(
        title, x1 + 22 + tag_w + 10, y1 + 17, 20, INK, family="serif", weight=700, max_width=230
    )
    canvas.text(
        sub,
        x2 - 22,
        y1 + 21,
        14,
        JADE if highlight else INK_MUTED,
        align="right",
        family="sans",
        weight=500,
        max_width=150,
    )
    canvas.line(x1 + 22, y1 + 48, x2 - 22, y1 + 48, BORDER_INNER, width=0.9)

    ring_r = 46 if highlight else 42
    ring_w = 10 if highlight else 8
    canvas.draw_score_ring(
        x1 + 82, y1 + 118, ring_r, score, level, sub_label="/100", ring_width=ring_w
    )

    rx = x1 + 158
    avail_w = x2 - 22 - rx
    canvas.text(
        score_label,
        rx,
        y1 + 66,
        13,
        JADE if highlight else INK_MUTED,
        family="sans",
        weight=600 if highlight else 500,
    )

    d_col = _delta_color(delta)
    d_txt = (
        "依原局基准" if delta_base == "依原局" and delta == 0 else _format_delta(delta, delta_base)
    )
    canvas.pill(
        d_txt,
        rx,
        y1 + 88,
        color=d_col,
        size=14,
        height=28,
        bold=True,
        solid=highlight and delta != 0,
    )

    for idx, (line_txt, line_col) in enumerate(detail_lines):
        canvas.text(
            line_txt,
            rx,
            y1 + 130 + idx * 23,
            14,
            line_col,
            family="sans",
            weight=400,
            max_width=avail_w,
        )


def _parse_calendar_box(date_str: str, lunar_str: str) -> tuple[str, str, str]:
    """Build right_calendar_box=(day_num, ym_str, lunar_label) from today_info."""
    norm = date_str.replace("-", ".").replace("/", ".")
    parts = [p for p in norm.split(".") if p]
    if len(parts) >= 3:
        ym_str = f"{parts[0]}.{parts[1]}"
        day_num = parts[2].zfill(2)
    else:
        ym_str = date_str
        day_num = date_str[-2:] if len(date_str) >= 2 else date_str
    lunar_label = lunar_str if lunar_str.startswith("农历") else f"农历{lunar_str}"
    return (day_num, ym_str, lunar_label)


def _draw_yi_ji_seal(
    canvas: ArtCanvas,
    *,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    seal_char: str,
    accent: str,
    items: list[str],
):
    """Draw a Song-style jade/cinnabar Yi/Ji seal plaque with strictly bounded width."""
    h = y2 - y1
    mid_y = (y1 + y2) / 2
    canvas.rect(
        (x1, y1, x2, y2),
        fill=mix(accent, PANEL_BG, 0.91),
        outline=mix(accent, PANEL_BG, 0.64),
        width=1.0,
        radius=6,
    )
    seal_sz = h - 18
    sx1, sy1 = x1 + 10, y1 + 9
    canvas.rect(
        (sx1, sy1, sx1 + seal_sz, sy1 + seal_sz), fill=accent, outline=accent, width=1.0, radius=4
    )
    canvas.rect(
        (sx1 + 2.5, sy1 + 2.5, sx1 + seal_sz - 2.5, sy1 + seal_sz - 2.5),
        fill=None,
        outline=mix(PANEL_BG, accent, 0.30),
        width=0.7,
        radius=2.5,
    )
    canvas.text(
        seal_char,
        sx1 + seal_sz / 2,
        sy1 + seal_sz / 2,
        16,
        PANEL_BG,
        family="serif",
        weight=700,
        anchor="mm",
    )

    txt_x = sx1 + seal_sz + 12
    avail_w = (x2 - 12) - txt_x
    body = " · ".join(items) if items else "从容处之"
    canvas.text(
        body, txt_x, mid_y, 15, INK, family="sans", weight=500, max_width=avail_w, anchor="lm"
    )


class BaziRenderer:
    """Unified Song-style rice-paper renderer for all four Bazi card modes."""

    def __init__(self, font_path: str = ""):
        self.fonts = FontRack(font_path)

    def _new_canvas(self, height: int) -> ArtCanvas:
        return ArtCanvas(height, fonts=self.fonts)

    def _measure_badges(self, badges: list[dict]) -> float:
        probe = self._new_canvas(100)
        content_h, _ = probe.measure_badges(badges)
        return content_h

    def render_bind_natal_flow(self, bundle: dict) -> bytes:
        """Render the natal chart & five-element flow card (supports 4-pillar & unknown-hour 3-pillar)."""
        chart = bundle["natal_chart"]
        graph = bundle["natal_graph"]

        badges = [
            {"name": chart["pattern"]["name"], "level": "吉", "prefix": "主格", "primary": True}
        ]
        for r in bundle.get("natal_rules", []):
            badges.append({"name": r["shortName"], "level": r["level"]})

        badges_content_h = self._measure_badges(badges)
        p1_top, p1_bot = 260, 804
        p2_top, p2_bot = 824, 944
        badges_y = 964
        badges_bot = badges_y + 74 + max(34, badges_content_h)
        height = round(badges_bot + 76)

        c = self._new_canvas(height)

        day_p = chart["pillars"]["day"]
        day_color = ELEMENT_COLORS[day_p["stemWuxing"]]
        gender_cn = "乾造" if chart["gender"] == "male" else "坤造"
        has_hour = bool(chart["pillars"].get("hour")) and not chart.get("unknownHour", False)
        pillar_word = "四柱" if has_hour else "三柱（缺时辰）"
        st_badge = _solar_time_badge(chart)
        c.draw_header_chrome(
            badge="绑定成功 · 原局五行流通",
            title_main=day_p["ganZhi"],
            title_pill="日柱",
            title_color=day_color,
            subtitle=(
                f"{chart['dayMaster']}{chart['dayMasterWuxing']}日主 · {gender_cn} · "
                f"{chart['pattern']['name']} · 身{chart['dayMasterStrength']['level']}"
            ),
            right_top=f"原局{pillar_word} · {st_badge}"
            if st_badge
            else f"原局{pillar_word} · 已保存",
            right_mid=f"生辰：农历{chart['lunarText']}（已隐去阳历原日）",
            right_bot=(
                f"{chart['startAgeInfo']['years']}岁{chart['startAgeInfo']['months']}月"
                f"起运（{chart['startAgeInfo']['startSolar'][:4]}）"
            ),
        )

        # Panel 01: Natal Pillars & Flow Diagram
        c.card(54, p1_top, 1026, p1_bot, fill=PANEL_BG, outline=BORDER_CARD, radius=8)
        panel_title = "原局四柱与五行流通" if has_hour else "原局三柱与五行流通"
        panel_hint = (
            "天干在上 · 地支在下 · 附十神与藏干" if has_hour else "天干在上 · 地支在下 · 时柱待补"
        )
        c.section_heading("01", panel_title, panel_hint, 78, p1_top + 18, 1002)

        centers = [208, 444, 680, 916]
        stem_y = 402
        branch_y = 556

        day_cx = centers[2]
        c.rect(
            (day_cx - 96, 320, day_cx + 96, 700),
            fill=PANEL_TINT_GREEN,
            outline=mix(JADE, BORDER_CARD, 0.45),
            width=1.0,
            radius=8,
        )
        c.line(day_cx - 56, 320, day_cx + 56, 320, JADE, width=2.2)

        for label, ly in (("干", stem_y), ("支", branch_y)):
            c.rect(
                (68, ly - 13, 94, ly + 13),
                fill=mix(GOLD, PANEL_BG, 0.88),
                outline=mix(GOLD, BORDER_CARD, 0.55),
                width=0.8,
                radius=13,
            )
            c.text(label, 81, ly, 13, INK_SUB, family="serif", weight=700, anchor="mm")

        pillar_keys = ("year", "month", "day", "hour")
        pillar_objs = [chart["pillars"][k] for k in pillar_keys if chart["pillars"].get(k)]
        cols = graph["columns"]

        for idx, col in enumerate(cols):
            pobj = pillar_objs[idx]
            cx = centers[idx]
            is_day = idx == 2

            title_col = JADE if is_day else INK_SUB
            c.text(
                f"{col['label']}柱 · {pobj['tenGod']}",
                cx,
                339,
                16,
                title_col,
                family="sans",
                weight=600 if is_day else 500,
                anchor="mm",
            )

            _draw_glyph_medallion(c, cx, stem_y, col["stem"], col["stem_element"], is_day=is_day)
            _draw_glyph_medallion(
                c, cx, branch_y, col["branch"], col["branch_element"], is_day=is_day
            )
            _draw_swallowtail_arrow(
                c, (cx, 446), (cx, 512), graph["vertical_edges"][idx], show_badge=True
            )

            c.text("藏干", cx, 608, 13, INK_MUTED, family="sans", weight=500, anchor="mm")
            hidden = col["hidden"]
            pill_w, pill_h, pill_gap = 52, 28, 5
            total_hw = len(hidden) * pill_w + max(0, len(hidden) - 1) * pill_gap
            start_hx = cx - total_hw / 2
            hy = 623

            for n, item in enumerate(hidden):
                hx = start_hx + n * (pill_w + pill_gap)
                ec = ELEMENT_COLORS.get(item["element"], INK_SUB)
                is_main_qi = item.get("qi") == "本气" or n == 0
                if is_main_qi:
                    c.rect(
                        (hx, hy, hx + pill_w, hy + pill_h), fill=ec, outline=ec, width=1.0, radius=4
                    )
                    txt_col = PANEL_BG
                else:
                    c.rect(
                        (hx, hy, hx + pill_w, hy + pill_h),
                        fill=PANEL_BG,
                        outline=mix(ec, PANEL_BG, 0.35),
                        width=1.0,
                        radius=4,
                    )
                    txt_col = ec
                c.text(
                    item["stem"] + item["element"],
                    hx + pill_w / 2,
                    hy + pill_h / 2,
                    14,
                    txt_col,
                    family="sans",
                    weight=600 if is_main_qi else 500,
                    anchor="mm",
                )

            c.text(
                f"{pobj['diShi']} · {pobj['nayin']}",
                cx,
                675,
                14,
                INK_SUB,
                family="sans",
                weight=400,
                anchor="mm",
            )

            # Inter-pillar horizontal arrows only between present adjacent pillars
            if idx < len(cols) - 1 and idx < len(graph.get("stem_edges", [])):
                next_cx = centers[idx + 1]
                x1, x2 = cx + 52, next_cx - 52
                _draw_swallowtail_arrow(
                    c, (x1, stem_y), (x2, stem_y), graph["stem_edges"][idx], show_badge=True
                )
                ann = graph.get("branch_annotations", [])
                _draw_swallowtail_arrow(
                    c,
                    (x1, branch_y),
                    (x2, branch_y),
                    graph["branch_edges"][idx],
                    show_badge=True,
                    annotation=ann[idx] if idx < len(ann) else "",
                )

        if not has_hour:
            _draw_missing_hour_pillar(c, centers[3], stem_y, branch_y)

        # Legend area inside Panel 01
        c.line(78, 718, 1002, 718, BORDER_INNER, width=1.0)
        c.text("图例", 78, 744, 15, INK_MUTED, family="sans", weight=500, anchor="lm")
        for kind, kx, direction in (("生", 148, 1), ("克", 312, 1), ("同气", 476, 0)):
            _draw_swallowtail_arrow(
                c,
                (kx, 744),
                (kx + 58, 744),
                {"kind": kind, "direction": direction},
                show_badge=False,
            )
            c.text(
                kind,
                kx + 70,
                744,
                15,
                RELATION_COLORS[kind],
                family="sans",
                weight=500,
                anchor="lm",
            )

        comb_raw = graph.get("combinations", "")
        comb_text = comb_raw or "原局无干合支冲"
        comb_col = GOLD if comb_raw else INK_MUTED
        c.text(
            comb_text,
            1002,
            744,
            15,
            comb_col,
            align="right",
            family="sans",
            weight=500,
            anchor="rm",
            max_width=360,
        )
        c.text(
            "横向相邻柱生克 · 纵向本柱干支生克 · 支线下标注合冲关系 · 藏干实底为本气、描边为兼气",
            78,
            776,
            14,
            INK_MUTED,
            family="sans",
            weight=400,
            anchor="lm",
        )

        # Panel 02: Five-Element Flow Summary & YongShen / TiaoHou
        c.card(
            54,
            p2_top,
            1026,
            p2_bot,
            fill=PANEL_TINT_GREEN,
            outline=mix(JADE, BORDER_CARD, 0.55),
            radius=8,
            accent_top=JADE,
            accent_width=104,
        )
        c.text("02", 78, p2_top + 32, 18, JADE, family="serif", weight=700, anchor="lm")
        c.text(
            "五行流通与喜用", 114, p2_top + 31, 22, JADE, family="serif", weight=700, anchor="lm"
        )
        c.text(
            chart["natalFlow"]["display_summary"],
            304,
            p2_top + 31,
            21,
            INK,
            family="serif",
            weight=700,
            anchor="lm",
            max_width=698,
        )
        c.line(78, p2_top + 62, 1002, p2_top + 62, mix(JADE, BORDER_INNER, 0.58), width=1.0)

        ys = chart["yongShen"]
        row2_y = p2_top + 91
        px = 78.0
        c.text("喜用：", px, row2_y, 16, INK_SUB, family="sans", weight=500, anchor="lm")
        px += 52
        for w in ys["xiWuxing"]:
            px += (
                c.pill(
                    w, px, row2_y - 14, ELEMENT_COLORS.get(w, JADE), size=15, height=28, bold=True
                )
                + 8
            )
        px += 16
        c.text("忌神：", px, row2_y, 16, INK_SUB, family="sans", weight=500, anchor="lm")
        px += 52
        for w in ys["jiWuxing"]:
            px += c.pill(w, px, row2_y - 14, CINNABAR, size=15, height=28, bold=True) + 8

        th = ys["tiaoHou"]
        th_text = (
            f"调候：{th['needWuxing']}（{'已得' if th['satisfied'] else '待补'}）"
            if th.get("needWuxing")
            else f"调候：{th['season']}"
        )
        c.text(
            th_text,
            1002,
            row2_y,
            16,
            JADE if th.get("satisfied") else GOLD,
            family="sans",
            weight=600,
            anchor="rm",
        )

        # Panel 03: Stratified Pattern & Technique Badges
        c.draw_badges_panel(
            badges_y,
            "03",
            "原局格局与技法简述",
            "可用 /八字 评分 查看各维度打分",
            badges,
        )
        c.draw_footer("BAZI · /八字 绑定", "子平八字通用计算 · 原局流通图")
        return c.to_png_bytes()

    def render_score_overall(self, bundle: dict) -> bytes:
        """Render the overall natal score & six-dimension radar card."""
        chart = bundle["natal_chart"]
        ov = bundle["overall_res"]
        has_hour = bool(chart["pillars"].get("hour")) and not chart.get("unknownHour", False)

        badges = [
            {"name": chart["pattern"]["name"], "level": "吉", "prefix": "主格", "primary": True}
        ]
        for r in bundle.get("natal_rules", []):
            badges.append({"name": r["shortName"], "level": r["level"]})

        badges_content_h = self._measure_badges(badges)
        warn_offset = 54 if not has_hour else 0
        p1_top, p1_bot = 260 + warn_offset, 602 + warn_offset
        s2_head_y = 626 + warn_offset
        grid_y = 668 + warn_offset
        grid_bot = grid_y + 2 * 148 + 20
        badges_y = grid_bot + 26
        badges_bot = badges_y + 74 + max(34, badges_content_h)
        height = round(badges_bot + 76)

        c = self._new_canvas(height)

        pillars_str = " ".join(
            chart["pillars"][k]["ganZhi"]
            for k in ("year", "month", "day", "hour")
            if chart["pillars"].get(k)
        )
        pillar_scope = "四柱" if has_hour else "三柱"
        day_p = chart["pillars"]["day"]
        st_badge = _solar_time_badge(chart)
        c.draw_header_chrome(
            badge="原局综合评分",
            title_main="综合评分",
            title_pill="原局总论",
            title_color=INK,
            subtitle=f"{day_p['ganZhi']}日柱 · {pillar_scope} {pillars_str} · {'乾造' if chart['gender'] == 'male' else '坤造'}",
            right_top=f"{chart['pattern']['name']} · 身{chart['dayMasterStrength']['level']}",
            right_mid=(
                f"同党占比 {chart['dayMasterStrength']['score']}% · "
                f"{'得令' if chart['dayMasterStrength']['deLing'] else '失令'}"
                + (f" · {st_badge}" if st_badge else "")
            ),
            right_bot=f"喜用：{'/'.join(chart['yongShen']['xiWuxing'])}  |  忌：{'/'.join(chart['yongShen']['jiWuxing'])}",
        )

        if not has_hour:
            c.rect(
                (54, 256, 1026, 298),
                fill=mix(CINNABAR, PANEL_BG, 0.90),
                outline=mix(CINNABAR, BORDER_CARD, 0.50),
                width=1.0,
                radius=6,
            )
            c.pill("缺时辰提醒", 70, 265, CINNABAR, size=13, height=24, bold=True)
            c.text(
                "未提供出生时刻（当前按三柱推演），部分时柱技法已跳过，评分准度有所下降",
                172,
                277,
                15,
                CINNABAR,
                family="sans",
                weight=500,
                anchor="lm",
                max_width=840,
            )

        # Panel 01: Golden Left-Ring + Right-Radar Composition
        c.card(54, p1_top, 1026, p1_bot, fill=PANEL_BG, outline=BORDER_CARD, radius=8)
        c.section_heading(
            "01", "原局综合指数与六维象限", "环形罗盘综合评分 · 六维蛛网雷达", 78, p1_top + 18, 1002
        )

        c.line(636, 326 + warn_offset, 636, 578 + warn_offset, BORDER_INNER, width=1.0)
        c.draw_score_ring(
            172,
            444 + warn_offset,
            74,
            ov["avgScore"],
            ov["level"],
            sub_label="/100",
            ring_width=11,
        )

        tx = 280
        tw = 334
        summary_title = (
            f"日主{chart['dayMaster']}({chart['dayMasterWuxing']})生于{chart['pillars']['month']['branch']}月 · "
            f"{chart['pattern']['name']}"
        )
        c.text(
            summary_title,
            tx,
            344 + warn_offset,
            19,
            INK,
            family="serif",
            weight=700,
            anchor="lm",
            max_width=tw,
        )

        direction_text = "顺行大运" if chart["startAgeInfo"]["isForward"] else "逆行大运"
        strength_line = (
            f"身{chart['dayMasterStrength']['level']}（同党占比{chart['dayMasterStrength']['score']}%），"
            f"{'得月令生扶' if chart['dayMasterStrength']['deLing'] else '失月令'} · {direction_text}"
        )
        c.text(
            strength_line,
            tx,
            376 + warn_offset,
            15,
            INK_SUB,
            family="sans",
            weight=500,
            anchor="lm",
            max_width=tw,
        )

        top_good = [r["shortName"] for r in bundle.get("natal_rules", []) if r["level"] == "吉"][:2]
        top_warn = [
            r["shortName"] for r in bundle.get("natal_rules", []) if r["level"] in ("凶", "警示")
        ][:2]
        good_str = f"得「{'、'.join(top_good)}」助益" if top_good else "命局整体气象平和"
        warn_str = f"留意「{'、'.join(top_warn)}」" if top_warn else "宜顺势而行、稳健守成"
        c.text(
            good_str,
            tx,
            412 + warn_offset,
            15,
            JADE if top_good else INK_SUB,
            family="sans",
            weight=500,
            anchor="lm",
            max_width=tw,
        )
        c.text(
            warn_str,
            tx,
            438 + warn_offset,
            15,
            CINNABAR if top_warn else INK_MUTED,
            family="sans",
            weight=400,
            anchor="lm",
            max_width=tw,
        )

        th = chart["yongShen"]["tiaoHou"]
        th_col = JADE if th.get("satisfied") else GOLD
        th_lines = _wrap_text(c, th["note"], tw - 28, "sans", 14, 400, max_lines=2)
        box_top = 468 + warn_offset
        box_bot = box_top + 42 + len(th_lines) * 24 + 8
        c.rect(
            (tx, box_top, tx + tw, box_bot),
            fill=PANEL_TINT_GREEN if th.get("satisfied") else mix(GOLD, PANEL_BG, 0.91),
            outline=mix(th_col, BORDER_CARD, 0.48),
            width=1.0,
            radius=6,
        )
        c.pill("调候提示", tx + 12, box_top + 10, th_col, size=12, height=22, bold=True)
        c.text(
            th["season"],
            tx + tw - 12,
            box_top + 21,
            13,
            th_col,
            family="sans",
            weight=500,
            anchor="rm",
        )
        for l_idx, line_txt in enumerate(th_lines):
            c.text(
                line_txt,
                tx + 14,
                box_top + 50 + l_idx * 24,
                14,
                INK_SUB,
                family="sans",
                weight=400,
                anchor="lm",
            )

        c.draw_radar_chart(831, 456 + warn_offset, 92, DIM_DEFS, ov["scores"])

        c.section_heading(
            "02",
            "六大维度分项评分",
            "基于原局十神分布、旺衰调候与古籍技法权重实算",
            54,
            s2_head_y,
            1026,
        )
        _draw_dim_grid_overall(c, grid_y, ov["scores"], bundle.get("natal_rules", []))

        c.draw_badges_panel(
            badges_y,
            "03",
            "原局格局与技法简述",
            "可用 /八字 <年份> 查看指定流年与大运评分",
            badges,
        )
        c.draw_footer("BAZI · /八字 评分", "子平八字通用计算 · 原局六维评分")
        return c.to_png_bytes()

    def render_year_compare(self, bundle: dict) -> bytes:
        """Render the Song-style dynamic annual vs. Dayun (or child-limit) comparison card."""
        chart = bundle["year_chart"]
        dy = chart.get("selectedDayun")
        ln = chart["selectedLiunian"]
        ov_res = bundle["overall_res"]
        dy_res = bundle.get("dayun_res") or ov_res
        yr_res = bundle["year_res"]

        year_val = bundle.get("target_year") or ln["year"]
        is_child_limit = (dy is None) or bool(dy.get("isChildLimit"))

        badges = [
            {"name": chart["pattern"]["name"], "level": "吉", "prefix": "主格", "primary": True}
        ]
        for b in bundle.get("year_badges", []):
            badges.append({"name": b["shortName"], "level": b["level"], "prefix": b["layer"]})

        badge_content_h = self._measure_badges(badges)
        badges_panel_h = 74 + max(34, badge_content_h)

        sec1_heading_y = 256
        cards_y1, cards_y2 = 294, 498
        sec2_heading_y = 522
        matrix_y1 = 560
        row_h = 54
        matrix_y2 = matrix_y1 + 42 + len(DIM_DEFS) * row_h + 14
        badges_y1 = matrix_y2 + 24
        badges_y2 = badges_y1 + badges_panel_h
        height = round(badges_y2) + 74

        canvas = self._new_canvas(height)

        pillars_str = " ".join(
            chart["pillars"][k]["ganZhi"]
            for k in ("year", "month", "day", "hour")
            if chart["pillars"].get(k)
        )
        xi_str = " / ".join(chart["yongShen"]["xiWuxing"])

        if is_child_limit:
            header_badge = "流年与童限底盘评分"
            header_sub = f"童限阶段（未起大运 · {ln['age']}岁） · {chart['pattern']['name']}"
            header_right_bot = f"童限依原局底盘 · 流年主气 {ln['mainHiddenTenGod']}"
        else:
            header_badge = "流年与关联大运评分"
            header_sub = f"关联大运 {dy['ganZhi']}（{dy['startYear']}–{dy['endYear']} · {ln['age']}岁） · {chart['pattern']['name']}"
            header_right_bot = (
                f"大运主气 {dy['mainHiddenTenGod']} · 流年主气 {ln['mainHiddenTenGod']}"
            )

        canvas.draw_header_chrome(
            badge=header_badge,
            title_main=f"{year_val} {ln['ganZhi']}",
            title_pill=f"{ln['tenGod']}流年",
            title_color=ELEMENT_COLORS[ln["stemWuxing"]],
            subtitle=header_sub,
            right_top=(
                f"{chart['pillars']['day']['ganZhi']}日柱 · "
                f"{'乾造' if chart['gender'] == 'male' else '坤造'} · 喜用 {xi_str}"
            ),
            right_mid=f"原局四柱：{pillars_str}"
            if chart["pillars"].get("hour")
            else f"原局三柱：{pillars_str}",
            right_bot=header_right_bot,
        )

        # 01 Dual couplet summary cards + gold transition medallion
        sec1_hint = (
            "左呈童限原局底盘 · 中衔流转趋向 · 右高亮当年实算"
            if is_child_limit
            else "左呈关联大运底盘 · 中衔流转趋向 · 右高亮当年实算"
        )
        canvas.section_heading("01", "岁运双联总分对比", sec1_hint, 54, sec1_heading_y, 1026)

        yr_delta_vs_base = yr_res["avgScore"] - dy_res["avgScore"]
        yr_delta_vs_natal = yr_res["avgScore"] - ov_res["avgScore"]

        if is_child_limit:
            start_info = chart["startAgeInfo"]
            _draw_comparison_card(
                canvas,
                x1=54,
                x2=498,
                y1=cards_y1,
                y2=cards_y2,
                tag_label="童限",
                tag_color=GOLD,
                title="童限 · 依原局底盘",
                sub=f"{ln['age']}岁 · 未起大运",
                score=dy_res["avgScore"],
                level=dy_res["level"],
                score_label="原局底盘指数",
                delta=0,
                delta_base="依原局",
                detail_lines=[
                    (f"起运：{start_info['years']}岁{start_info['months']}月起运", INK_SUB),
                    (f"交运年份：{start_info['startSolar'][:4]}年", INK_SUB),
                    (f"原局底盘：{ov_res['avgScore']}分（{ov_res['level']}）", INK_MUTED),
                ],
                highlight=False,
            )
            delta_base_word = "较原局"
        else:
            dy_delta_vs_natal = dy_res["avgScore"] - ov_res["avgScore"]
            _draw_comparison_card(
                canvas,
                x1=54,
                x2=498,
                y1=cards_y1,
                y2=cards_y2,
                tag_label="大运",
                tag_color=GOLD,
                title=f"关联大运 · {dy['ganZhi']}",
                sub=f"{dy['startYear']}–{dy['endYear']} · {dy['tenGod']}",
                score=dy_res["avgScore"],
                level=dy_res["level"],
                score_label="大运综合指数",
                delta=dy_delta_vs_natal,
                delta_base="较原局",
                detail_lines=[
                    (
                        f"运干 {dy['stem']}({dy['stemWuxing']}) · 运支 {dy['branch']}({dy['branchWuxing']})",
                        INK_SUB,
                    ),
                    (f"行运地势：{dy['diShi']} · 纳音{dy['nayin']}", INK_SUB),
                    (f"原局底盘：{ov_res['avgScore']}分（{ov_res['level']}）", INK_MUTED),
                ],
                highlight=False,
            )
            delta_base_word = "较大运"

        _draw_comparison_card(
            canvas,
            x1=582,
            x2=1026,
            y1=cards_y1,
            y2=cards_y2,
            tag_label="当年",
            tag_color=JADE,
            title=f"{year_val} · {ln['ganZhi']}",
            sub=f"{ln['age']}岁 · {ln['tenGod']}/{ln['mainHiddenTenGod']}",
            score=yr_res["avgScore"],
            level=yr_res["level"],
            score_label="流年综合指数",
            delta=yr_delta_vs_base,
            delta_base=delta_base_word,
            detail_lines=[
                (
                    f"岁君 {ln['stem']}({ln['stemWuxing']}) · 太岁 {ln['branch']}({ln['branchWuxing']})",
                    INK,
                ),
                (f"流年地势：{ln['diShi']} · 纳音{ln['nayin']}", INK_SUB),
                (
                    f"较原局底盘：{'+' if yr_delta_vs_natal > 0 else ''}{yr_delta_vs_natal}分（{ov_res['avgScore']}→{yr_res['avgScore']}）"
                    if yr_delta_vs_natal != 0
                    else f"较原局底盘：持平（{ov_res['avgScore']}分）",
                    JADE
                    if yr_delta_vs_natal > 0
                    else CINNABAR
                    if yr_delta_vs_natal < 0
                    else INK_MUTED,
                ),
            ],
            highlight=True,
        )

        _draw_transition_medallion(
            canvas, cx=540, cy=(cards_y1 + cards_y2) / 2, delta=yr_delta_vs_base
        )

        # 02 Six-dimension dual-track comparison matrix
        base_track_name = "童限原局" if is_child_limit else "关联大运"
        base_col_name = "底盘分" if is_child_limit else "大运分"
        canvas.section_heading(
            "02",
            "六大维度双轨对比",
            f"上轨素墨灰 = {base_track_name}  ·  下轨渐变条 = {year_val} 当年",
            54,
            sec2_heading_y,
            1026,
        )
        canvas.card(54, matrix_y1, 1026, matrix_y2, fill=PANEL_BG, outline=BORDER_CARD, radius=8)

        col_header_y = matrix_y1 + 20
        bar_x1, bar_x2 = 210, 712
        col_dy_x = 776
        col_yr_x = 858
        col_pill_cx = 958

        canvas.text("维度", 82, col_header_y, 13, INK_MUTED, family="sans", weight=500, anchor="lm")
        canvas.text(
            "双轨分值走势（0 – 100）",
            bar_x1,
            col_header_y,
            13,
            INK_MUTED,
            family="sans",
            weight=500,
            anchor="lm",
        )
        canvas.text(
            base_col_name,
            col_dy_x,
            col_header_y,
            13,
            INK_MUTED,
            family="sans",
            weight=500,
            anchor="mm",
        )
        canvas.text(
            "当年分", col_yr_x, col_header_y, 13, INK_MUTED, family="sans", weight=500, anchor="mm"
        )
        canvas.text(
            "涨跌幅度",
            col_pill_cx,
            col_header_y,
            13,
            INK_MUTED,
            family="sans",
            weight=500,
            anchor="mm",
        )
        canvas.line(74, matrix_y1 + 36, 1006, matrix_y1 + 36, BORDER_INNER, width=0.9)

        bw = bar_x2 - bar_x1
        for idx, (key, label) in enumerate(DIM_DEFS):
            ry = matrix_y1 + 42 + idx * row_h
            if idx % 2 == 0:
                canvas.rect((70, ry + 3, 1010, ry + row_h - 3), fill=PANEL_SUBTLE, radius=5)

            d_sc = dy_res["scores"][key]
            y_sc = yr_res["scores"][key]
            delta = y_sc - d_sc
            y_col = score_color(y_sc)
            d_col = _delta_color(delta)
            mid_y = ry + row_h / 2

            canvas.text(label, 82, mid_y, 18, INK, family="serif", weight=700, anchor="lm")

            dy_bar_y1, dy_bar_y2 = mid_y - 12, mid_y - 4
            canvas.rect((bar_x1, dy_bar_y1, bar_x2, dy_bar_y2), fill="#E6E0D2", radius=4)
            dy_fill_w = max(10.0, bw * (d_sc / 100.0))
            canvas.rect((bar_x1, dy_bar_y1, bar_x1 + dy_fill_w, dy_bar_y2), fill=ASH, radius=4)

            yr_bar_y1, yr_bar_y2 = mid_y + 1, mid_y + 13
            canvas.draw_gradient_bar(bar_x1, yr_bar_y1, bar_x2, yr_bar_y2, y_sc)

            canvas.text(f"{d_sc}", col_dy_x, mid_y, 16, ASH, family="sans", weight=500, anchor="mm")
            canvas.text(
                "·",
                (col_dy_x + col_yr_x) / 2,
                mid_y,
                16,
                BORDER_OUTER,
                family="sans",
                weight=600,
                anchor="mm",
            )
            canvas.text(
                f"{y_sc}", col_yr_x, mid_y, 20, y_col, family="serif", weight=800, anchor="mm"
            )

            cap_w, cap_h = 84, 26
            cap_x1 = col_pill_cx - cap_w / 2
            cap_y1 = mid_y - cap_h / 2
            canvas.rect(
                (cap_x1, cap_y1, cap_x1 + cap_w, cap_y1 + cap_h),
                fill=mix(d_col, PANEL_BG, 0.88),
                outline=mix(d_col, PANEL_BG, 0.62),
                width=1.0,
                radius=4,
            )
            canvas.text(
                _format_delta(delta),
                col_pill_cx,
                mid_y,
                14,
                d_col,
                family="sans",
                weight=600,
                anchor="mm",
            )

        # 03 Stratified badges panel
        canvas.draw_badges_panel(
            badges_y1,
            "03",
            "格局与技法简述（按激活层级）",
            "主格统领 · 原局底盘 · 大运引动 · 当年触发"
            if not is_child_limit
            else "主格统领 · 原局底盘 · 当年触发",
            badges,
        )

        canvas.draw_footer(f"BAZI · /八字 {year_val}", "子平八字通用计算 · 岁运逐层对比")
        return canvas.to_png_bytes()

    render_year_2026 = render_year_compare

    def render_today_score(self, bundle: dict) -> bytes:
        """Render the today-only fortune note card (strictly zero Dayun/Liunian/Liumonth displays)."""
        chart = bundle["natal_chart"]
        ti = bundle["today_info"]
        t_res = ti["res"]
        day_p = chart["pillars"]["day"]

        badges: list[dict] = []
        for b in ti.get("badges", []):
            name = b["name"]
            if any(k in name for k in ("岁运", "大运", "流年", "流月")):
                continue
            scope = b.get("scope", "底盘")
            is_primary = scope == "主格"
            prefix = "今日" if scope == "今日新触发" else scope
            badges.append(
                {
                    "prefix": prefix,
                    "name": name,
                    "level": b.get("level", "平"),
                    "primary": is_primary,
                }
            )

        badge_content_h = self._measure_badges(badges)
        badges_panel_h = 74 + max(34, badge_content_h)

        hero_y1, hero_y2 = 258, 492
        sec2_heading_y = 516
        grid_y1 = 554
        card_w, card_h = 310, 146
        gap_x, gap_y = 21, 18
        grid_y2 = grid_y1 + 2 * card_h + gap_y
        badges_y1 = grid_y2 + 24
        badges_y2 = badges_y1 + badges_panel_h
        height = round(badges_y2) + 74

        canvas = self._new_canvas(height)

        cal_box = _parse_calendar_box(ti["date"], ti["lunar"])
        canvas.draw_header_chrome(
            badge="今日运势 · 岁时雅笺",
            title_main="今日运势",
            title_pill="",
            title_color=INK,
            subtitle=(
                f"{day_p['ganZhi']}日柱 · {'乾造' if chart['gender'] == 'male' else '坤造'} · "
                f"日主{chart['dayMaster']}({chart['dayMasterWuxing']}) · 今日主星：{ti['dayGod']}"
            ),
            right_top="",
            right_mid="",
            right_bot="",
            right_calendar_box=cal_box,
        )
        title_w = canvas.text_width("今日运势", "serif", 58, 700)
        canvas.pill(
            f"{ti['dayGZ']}日 · {ti['dayGod']}",
            54 + title_w + 16,
            129,
            color=JADE,
            size=16,
            height=30,
            bold=True,
        )

        # 01 Today's overall score ring + Ten-God theme + brief explanation + Jade/Cinnabar Yi/Ji seals
        sc_col = score_color(t_res["avgScore"])
        canvas.card(
            54,
            hero_y1,
            1026,
            hero_y2,
            fill=PANEL_BG,
            outline=BORDER_CARD,
            radius=8,
            accent_top=sc_col,
            accent_width=104,
        )
        canvas.section_heading(
            "01",
            "今日综合评分",
            f"{ti['dayGZ']}流日与原局实时感应 · 仅呈今日",
            78,
            hero_y1 + 18,
            1002,
        )

        canvas.draw_score_ring(
            168, 392, 54, t_res["avgScore"], t_res["level"], sub_label="/100", ring_width=10
        )
        canvas.line(266, hero_y1 + 60, 266, hero_y2 - 22, BORDER_INNER, width=1.0)

        rx = 294
        r_right = 1002
        r_avail = r_right - rx

        theme_title = f"「{ti['dayGod']}」当令 · {ti['advice']['theme']}"
        canvas.text(
            theme_title, rx, hero_y1 + 62, 24, INK, family="serif", weight=700, max_width=r_avail
        )

        raw_detail = ti["advice"]["detail"].split("。")[0].strip()
        detail_line = f"{raw_detail}。" if raw_detail else ""
        wrapped = _wrap_text(canvas, detail_line, r_avail, "sans", 16, 400, max_lines=2)
        for idx, line_txt in enumerate(wrapped):
            canvas.text(
                line_txt,
                rx,
                hero_y1 + 102 + idx * 24,
                16,
                INK_SUB,
                family="sans",
                weight=400,
                max_width=r_avail,
            )

        seal_y1 = hero_y2 - 74
        seal_y2 = hero_y2 - 22
        seal_gap = 16
        seal_w = (r_avail - seal_gap) / 2
        _draw_yi_ji_seal(
            canvas,
            x1=rx,
            y1=seal_y1,
            x2=rx + seal_w,
            y2=seal_y2,
            seal_char="宜",
            accent=JADE,
            items=ti["advice"]["yi"],
        )
        _draw_yi_ji_seal(
            canvas,
            x1=rx + seal_w + seal_gap,
            y1=seal_y1,
            x2=r_right,
            y2=seal_y2,
            seal_char="忌",
            accent=CINNABAR,
            items=ti["advice"]["ji"],
        )

        # 02 Today's 6 dimensions in an elegant 2x3 card grid
        canvas.section_heading(
            "02", "今日六大维度评分", "仅呈当日各维度气运指数与核心技法", 54, sec2_heading_y, 1026
        )

        for idx, (key, label) in enumerate(DIM_DEFS):
            col = idx % 3
            row = idx // 3
            cx = 54 + col * (card_w + gap_x)
            cy = grid_y1 + row * (card_h + gap_y)
            sc = t_res["scores"][key]
            c = score_color(sc)
            lvl = score_to_level(sc)

            canvas.card(
                cx,
                cy,
                cx + card_w,
                cy + card_h,
                fill=PANEL_BG,
                outline=BORDER_CARD,
                radius=8,
                accent_top=c,
                accent_width=78,
            )

            canvas.text(label, cx + 20, cy + 28, 19, INK, family="serif", weight=700, anchor="lm")
            lvl_w = canvas.text_width(lvl, "sans", 13, 600) + 20
            pill_x = cx + card_w - 20 - lvl_w
            canvas.pill(lvl, pill_x, cy + 16, color=c, size=13, height=24, bold=True)
            canvas.text(
                str(sc), pill_x - 10, cy + 27, 27, c, family="serif", weight=800, anchor="rm"
            )

            canvas.draw_gradient_bar(cx + 20, cy + 64, cx + card_w - 20, cy + 76, sc)

            canvas.line(cx + 20, cy + 96, cx + card_w - 20, cy + 96, BORDER_INNER, width=0.8)
            rel_tags = []
            for r in sorted(
                ti.get("all_rules", []),
                key=lambda x: abs(x.get("impact", {}).get(key, 0)),
                reverse=True,
            ):
                if any(kw in r["shortName"] for kw in ("岁运", "大运", "流年", "流月")):
                    continue
                v = r.get("impact", {}).get(key, 0)
                if v != 0:
                    rel_tags.append(f"{r['shortName']}({'+' if v > 0 else ''}{v})")
            rel_txt = " · ".join(rel_tags[:2]) if rel_tags else "当日气机平稳"
            canvas.text(
                rel_txt,
                cx + 20,
                cy + 119,
                14,
                INK_SUB,
                family="sans",
                weight=400,
                max_width=card_w - 40,
                anchor="lm",
            )

        # 03 Bottom pattern & liuday-triggered technique seals
        canvas.draw_badges_panel(
            badges_y1,
            "03",
            "今日格局与流日技法简述",
            "主格统领 · 今日流日引动 · 原局底盘",
            badges,
        )

        canvas.draw_footer("BAZI · /八字 今日", "岁时雅笺 · 仅呈今日运势评分")
        return canvas.to_png_bytes()

    def render_help_card(self) -> bytes:
        """Render the large-font minimalist Song-style help guide card for `/八字`."""
        sections = [
            (
                "绑定与排盘",
                JADE,
                [
                    ("/八字 绑定 199012031030 男", "绑定生辰或四柱（可附城市校正）"),
                    ("/八字 庚午 辛巳 庚辰 辛巳 女", "支持直接输入四柱或三柱排盘"),
                    ("/八字 我的  ·  /八字 解绑", "查看或删除绑定（隐藏原生日）"),
                ],
            ),
            (
                "运势与评分",
                CINNABAR,
                [
                    ("/八字 评分", "原局综合评分（可附他人八字）"),
                    ("/八字 大运", "绑定日主当前大运与十年流年"),
                    ("/八字 今年  /  /八字 2026", "流年与关联大运对比评分"),
                    ("/八字 今日", "今日综合评分与宜忌雅笺"),
                ],
            ),
            (
                "更多用法",
                GOLD,
                [
                    ("/八字日报 开 | 关 | 状态", "群管开关每日 08:00 日报图"),
                    ("/八字 help  ·  /八字 此刻", "纯文本帮助 / 当前公共四柱"),
                ],
            ),
        ]

        card_x1, card_x2 = 54, 1026
        card_y1 = 264
        top_pad = 34
        sec_title_h = 46
        row_h = 62
        sec_gap = 26
        inner_h = (
            top_pad
            + sum(sec_title_h + len(rows) * row_h for _, _, rows in sections)
            + (len(sections) - 1) * (sec_gap * 2)
            + 24
        )
        card_y2 = card_y1 + inner_h
        total_h = round(card_y2 + 106)

        c = self._new_canvas(total_h)
        c.draw_song_frame()
        c.draw_ink_mountains(244)

        c.rect((54, 46, 100, 92), fill=CINNABAR, radius=3)
        c.rect((57, 49, 97, 89), fill=None, outline="#F6E9DE", width=0.8, radius=2)
        c.text("八", 77, 59, 17, PANEL_BG, family="serif", weight=700, anchor="mm")
        c.text("字", 77, 79, 17, PANEL_BG, family="serif", weight=700, anchor="mm")
        c.line(114, 54, 114, 84, GOLD, width=1.4)
        c.text("BAZI · 子平八字", 128, 57, 19, JADE, family="sans", weight=600)
        c.text("使用指南", 1026, 57, 19, INK_MUTED, align="right", family="sans", weight=500)

        c.text("八字指南", 54, 110, 66, INK, family="serif", weight=700)
        c.text(
            "子平八字排盘 · 运势评分 · 干支日报", 56, 196, 22, INK_SUB, family="sans", weight=400
        )
        c.text(
            "支持阳历生辰与四柱干支",
            1026,
            152,
            22,
            INK_SUB,
            align="right",
            family="sans",
            weight=500,
        )
        c.text(
            "别名 /干支 · /干支纪时法 等效",
            1026,
            194,
            21,
            JADE,
            align="right",
            family="sans",
            weight=500,
        )

        c.line(54, 244, 1026, 244, BORDER_OUTER, width=1.0)
        c.line(54, 244, 156, 244, CINNABAR, width=2.8)

        c.rect(
            (card_x1, card_y1, card_x2, card_y2),
            fill=PANEL_BG,
            outline=BORDER_CARD,
            width=1.2,
            radius=8,
        )

        y = card_y1 + top_pad
        cmd_x1 = 82
        cmd_x2 = 496
        desc_x = 522
        desc_max_w = 998 - desc_x

        for sec_idx, (sec_title, accent, rows) in enumerate(sections):
            c.rect((cmd_x1, y + 4, cmd_x1 + 5, y + 34), fill=accent, radius=2)
            c.text(sec_title, cmd_x1 + 18, y + 19, 30, INK, family="serif", weight=700, anchor="lm")
            y += sec_title_h

            for cmd_text, desc_text in rows:
                c.rect((cmd_x1, y + 6, cmd_x2, y + 54), fill=PANEL_SUBTLE, radius=6)
                c.text(
                    cmd_text,
                    cmd_x1 + 16,
                    y + 30,
                    22,
                    accent,
                    family="sans",
                    weight=600,
                    anchor="lm",
                    max_width=(cmd_x2 - cmd_x1 - 32),
                )
                c.text(
                    desc_text,
                    desc_x,
                    y + 30,
                    22,
                    INK,
                    family="sans",
                    weight=400,
                    anchor="lm",
                    max_width=desc_max_w,
                )
                y += row_h

            if sec_idx < len(sections) - 1:
                sep_y = y + sec_gap - 6
                c.rect((cmd_x1, sep_y, 998, sep_y + 1), fill=BORDER_INNER)
                y += sec_gap * 2

        c.text(
            "北京时间 UTC+8 · 立春换年 · 传统文化日常参考",
            c.w / 2,
            card_y2 + 32,
            19,
            INK_MUTED,
            family="sans",
            weight=400,
            anchor="mm",
        )
        c.draw_footer("BAZI · /八字", "子平八字排盘与干支纪时")
        return c.to_png_bytes()

    def _draw_luck_strip_table(
        self,
        c: ArtCanvas,
        y_top: float,
        title_chars: tuple[str, str],
        items: list[dict],
        *,
        is_dayun: bool,
        active_idx: int = -1,
        current_year: int = 0,
        accent: str = JADE,
    ) -> float:
        """Render horizontal 10-column Dayun or Liunian table in Song style."""
        row_h = 164 if is_dayun else 150
        y_bot = y_top + row_h
        c.card(54, y_top, 1026, y_bot, fill=PANEL_BG, outline=BORDER_CARD, radius=8)

        # Left vertical label strip
        c.rect((54, y_top, 120, y_bot), fill=PANEL_SUBTLE, outline=None, radius=8)
        c.rect((108, y_top, 120, y_bot), fill=PANEL_SUBTLE, outline=None)
        c.line(120, y_top + 10, 120, y_bot - 10, BORDER_INNER, width=1.0)
        c.text(
            title_chars[0],
            87,
            y_top + row_h * 0.36,
            24,
            accent,
            family="serif",
            weight=700,
            anchor="mm",
        )
        c.text(
            title_chars[1],
            87,
            y_top + row_h * 0.64,
            24,
            accent,
            family="serif",
            weight=700,
            anchor="mm",
        )

        cols = items[:10]
        if not cols:
            c.text("暂无数据", 573, y_top + row_h / 2, 16, INK_MUTED, anchor="mm")
            return y_bot

        grid_x1, grid_x2 = 128, 1018
        col_w = (grid_x2 - grid_x1) / len(cols)

        for i, item in enumerate(cols):
            cx1 = grid_x1 + i * col_w
            cx2 = cx1 + col_w
            cx = (cx1 + cx2) / 2
            is_active = (i == active_idx) if is_dayun else (item.get("year") == current_year)

            if is_active:
                c.rect(
                    (cx1 + 2, y_top + 6, cx2 - 2, y_bot - 6),
                    fill=mix(accent, PANEL_BG, 0.89),
                    outline=mix(accent, PANEL_BG, 0.55),
                    width=1.0,
                    radius=6,
                )
                c.line(cx1 + 14, y_top + 6, cx2 - 14, y_top + 6, accent, width=2.4)
            elif i > 0:
                c.line(cx1, y_top + 14, cx1, y_bot - 14, BORDER_INNER, width=0.7)

            if is_dayun:
                yr_txt = str(item.get("startYear", ""))
                age_txt = (
                    f"{item.get('startAge', '')}~{item.get('endAge', '')}岁"
                    if item.get("isChildLimit")
                    else f"{item.get('startAge', '')}岁"
                )
                c.text(
                    yr_txt,
                    cx,
                    y_top + 22,
                    14,
                    accent if is_active else INK_SUB,
                    family="sans",
                    weight=600 if is_active else 500,
                    anchor="mm",
                )
                c.text(
                    age_txt, cx, y_top + 41, 13, INK_MUTED, family="sans", weight=400, anchor="mm"
                )
                if item.get("isChildLimit"):
                    c.text(
                        "小", cx, y_top + 74, 24, INK_SUB, family="serif", weight=700, anchor="mm"
                    )
                    c.text(
                        "运", cx, y_top + 108, 24, INK_SUB, family="serif", weight=700, anchor="mm"
                    )
                    c.text(
                        "童限",
                        cx,
                        y_top + 142,
                        14,
                        INK_MUTED,
                        family="sans",
                        weight=500,
                        anchor="mm",
                    )
                else:
                    sc_col = ELEMENT_COLORS.get(item.get("stemWuxing", ""), INK)
                    bc_col = ELEMENT_COLORS.get(item.get("branchWuxing", ""), INK)
                    c.text(
                        item["stem"],
                        cx - 9,
                        y_top + 74,
                        28,
                        sc_col,
                        family="serif",
                        weight=700,
                        anchor="mm",
                    )
                    c.text(
                        item.get("stemTenGodShort", ""),
                        cx + 18,
                        y_top + 74,
                        13,
                        INK_SUB,
                        family="sans",
                        weight=500,
                        anchor="mm",
                    )
                    c.text(
                        item["branch"],
                        cx - 9,
                        y_top + 109,
                        28,
                        bc_col,
                        family="serif",
                        weight=700,
                        anchor="mm",
                    )
                    c.text(
                        item.get("branchMainTenGodShort", ""),
                        cx + 18,
                        y_top + 109,
                        13,
                        INK_SUB,
                        family="sans",
                        weight=500,
                        anchor="mm",
                    )
                    c.text(
                        item.get("diShi", ""),
                        cx,
                        y_top + 143,
                        14,
                        accent if is_active else INK_SUB,
                        family="sans",
                        weight=500,
                        anchor="mm",
                    )
            else:
                yr_txt = str(item.get("year", ""))
                c.text(
                    yr_txt,
                    cx,
                    y_top + 24,
                    15,
                    accent if is_active else INK_SUB,
                    family="sans",
                    weight=700 if is_active else 500,
                    anchor="mm",
                )
                sc_col = ELEMENT_COLORS.get(item.get("stemWuxing", ""), INK)
                bc_col = ELEMENT_COLORS.get(item.get("branchWuxing", ""), INK)
                c.text(
                    item["stem"],
                    cx - 9,
                    y_top + 60,
                    28,
                    sc_col,
                    family="serif",
                    weight=700,
                    anchor="mm",
                )
                c.text(
                    item.get("stemTenGodShort", ""),
                    cx + 18,
                    y_top + 60,
                    13,
                    INK_SUB,
                    family="sans",
                    weight=500,
                    anchor="mm",
                )
                c.text(
                    item["branch"],
                    cx - 9,
                    y_top + 96,
                    28,
                    bc_col,
                    family="serif",
                    weight=700,
                    anchor="mm",
                )
                c.text(
                    item.get("branchMainTenGodShort", ""),
                    cx + 18,
                    y_top + 96,
                    13,
                    INK_SUB,
                    family="sans",
                    weight=500,
                    anchor="mm",
                )
                c.text(
                    item.get("diShi", ""),
                    cx,
                    y_top + 130,
                    14,
                    accent if is_active else INK_SUB,
                    family="sans",
                    weight=500,
                    anchor="mm",
                )
                if is_active:
                    dr = 3.0 * SCALE
                    c.draw.ellipse(
                        (
                            cx * SCALE - dr,
                            (y_top + 143) * SCALE - dr,
                            cx * SCALE + dr,
                            (y_top + 143) * SCALE + dr,
                        ),
                        fill=rgb(accent),
                    )
        return y_bot

    def render_paipan_card(self, bundle: dict) -> bytes:
        """Render pure Bazi charting card: 4 pillars + five-element flow + Dayun + active Liunian."""
        chart = bundle["natal_chart"]
        graph = bundle["natal_graph"]
        has_hour = bool(chart["pillars"].get("hour")) and not chart.get("unknownHour", False)

        p1_top = 258
        p1_bot = 858
        dayun_top = p1_bot + 18
        dayun_bot = dayun_top + 164
        liunian_top = dayun_bot + 14
        liunian_bot = liunian_top + 150
        height = liunian_bot + 72

        c = self._new_canvas(height)
        gender_cn = "乾造" if chart["gender"] == "male" else "坤造"
        sa = chart["startAgeInfo"]
        dir_cn = "顺排" if sa["isForward"] else "逆排"
        cur_dy = bundle.get("active_dayun")
        cur_dy_txt = "童限" if not cur_dy or cur_dy.get("isChildLimit") else f"{cur_dy['ganZhi']}运"

        st_badge = _solar_time_badge(chart)
        c.draw_header_chrome(
            badge="专业排盘 · 干支流通",
            title_main="子平排盘",
            title_pill=gender_cn,
            title_color=INK,
            subtitle=(
                f"{chart['dayMaster']}{chart['dayMasterWuxing']}日主 · {chart['pattern']['name']} · "
                f"{bundle['current_age']}岁 · {cur_dy_txt}"
            ),
            right_top=f"农历{chart['lunarText']}",
            right_mid=f"{sa['years']}岁{sa['months']}月起运（{dir_cn}）",
            right_bot=(
                f"四柱齐全 · {st_badge}"
                if (has_hour and st_badge)
                else ("四柱齐全" if has_hour else "缺时辰（时柱以 * 占位）")
            ),
        )

        # Panel 01: Professional Four-Pillar Table + Flow Arrows
        c.card(54, p1_top, 1026, p1_bot, fill=PANEL_BG, outline=BORDER_CARD, radius=8)
        c.section_heading(
            "01",
            "四柱干支与五行流通",
            "天干生克 · 地支流转 · 藏干与神运全览",
            78,
            p1_top + 16,
            1002,
        )

        label_x = 112
        col_centers = [248, 456, 664, 872]
        cols_order = ("year", "month", "day", "hour")
        col_titles = ("年柱", "月柱", "日柱", "时柱")

        # Day pillar subtle highlight
        c.rect((col_centers[2] - 88, 304, col_centers[2] + 88, 774), fill="#EDF2EA", radius=6)
        c.line(col_centers[2] - 60, 304, col_centers[2] + 60, 304, JADE, width=2.2)

        # Table header row
        c.text("日期", label_x, 324, 15, INK_MUTED, family="sans", weight=500, anchor="mm")
        for idx, title in enumerate(col_titles):
            c.text(
                title,
                col_centers[idx],
                324,
                16,
                JADE if idx == 2 else INK_SUB,
                family="sans",
                weight=600 if idx == 2 else 500,
                anchor="mm",
            )
        c.line(78, 342, 1002, 342, BORDER_INNER, width=1.0)

        # Left attribute labels
        c.text("主星", label_x, 364, 15, INK_MUTED, anchor="mm")
        c.text("天干", label_x, 414, 15, INK_MUTED, anchor="mm")
        c.text("地支", label_x, 514, 15, INK_MUTED, anchor="mm")
        c.text("藏干", label_x, 594, 15, INK_MUTED, anchor="mm")

        attr_rows = [("星运", "diShi"), ("自坐", "ziZuo"), ("空亡", "xunKong"), ("纳音", "nayin")]
        attr_y0 = 664
        attr_rh = 27
        for r_idx, (r_label, _) in enumerate(attr_rows):
            ry = attr_y0 + r_idx * attr_rh
            if r_idx % 2 == 0:
                c.rect((78, ry - 13, 1002, ry + 13), fill=PANEL_SUBTLE, radius=3)
            c.text(r_label, label_x, ry, 15, INK_MUTED, anchor="mm")

        stem_y = 414
        branch_y = 514
        pillar_objs = [chart["pillars"].get(k) for k in cols_order]

        for idx, pobj in enumerate(pillar_objs):
            cx = col_centers[idx]
            if pobj is None:
                c.text("*", cx, 364, 18, INK_MUTED, anchor="mm")
                c.text("*", cx, stem_y, 26, INK_MUTED, anchor="mm")
                c.text("*", cx, branch_y, 26, INK_MUTED, anchor="mm")
                c.text("**", cx, 594, 16, INK_MUTED, anchor="mm")
                for r_idx in range(len(attr_rows)):
                    c.text("*", cx, attr_y0 + r_idx * attr_rh, 15, INK_MUTED, anchor="mm")
                continue

            is_day = idx == 2
            star_txt = (
                ("元男" if chart["gender"] == "male" else "元女") if is_day else pobj["tenGod"]
            )
            c.text(
                star_txt,
                cx,
                364,
                16,
                JADE if is_day else INK_SUB,
                family="sans",
                weight=600 if is_day else 500,
                anchor="mm",
            )

            sc_col = ELEMENT_COLORS.get(pobj["stemWuxing"], INK)
            bc_col = ELEMENT_COLORS.get(pobj["branchWuxing"], INK)
            c.text(pobj["stem"], cx, stem_y, 50, sc_col, family="serif", weight=700, anchor="mm")
            c.text(
                pobj["branch"], cx, branch_y, 50, bc_col, family="serif", weight=700, anchor="mm"
            )

            # Vertical stem-branch relation arrow
            _draw_swallowtail_arrow(
                c, (cx, 448), (cx, 482), graph["vertical_edges"][idx], show_badge=True
            )

            # Horizontal arrows to next pillar if present
            if idx < len(graph["columns"]) - 1 and idx < len(graph["stem_edges"]):
                nx = col_centers[idx + 1]
                _draw_swallowtail_arrow(
                    c,
                    (cx + 42, stem_y),
                    (nx - 42, stem_y),
                    graph["stem_edges"][idx],
                    show_badge=True,
                )
                ann = graph.get("branch_annotations", [])
                _draw_swallowtail_arrow(
                    c,
                    (cx + 42, branch_y),
                    (nx - 42, branch_y),
                    graph["branch_edges"][idx],
                    show_badge=True,
                    annotation=ann[idx] if idx < len(ann) else "",
                )

            # Hidden stems stacked cleanly
            for h_idx, (hs, htg) in enumerate(zip(pobj["hiddenStems"], pobj["hiddenTenGods"])):
                hy = 568 + h_idx * 26
                hc = ELEMENT_COLORS.get(PRIMITIVES_STEM_WX(hs), INK_SUB)
                c.text(hs, cx - 22, hy, 16, hc, family="serif", weight=700, anchor="mm")
                c.text(htg, cx + 10, hy, 15, INK_SUB, family="sans", weight=400, anchor="mm")

            for r_idx, (_, field_key) in enumerate(attr_rows):
                ry = attr_y0 + r_idx * attr_rh
                c.text(
                    pobj.get(field_key, ""),
                    cx,
                    ry,
                    15,
                    INK if field_key in ("diShi", "nayin") else INK_SUB,
                    family="sans",
                    weight=500 if field_key == "diShi" else 400,
                    anchor="mm",
                )

        # Flow summary & legend bar at bottom of Panel 01
        c.line(78, 782, 1002, 782, BORDER_INNER, width=1.0)
        c.text(
            f"五行流通：{chart['natalFlow']['display_summary']}",
            78,
            806,
            16,
            JADE,
            family="serif",
            weight=700,
            anchor="lm",
            max_width=640,
        )
        comb_raw = graph.get("combinations", "") or "原局无干合支冲"
        c.text(
            comb_raw,
            1002,
            806,
            14,
            GOLD if graph.get("combinations") else INK_MUTED,
            family="sans",
            weight=500,
            anchor="rm",
            max_width=300,
        )
        c.text(
            f"起运：{sa['years']}年{sa['months']}月{sa['days']}天 · 交运：{sa['startSolar']} · 青绿箭头=生 · 朱砂箭头=克 · 虚线=同气",
            78,
            835,
            14,
            INK_MUTED,
            family="sans",
            weight=400,
            anchor="lm",
            max_width=924,
        )

        # Panel 02: Dayun horizontal table
        self._draw_luck_strip_table(
            c,
            dayun_top,
            ("大", "运"),
            bundle.get("dayun_display_list", []),
            is_dayun=True,
            active_idx=bundle.get("active_dayun_index", 0),
            accent=JADE,
        )

        # Panel 03: Active Dayun's Liunian horizontal table
        self._draw_luck_strip_table(
            c,
            liunian_top,
            ("流", "年"),
            bundle.get("active_liunian_list", []),
            is_dayun=False,
            current_year=bundle.get("current_year", 0),
            accent=CINNABAR,
        )

        c.draw_footer("BAZI · 子平排盘", "干支流通 · 大运流年全览（不含评分）")
        return c.to_png_bytes()

    def render_dayun_card(self, bundle: dict) -> bytes:
        """Render current Dayun overview, six-dimension scores, 10-year Liunian, and techniques."""
        chart = bundle["natal_chart"]
        ov = bundle["overall_res"]
        dy_res = bundle["dayun_res"]
        cur_dy = bundle.get("active_dayun")
        is_child = not cur_dy or cur_dy.get("isChildLimit")

        badges = [
            {"name": chart["pattern"]["name"], "level": "吉", "prefix": "主格", "primary": True}
        ]
        for b in bundle.get("dayun_badges", []):
            badges.append({"name": b["shortName"], "level": b["level"], "prefix": b["layer"]})

        badge_h = self._measure_badges(badges)
        p1_top, p1_bot = 260, 588
        ln_head_y = 614
        ln_top = 650
        ln_bot = ln_top + 150
        badges_y = ln_bot + 24
        badges_bot = badges_y + 74 + max(34, badge_h)
        height = round(badges_bot + 74)

        c = self._new_canvas(height)
        pillars_str = " ".join(
            chart["pillars"][k]["ganZhi"]
            for k in ("year", "month", "day", "hour")
            if chart["pillars"].get(k)
        )
        xi_str = " / ".join(chart["yongShen"]["xiWuxing"])
        dy_delta = dy_res["avgScore"] - ov["avgScore"]

        if is_child:
            title_main = "童限阶段"
            title_pill = f"{cur_dy['startYear']}–{cur_dy['endYear']}" if cur_dy else "未起大运"
            title_col = GOLD
            sub = f"当前{bundle['current_age']}岁 · 尚未交入大运，依原局底盘推演"
            r_bot = "原局底盘承托"
        else:
            title_main = f"{cur_dy['ganZhi']}大运"
            title_pill = f"{cur_dy['startYear']}–{cur_dy['endYear']}"
            title_col = ELEMENT_COLORS.get(cur_dy.get("stemWuxing", ""), JADE)
            sub = (
                f"当前{bundle['current_age']}岁（{cur_dy['startAge']}–{cur_dy['endAge']}岁） · "
                f"大运 {cur_dy['tenGod']} / 星运{cur_dy['diShi']}"
            )
            r_bot = f"大运干{cur_dy['stem']}({cur_dy['stemWuxing']}) 支{cur_dy['branch']}({cur_dy['branchWuxing']})"

        c.draw_header_chrome(
            badge="当前大运 · 运势详览",
            title_main=title_main,
            title_pill=title_pill,
            title_color=title_col,
            subtitle=sub,
            right_top=(
                f"{chart['pillars']['day']['ganZhi']}日柱 · "
                f"{'乾造' if chart['gender'] == 'male' else '坤造'} · 喜用 {xi_str}"
            ),
            right_mid=f"原局：{pillars_str}",
            right_bot=r_bot,
        )

        # Panel 01: Ring + 6-dimension Dayun breakdown
        c.card(54, p1_top, 1026, p1_bot, fill=PANEL_BG, outline=BORDER_CARD, radius=8)
        c.section_heading(
            "01",
            "当前大运综合指数与六维评分",
            f"较原局底盘（{ov['avgScore']}分）对照",
            78,
            p1_top + 18,
            1002,
        )

        c.draw_score_ring(
            168, 418, 66, dy_res["avgScore"], dy_res["level"], sub_label="/100", ring_width=10
        )
        d_txt = _format_delta(dy_delta, "较原局")
        d_col = _delta_color(dy_delta)
        dw = c.text_width(d_txt, "sans", 14, 600) + 24
        c.pill(d_txt, 168 - dw / 2, 526, d_col, size=14, height=28, bold=True)

        c.line(276, 326, 276, 564, BORDER_INNER, width=1.0)

        bar_x1, bar_x2 = 418, 816
        for idx, (key, label) in enumerate(DIM_DEFS):
            ry = 334 + idx * 40
            if idx % 2 == 0:
                c.rect((296, ry - 4, 1004, ry + 28), fill=PANEL_SUBTLE, radius=4)
            sc = dy_res["scores"][key]
            base_sc = ov["scores"][key]
            diff = sc - base_sc
            c.text(label, 310, ry + 12, 16, INK, family="serif", weight=700, anchor="lm")
            c.draw_gradient_bar(bar_x1, ry + 7, bar_x2, ry + 17, sc)
            c.text(
                f"{sc}分",
                884,
                ry + 12,
                17,
                score_color(sc),
                family="serif",
                weight=800,
                anchor="rm",
            )
            diff_str = _format_delta(diff)
            c.pill(diff_str, 910, ry - 1, _delta_color(diff), size=13, height=25, bold=True)

        # Panel 02: 10-year Liunian strip inside this Dayun
        c.section_heading(
            "02",
            "本步大运十年流年速览",
            f"朱砂高亮为今年（{bundle['current_year']}）",
            54,
            ln_head_y,
            1026,
        )
        self._draw_luck_strip_table(
            c,
            ln_top,
            ("流", "年"),
            bundle.get("active_liunian_list", []),
            is_dayun=False,
            current_year=bundle.get("current_year", 0),
            accent=CINNABAR,
        )

        # Panel 03: Stratified pattern & technique seals
        c.draw_badges_panel(
            badges_y,
            "03",
            "原局与大运激活技法",
            "可用 /八字 今年 查看流年与大运对照",
            badges,
        )

        c.draw_footer("BAZI · /八字 大运", "子平八字通用计算 · 当前大运详览")
        return c.to_png_bytes()
