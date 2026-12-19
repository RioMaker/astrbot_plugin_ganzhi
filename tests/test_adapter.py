import asyncio
import inspect
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from astrbot_plugin_ganzhi.calendar_core import BEIJING
from astrbot_plugin_ganzhi.main import GanzhiPlugin, capture
from astrbot_plugin_ganzhi.renderer import compact_text
from conftest import Context, Event


async def command(plugin, event, text):
    return [item async for item in plugin.ganzhi_command(event, text)]


async def test_binding_persists_and_temporary_input_does_not_overwrite():
    ctx, e = Context(), Event()
    plugin = GanzhiPlugin(ctx, {})
    result = await command(plugin, e, "绑定 20010319")
    assert e.stopped
    assert [item.type for item in result[0]] == ["plain", "image"]
    assert "辛巳" in result[0][0].text
    assert "2001-03-19" not in result[0][0].text and "20010319" not in result[0][0].text
    assert result[0][1].data.startswith(b"\x89PNG")
    assert (await plugin._report())["personal"] is None
    reloaded = GanzhiPlugin(Context(ctx.db), {})
    assert (await reloaded._profile(capture(e))).day_pillar == "辛巳"

    full_res = await command(reloaded, e, "绑定 19900515 10:30 男")
    assert [item.type for item in full_res[0]] == ["plain", "image"]
    assert "庚辰" in full_res[0][0].text
    assert "1990-05-15" not in full_res[0][0].text and "19900515" not in full_res[0][0].text
    assert full_res[0][1].data.startswith(b"\x89PNG")

    reloaded.bazi_renderer = None
    fallback_res = await command(reloaded, e, "绑定 19900515 10:30 男")
    assert [item.type for item in fallback_res[0]] == ["plain"]
    assert "庚辰" in fallback_res[0][0].text
    assert "1990-05-15" not in fallback_res[0][0].text

    assert "删除" in (await command(reloaded, e, "解绑"))[0]
    assert await reloaded._profile(capture(e)) is None


async def test_my_and_single_pillar_closed():
    plugin, e = GanzhiPlugin(Context(), {}), Event()
    assert "尚未绑定" in (await command(plugin, e, "我的"))[0]

    for rejected in ("绑定 辛巳", "绑定 辛", "辛巳", "辛"):
        reply = (await command(plugin, e, rejected))[0]
        assert isinstance(reply, str) and "已关闭" in reply

    tail_now = (await command(plugin, e, "此刻 辛巳"))[0]
    assert isinstance(tail_now, str) and "已关闭" in tail_now

    # Legacy single-pillar KV record prompts rebinding instead of crashing
    scope = capture(e)
    await plugin.put_kv_data(
        scope.profile_key, {"source": "pillar", "value": "辛巳", "day_pillar": "辛巳"}
    )
    assert "已停用" in (await command(plugin, e, "我的"))[0]
    assert "已停用" in (await command(plugin, e, "评分"))[0]

    await command(plugin, e, "绑定 20010319")
    my_3 = (await command(plugin, e, "我的"))[0]
    assert "缺出生时刻（三柱模式）" in my_3 and "2001-03-19" not in my_3

    await command(plugin, e, "绑定 19900515 10:30 女")
    my_4 = (await command(plugin, e, "我的"))[0]
    assert "已含出生时刻/性别（女）" in my_4 and "1990-05-15" not in my_4

    assert "删除" in (await command(plugin, e, "解绑"))[0]
    assert "尚未绑定" in (await command(plugin, e, "我的"))[0]


async def test_bazi_score_year_and_today_commands():
    plugin, e = GanzhiPlugin(Context(), {}), Event()
    assert "尚未绑定" in (await command(plugin, e, "评分"))[0]

    # 3-pillar birthday binding works for /八字 评分
    await command(plugin, e, "绑定 20010319")
    score_3 = (await command(plugin, e, "评分"))[0]
    assert [x.type for x in score_3] == ["image"] and score_3[0].data.startswith(b"\x89PNG")

    # Full 4-pillar binding works for /八字 评分, /八字 2026, temporary /八字 2027, and /八字 今日
    await command(plugin, e, "绑定 19900515 10:30 男")
    score_4 = (await command(plugin, e, "评分"))[0]
    assert [x.type for x in score_4] == ["image"] and score_4[0].data.startswith(b"\x89PNG")

    year_2026 = (await command(plugin, e, "2026"))[0]
    assert [x.type for x in year_2026] == ["image"] and year_2026[0].data.startswith(b"\x89PNG")

    temp_2027 = (await command(plugin, e, "2027 19900515 10:30 女"))[0]
    assert [x.type for x in temp_2027] == ["image"] and temp_2027[0].data.startswith(b"\x89PNG")
    # Temporary argument must not overwrite persisted profile
    assert (await plugin._profile(capture(e))).gender == "male"

    today_img = (await command(plugin, e, "今日"))[0]
    assert [x.type for x in today_img] == ["image"] and today_img[0].data.startswith(b"\x89PNG")

    # Fallback text under today mode strictly hides Dayun / Liunian / Liumonth
    plugin.bazi_renderer = None
    today_txt = (await command(plugin, e, "今日"))[0]
    assert [x.type for x in today_txt] == ["plain"]
    assert "今日综合" in today_txt[0].text
    for forbidden in ("大运", "流年", "流月", "1990-05-15", "19900515"):
        assert forbidden not in today_txt[0].text


