from datetime import date, datetime
from io import BytesIO
from pathlib import Path

from astrbot_plugin_ganzhi.bazi_cards import BaziRenderer
from astrbot_plugin_ganzhi.bazi_engine import (
    build_dayun_report,
    build_natal_report,
    build_paipan_report,
    build_today_report,
    build_year_report,
)
from astrbot_plugin_ganzhi.calendar_core import BEIJING, parse_profile
from fontTools.ttLib import TTFont
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _assert_valid_png(data: bytes) -> tuple[int, int]:
    assert data.startswith(PNG_MAGIC)
    img = Image.open(BytesIO(data))
    img.verify()
    return Image.open(BytesIO(data)).size


def test_render_all_four_cards_plus_three_pillar_and_dynamic_years():
    renderer = BaziRenderer()
    prof_4 = parse_profile("19900515 10:30 男", today=date(2026, 12, 18))
    prof_3 = parse_profile("19900515 男", today=date(2026, 12, 18))

    natal_4 = build_natal_report(prof_4)
    natal_3 = build_natal_report(prof_3)
    year_2026 = build_year_report(prof_4, 2026)
    year_2027 = build_year_report(prof_4, 2027)
    year_child = build_year_report(prof_4, 1992)
    today_dt = datetime(2026, 12, 18, 14, 0, tzinfo=BEIJING)
    today_bundle = build_today_report(prof_4, today_dt)
    paipan_4 = build_paipan_report(parse_profile("200108231230 男"), today_dt)
    paipan_3 = build_paipan_report(parse_profile("20010823"), today_dt)
    dayun_bundle = build_dayun_report(prof_4, today_dt)

    for data in (
        renderer.render_help_card(),
        renderer.render_paipan_card(paipan_4),
        renderer.render_paipan_card(paipan_3),
        renderer.render_dayun_card(dayun_bundle),
        renderer.render_bind_natal_flow(natal_4),
        renderer.render_bind_natal_flow(natal_3),
        renderer.render_score_overall(natal_4),
        renderer.render_score_overall(natal_3),
        renderer.render_year_compare(year_2026),
        renderer.render_year_compare(year_2027),
        renderer.render_year_compare(year_child),
        renderer.render_today_score(today_bundle),
    ):
        w, h = _assert_valid_png(data)
        assert w == 1080 and h > 800


def test_builtin_subset_fonts_variable_weight_and_coverage():
    fonts_dir = ROOT / "assets" / "fonts"
    for fname in ("BaziSerif.ttf", "BaziSans.ttf"):
        fpath = fonts_dir / fname
        assert fpath.is_file(), f"Missing built-in font: {fpath}"
        tt = TTFont(fpath)
        assert "fvar" in tt, f"{fname} must preserve variable fvar table"
        axes = {ax.axisTag: ax for ax in tt["fvar"].axes}
        assert "wght" in axes
        assert axes["wght"].minValue <= 400 and axes["wght"].maxValue >= 700
        cmap = tt.getBestCmap()
        required = "子平八字庚午辛巳庚辰丙寅七杀格主格原局大运当年今日宜忌▲▼·—–「」0123456789"
        missing = [ch for ch in required if ord(ch) not in cmap]
        assert not missing, f"{fname} missing glyphs: {missing}"


def test_static_font_fallback_renders_cleanly():
    static_font = ROOT / "assets" / "fonts" / "GanzhiSans.otf"
    assert static_font.is_file()
    renderer = BaziRenderer(font_path=str(static_font))
    prof = parse_profile("19900515 10:30 男", today=date(2026, 12, 18))
    data = renderer.render_bind_natal_flow(build_natal_report(prof))
    w, _ = _assert_valid_png(data)
    assert w == 1080
