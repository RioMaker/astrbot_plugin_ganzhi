"""AstrBot adapter. Only dedicated commands and explicit LLM tools are registered."""

import asyncio
import hashlib
import json
import re
from dataclasses import dataclass

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.message_components import Image, Plain
from astrbot.api.star import Context, Star, register
from astrbot.core.star.filter.command import GreedyStr

from .bazi_cards import BaziRenderer
from .bazi_engine import (
    build_dayun_report,
    build_natal_report,
    build_paipan_report,
    build_today_report,
    build_year_report,
    format_bazi_text,
)
from .calendar_core import now_beijing, parse_profile, snapshot
from .engine import agent_payload, build_report
from .renderer import Renderer, compact_text
from .scheduler import DailyScheduler

HELP_TEXT = """ganzhi · 子平八字排盘与干支纪时
/八字：返回大字极简版使用指南图片。
/八字 绑定 199012031030 男 成都：绑定阳历生辰（附城市或经度自动校正真太阳时），生成原局流通图。
/八字 绑定 庚午 辛巳 庚辰 辛巳 女：也可直接绑定四柱干支（或三柱干支，支持连写/分隔符/柱名）。
/八字 绑定 20010319：仅绑阳历日期（三柱模式）并生成原局五行流通图。
/八字 200108231130 成都 或 /八字 庚午 辛巳 庚辰 辛巳 女：临时专业排盘（含大运流年，不含评分）。
/八字 评分 [临时生辰或四柱]：查看原局综合指数与六维雷达评分图（无时辰按三柱推演并提示准度）。
/八字 大运 [临时生辰或四柱]：查看当前所在大运综合评分与本步十年流年。
/八字 今年 / /八字 2026 [临时生辰或四柱]：查看今年或指定年份流年与关联大运对比评分。
/八字 今日 [临时生辰或四柱]：查看今日流日综合评分、六维表现与宜忌雅笺。
/八字 此刻：查看当前时刻公共四柱图（已关闭单日主个人日运查询）。
/八字 我的：查看绑定四柱/日柱与完整度（不回显阳历原日期）。
/八字 解绑：删除自己的绑定。
/八字 help：纯文本帮助。

/八字日报 开|关|状态（也支持 /八字 日报 开|关|状态）
日报按当前群单独设置，默认关闭，每天北京时间 {daily_time} 播报，默认只发送图片。
群主、群管理员、AstrBot 管理员可开关；包含五行流通与十天干日主简览。

别名 /干支、/干支纪年法、/干支纪时法 与 /八字 完全等效；/干支日报 等与 /八字日报 等效。
默认用户输入即为太阳时直排；附带出生地城市或经度（如 成都 / 经度=104.07）时自动按真太阳时校正。
生日默认且只接受阳历，不接受农历；已关闭单独录入/查询日柱或日主功能；临时分析不覆盖绑定。
默认北京时间、立春换年、节气换月、零点换日；当前配置：{boundary}。
缺出生时刻时不虚构时柱，按三柱模式排盘；群内图片与工具结果均隐藏完整阳历生日。"""

_YEAR_CMD_RE = re.compile(r"^(?:19\d{2}|20\d{2}|2100)$")
_YEAR_ALIASES = {"今年", "本年", "当年", "流年"}


def field(obj, name, default=None):
    return obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)


def _compact_pillars(pillars: dict) -> dict:
    return {
        key: {
            "ganZhi": p["ganZhi"],
            "tenGod": p["tenGod"],
            "diShi": p["diShi"],
            "nayin": p["nayin"],
            "hidden": [
                {"stem": stem, "tenGod": tg}
                for stem, tg in zip(p["hiddenStems"], p["hiddenTenGods"])
            ],
        }
        for key, p in pillars.items()
        if p
    }


def _compact_rules(rules: list[dict]) -> list[dict]:
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "shortName": r["shortName"],
            "level": r["level"],
            "explanation": r.get("explanation", ""),
            "impact": r.get("impact", {}),
        }
        for r in rules
    ]


