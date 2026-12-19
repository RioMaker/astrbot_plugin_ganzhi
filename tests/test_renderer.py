from datetime import datetime
from io import BytesIO

from astrbot_plugin_ganzhi.calendar_core import BEIJING, Profile, parse_profile, snapshot
from astrbot_plugin_ganzhi.engine import build_report
from astrbot_plugin_ganzhi.renderer import FONT_PATH, Renderer, compact_text
from fontTools.ttLib import TTFont
from PIL import Image


def test_png_variants_and_character_coverage():
    renderer = Renderer()
    cmap = TTFont(FONT_PATH).getBestCmap()
    cal = snapshot(datetime(2026, 9, 24, 8, tzinfo=BEIJING))
    for profile, daily in (
        (None, False),
        (Profile("pillar", "辛巳", "辛巳"), False),
        (Profile("pillar", "丁未", "丁未"), False),
        (parse_profile("20010319"), False),
        (Profile("stem", "甲", "甲"), False),
        (None, True),
    ):
        report = build_report(cal, profile, daily)
        png = renderer.render(report)
        image = Image.open(BytesIO(png))
        assert image.width == 960
        assert image.height == (1500 if daily else 1240 if profile else 900)
        image.verify()
        fallback = compact_text(report)
        assert {ord(x) for x in fallback if not x.isspace()} <= set(cmap)
        if profile:
            assert "个人日运" in fallback and "以下宜忌仅针对该日主" in fallback
            assert "20010319" not in fallback and "2001-03-19" not in fallback
        else:
            assert "个人日运" not in fallback
