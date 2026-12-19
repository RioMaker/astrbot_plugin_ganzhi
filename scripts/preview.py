"""Create real rendered sample cards without an AstrBot instance."""

import json
import sys
from datetime import datetime
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))

from astrbot_plugin_ganzhi.bazi_cards import BaziRenderer  # noqa: E402
from astrbot_plugin_ganzhi.bazi_engine import (  # noqa: E402
    build_dayun_report,
    build_natal_report,
    build_paipan_report,
    build_today_report,
    build_year_report,
)
from astrbot_plugin_ganzhi.calendar_core import BEIJING, parse_profile, snapshot  # noqa: E402
from astrbot_plugin_ganzhi.engine import build_report  # noqa: E402
from astrbot_plugin_ganzhi.renderer import Renderer  # noqa: E402

out = ROOT / ".dev" / "previews"
out.mkdir(parents=True, exist_ok=True)

renderer = Renderer()
legacy_examples = []
for name, command, profile, daily in (
    ("public", "/八字 此刻（当前公共四柱）", None, False),
    ("birthday", "/八字 20010319（示例）", parse_profile("20010319"), False),
    ("daily", "/八字日报 开 → 每日 08:00 推送", None, True),
):
    cal = snapshot(datetime(2026, 10, 6, 8 if daily else 14, tzinfo=BEIJING))
    path = out / f"{name}.png"
    report = build_report(cal, profile, daily)
    path.write_bytes(renderer.render(report))
    legacy_examples.append({"command": command, "image": path.name, "instant": cal.instant})
    print(path)
    if name == "birthday":
        data = {
            "source": "lunar-python 1.4.8 + ganzhi 本地规则引擎；固定时间的真实计算结果",
            "example_profile": "20010319（演示输入，不表示当前用户已绑定）",
            "calendar": report["calendar"],
            "pillars": report["pillar_graph"]["columns"],
            "day_overview": report["day_flow"]["display_summary"],
            "current_branch_relations": report["current_flow"]["branch_relations"],
            "personal": report["personal"],
        }
        (out / "personal-data.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

bazi_renderer = BaziRenderer()
demo_4pillar = parse_profile("19900515 10:30 男")
demo_3pillar = parse_profile("19900515 男")
demo_paipan = parse_profile("200108231230 男")
demo_paipan_chengdu = parse_profile("20010823 11:30 男 成都")
demo_bazi_pillars = parse_profile("庚午 辛巳 庚辰 辛巳 女")
demo_nohour_score = parse_profile("20031201")
today_instant = datetime(2026, 12, 18, 14, 0, tzinfo=BEIJING)

bazi_specs = [
    (
        "bazi_help.png",
        "/八字（大字极简帮助指南）",
        bazi_renderer.render_help_card(),
    ),
    (
        "bazi_paipan.png",
        "/八字 200108231230（专业排盘：干支流通 + 大运 + 当前大运流年）",
        bazi_renderer.render_paipan_card(build_paipan_report(demo_paipan, today_instant)),
    ),
    (
        "bazi_paipan_chengdu.png",
        "/八字 20010823 11:30 男 成都（真太阳时校正排盘）",
        bazi_renderer.render_paipan_card(build_paipan_report(demo_paipan_chengdu, today_instant)),
    ),
    (
        "bazi_paipan_pillars.png",
        "/八字 庚午 辛巳 庚辰 辛巳 女（四柱干支直接输入排盘）",
        bazi_renderer.render_paipan_card(build_paipan_report(demo_bazi_pillars, today_instant)),
    ),
    (
        "bazi_paipan_nohour.png",
        "/八字 20010823（缺时辰三柱专业排盘）",
        bazi_renderer.render_paipan_card(
            build_paipan_report(parse_profile("20010823"), today_instant)
        ),
    ),
    (
        "bazi_dayun.png",
        "/八字 大运（绑定日主当前大运评分与十年流年）",
        bazi_renderer.render_dayun_card(build_dayun_report(demo_4pillar, today_instant)),
    ),
    (
        "bazi_score_nohour.png",
        "/八字 评分 20031201（无时辰三柱评分与准度下降提醒）",
        bazi_renderer.render_score_overall(build_natal_report(demo_nohour_score)),
    ),
    (
        "bazi_bind.png",
        "/八字 绑定 19900515 10:30 男（四柱完整模式）",
        bazi_renderer.render_bind_natal_flow(build_natal_report(demo_4pillar)),
    ),
    (
        "bazi_bind_3pillar.png",
        "/八字 绑定 19900515 男（缺时辰三柱模式）",
        bazi_renderer.render_bind_natal_flow(build_natal_report(demo_3pillar)),
    ),
    (
        "bazi_score.png",
        "/八字 评分（原局综合评分与六维雷达）",
        bazi_renderer.render_score_overall(build_natal_report(demo_4pillar)),
    ),
    (
        "bazi_year_2026.png",
        "/八字 今年 / 2026（流年与关联大运对比）",
        bazi_renderer.render_year_compare(build_year_report(demo_4pillar, 2026)),
    ),
    (
        "bazi_today.png",
        "/八字 今日（五层实算 · 仅呈今日运势）",
        bazi_renderer.render_today_score(build_today_report(demo_4pillar, today_instant)),
    ),
]

bazi_examples = []
for fname, command, png_bytes in bazi_specs:
    path = out / fname
    path.write_bytes(png_bytes)
    bazi_examples.append({"command": command, "image": fname})
    print(path)


def render_section_cards(items: list[dict]) -> str:
    return "\n".join(
        f'<article class="card">'
        f"<h3>{escape(item['command'])}</h3>"
        f'<a class="frame" href="{escape(item["image"])}" target="_blank" rel="noopener">'
        f'<img src="{escape(item["image"])}" alt="{escape(item["command"])}" loading="lazy">'
        f"</a></article>"
        for item in items
    )


html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>干支 · 子平八字与指令图片一览</title>
<style>
:root {{
  --paper: #F6F2E8;
  --paper-edge: #ECE5D6;
  --panel: #FBF8F1;
  --ink: #232B26;
  --sub: #5A635C;
  --muted: #8A8F84;
  --border: #CFC7B6;
  --border-in: #E2DBCC;
  --jade: #2E5E4E;
  --cinnabar: #A63A2E;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  color: var(--ink);
  background: radial-gradient(ellipse at top, var(--paper), var(--paper-edge));
  font: 15px/1.7 "Noto Sans SC", "Microsoft YaHei", system-ui, sans-serif;
}}
.wrap {{ max-width: 1440px; margin: 0 auto; padding: 28px 24px 48px; }}
header {{
  background: var(--panel);
  border: 1px solid var(--border);
  padding: 24px 28px;
  margin-bottom: 28px;
  position: relative;
}}
header::after {{
  content: "";
  position: absolute;
  inset: 5px;
  border: 1px solid var(--border-in);
  pointer-events: none;
}}
h1 {{
  margin: 0 0 8px;
  font-family: "Noto Serif SC", "Songti SC", serif;
  font-size: 28px;
}}
h2 {{
  margin: 28px 0 14px;
  padding-left: 12px;
  border-left: 3px solid var(--cinnabar);
  font-family: "Noto Serif SC", "Songti SC", serif;
  font-size: 21px;
}}
p {{ margin: 6px 0; color: var(--sub); }}
.grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 440px), 1fr));
  gap: 24px;
}}
.card {{
  background: var(--panel);
  border: 1px solid var(--border);
  padding: 16px 18px 18px;
}}
.card h3 {{
  margin: 0 0 10px;
  font-size: 16px;
  color: var(--jade);
  min-height: 44px;
}}
.frame {{ display: block; border: 1px solid var(--border-in); background: #F2EDE1; padding: 4px; }}
.frame img {{ display: block; width: 100%; height: auto; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>ganzhi 0.4.0 · 子平八字与干支纪时预览一览</h1>
    <p>宋韵八字卡片使用内置裁剪可变字体（BaziSerif.ttf / BaziSans.ttf）+ 28 条古籍规则引擎实算；示范命例：19900515 10:30 男（及缺时辰三柱模式），今日参考时间 2026-12-18 14:00 北京时间。</p>
    <p>经典公共与日报卡片使用 2026-10-06 北京时间（普通查询 14:00，日报 08:00）。示例资料不代表用户绑定；点击任意图片可查看原尺寸。</p>
  </header>
  <h2>一、子平八字宋韵卡片（/八字 绑定 · 评分 · 年份 · 今日）</h2>
  <section class="grid">{render_section_cards(bazi_examples)}</section>
  <h2>二、经典干支纪时与群日报卡片（/八字 · /干支 · /八字日报）</h2>
  <section class="grid">{render_section_cards(legacy_examples)}</section>
</div>
</body>
</html>
"""
(out / "index.html").write_text(html, encoding="utf-8")
print(out / "index.html")