def _format_solar_note(profile) -> str:
    if profile.source == "bazi" or profile.unknown_hour:
        return ""
    if profile.true_solar:
        if profile.location:
            return f"真太阳时·{profile.location}"
        if profile.longitude is not None:
            hem = "E" if profile.longitude >= 0 else "W"
            return f"真太阳时·{abs(profile.longitude):.2f}°{hem}"
        return "真太阳时·120°E"
    return "默认按太阳时直排"


def _bazi_agent_payload(mode: str, bundle: dict) -> str:
    """Return desensitized structured Bazi facts for LLM interpretation."""
    chart = bundle["natal_chart"]
    base = {
        "mode": mode,
        "birth_display": bundle["birth_display"],
        "unknownHour": chart.get("unknownHour", False),
        "solarTimeInfo": chart.get("solarTimeInfo", {}),
        "pillars": _compact_pillars(chart["pillars"]),
        "dayMaster": chart["dayMaster"],
        "dayMasterWuxing": chart["dayMasterWuxing"],
        "pattern": chart["pattern"],
        "yongShen": chart["yongShen"],
    }
    if mode in {"natal", "score"}:
        base.update(
            {
                "dayMasterStrength": chart["dayMasterStrength"],
                "startAge": {
                    "years": chart["startAgeInfo"]["years"],
                    "months": chart["startAgeInfo"]["months"],
                    "isForward": chart["startAgeInfo"]["isForward"],
                },
                "natalFlow": {
                    "display_summary": chart["natalFlow"]["display_summary"],
                    "relations": chart["natalFlow"]["relations"],
                    "mechanisms": chart["natalFlow"]["mechanisms"],
                },
                "natalRelations": chart["natalRelations"],
                "natal_rules": _compact_rules(bundle["natal_rules"]),
                "overall_res": bundle["overall_res"],
                "instruction": "依据原局四柱、喜用调候、五行流通与命中格局技法解读，不回显或推测原始阳历出生日期。",
            }
        )
    elif mode == "year":
        yc = bundle["year_chart"]
        dy = yc["selectedDayun"]
        ln = yc["selectedLiunian"]
        base.update(
            {
                "target_year": bundle["target_year"],
                "dayMasterStrength": chart["dayMasterStrength"],
                "selectedDayun": (
                    {
                        "ganZhi": dy["ganZhi"],
                        "startYear": dy["startYear"],
                        "endYear": dy["endYear"],
                        "tenGod": dy["tenGod"],
                    }
                    if dy
                    else {"ganZhi": "童限", "isChildLimit": True}
                ),
                "selectedLiunian": {
                    "year": ln["year"],
                    "age": ln["age"],
                    "ganZhi": ln["ganZhi"],
                    "tenGod": ln["tenGod"],
                },
                "overall_res": bundle["overall_res"],
                "dayun_res": bundle["dayun_res"],
                "year_res": bundle["year_res"],
                "year_badges": [
                    {
                        "id": b["id"],
                        "name": b["name"],
                        "shortName": b["shortName"],
                        "level": b["level"],
                        "layer": b["layer"],
                        "explanation": b.get("explanation", ""),
                    }
                    for b in bundle["year_badges"]
                ],
                "instruction": "结合关联大运与目标年份流年的逐层得分变化与层级触发技法解读，不回显或推测原始阳历出生日期。",
            }
        )
    elif mode == "paipan":
        dy_list = bundle.get("dayun_display_list", [])
        base.update(
            {
                "current_year": bundle.get("current_year"),
                "current_age": bundle.get("current_age"),
                "natalFlow": {
                    "display_summary": chart["natalFlow"]["display_summary"],
                    "relations": chart["natalFlow"]["relations"],
                },
                "dayunList": [
                    {
                        "startYear": d["startYear"],
                        "endYear": d["endYear"],
                        "startAge": d["startAge"],
                        "ganZhi": d["ganZhi"],
                        "tenGod": d["tenGod"],
                        "diShi": d["diShi"],
                        "isChildLimit": d["isChildLimit"],
                    }
                    for d in dy_list
                ],
                "activeLiunian": [
                    {
                        "year": ln["year"],
                        "age": ln["age"],
                        "ganZhi": ln["ganZhi"],
                        "tenGod": ln["tenGod"],
                        "diShi": ln["diShi"],
                    }
                    for ln in bundle.get("active_liunian_list", [])
                ],
                "instruction": "依据四柱排盘、五行流通与大运流年序列客观解读，不回显或推测原始阳历出生日期。",
            }
        )
    elif mode == "dayun":
        cur_dy = bundle.get("active_dayun")
        base.update(
            {
                "current_year": bundle.get("current_year"),
                "current_age": bundle.get("current_age"),
                "activeDayun": (
                    {
                        "ganZhi": cur_dy["ganZhi"],
                        "startYear": cur_dy["startYear"],
                        "endYear": cur_dy["endYear"],
                        "startAge": cur_dy["startAge"],
                        "endAge": cur_dy["endAge"],
                        "tenGod": cur_dy["tenGod"],
                        "diShi": cur_dy["diShi"],
                        "isChildLimit": cur_dy["isChildLimit"],
                    }
                    if cur_dy
                    else {"ganZhi": "童限", "isChildLimit": True}
                ),
                "overall_res": bundle["overall_res"],
                "dayun_res": bundle["dayun_res"],
                "activeLiunian": [
                    {
                        "year": ln["year"],
                        "age": ln["age"],
                        "ganZhi": ln["ganZhi"],
                        "tenGod": ln["tenGod"],
                    }
                    for ln in bundle.get("active_liunian_list", [])
                ],
                "dayun_rules": _compact_rules(bundle["dayun_rules"]),
                "instruction": "围绕当前大运各维分值变化、十年流年节律与激活技法解读，不回显或推测原始阳历出生日期。",
            }
        )
    elif mode == "today":
        ti = bundle["today_info"]
        base.update(
            {
                "today_info": {
                    "date": ti["date"],
                    "lunar": ti["lunar"],
                    "dayGZ": ti["dayGZ"],
                    "dayGod": ti["dayGod"],
                    "advice": ti["advice"],
                    "badges": ti["badges"],
                    "all_rules": _compact_rules(ti["all_rules"]),
                    "res": ti["res"],
                },
                "instruction": "仅围绕今日流日、今日十神主题、今日宜忌与今日维度得分解读，严禁提及大运、流年或流月评分。",
            }
        )
    return json.dumps(base, ensure_ascii=False)


