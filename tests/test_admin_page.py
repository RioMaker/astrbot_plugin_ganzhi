import asyncio
import json
import sys
import types
from datetime import date, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
import yaml
from astrbot_plugin_ganzhi.admin_api import AdminAPI
from astrbot_plugin_ganzhi.bazi_engine import (
    build_admin_detail,
    build_dayun_report,
    build_natal_report,
    build_year_report,
)
from astrbot_plugin_ganzhi.calendar_core import BEIJING, parse_profile
from astrbot_plugin_ganzhi.main import GanzhiPlugin, capture
from conftest import Context, Event

ROOT = Path(__file__).resolve().parents[1]


async def command(plugin, event, text):
    return [item async for item in plugin.ganzhi_command(event, text)]


def make_named_event(
    *,
    user="10001",
    nick="张三",
    card="",
    group="20001",
    group_name="测试群",
    platform="qq-one",
):
    e = Event(user=user, group=group, platform=platform)
    e.message_obj.raw_message = {
        "sender": {"role": "member", "nickname": nick, "card": card},
        "group_name": group_name,
    }
    return e


@pytest.mark.parametrize(
    "raw",
    [
        "19900515 10:30 男",
        "20010823 11:30 女 成都",
        "20031201 女",
    ],
)
def test_admin_detail_matches_exact_dayun_and_year_reports(raw):
    today = date(2026, 12, 19)
    instant = datetime(2026, 12, 19, 15, 0, tzinfo=BEIJING)
    prof = parse_profile(raw, today=today)
    detail = build_admin_detail(prof, instant)
    natal = build_natal_report(prof)
    assert detail["overall"]["avgScore"] == natal["overall_res"]["avgScore"]
    assert detail["overall"]["scores"] == natal["overall_res"]["scores"]

    cur_dy = detail["dayunList"][detail["activeDayunIndex"]]
    exact_dy = build_dayun_report(prof, instant)
    assert cur_dy["avgScore"] == exact_dy["dayun_res"]["avgScore"]
    assert cur_dy["scores"] == exact_dy["dayun_res"]["scores"]

    cur_ln = next(x for x in cur_dy["liuNian"] if x["isCurrent"])
    exact_yr = build_year_report(prof, 2026)
    assert cur_ln["avgScore"] == exact_yr["year_res"]["avgScore"]
    assert cur_ln["scores"] == exact_yr["year_res"]["scores"]