async def test_analyze_tool_modes_and_privacy():
    ctx, e = Context(), Event()
    p = GanzhiPlugin(ctx, {})
    await p._bind(capture(e), "19900515 10:30 男")

    for mode, extra_kw in (
        ("now", {}),
        ("natal", {}),
        ("paipan", {}),
        ("score", {}),
        ("dayun", {}),
        ("year", {"year": "今年"}),
        ("today", {}),
    ):
        ctx.sent.clear()
        out = await p.analyze_tool(e, mode=mode, **extra_kw)
        assert "1990-05-15" not in out and "19900515" not in out
        assert len(ctx.sent) == 1
        assert ctx.sent[0][1].chain[0].type == "image"
        data = json.loads(out.split("\n", 1)[1])
        if mode == "now":
            assert data["calculated"]["personal"] is None
        else:
            assert data["mode"] == mode
            if mode == "year":
                assert data["target_year"] == 2026
            if mode == "today":
                assert "today_info" in data
                for hidden_key in (
                    "dayun_res",
                    "year_res",
                    "month_res",
                    "selectedDayun",
                    "selectedLiunian",
                ):
                    assert hidden_key not in data


async def test_profile_isolation_across_users_and_platform_instances():
    p = GanzhiPlugin(Context(), {})
    await p._bind(capture(Event()), "庚午 辛巳 庚辰 辛巳 女")
    assert await p._profile(capture(Event(user="other"))) is None
    assert await p._profile(capture(Event(platform="other-bot"))) is None
    assert (await p._profile(capture(Event(group="other-group")))).day_pillar == "庚辰"


@pytest.mark.parametrize(
    "role,admin,expected",
    [
        ("member", False, False),
        ("owner", False, True),
        ("admin", False, True),
        ("member", True, True),
    ],
)
async def test_daily_permission(role, admin, expected):
    p, e = GanzhiPlugin(Context(), {}), Event(role=role, admin=admin)
    assert not (await p.scheduler.status(e.unified_msg_origin)).get("enabled", False)
    reply = await p._daily_switch(capture(e), "开")
    assert (await p.scheduler.status(e.unified_msg_origin)).get("enabled", False) == expected
    assert ("已开" in reply) == expected


async def test_daily_scope_and_private_chat():
    p = GanzhiPlugin(Context(), {})
    await p._daily_switch(capture(Event(role="owner")), "开")
    other = capture(Event(group="other"))
    assert "关" in await p._daily_switch(other, "状态")
    assert "群内" in await p._daily_switch(capture(Event(group="", admin=True)), "开")


async def test_unique_session_mode_still_has_one_group_switch():
    p = GanzhiPlugin(Context(), {})
    owner = Event(role="owner")
    owner.unified_msg_origin = "qq-one:GroupMessage:10001_20001"
    await p._daily_switch(capture(owner), "开")
    another_admin = Event(user="10002", role="admin")
    another_admin.unified_msg_origin = "qq-one:GroupMessage:10002_20001"
    assert "：开" in await p._daily_switch(capture(another_admin), "状态")
    await p._daily_switch(capture(another_admin), "关")
    assert "：关" in await p._daily_switch(capture(owner), "状态")
    assert list(p.db["daily_subscriptions_v1"]) == ["qq-one:GroupMessage:20001"]


async def test_missing_role_onebot_lookup_and_freeze():
    e = Event(role="")

    async def lookup(**kwargs):
        assert kwargs["group_id"] == 20001
        assert kwargs["user_id"] == 10001
        assert kwargs["no_cache"] is True
        e.user = "hijacked"
        return {"data": {"role": "admin"}}

    e.bot = SimpleNamespace(call_action=lookup)
    scope = capture(e)
    p = GanzhiPlugin(Context(), {})
    assert "已开" in await p._daily_switch(scope, "开")
    assert scope.user_id == "10001"