@dataclass(frozen=True)
class Scope:
    umo: str
    platform_id: str
    platform_name: str
    user_id: str
    group_id: str
    admin: bool
    role: str
    bot: object

    @property
    def profile_key(self):
        raw = f"{self.platform_id}\0{self.user_id}"
        return "profile_v1_" + hashlib.sha256(raw.encode()).hexdigest()

    @property
    def group_umo(self):
        # OneBot's unique-session mode may append a user dimension to umo.
        # Public daily subscriptions always belong to the group itself.
        return f"{self.platform_id}:GroupMessage:{self.group_id}"


def capture(event):
    """Freeze all routing, identity and permission facts before the first await."""
    umo = str(event.unified_msg_origin)
    raw = field(event.message_obj, "raw_message")
    sender = field(raw, "sender")
    return Scope(
        umo=umo,
        platform_id=str(event.get_platform_id()),
        platform_name=str(event.get_platform_name()),
        user_id=str(event.get_sender_id()),
        group_id=str(event.get_group_id() or ""),
        admin=bool(event.is_admin()),
        role=str(field(sender, "role", "") or "").lower(),
        bot=getattr(event, "bot", None),
    )


@register("astrbot_plugin_ganzhi", "Rio", "子平八字排盘、多层评分与干支日报", "0.5.3")
class GanzhiPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.context = context
        self.config = config
        self.boundary = str(config.get("day_boundary", "midnight"))
        if self.boundary not in {"midnight", "zi"}:
            raise ValueError("day_boundary 只能为 midnight 或 zi")
        at = str(config.get("daily_time", "08:00"))
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", at):
            raise ValueError("daily_time 须为有效的 HH:MM")
        self.daily_time = at
        self.timeout = max(5, min(120, int(config.get("ai_timeout_seconds", 45))))
        self.render_gate = asyncio.Semaphore(2)
        self.profile_lock = asyncio.Lock()
        font_path = str(config.get("chart_font_path", "") or "")
        try:
            self.renderer = Renderer(font_path)
        except (OSError, ValueError) as exc:
            self.renderer = None
            logger.warning(
                f"ganzhi 中文字体不可用，普通查询返回文字、日报无法出图：{type(exc).__name__}"
            )
        try:
            self.bazi_renderer = BaziRenderer(font_path)
        except (OSError, ValueError) as exc:
            self.bazi_renderer = None
            logger.warning(f"ganzhi 八字宋韵渲染器不可用，八字指令将回退文字：{type(exc).__name__}")
        self.scheduler = DailyScheduler(
            self.get_kv_data,
            self.put_kv_data,
            self._publish_daily,
            at=at,
            grace=max(1, min(180, int(config.get("daily_grace_minutes", 30)))),
            log=logger.warning,
        )

    async def initialize(self):
        self.scheduler.start()

    async def terminate(self):
        await self.scheduler.close()

    def help_text(self):
        return HELP_TEXT.format(
            daily_time=self.daily_time,
            boundary="零点换日" if self.boundary == "midnight" else "子初换日",
        )

    async def _profile(self, scope):
        stored = await self.get_kv_data(scope.profile_key, None)
        if stored is None:
            return None
        if isinstance(stored, dict) and stored.get("source") in {"stem", "pillar"}:
            raise ValueError(
                "旧版单日柱/日主绑定已停用，请使用 /八字 绑定 重新录入阳历生辰"
                "（如 199012031030 男）或四柱干支（如 庚午 辛巳 庚辰 辛巳 男），"
                "或使用 /八字 解绑。"
            )
        try:
            return parse_profile(stored["value"], boundary=self.boundary)
        except (ValueError, KeyError, TypeError):
            raise ValueError(
                "旧版或已保存的资料无法读取，请使用 /八字 绑定 重新录入阳历生辰或四柱干支，"
                "或 /八字 解绑。"
            ) from None

    async def _bind_profile(self, scope, content):
        profile = parse_profile(content, boundary=self.boundary)
        if not scope.user_id:
            raise ValueError("无法识别当前用户。")
        async with self.profile_lock:
            await self.put_kv_data(scope.profile_key, profile.to_dict())
        hour_note = "缺出生时刻（三柱模式）" if profile.unknown_hour else "已含出生时刻"
        gender_note = (
            "男"
            if profile.gender == "male"
            else "女"
            if profile.gender == "female"
            else "未指定，默认男"
        )
        solar_note = _format_solar_note(profile)
        solar_suffix = f" · {solar_note}" if solar_note else ""
        if profile.source == "bazi":
            pillars_text = " ".join(profile.pillars)
            scope_note = "三柱模式（缺时柱）" if profile.unknown_hour else "四柱完整"
            confirm = (
                f"已绑定你的四柱干支：{pillars_text}（{scope_note} · {gender_note}），"
                f"日柱为 {profile.day_pillar}。"
                "以后可用 /八字 评分、/八字 大运、/八字 今年 或 /八字 今日 查看分析。"
            )
        else:
            confirm = (
                f"已绑定你的阳历生日（{hour_note} · {gender_note}{solar_suffix}），日柱为 {profile.day_pillar}。"
                "以后可用 /八字 评分、/八字 大运、/八字 今年 或 /八字 今日 查看分析。"
            )
        return profile, confirm

    async def _bind(self, scope, content):
        _, confirm = await self._bind_profile(scope, content)
        return confirm

    async def _unbind(self, scope):
        async with self.profile_lock:
            await self.delete_kv_data(scope.profile_key)
        return "已删除你的八字绑定。"

    async def _resolve_bazi_profile(self, scope, content=""):
        supplied = str(content or "").strip()
        if supplied:
            return parse_profile(supplied, boundary=self.boundary)
        profile = await self._profile(scope)
        if profile is None:
            raise ValueError(
                "尚未绑定生辰资料。请先用 /八字 绑定 YYYYMMDD [HH:MM] [男/女]"
                " 或四柱干支（如 庚午 辛巳 庚辰 辛巳 男），或在指令后附带参数。"
            )
        return profile

    async def _can_manage(self, scope):
        if scope.admin:
            return True
        if scope.platform_name != "aiocqhttp":
            return False
        if scope.role:
            return scope.role in {"owner", "admin"}
        lookup = getattr(scope.bot, "call_action", None)
        if not lookup:
            return False
        try:
            response = await asyncio.wait_for(
                lookup(
                    action="get_group_member_info",
                    group_id=int(scope.group_id),
                    user_id=int(scope.user_id),
                    no_cache=True,
                ),
                timeout=8,
            )
            member = field(response, "data", response)
            return field(member, "role", "") in {"owner", "admin"}
        except Exception:
            return False

    async def _daily_switch(self, scope, action):
        if not scope.group_id:
            return "请在需要播报的群内使用 /八字日报 开|关|状态。"
        if action in {"", "状态"}:
            row = await self.scheduler.status(scope.group_umo)
            return f"本群干支日报：{'开' if row.get('enabled') else '关'}；北京时间 {self.daily_time}。"
        if action not in {"开", "关"}:
            return "格式：/八字日报 开|关|状态。"
        if not await self._can_manage(scope):
            return "仅群主、群管理员或 AstrBot 管理员可以设置本群日报。"
        await self.scheduler.set_enabled(scope.group_umo, action == "开")
        return f"本群干支日报已{action}。" + (
            f"每天北京时间 {self.daily_time} 发送五行流通和十天干日主简览图片，默认不配文字。"
            if action == "开"
            else ""
        )

    async def _report(self, instant=None):
        instant = instant or now_beijing()
        return build_report(snapshot(instant, self.boundary), profile=None)

    async def _components(self, report, *, image_only=False):
        if self.renderer is not None:
            try:
                async with self.render_gate:
                    png = await asyncio.to_thread(self.renderer.render, report)
                return [Image.fromBytes(png)]
            except Exception as exc:
                logger.warning(f"ganzhi 图片生成失败：{type(exc).__name__}")
        if image_only:
            # Let the scheduler record a failed attempt and retry without sending text.
            raise RuntimeError("日报图片暂不可用")
        return [Plain("图片暂不可用，以下为文字内容：\n" + compact_text(report))]

    async def _bazi_components(self, mode: str, bundle: dict):
        if self.bazi_renderer is not None:
            render_map = {
                "natal": self.bazi_renderer.render_bind_natal_flow,
                "paipan": self.bazi_renderer.render_paipan_card,
                "score": self.bazi_renderer.render_score_overall,
                "dayun": self.bazi_renderer.render_dayun_card,
                "year": self.bazi_renderer.render_year_compare,
                "today": self.bazi_renderer.render_today_score,
            }
            render_fn = render_map[mode]
            try:
                async with self.render_gate:
                    png = await asyncio.to_thread(render_fn, bundle)
                return [Image.fromBytes(png)]
            except Exception as exc:
                logger.warning(f"ganzhi 八字图片生成失败（{mode}）：{type(exc).__name__}")
        return [Plain("图片暂不可用，以下为文字内容：\n" + format_bazi_text(mode, bundle))]

    async def _help_components(self):
        if self.bazi_renderer is not None:
            try:
                async with self.render_gate:
                    png = await asyncio.to_thread(self.bazi_renderer.render_help_card)
                return [Image.fromBytes(png)]
            except Exception as exc:
                logger.warning(f"ganzhi 帮助图生成失败：{type(exc).__name__}")
        return [Plain(self.help_text())]

    @filter.command("八字", alias={"干支", "干支纪年法", "干支纪时法"})
    async def ganzhi_command(self, event: AstrMessageEvent, content: GreedyStr):
        """子平八字排盘、大运/流年/今日评分与指南图；help 查看纯文本说明。"""
        scope, instant = capture(event), now_beijing()
        text = str(content or "").strip()
        event.stop_event()
        try:
            if not text:
                yield event.chain_result(await self._help_components())
            elif text.lower() in {"help", "帮助"}:
                yield event.plain_result(self.help_text())
            elif text == "解绑":
                yield event.plain_result(await self._unbind(scope))
            elif text == "我的":
                p = await self._profile(scope)
                if not p:
                    yield event.plain_result(
                        "尚未绑定。用 /八字 绑定 199012031030 男 或 /八字 绑定 庚午 辛巳 庚辰 辛巳 女。"
                    )
                else:
                    gender_text = (
                        "男" if p.gender == "male" else "女" if p.gender == "female" else "未指定"
                    )
                    if p.source == "bazi":
                        scope_text = "三柱模式" if p.unknown_hour else "四柱完整"
                        yield event.plain_result(
                            f"已绑定四柱干支：{' '.join(p.pillars)}（{scope_text}/性别（{gender_text}），日柱：{p.day_pillar}）。"
                        )
                    elif p.unknown_hour:
                        detail = f"阳历生日换算 · 缺出生时刻（三柱模式）/性别（{gender_text}）"
                        yield event.plain_result(f"已绑定日柱/日主：{p.day_pillar}（{detail}）。")
                    else:
                        solar_note = _format_solar_note(p)
                        solar_suffix = f" · {solar_note}" if solar_note else ""
                        detail = f"阳历生辰换算 · 已含出生时刻/性别（{gender_text}）{solar_suffix}"
                        yield event.plain_result(f"已绑定日柱/日主：{p.day_pillar}（{detail}）。")
            else:
                parts = text.split(maxsplit=1)
                head = parts[0] if parts else ""
                tail = parts[1].strip() if len(parts) > 1 else ""
                if head == "绑定":
                    profile, confirm_text = await self._bind_profile(scope, tail)
                    natal_bundle = await asyncio.to_thread(
                        build_natal_report, profile, self.boundary
                    )
                    if self.bazi_renderer is not None:
                        try:
                            async with self.render_gate:
                                png = await asyncio.to_thread(
                                    self.bazi_renderer.render_bind_natal_flow, natal_bundle
                                )
                            yield event.chain_result([Plain(confirm_text), Image.fromBytes(png)])
                            return
                        except Exception as exc:
                            logger.warning(f"ganzhi 原局流通图生成失败：{type(exc).__name__}")
                    yield event.chain_result(
                        [Plain(confirm_text + "\n" + format_bazi_text("natal", natal_bundle))]
                    )
                elif head == "日报":
                    yield event.plain_result(await self._daily_switch(scope, tail or "状态"))
                elif head in {"此刻", "当前"}:
                    if tail:
                        yield event.plain_result(
                            "已关闭按单日主查看个人日运功能；查看当前公共四柱请发 /八字 此刻，"
                            "查看个人今日运势请用 /八字 今日，排盘请直接输入阳历生辰或四柱干支。"
                        )
                    else:
                        report = await self._report(instant)
                        yield event.chain_result(await self._components(report))
                elif head == "评分":
                    profile = await self._resolve_bazi_profile(scope, tail)
                    bundle = await asyncio.to_thread(build_natal_report, profile, self.boundary)
                    yield event.chain_result(await self._bazi_components("score", bundle))
                elif head == "大运":
                    profile = await self._resolve_bazi_profile(scope, tail)
                    bundle = await asyncio.to_thread(
                        build_dayun_report, profile, instant, self.boundary
                    )
                    yield event.chain_result(await self._bazi_components("dayun", bundle))
                elif head in _YEAR_ALIASES or _YEAR_CMD_RE.fullmatch(head):
                    target_year = instant.year if head in _YEAR_ALIASES else int(head)
                    profile = await self._resolve_bazi_profile(scope, tail)
                    bundle = await asyncio.to_thread(
                        build_year_report, profile, target_year, self.boundary
                    )
                    yield event.chain_result(await self._bazi_components("year", bundle))
                elif head == "今日":
                    profile = await self._resolve_bazi_profile(scope, tail)
                    bundle = await asyncio.to_thread(
                        build_today_report, profile, instant, self.boundary
                    )
                    yield event.chain_result(await self._bazi_components("today", bundle))
                else:
                    parsed = parse_profile(text, boundary=self.boundary)
                    bundle = await asyncio.to_thread(
                        build_paipan_report, parsed, instant, self.boundary
                    )
                    yield event.chain_result(await self._bazi_components("paipan", bundle))
        except ValueError as exc:
            yield event.plain_result(str(exc))
        except Exception as exc:
            logger.error(f"ganzhi 指令处理失败：{type(exc).__name__}")
            yield event.plain_result("八字处理暂时失败，请稍后重试；管理员可查看插件日志。")

    @filter.command("八字日报", alias={"干支日报", "干支纪年法日报", "干支纪时法日报"})
    async def daily_command(self, event: AstrMessageEvent, content: GreedyStr):
        """群主、群管理员或 AstrBot 管理员设置本群干支日报开关。"""
        scope = capture(event)
        action = str(content or "").strip()
        event.stop_event()
        try:
            yield event.plain_result(await self._daily_switch(scope, action))
        except Exception as exc:
            logger.error(f"ganzhi 日报设置失败：{type(exc).__name__}")
            yield event.plain_result("日报设置暂时失败，请稍后重试。")

    @filter.llm_tool(name="ganzhi_analyze")
    async def analyze_tool(
        self,
        event: AstrMessageEvent,
        profile: str = "",
        send_image: bool = True,
        mode: str = "now",
        year: str = "",
    ) -> str:
        """查询当前公共四柱、原局五行流通、专业排盘、原局评分、当前大运、指定流年对比或今日运势，返回脱敏计算事实供解读。默认输入即为太阳时直排，附带城市或经度时按真太阳时校正。生日默认且只接受阳历，也支持直接输入四柱干支。已关闭单日主日运查询。

        Args:
            profile(string): 可留空，或阳历生辰如 19900515 10:30 男 成都、阳历生日如 20010319、四柱干支如 庚午 辛巳 庚辰 辛巳 女。用户说农历时先让其换成阳历，不得当作阳历。
            send_image(boolean): 是否同时向当前会话发送对应图片，默认 true。
            mode(string): 查询模式，可选 now（当前公共四柱，默认，不带 profile）、natal（原局五行流通）、paipan（专业排盘大运流年）、score（原局综合评分）、dayun（当前大运评分）、year（指定年份与大运对比）、today（今日运势评分）。
            year(string): 当 mode 为 year 时指定 4 位公历年份如 2026（也支持 今年）；留空默认当年。
        """
        scope, instant = capture(event), now_beijing()
        supplied = str(profile or "").strip()
        mode_norm = str(mode or "now").strip().lower()
        try:
            if mode_norm == "now":
                if supplied:
                    return "已关闭单日主日运查询，个人分析请使用 mode='today'、'paipan'、'score'、'dayun' 或 'year'。"
                report = await self._report(instant)
                components = await self._components(report) if send_image else None
                payload_text = agent_payload(report)
            elif mode_norm in {"natal", "paipan", "score", "dayun", "year", "today"}:
                prof = await self._resolve_bazi_profile(scope, supplied)
                if mode_norm in {"natal", "score"}:
                    bundle = await asyncio.to_thread(build_natal_report, prof, self.boundary)
                elif mode_norm == "paipan":
                    bundle = await asyncio.to_thread(
                        build_paipan_report, prof, instant, self.boundary
                    )
                elif mode_norm == "dayun":
                    bundle = await asyncio.to_thread(
                        build_dayun_report, prof, instant, self.boundary
                    )
                elif mode_norm == "year":
                    year_raw = str(year or "").strip()
                    year_str = (
                        str(instant.year) if not year_raw or year_raw in _YEAR_ALIASES else year_raw
                    )
                    if not _YEAR_CMD_RE.fullmatch(year_str):
                        raise ValueError("year 须为 1900–2100 之间的 4 位公历年份，例如 2026。")
                    bundle = await asyncio.to_thread(
                        build_year_report, prof, int(year_str), self.boundary
                    )
                else:
                    bundle = await asyncio.to_thread(
                        build_today_report, prof, instant, self.boundary
                    )
                components = await self._bazi_components(mode_norm, bundle) if send_image else None
                payload_text = _bazi_agent_payload(mode_norm, bundle)
            else:
                return "mode 只能是 now、natal、paipan、score、dayun、year 或 today。"

            status = "未请求发送图片"
            if send_image and components is not None:
                try:
                    sent = await asyncio.wait_for(
                        self.context.send_message(scope.umo, MessageChain(components)),
                        timeout=30,
                    )
                    status = (
                        "简明卡片已发送"
                        if sent is not False
                        else "平台未接受卡片，仍可按以下数据解读"
                    )
                except Exception:
                    status = "卡片发送失败，仍可按以下数据解读"
            return status + "\n" + payload_text
        except ValueError as exc:
            return str(exc)
        except Exception as exc:
            logger.error(f"ganzhi 工具失败：{type(exc).__name__}")
            return "干支查询暂时失败，请稍后重试；不要自行猜测计算结果。"

    @filter.llm_tool(name="ganzhi_profile")
    async def profile_tool(
        self, event: AstrMessageEvent, action: str = "view", profile: str = ""
    ) -> str:
        """管理当前发送人自己的阳历生辰或四柱干支绑定。只有用户明确要求记住、绑定、修改或删除时才用 bind/unbind；临时分析请调用 ganzhi_analyze。已关闭单独录入日柱或日主功能。

        Args:
            action(string): view 查看自己的绑定摘要，bind 绑定或覆盖自己的资料，unbind 删除自己的资料。
            profile(string): bind 时必填；支持阳历生辰如 19900515 10:30 男 成都、阳历生日如 20010319 或四柱干支如 庚午 辛巳 庚辰 辛巳 女。默认阳历，不接受农历或单日柱；填城市或经度时自动按真太阳时校正。
        """
        scope = capture(event)
        try:
            if action == "bind":
                return await self._bind(scope, profile)
            if action == "unbind":
                return await self._unbind(scope)
            if action == "view":
                p = await self._profile(scope)
                if not p:
                    return "尚未绑定八字资料。"
                if p.source == "bazi":
                    return f"已绑定四柱干支：{' '.join(p.pillars)}（日柱：{p.day_pillar}）。"
                return f"已绑定日柱：{p.day_pillar}。"
            return "action 只能是 view、bind 或 unbind。"
        except ValueError as exc:
            return str(exc)
        except Exception as exc:
            logger.error(f"ganzhi 资料管理失败：{type(exc).__name__}")
            return "资料处理暂时失败，请稍后重试。"

    async def _publish_daily(self, umo, instant, guarded_send):
        report = build_report(snapshot(instant, self.boundary), daily=True)
        components = await self._components(report, image_only=True)
        append_text = bool(self.config.get("daily_append_text", False))
        narration = ""
        if append_text and self.config.get("daily_use_ai", True):
            try:

                async def generate():
                    provider_id = str(self.config.get("daily_provider_id", "") or "")
                    if not provider_id:
                        provider_id = await self.context.get_current_chat_provider_id(umo=umo)
                    if not provider_id:
                        raise ValueError("无可用日报模型")
                    return await self.context.llm_generate(
                        chat_provider_id=provider_id,
                        prompt="请写简短群公共干支日报，控制在250–400字。先用一句话报当日干支与五行流通，"
                        "然后逐个覆盖甲乙丙丁戊己庚辛壬癸十个日主，每个只写一行短建议。"
                        "图片已有宜忌表，不要重复整表，不写长篇原理、百分比、免责声明和结尾总结。"
                        "不针对群成员，不编造完整命局，不改写工具历法结果。"
                        "候选通关、制约和合化须保留条件语气，不能说成已经成功。依据：\n"
                        + agent_payload(report),
                    )

                response = await asyncio.wait_for(generate(), timeout=self.timeout)
                narration = str(response.completion_text or "").strip()
                if not narration or len(narration) > 3500:
                    raise ValueError("日报模型输出为空或过长")
            except Exception as exc:
                narration = ""
                logger.warning(f"ganzhi 日报使用规则简报：{type(exc).__name__}")
        # The deterministic card includes all ten stems even if the model omits one.
        if narration:
            components.append(Plain("AI 日报解读\n" + narration))
        elif append_text:
            components.append(Plain(compact_text(report)))
        await guarded_send(lambda: self.context.send_message(umo, MessageChain(components)))