async def test_bindings_history_backfill_filter_and_privacy():
    ctx = Context()
    p = GanzhiPlugin(ctx, {})

    # User 1 binds with nickname/card and group name
    e1 = make_named_event(
        user="10001", nick="小明", card="群名片小明", group="88801", group_name="太鼓交流群"
    )
    res = (await command(p, e1, "绑定 20010823 11:30 男 成都"))[0]
    assert "2001-08-23" not in res[0].text and "20010823" not in res[0].text
    assert "2001-08-23" not in (await command(p, e1, "我的"))[0]

    # User 1 calls year & tool today
    await command(p, e1, "2026")
    await p.analyze_tool(e1, mode="today", send_image=False)

    # User 2 calls temporary paipan in another group & private chat
    e2 = make_named_event(user="20002", nick="小红", group="88802", group_name="命理研究群")
    await command(p, e2, "庚午 辛巳 庚辰 辛巳 女")
    e2_priv = make_named_event(user="20002", nick="小红", group="", group_name="")
    await command(p, e2_priv, "评分 200512031030 女")

    # Legacy user 3 already has raw profile KV without admin_bindings_v1 entry
    e3 = make_named_event(user="30003", nick="老用户", group="88801", group_name="太鼓交流群")
    s3 = capture(e3)
    legacy_prof = parse_profile("19900515 10:30 男", today=date(2026, 12, 19))
    await p.put_kv_data(s3.profile_key, legacy_prof.to_dict())
    # Reading via /八字 我的 triggers silent backfill
    await command(p, e3, "我的")

    state = await p.admin_state()
    assert state["stats"]["binding_count"] == 2
    assert state["stats"]["full_pillar_count"] == 2
    assert state["stats"]["group_count"] == 2
    assert state["history_total"] == 5

    b_map = {b["user_id"]: b for b in state["bindings"]}
    assert b_map["10001"]["user_name"] == "群名片小明"
    assert b_map["10001"]["gender"] == "male"
    assert b_map["10001"]["birth_date"] == "2001-08-23"
    assert b_map["10001"]["birth_time"] == "11:30"
    assert b_map["10001"]["location"] == "成都"
    assert len(b_map["10001"]["pillars"]) == 4
    assert b_map["10001"]["overall_score"] is not None
    assert b_map["10001"]["bound_at"]
    assert b_map["30003"]["backfilled"] is True

    # Filter history by group, private, action, and keyword
    h_grp = await p.admin_history({"group_id": "88801"})
    assert h_grp["total"] == 3
    h_priv = await p.admin_history({"group_id": "__private__"})
    assert h_priv["total"] == 1
    assert h_priv["items"][0]["user_id"] == "20002"
    h_year = await p.admin_history({"action": "year"})
    assert h_year["total"] == 1
    h_kw = await p.admin_history({"query": "命理研究群"})
    assert h_kw["total"] == 1

    # Detail by profile_key and by history_id
    d_bind = await p.admin_detail({"profile_key": b_map["10001"]["profile_key"]})
    assert d_bind["meta"]["userName"] == "群名片小明"
    assert len(d_bind["detail"]["dayunList"]) == 10

    hist_id = h_kw["items"][0]["id"]
    d_hist = await p.admin_detail({"history_id": hist_id})
    assert d_hist["meta"]["groupName"] == "命理研究群"
    assert d_hist["detail"]["gender"] == "female"

    # Unbinding removes from bindings table while keeping history intact
    await command(p, e1, "解绑")
    state_after = await p.admin_state()
    assert state_after["stats"]["binding_count"] == 1
    assert state_after["history_total"] == 5


def test_admin_api_auth_and_lifecycle(monkeypatch):
    routes = []
    ctx = Context()
    ctx.registered_web_apis = routes
    ctx.register_web_api = lambda *args: routes.append(args)
    plugin = GanzhiPlugin(ctx, {})

    request = types.SimpleNamespace(
        username="admin",
        headers={},
        content_type="application/json",
        body=AsyncMock(return_value=b'{"page":1}'),
    )
    web = types.SimpleNamespace(
        request=request,
        error_response=lambda msg, status_code=400: {"error": msg, "code": status_code},
        json_response=lambda data, **kw: {"data": data, "headers": kw.get("headers", {})},
    )
    monkeypatch.setitem(sys.modules, "astrbot.api.web", web)

    async def run():
        await plugin.initialize()
        assert len(routes) == 3

        api = AdminAPI(plugin, web)
        request.username = None
        assert (await api.guard(api.state)())["code"] == 401
        request.username = "admin"
        request.headers["Sec-Fetch-Site"] = "cross-site"
        assert (await api.guard(api.state)())["code"] == 403
        request.headers.clear()
        ok = await api.guard(api.state)()
        assert ok["headers"]["Cache-Control"] == "no-store"
        assert "bindings" in ok["data"]

        await plugin.terminate()
        assert plugin.closed is True
        assert routes == []
        assert (await api.guard(api.state)())["code"] == 503

    asyncio.run(run())


def test_single_view_metadata_i18n_and_static_assets():
    meta = yaml.safe_load((ROOT / "metadata.yaml").read_text(encoding="utf-8"))
    views = meta["views"]
    assert len(views) == 1
    assert views[0] == {"name": "bazi", "target": "plugin_page", "title": "八字"}

    i18n = json.loads(
        (ROOT / ".astrbot-plugin" / "i18n" / "zh-CN.json").read_text(encoding="utf-8")
    )
    assert i18n["views"]["bazi"]["title"] == "八字"
    assert i18n["pages"]["bazi"]["title"] == "八字"

    page_dir = ROOT / "pages" / "bazi"
    for fname in ("index.html", "style.css", "app.js"):
        assert (page_dir / fname).is_file()
    js_text = (page_dir / "app.js").read_text(encoding="utf-8")
    assert "innerHTML" not in js_text