async def test_image_command_and_invalid_input():
    p, e = GanzhiPlugin(Context(), {}), Event()
    result = await command(p, e, "")
    assert result[0][0].type == "image"
    assert result[0][0].data.startswith(b"\x89PNG")
    now_res = await command(p, e, "此刻")
    assert now_res[0][0].type == "image" and now_res[0][0].data.startswith(b"\x89PNG")
    assert "阳历" in (await command(p, e, "help"))[0]
    assert "六十甲子" in (await command(p, e, "甲丑"))[0]
    assert "已关闭" in (await command(p, e, "辛巳"))[0]
    p.renderer = None
    assert (await command(p, e, "此刻"))[0][0].type == "plain"
    p.bazi_renderer = None
    assert (
        "指南" in (await command(p, e, ""))[0][0].text
        or "子平" in (await command(p, e, ""))[0][0].text
    )


async def test_llm_payload_binding_and_original_route():
    ctx, e = Context(), Event()
    p = GanzhiPlugin(ctx, {})
    await p._bind(capture(e), "20010319")
    original = e.unified_msg_origin
    get = p.get_kv_data

    async def mutate_event(key, default=None):
        e.unified_msg_origin = "other:GroupMessage:hijacked"
        e.user = "changed"
        return await get(key, default)

    p.get_kv_data = mutate_event
    payload = await p.analyze_tool(e, mode="score")
    report = json.loads(payload.split("\n", 1)[1])
    assert report["pillars"]["day"]["ganZhi"] == "辛巳"
    assert "2001-03-19" not in payload
    assert ctx.sent[0][0] == original
    assert "已关闭" in await p.analyze_tool(e, profile="辛巳", mode="now")


async def test_profile_tool_only_current_sender():
    p, e = GanzhiPlugin(Context(), {}), Event()
    assert "已关闭" in await p.profile_tool(e, "bind", "壬寅")
    assert "已绑定" in await p.profile_tool(e, "bind", "庚午 辛巳 庚辰 辛巳 女")
    assert "庚午 辛巳 庚辰 辛巳" in await p.profile_tool(e)
    assert "尚未" in await p.profile_tool(Event(user="stranger"))
    assert "删除" in await p.profile_tool(e, "unbind")


@pytest.mark.parametrize("ai_failure", [None, RuntimeError("unavailable"), asyncio.TimeoutError()])
async def test_daily_contains_ten_masters_and_model_failure_fallback(ai_failure):
    ctx = Context()
    ctx.failure = ai_failure
    p = GanzhiPlugin(ctx, {"daily_append_text": True})
    # Include a binding to make sure group broadcasts never consult it.
    await p._bind(capture(Event()), "20010319")

    async def guard(send):
        await send()

    await p._publish_daily(
        "qq-one:GroupMessage:20001", datetime(2026, 9, 24, 8, tzinfo=BEIJING), guard
    )
    assert len(ctx.sent) == 1
    assert ctx.sent[0][1].chain[0].type == "image"
    assert "2001-03-19" not in ctx.prompts[0]["prompt"]
    if ai_failure:
        text = ctx.sent[0][1].chain[-1].text
        assert all(stem in text for stem in "甲乙丙丁戊己庚辛壬癸")
    else:
        assert "AI 日报" in ctx.sent[0][1].chain[-1].text


@pytest.mark.parametrize("config", [{}, {"daily_use_ai": True}, {"daily_use_ai": False}])
async def test_daily_defaults_and_legacy_configs_send_only_image(config):
    ctx = Context()
    p = GanzhiPlugin(ctx, config)
    await p._bind(capture(Event()), "20010319")
    reports = []
    render = p.renderer.render

    def record(report):
        reports.append(report)
        return render(report)

    p.renderer.render = record

    async def guard(send):
        return await send()

    await p._publish_daily(
        "qq-one:GroupMessage:20001", datetime(2026, 10, 6, 8, tzinfo=BEIJING), guard
    )
    assert len(ctx.sent) == 1
    umo, message = ctx.sent[0]
    assert umo == "qq-one:GroupMessage:20001"
    assert [item.type for item in message.chain] == ["image"]
    assert message.chain[0].data.startswith(b"\x89PNG")
    assert ctx.prompts == []
    assert reports[0]["personal"] is None
    assert [row["master"] for row in reports[0]["ten_masters"]] == list("甲乙丙丁戊己庚辛壬癸")


async def test_schema_defaults_send_only_image():
    schema = json.loads((Path(__file__).parents[1] / "_conf_schema.json").read_text("utf-8"))
    defaults = {key: row["default"] for key, row in schema.items()}
    assert defaults["daily_append_text"] is False
    await test_daily_defaults_and_legacy_configs_send_only_image(defaults)


async def test_opt_in_rule_text_does_not_call_model():
    ctx = Context()
    p = GanzhiPlugin(ctx, {"daily_append_text": True, "daily_use_ai": False})
    instant = datetime(2026, 10, 6, 8, tzinfo=BEIJING)

    async def guard(send):
        return await send()

    await p._publish_daily("qq-one:GroupMessage:20001", instant, guard)
    chain = ctx.sent[0][1].chain
    assert [item.type for item in chain] == ["image", "plain"]
    report = await p._report(instant=instant)
    assert compact_text(report).splitlines()[1] in chain[1].text
    assert all(stem in chain[1].text for stem in "甲乙丙丁戊己庚辛壬癸")
    assert ctx.prompts == []


@pytest.mark.parametrize("broken_render", [False, True])
async def test_daily_render_failure_sends_nothing_and_retries(monkeypatch, broken_render):
    from astrbot_plugin_ganzhi import scheduler as scheduler_module

    ctx = Context()
    p = GanzhiPlugin(ctx, {"daily_append_text": True})
    working_renderer = p.renderer
    clock = [datetime(2026, 10, 6, 8, tzinfo=BEIJING)]
    monkeypatch.setattr(scheduler_module, "now_beijing", lambda: clock[0])
    umo = "qq-one:GroupMessage:20001"

    def fail(report):
        raise OSError("render unavailable")

    p.renderer = SimpleNamespace(render=fail) if broken_render else None
    await p.scheduler.set_enabled(umo, True)
    await p.scheduler.tick()
    state = await p.scheduler.status(umo)
    assert state["attempts"] == 1 and not state.get("sent_date")
    assert ctx.sent == [] and ctx.prompts == []
    await p.scheduler.tick()
    assert (await p.scheduler.status(umo))["attempts"] == 1
    p.renderer = working_renderer
    p.config["daily_append_text"] = False
    clock[0] += timedelta(minutes=5)
    await p.scheduler.tick()
    assert len(ctx.sent) == 1
    assert [item.type for item in ctx.sent[0][1].chain] == ["image"]
    state = await p.scheduler.status(umo)
    assert state["attempts"] == 2 and state["sent_date"] == "2026-10-06"


def test_aliases_and_tool_arg_contract():
    assert GanzhiPlugin.ganzhi_command.command_meta["name"] == "八字"
    assert GanzhiPlugin.ganzhi_command.command_meta["alias"] == {"干支", "干支纪年法", "干支纪时法"}
    assert GanzhiPlugin.daily_command.command_meta["name"] == "八字日报"
    assert GanzhiPlugin.daily_command.command_meta["alias"] == {
        "干支日报",
        "干支纪年法日报",
        "干支纪时法日报",
    }
    for fn in (GanzhiPlugin.analyze_tool, GanzhiPlugin.profile_tool):
        params = set(inspect.signature(fn).parameters) - {"self", "event"}
        docs = set(re.findall(r"^\s+(\w+)\((?:string|boolean)\):", inspect.getdoc(fn), re.M))
        assert params == docs


async def test_scheduler_lifecycle_cleans_task():
    p = GanzhiPlugin(Context(), {})
    await p.initialize()
    task = p.scheduler.task
    assert task is not None
    await p.initialize()
    assert p.scheduler.task is task
    await p.terminate()
    assert task.done() and p.scheduler.task is None


async def test_bind_compact_datetime_string():
    ctx, e = Context(), Event()
    p = GanzhiPlugin(ctx, {})
    res = await command(p, e, "绑定 199012031030")
    chain = res[0]
    assert [item.type for item in chain] == ["plain", "image"]
    assert "已含出生时刻" in chain[0].text
    assert chain[1].data.startswith(b"\x89PNG")
    profile = await p._profile(capture(e))
    assert profile is not None
    assert profile.birth_date == "1990-12-03"
    assert profile.birth_time == "10:30"
    assert profile.unknown_hour is False


async def test_new_paipan_dayun_this_year_and_nohour_score_commands():
    ctx, e = Context(), Event()
    p = GanzhiPlugin(ctx, {})
    await command(p, e, "绑定 19900515 10:30 男")

    # /八字 大运（默认读取绑定日主当前大运）
    dy_img = (await command(p, e, "大运"))[0]
    assert [x.type for x in dy_img] == ["image"] and dy_img[0].data.startswith(b"\x89PNG")

    # /八字 今年（兼容 今年 / 本年）
    yr_img = (await command(p, e, "今年"))[0]
    assert [x.type for x in yr_img] == ["image"] and yr_img[0].data.startswith(b"\x89PNG")

    # /八字 评分 200512031030（允许调用他人八字，不覆盖绑定）
    other_score = (await command(p, e, "评分 200512031030"))[0]
    assert [x.type for x in other_score] == ["image"] and other_score[0].data.startswith(b"\x89PNG")
    assert (await p._profile(capture(e))).birth_date == "1990-05-15"

    # /八字 200108231230（临时专业排盘：干支流通+大运+当前大运流年）
    pp_img = (await command(p, e, "200108231230"))[0]
    assert [x.type for x in pp_img] == ["image"] and pp_img[0].data.startswith(b"\x89PNG")

    # /八字 评分 20031201（无时辰评分准度下降提醒）
    no_hour_img = (await command(p, e, "评分 20031201"))[0]
    assert [x.type for x in no_hour_img] == ["image"] and no_hour_img[0].data.startswith(b"\x89PNG")
    p.bazi_renderer = None
    no_hour_txt = (await command(p, e, "评分 20031201"))[0]
    assert "准度有所下降" in no_hour_txt[0].text
    pp_txt = (await command(p, e, "200108231230"))[0]
    assert "专业排盘" in pp_txt[0].text and "综合指数" not in pp_txt[0].text


async def test_male_and_female_score_cards_differ_and_mine_shows_gender():
    ctx, e = Context(), Event()
    p = GanzhiPlugin(ctx, {})

    male_score = (await command(p, e, "评分 200512031030 男"))[0]
    female_score = (await command(p, e, "评分 200512031030 女"))[0]
    assert [x.type for x in male_score] == ["image"]
    assert [x.type for x in female_score] == ["image"]
    assert male_score[0].data != female_score[0].data

    # Prefix-attached gender works for scoring and binding
    female_prefix = (await command(p, e, "评分 女200512031030"))[0]
    assert female_prefix[0].data == female_score[0].data

    # No-hour bind preserves and displays gender in both confirm and /八字 我的
    bind_chain = (await command(p, e, "绑定 20031201 女"))[0]
    assert "女" in bind_chain[0].text
    mine_text = (await command(p, e, "我的"))[0]
    assert "女" in mine_text and "三柱模式" in mine_text


async def test_four_pillar_end_to_end_commands_hide_solar_date():
    ctx, e = Context(), Event()
    p = GanzhiPlugin(ctx, {})

    bind_chain = (await command(p, e, "绑定 庚午 辛巳 庚辰 辛巳 女"))[0]
    assert [x.type for x in bind_chain] == ["plain", "image"]
    assert "庚午 辛巳 庚辰 辛巳" in bind_chain[0].text
    assert "1990-05-15" not in bind_chain[0].text and "19900515" not in bind_chain[0].text
    mine_text = (await command(p, e, "我的"))[0]
    assert "庚午 辛巳 庚辰 辛巳" in mine_text and "女" in mine_text
    assert "1990-05-15" not in mine_text and "19900515" not in mine_text

    for cmd in (
        "庚午辛巳庚辰辛巳男",
        "评分 庚午 辛巳 庚辰 辛巳 女",
        "大运 庚午 辛巳 庚辰 辛巳 女",
        "今年 庚午 辛巳 庚辰 辛巳 女",
        "今日 庚午 辛巳 庚辰 辛巳 女",
    ):
        res = (await command(p, e, cmd))[0]
        assert [x.type for x in res] == ["image"] and res[0].data.startswith(b"\x89PNG")

    # Temporary four-pillar input must not overwrite binding
    assert (await p._profile(capture(e))).gender == "female"


async def test_city_true_solar_binding_and_privacy():
    ctx, e = Context(), Event()
    p = GanzhiPlugin(ctx, {})

    res = (await command(p, e, "绑定 20010823 11:30 男 成都"))[0]
    assert [x.type for x in res] == ["plain", "image"]
    assert "真太阳时·成都" in res[0].text
    assert "2001-08-23" not in res[0].text and "20010823" not in res[0].text

    mine = (await command(p, e, "我的"))[0]
    assert "真太阳时·成都" in mine
    assert "2001-08-23" not in mine and "20010823" not in mine

    # Reload preserves city true-solar configuration
    reloaded = GanzhiPlugin(Context(ctx.db), {})
    prof = await reloaded._profile(capture(e))
    assert prof.true_solar is True and prof.location == "成都" and prof.longitude == 104.07

    # Default input without city uses solar time directly (0 offset)
    res_plain = (await command(reloaded, e, "绑定 20010823 11:30 男"))[0]
    assert "默认按太阳时直排" in res_plain[0].text
