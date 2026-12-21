"""Formal Bazi chart calculation, classical rule evaluation, and layered scoring engine."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from lunar_python import Solar
from lunar_python.util import LunarUtil

from .calendar_core import BEIJING, Profile, resolve_true_solar
from .engine import ten_god as plugin_ten_god
from .wuxing import element_relation, flow

ROOT = Path(__file__).resolve().parent
PRIMITIVES = json.loads((ROOT / "data" / "primitives.json").read_text(encoding="utf-8"))
RULES_DATA = json.loads((ROOT / "data" / "bazi_rules.json").read_text(encoding="utf-8"))
RULES = [r for r in RULES_DATA["rules"] if r.get("enabled", True)]
TEN_GODS_DATA = json.loads((ROOT / "data" / "ten_gods.json").read_text(encoding="utf-8"))

CHANG_SHENG_ORDER = [
    "长生",
    "沐浴",
    "冠带",
    "临官",
    "帝旺",
    "衰",
    "病",
    "死",
    "墓",
    "绝",
    "胎",
    "养",
]

CHANG_SHENG_START = {
    "甲": 11,
    "乙": 6,
    "丙": 2,
    "丁": 9,
    "戊": 2,
    "己": 9,
    "庚": 5,
    "辛": 0,
    "壬": 8,
    "癸": 3,
}

DIM_DEFS = [
    ("pattern", "格局层次"),
    ("career", "事业官运"),
    ("wealth", "财富运势"),
    ("love", "婚姻感情"),
    ("personality", "才智心性"),
    ("stability", "岁运安稳"),
]

TEN_GOD_SHORT = {
    "比肩": "比",
    "劫财": "劫",
    "食神": "食",
    "伤官": "伤",
    "偏财": "才",
    "正财": "财",
    "七杀": "杀",
    "正官": "官",
    "偏印": "枭",
    "正印": "印",
    "日主": "元",
}

# 《子平真诠》《三命通会》男女命（乾造/坤造）核心规则权重修正差值
GENDER_RULE_IMPACT_DELTA: dict[str, dict[str, dict[str, int]]] = {
    "rule_shang_guan_jian_guan": {"male": {"love": 4}, "female": {"love": -5}},
    "rule_guan_sha_hun_za": {"male": {"love": 4}, "female": {"love": -4}},
    "rule_bi_jie_duo_cai": {"male": {"love": -5}, "female": {"love": 3}},
    "rule_cai_guan_shuang_mei": {"male": {"love": 2}, "female": {"love": 6}},
    "rule_shi_shen_sheng_cai": {"male": {"love": 4}, "female": {"love": 1}},
    "rule_shang_guan_pei_yin": {
        "male": {"career": 2},
        "female": {"love": 5, "stability": 3},
    },
    "rule_sha_yin_xiang_sheng": {
        "male": {"career": 2},
        "female": {"love": 4, "stability": 2},
    },
    "rule_kui_gang_ri_zhu": {
        "male": {"career": 2, "love": 1},
        "female": {"love": -3, "personality": 2},
    },
    "rule_yang_ren_jia_sha": {
        "male": {"career": 2},
        "female": {"love": -3, "stability": -2},
    },
    "rule_shi_shang_pian_guan": {"male": {"career": 2}, "female": {"love": 3}},
    "rule_cai_guan_you_gen": {"male": {"wealth": 2, "love": 2}, "female": {"love": 4}},
}

_BIRTH_REQUIRED_MSG = (
    "旧版单日柱/日主绑定已停用，请先用 /八字 绑定 YYYYMMDD [HH:MM] [男/女]"
    " 或四柱干支（如 庚午 辛巳 庚辰 辛巳 男）重新绑定后再查看完整排盘与评分。"
)


def clamp_score(value: float) -> int:
    return max(20, min(98, round(value)))


def score_to_level(score: int) -> str:
    if score >= 82:
        return "上佳"
    if score >= 68:
        return "良好"
    if score >= 52:
        return "平稳"
    return "需防"


def get_ten_god(day_master: str, target_stem: str) -> str | None:
    if not day_master or not target_stem:
        return None
    if day_master not in PRIMITIVES["stems"] or target_stem not in PRIMITIVES["stems"]:
        return None
    return plugin_ten_god(day_master, target_stem)


def get_di_shi(day_master: str, branch: str) -> str:
    dm_info = PRIMITIVES["stems"].get(day_master)
    br_info = PRIMITIVES["branches"].get(branch)
    if not dm_info or not br_info:
        return ""
    start_idx = CHANG_SHENG_START[day_master]
    cur_idx = br_info["index"]
    offset = (
        (cur_idx - start_idx + 12) % 12
        if dm_info["yinyang"] == "阳"
        else (start_idx - cur_idx + 12) % 12
    )
    return CHANG_SHENG_ORDER[offset]


def build_pillar(
    key: str, label: str, gan_zhi: str, day_master: str, is_day: bool = False
) -> dict | None:
    if not gan_zhi or len(gan_zhi) != 2:
        return None
    stem, branch = gan_zhi[0], gan_zhi[1]
    stem_info = PRIMITIVES["stems"][stem]
    branch_info = PRIMITIVES["branches"][branch]
    hidden = branch_info.get("hidden", [])
    hidden_tg = [get_ten_god(day_master, h) for h in hidden]
    stem_tg = "日主" if is_day else get_ten_god(day_master, stem)
    main_tg = hidden_tg[0] if hidden_tg else None
    return {
        "key": key,
        "label": label,
        "ganZhi": gan_zhi,
        "stem": stem,
        "branch": branch,
        "stemWuxing": stem_info["wuxing"],
        "stemYinYang": stem_info["yinyang"],
        "branchWuxing": branch_info["wuxing"],
        "branchYinYang": branch_info["yinyang"],
        "tenGod": stem_tg,
        "tenGodShort": TEN_GOD_SHORT.get(stem_tg or "", ""),
        "hiddenStems": hidden,
        "hiddenTenGods": hidden_tg,
        "mainHiddenTenGod": main_tg,
        "mainHiddenTenGodShort": TEN_GOD_SHORT.get(main_tg or "", ""),
        "nayin": LunarUtil.NAYIN.get(gan_zhi, ""),
        "diShi": get_di_shi(day_master, branch),
        "ziZuo": get_di_shi(stem, branch),
        "xunKong": LunarUtil.getXunKong(gan_zhi),
    }


def extract_relations(entities: list[dict]) -> dict:
    result = {
        "liu_he": [],
        "liu_chong": [],
        "san_he": [],
        "san_hui": [],
        "xiang_xing": [],
        "xiang_hai": [],
        "gan_he": [],
        "gan_chong": [],
        "tian_ke_di_chong": [],
        "fu_yin": [],
    }
    pair_map = {k: {} for k in ("liu_he", "liu_chong", "xiang_hai", "gan_he", "gan_chong")}
    for rel_key, cfg_key in (
        ("liu_he", "rel_liu_he"),
        ("liu_chong", "rel_liu_chong"),
        ("xiang_hai", "rel_xiang_hai"),
        ("gan_he", "rel_gan_he"),
        ("gan_chong", "rel_gan_chong"),
    ):
        for p in PRIMITIVES["relations"][cfg_key]["pairs"]:
            pair_map[rel_key][p["a"] + p["b"]] = p
            pair_map[rel_key][p["b"] + p["a"]] = p

    for i in range(len(entities)):
        for j in range(i + 1, len(entities)):
            e1, e2 = entities[i], entities[j]
            pillars = [e1["key"], e2["key"]]
            labels = f"{e1['label']}({e1['ganZhi']}) ↔ {e2['label']}({e2['ganZhi']})"
            if e1["ganZhi"] == e2["ganZhi"]:
                result["fu_yin"].append(
                    {
                        "type": "fu_yin",
                        "label": f"{e1['ganZhi']}伏吟",
                        "detail": f"{labels} 干支全同",
                        "pillars": pillars,
                    }
                )
            br_pair = e1["branch"] + e2["branch"]
            if br_pair in pair_map["liu_he"]:
                info = pair_map["liu_he"][br_pair]
                result["liu_he"].append(
                    {
                        "type": "liu_he",
                        "label": info["label"],
                        "detail": f"{labels}：{info['label']}",
                        "pillars": pillars,
                    }
                )
            if br_pair in pair_map["liu_chong"]:
                info = pair_map["liu_chong"][br_pair]
                result["liu_chong"].append(
                    {
                        "type": "liu_chong",
                        "label": info["label"],
                        "detail": f"{labels}：{info['label']}",
                        "pillars": pillars,
                    }
                )
                w1 = PRIMITIVES["stems"][e1["stem"]]["wuxing"]
                w2 = PRIMITIVES["stems"][e2["stem"]]["wuxing"]
                if (
                    PRIMITIVES["wuxingRelations"][w1]["controls"] == w2
                    or PRIMITIVES["wuxingRelations"][w2]["controls"] == w1
                ):
                    result["tian_ke_di_chong"].append(
                        {
                            "type": "tian_ke_di_chong",
                            "label": f"{e1['ganZhi']}与{e2['ganZhi']}天克地冲",
                            "detail": f"{labels}：天干({e1['stem']}/{e2['stem']})相克且地支({info['label']})",
                            "pillars": pillars,
                        }
                    )
            if br_pair in pair_map["xiang_hai"]:
                info = pair_map["xiang_hai"][br_pair]
                result["xiang_hai"].append(
                    {
                        "type": "xiang_hai",
                        "label": info["label"],
                        "detail": f"{labels}：{info['label']}",
                        "pillars": pillars,
                    }
                )
            st_pair = e1["stem"] + e2["stem"]
            if st_pair in pair_map["gan_he"]:
                info = pair_map["gan_he"][st_pair]
                result["gan_he"].append(
                    {
                        "type": "gan_he",
                        "label": info["label"],
                        "detail": f"{labels}：{info['label']}",
                        "pillars": pillars,
                    }
                )
            if st_pair in pair_map["gan_chong"]:
                info = pair_map["gan_chong"][st_pair]
                result["gan_chong"].append(
                    {
                        "type": "gan_chong",
                        "label": info["label"],
                        "detail": f"{labels}：{info['label']}",
                        "pillars": pillars,
                    }
                )

    branch_to_entities: dict[str, list[dict]] = {}
    for e in entities:
        branch_to_entities.setdefault(e["branch"], []).append(e)

    for g in PRIMITIVES["relations"]["rel_san_he"]["groups"]:
        if all(b in branch_to_entities for b in g["branches"]):
            involved = [x for b in g["branches"] for x in branch_to_entities[b]]
            result["san_he"].append(
                {
                    "type": "san_he",
                    "label": g["label"],
                    "result": g["result"],
                    "detail": " + ".join(f"{x['label']}({x['branch']})" for x in involved)
                    + f" 聚成 {g['label']}",
                    "pillars": list(dict.fromkeys(x["key"] for x in involved)),
                }
            )

    for g in PRIMITIVES["relations"]["rel_san_hui"]["groups"]:
        if all(b in branch_to_entities for b in g["branches"]):
            involved = [x for b in g["branches"] for x in branch_to_entities[b]]
            result["san_hui"].append(
                {
                    "type": "san_hui",
                    "label": g["label"],
                    "result": g["result"],
                    "detail": " + ".join(f"{x['label']}({x['branch']})" for x in involved)
                    + f" 会成 {g['label']}",
                    "pillars": list(dict.fromkeys(x["key"] for x in involved)),
                }
            )

    for rule in PRIMITIVES["relations"]["rel_xiang_xing"]["rules"]:
        if "selfBranches" in rule:
            for b in rule["selfBranches"]:
                lst = branch_to_entities.get(b, [])
                if len(lst) >= 2:
                    result["xiang_xing"].append(
                        {
                            "type": "xiang_xing",
                            "label": f"{b}{b}自刑",
                            "detail": "、".join(f"{x['label']}({x['branch']})" for x in lst)
                            + f" 构成{b}{b}自刑",
                            "pillars": [x["key"] for x in lst],
                        }
                    )
        else:
            matched_br = [b for b in rule["branches"] if b in branch_to_entities]
            if len(matched_br) >= rule.get("minMatch", 2):
                involved = [x for b in matched_br for x in branch_to_entities[b]]
                result["xiang_xing"].append(
                    {
                        "type": "xiang_xing",
                        "label": rule["label"],
                        "detail": " + ".join(f"{x['label']}({x['branch']})" for x in involved)
                        + f" 触发{rule['label']}",
                        "pillars": list(dict.fromkeys(x["key"] for x in involved)),
                    }
                )
    return result


def evaluate_wuxing_and_strength(pillars_list: list[dict], day_master: str) -> tuple[dict, dict]:
    scores = {"木": 0.0, "火": 0.0, "土": 0.0, "金": 0.0, "水": 0.0}
    hidden_weights = [1.0, 0.45, 0.25]
    for p in pillars_list:
        if not p:
            continue
        w_stem = 1.2 if p["key"] == "month" else 1.0
        w_branch = 2.6 if p["key"] == "month" else 1.4
        scores[p["stemWuxing"]] += w_stem
        for idx, hs in enumerate(p["hiddenStems"]):
            hw = PRIMITIVES["stems"][hs]["wuxing"]
            hw_factor = hidden_weights[idx] if idx < len(hidden_weights) else 0.2
            scores[hw] += hw_factor * (w_branch / 1.4)
    for k in scores:
        scores[k] = round(scores[k], 2)

    dm_wx = PRIMITIVES["stems"][day_master]["wuxing"]
    dm_rel = PRIMITIVES["wuxingRelations"][dm_wx]
    same_party = scores[dm_wx] + scores[dm_rel["generatedBy"]]
    total = sum(scores.values()) or 1.0
    ratio = round((same_party / total) * 100)

    month_p = next((p for p in pillars_list if p and p["key"] == "month"), None)
    de_ling = False
    if month_p and month_p["hiddenStems"]:
        main_wx = PRIMITIVES["stems"][month_p["hiddenStems"][0]]["wuxing"]
        de_ling = main_wx in (dm_wx, dm_rel["generatedBy"])

    if ratio >= 62:
        level = "极强"
    elif ratio >= 50:
        level = "偏强"
    elif ratio >= 38:
        level = "中和"
    elif ratio >= 26:
        level = "偏弱"
    else:
        level = "极弱"

    return scores, {
        "score": ratio,
        "level": level,
        "deLing": de_ling,
        "samePartyScore": round(same_party, 2),
        "otherPartyScore": round(total - same_party, 2),
        "summary": f"同党({dm_wx}/{dm_rel['generatedBy']})占比 {ratio}%，{'得月令生扶' if de_ling else '失月令'}，判定：{level}",
    }


def summarize_ten_gods(pillars_list: list[dict], extra_pillars: list[dict]) -> dict:
    natal_stems = []
    natal_hidden = []
    natal_counts: dict[str, int] = {}
    for p in pillars_list:
        if not p:
            continue
        if p["key"] != "day" and p["tenGod"]:
            natal_stems.append(p["tenGod"])
            natal_counts[p["tenGod"]] = natal_counts.get(p["tenGod"], 0) + 1
        for htg in p["hiddenTenGods"]:
            natal_hidden.append(htg)
            natal_counts[htg] = natal_counts.get(htg, 0) + 1

    comb_stems = list(natal_stems)
    comb_hidden = list(natal_hidden)
    comb_counts = dict(natal_counts)
    for lp in extra_pillars:
        if not lp:
            continue
        if lp["tenGod"]:
            comb_stems.append(lp["tenGod"])
            comb_counts[lp["tenGod"]] = comb_counts.get(lp["tenGod"], 0) + 1
        for htg in lp["hiddenTenGods"]:
            comb_hidden.append(htg)
            comb_counts[htg] = comb_counts.get(htg, 0) + 1

    return {
        "natalStemsTenGods": natal_stems,
        "natalBranchesHiddenTenGods": natal_hidden,
        "natalCounts": natal_counts,
        "combinedStemsTenGods": comb_stems,
        "combinedBranchesHiddenTenGods": comb_hidden,
        "combinedCounts": comb_counts,
    }


def infer_main_pattern(month_p: dict, day_master: str) -> dict:
    lu_br = PRIMITIVES["luMap"][day_master]
    yr_br = PRIMITIVES["yangRenMap"][day_master]
    main_tg = month_p["mainHiddenTenGod"]
    if month_p["branch"] == lu_br:
        return {
            "name": "建禄格",
            "monthTenGod": main_tg,
            "summary": f"月令{month_p['branch']}为日主{day_master}临官建禄之地，身有根基，宜见财官或食伤泄秀。",
        }
    if month_p["branch"] == yr_br:
        return {
            "name": "阳刃格",
            "monthTenGod": main_tg,
            "summary": f"月令{month_p['branch']}为日主{day_master}帝旺阳刃之地，刚烈气足，喜官杀制伏或食伤泄气。",
        }
    return {
        "name": f"{main_tg}格",
        "monthTenGod": main_tg,
        "summary": f"月令{month_p['branch']}本气司权为「{main_tg}」，按《子平真诠》月令取格法立为{main_tg}格。",
    }


def infer_yong_shen(day_master: str, month_branch: str, strength: dict, wx_scores: dict) -> dict:
    dm_wx = PRIMITIVES["stems"][day_master]["wuxing"]
    rel = PRIMITIVES["wuxingRelations"][dm_wx]
    yin_wx = rel["generatedBy"]
    shishang_wx = rel["generates"]
    cai_wx = rel["controls"]
    guan_wx = rel["controlledBy"]

    wx_to_tg = {
        dm_wx: "比肩/劫财",
        yin_wx: "正印/偏印",
        shishang_wx: "食神/伤官",
        cai_wx: "正财/偏财",
        guan_wx: "正官/七杀",
    }
    reason_parts = []
    if strength["level"] in ("极强", "偏强"):
        cands = sorted([guan_wx, shishang_wx, cai_wx], key=lambda w: wx_scores[w])
        fuyi = cands[:2]
        xi_wx = [guan_wx, shishang_wx, cai_wx]
        ji_wx = [dm_wx, yin_wx]
        reason_parts.append(
            f"日主{day_master}({dm_wx})【{strength['level']}】（同党占比{strength['score']}%），扶抑法宜克泄耗，首选【{'、'.join(fuyi)}】。"
        )
    elif strength["level"] in ("极弱", "偏弱"):
        fuyi = [yin_wx, dm_wx]
        xi_wx = [yin_wx, dm_wx]
        ji_wx = [guan_wx, shishang_wx, cai_wx]
        reason_parts.append(
            f"日主{day_master}({dm_wx})【{strength['level']}】（同党占比{strength['score']}%），扶抑法急需生扶，首选印比【{yin_wx}、{dm_wx}】。"
        )
    else:
        sorted_wx = sorted(["木", "火", "土", "金", "水"], key=lambda w: wx_scores[w])
        fuyi = sorted_wx[:2]
        xi_wx = list(dict.fromkeys([yin_wx, guan_wx, shishang_wx]))
        if sorted_wx[0] not in xi_wx:
            xi_wx.insert(0, sorted_wx[0])
        heaviest = sorted_wx[4]
        ji_wx = [dm_wx] if heaviest == dm_wx else [heaviest]
        reason_parts.append(
            f"日主{day_master}({dm_wx})【中和】平衡，宜顺势流通并兼顾最弱五行【{sorted_wx[0]}】。"
        )

    if month_branch in ("亥", "子", "丑"):
        has_fire = wx_scores["火"] >= 0.8
        tiao_hou = {
            "season": "冬季寒湿",
            "needWuxing": "火",
            "satisfied": has_fire,
            "note": "冬令寒局原局已见火暖局调候"
            if has_fire
            else "冬令水冷金寒，急需丙丁巳午火暖局调候",
        }
        if "火" not in xi_wx:
            xi_wx.append("火")
        ji_wx = [w for w in ji_wx if w != "火"]
    elif month_branch in ("巳", "午", "未"):
        has_water = wx_scores["水"] >= 0.8
        tiao_hou = {
            "season": "夏季炎燥",
            "needWuxing": "水",
            "satisfied": has_water,
            "note": "夏令炎燥已见水润泽，成水火既济之象"
            if has_water
            else "夏令火炎土燥，宜见壬癸亥子水润泽降温",
        }
        if "水" not in xi_wx:
            xi_wx.append("水")
        ji_wx = [w for w in ji_wx if w != "水"]
    else:
        tiao_hou = {
            "season": "春季温和" if month_branch in ("寅", "卯", "辰") else "秋季清肃",
            "needWuxing": None,
            "satisfied": True,
            "note": "春秋令寒暖适中，以扶抑顺用为主",
        }

    return {
        "fuyi": fuyi,
        "tiaoHou": tiao_hou,
        "xiWuxing": xi_wx,
        "jiWuxing": ji_wx,
        "xiTenGods": [wx_to_tg[w] for w in xi_wx if w in wx_to_tg],
        "jiTenGods": [wx_to_tg[w] for w in ji_wx if w in wx_to_tg],
        "reasoning": " ".join(reason_parts),
    }


def calculate_bazi(
    *,
    year: int,
    month: int,
    day: int,
    hour: int = 12,
    minute: int = 0,
    gender: str = "male",
    unknown_hour: bool = False,
    boundary: str = "midnight",
    target_year: int | None = None,
    ignore_luck: bool = False,
    ignore_liunian: bool = False,
    extra_month_gz: str | None = None,
    extra_day_gz: str | None = None,
    location: str = "",
    longitude: float | None = None,
    timezone_offset: float = 8.0,
    true_solar: bool = False,
) -> dict:
    if boundary not in {"midnight", "zi"}:
        raise ValueError("换日规则只能是 midnight 或 zi。")
    if not 1900 <= year <= 2100:
        raise ValueError("目前支持 1900–2100 年。")
    if target_year is not None and (target_year < year or target_year > 2100):
        raise ValueError(f"查询年份 {target_year} 须在出生年份 {year} 与 2100 之间。")

    eff_gender = gender or "male"
    apply_correction = bool(true_solar and not unknown_hour)
    eff_lon = 120.0 if longitude is None else float(longitude)
    ts = resolve_true_solar(
        year,
        month,
        day,
        12 if unknown_hour else hour,
        0 if unknown_hour else minute,
        longitude=eff_lon,
        timezone_offset=timezone_offset,
        apply_correction=apply_correction,
    )
    bj_dt = ts["bj_dt"]
    solar_dt = ts["solar_dt"]

    # Year/Month pillars and Dayun start strictly follow astronomical UT+8 solar-term instants.
    term_solar = Solar.fromYmdHms(
        bj_dt.year, bj_dt.month, bj_dt.day, bj_dt.hour, bj_dt.minute, bj_dt.second
    )
    term_ec = term_solar.getLunar().getEightChar()
    term_ec.setSect(2 if boundary == "midnight" else 1)

    # Day/Hour pillars and lunar calendar display follow local true-solar datetime.
    local_solar = Solar.fromYmdHms(
        solar_dt.year, solar_dt.month, solar_dt.day, solar_dt.hour, solar_dt.minute, solar_dt.second
    )
    lunar = local_solar.getLunar()
    ec = lunar.getEightChar()
    ec.setSect(2 if boundary == "midnight" else 1)

    year_gz = term_ec.getYear()
    month_gz = term_ec.getMonth()
    day_gz = ec.getDay()
    hour_gz = None if unknown_hour else ec.getTime()

    gender_num = 1 if eff_gender == "male" else 0
    yun = term_ec.getYun(gender_num)
    start_age_info = {
        "years": yun.getStartYear(),
        "months": yun.getStartMonth(),
        "days": yun.getStartDay(),
        "isForward": yun.isForward(),
        "startSolar": yun.getStartSolar().toYmd(),
    }

    day_master = day_gz[0]
    dayun_list = []
    for idx, dy in enumerate(yun.getDaYun()):
        dy_gz = dy.getGanZhi() or "童限"
        is_child = not dy.getGanZhi()
        dy_pillar = None if is_child else build_pillar("dayun", "大运", dy_gz, day_master)
        lns = []
        for ln in dy.getLiuNian():
            ln_gz = ln.getGanZhi()
            ln_p = build_pillar("liunian", "流年", ln_gz, day_master)
            lns.append(
                {
                    "year": ln.getYear(),
                    "age": ln.getAge(),
                    "ganZhi": ln_gz,
                    "stem": ln_gz[0],
                    "branch": ln_gz[1],
                    "stemWuxing": ln_p["stemWuxing"],
                    "branchWuxing": ln_p["branchWuxing"],
                    "tenGod": ln_p["tenGod"],
                    "stemTenGodShort": ln_p["tenGodShort"],
                    "branchMainTenGodShort": ln_p["mainHiddenTenGodShort"],
                    "diShi": ln_p["diShi"],
                }
            )
        dayun_list.append(
            {
                "index": idx,
                "ganZhi": dy_gz,
                "isChildLimit": is_child,
                "startYear": dy.getStartYear(),
                "endYear": dy.getEndYear(),
                "startAge": dy.getStartAge(),
                "endAge": dy.getEndAge(),
                "stem": "" if is_child else dy_gz[0],
                "branch": "" if is_child else dy_gz[1],
                "stemWuxing": "" if is_child else dy_pillar["stemWuxing"],
                "branchWuxing": "" if is_child else dy_pillar["branchWuxing"],
                "tenGod": "" if is_child else dy_pillar["tenGod"],
                "stemTenGodShort": "" if is_child else dy_pillar["tenGodShort"],
                "branchMainTenGodShort": "" if is_child else dy_pillar["mainHiddenTenGodShort"],
                "diShi": "" if is_child else dy_pillar["diShi"],
                "liuNian": lns,
            }
        )

    year_p = build_pillar("year", "年柱", year_gz, day_master)
    month_p = build_pillar("month", "月柱", month_gz, day_master)
    day_p = build_pillar("day", "日柱", day_gz, day_master, is_day=True)
    hour_p = build_pillar("hour", "时柱", hour_gz, day_master) if hour_gz else None
    pillars_list = [p for p in (year_p, month_p, day_p, hour_p) if p]

    selected_dayun = None
    selected_liunian = None
    if not ignore_luck and dayun_list:
        chosen_dy = None
        chosen_ln = None
        if target_year is not None:
            for dy in dayun_list:
                for ln in dy["liuNian"]:
                    if ln["year"] == target_year:
                        chosen_dy = dy
                        chosen_ln = ln
                        break
                if chosen_dy:
                    break
        else:
            chosen_dy = next((d for d in dayun_list if not d["isChildLimit"]), dayun_list[0])

        if chosen_dy and not chosen_dy["isChildLimit"]:
            selected_dayun = {
                **build_pillar("dayun", "大运", chosen_dy["ganZhi"], day_master),
                "index": chosen_dy["index"],
                "startYear": chosen_dy["startYear"],
                "endYear": chosen_dy["endYear"],
                "startAge": chosen_dy["startAge"],
                "endAge": chosen_dy["endAge"],
                "isChildLimit": False,
                "liuNianList": chosen_dy["liuNian"],
            }
        if not ignore_liunian:
            if chosen_ln is None and chosen_dy and chosen_dy["liuNian"]:
                chosen_ln = chosen_dy["liuNian"][0]
            if chosen_ln is None and target_year is not None:
                # Fallback for target years beyond the 10th Dayun cycle within 1900..2100.
                mid_year_ec = (
                    Solar.fromYmdHms(target_year, 6, 15, 12, 0, 0).getLunar().getEightChar()
                )
                ln_gz = mid_year_ec.getYear()
                chosen_ln = {
                    "year": target_year,
                    "age": target_year - year + 1,
                    "ganZhi": ln_gz,
                    "tenGod": get_ten_god(day_master, ln_gz[0]),
                }
            if chosen_ln:
                selected_liunian = {
                    **build_pillar("liunian", "流年", chosen_ln["ganZhi"], day_master),
                    "year": chosen_ln["year"],
                    "age": chosen_ln["age"],
                }

    selected_liumonth = (
        build_pillar("liumonth", "流月", extra_month_gz, day_master) if extra_month_gz else None
    )
    selected_liuday = (
        build_pillar("liuday", "流日", extra_day_gz, day_master) if extra_day_gz else None
    )

    extra_pillars = [
        p for p in (selected_dayun, selected_liunian, selected_liumonth, selected_liuday) if p
    ]
    natal_relations = extract_relations(pillars_list)
    combined_relations = extract_relations(pillars_list + extra_pillars)
    luck_relations = {
        k: [
            item
            for item in v
            if any(pk in item["pillars"] for pk in ("dayun", "liunian", "liumonth", "liuday"))
        ]
        for k, v in combined_relations.items()
    }

    wx_scores, dm_strength = evaluate_wuxing_and_strength(pillars_list, day_master)
    tg_summary = summarize_ten_gods(pillars_list, extra_pillars)
    pattern = infer_main_pattern(month_p, day_master)
    yong_shen = infer_yong_shen(day_master, month_p["branch"], dm_strength, wx_scores)

    flow_pillars = [
        (label, p["ganZhi"])
        for label, p in (("年", year_p), ("月", month_p), ("日", day_p), ("时", hour_p))
        if p
    ]
    natal_flow = flow(flow_pillars, month_p["branch"])

    lu_branch = PRIMITIVES["luMap"][day_master]
    params = {
        "dayPillar": day_p["ganZhi"],
        "dayMaster": day_master,
        "dayBranch": day_p["branch"],
        "monthBranch": month_p["branch"],
        "hourStem": hour_p["stem"] if hour_p else None,
        "hourBranch": hour_p["branch"] if hour_p else None,
        "hourTenGod": hour_p["tenGod"] if hour_p else None,
        "isMonthJianLu": month_p["branch"] == lu_branch,
        "isHourGuiLu": (hour_p["branch"] == lu_branch) if hour_p else None,
    }

    return {
        "gender": eff_gender,
        "unknownHour": unknown_hour,
        "solarTimeInfo": {
            "applied": apply_correction,
            "location": location,
            "longitude": round(eff_lon, 2),
            "timezone": timezone_offset,
            "correctionMinutes": ts["correction_minutes"],
        },
        "lunarText": f"{lunar.getMonthInChinese()}月{lunar.getDayInChinese()}",
        "startAgeInfo": start_age_info,
        "pillars": {"year": year_p, "month": month_p, "day": day_p, "hour": hour_p},
        "extraPillars": extra_pillars,
        "selectedDayun": selected_dayun,
        "selectedLiunian": selected_liunian,
        "selectedLiumonth": selected_liumonth,
        "selectedLiuday": selected_liuday,
        "dayMaster": day_master,
        "dayMasterWuxing": PRIMITIVES["stems"][day_master]["wuxing"],
        "dayunList": dayun_list,
        "wuxingScores": wx_scores,
        "dayMasterStrength": dm_strength,
        "pattern": pattern,
        "yongShen": yong_shen,
        "tenGodSummary": tg_summary,
        "natalRelations": natal_relations,
        "combinedRelations": combined_relations,
        "luckRelations": luck_relations,
        "natalFlow": natal_flow,
        "params": params,
    }


def _get_ten_god_count(
    chart: dict, targets, scope: str = "combined", include_hidden: bool = True
) -> int:
    tset = set(targets if isinstance(targets, list) else [targets])
    if scope == "stems":
        return sum(1 for tg in chart["tenGodSummary"]["combinedStemsTenGods"] if tg in tset)
    if scope == "natal_stems":
        return sum(1 for tg in chart["tenGodSummary"]["natalStemsTenGods"] if tg in tset)
    if include_hidden:
        cmap = (
            chart["tenGodSummary"]["natalCounts"]
            if scope == "natal"
            else chart["tenGodSummary"]["combinedCounts"]
        )
        return sum(cmap.get(t, 0) for t in tset)
    plist = [chart["pillars"][k] for k in ("year", "month", "day", "hour") if chart["pillars"][k]]
    if scope != "natal":
        plist += chart["extraPillars"]
    total = 0
    for p in plist:
        if p["key"] != "day" and p["tenGod"] in tset:
            total += 1
        if p["mainHiddenTenGod"] in tset:
            total += 1
    return total


def _prominent_ten_gods(chart: dict, scope: str = "combined") -> list[dict]:
    plist = [chart["pillars"][k] for k in ("year", "month", "day", "hour") if chart["pillars"][k]]
    if scope != "natal":
        plist += chart["extraPillars"]
    out = []
    for p in plist:
        if p["key"] != "day" and p["tenGod"]:
            out.append({"pillar": p["label"], "pos": "天干", "tenGod": p["tenGod"]})
        if p["mainHiddenTenGod"]:
            out.append({"pillar": p["label"], "pos": "地支本气", "tenGod": p["mainHiddenTenGod"]})
    return out


def evaluate_references(chart: dict) -> dict:
    def eval_scope(scope: str) -> dict:
        m = {}
        rel_source = chart["natalRelations"] if scope == "natal" else chart["combinedRelations"]
        for ref_id, cfg in PRIMITIVES["relations"].items():
            items = rel_source.get(cfg["relType"], [])
            m[ref_id] = {"matched": len(items) > 0, "items": items}

        def cnt(tg, hidden=True):
            return _get_ten_god_count(chart, tg, scope, hidden)

        prom = _prominent_ten_gods(chart, scope)

        def has_prom(tgs):
            return [x for x in prom if x["tenGod"] in tgs]

        m["tech_sha_yin_xiang_sheng"] = {"matched": cnt(["七杀"]) > 0 and cnt(["正印", "偏印"]) > 0}
        m["tech_shang_guan_pei_yin"] = {"matched": cnt(["伤官"]) > 0 and cnt(["正印", "偏印"]) > 0}
        m["tech_shi_shen_zhi_sha"] = {"matched": cnt(["食神"]) > 0 and cnt(["七杀"]) > 0}
        guan_stem = _get_ten_god_count(
            chart, ["正官", "七杀"], "natal_stems" if scope == "natal" else "stems", False
        )
        m["cond_cai_huai_yin"] = {
            "matched": cnt(["正财", "偏财"]) >= 2 and cnt(["正印", "偏印"]) >= 1 and guan_stem == 0
        }
        m["cond_guan_sha_hun_za"] = {
            "matched": bool(has_prom(["正官"])) and bool(has_prom(["七杀"]))
        }
        m["cond_shang_guan_jian_guan"] = {
            "matched": bool(has_prom(["伤官"])) and bool(has_prom(["正官"]))
        }
        pc_stem = _get_ten_god_count(
            chart, ["偏财"], "natal_stems" if scope == "natal" else "stems", False
        )
        m["cond_xiao_shen_duo_shi"] = {
            "matched": bool(has_prom(["偏印"])) and bool(has_prom(["食神"])) and pc_stem == 0
        }

        plist = [
            chart["pillars"][k] for k in ("year", "month", "day", "hour") if chart["pillars"][k]
        ]
        if scope != "natal":
            plist += chart["extraPillars"]
        yr_br = PRIMITIVES["yangRenMap"][chart["dayMaster"]]
        lu_br = PRIMITIVES["luMap"][chart["dayMaster"]]
        m["cond_yang_ren"] = {"matched": any(p["branch"] == yr_br for p in plist)}
        m["cond_lu_shen"] = {"matched": any(p["branch"] == lu_br for p in plist)}
        m["cond_tian_ke_di_chong"] = {"matched": bool(rel_source.get("tian_ke_di_chong"))}
        m["cond_fu_yin"] = {"matched": bool(rel_source.get("fu_yin"))}
        return m

    return {
        "natal": eval_scope("natal"),
        "combined": eval_scope("combined"),
        "luck": {
            "cond_tian_ke_di_chong": {
                "matched": bool(chart["luckRelations"].get("tian_ke_di_chong"))
            },
            "cond_fu_yin": {"matched": bool(chart["luckRelations"].get("fu_yin"))},
        },
    }


def _eval_step(step: dict, chart: dict, refs: dict) -> bool:
    op = step.get("op")
    scope = step.get("scope", "combined")
    if op in ("hasRef", "notRef"):
        smap = refs.get(scope, refs["combined"])
        exists = smap.get(step["refId"], refs["combined"].get(step["refId"], {})).get(
            "matched", False
        )
        return exists if op == "hasRef" else (not exists)
    if op == "hasTenGod":
        return _get_ten_god_count(
            chart, step["target"], scope, step.get("includeHidden", True)
        ) >= step.get("minCount", 1)
    if op == "tenGodCount":
        c = _get_ten_god_count(chart, step["target"], scope, step.get("includeHidden", True))
        return step.get("min", 0) <= c <= step.get("max", 99)
    if op == "hasRelation":
        rel_src = (
            chart["natalRelations"]
            if scope == "natal"
            else chart["luckRelations"]
            if scope == "luck"
            else chart["combinedRelations"]
        )
        items = rel_src.get(step["relType"], [])
        if step.get("involvePillar"):
            items = [i for i in items if step["involvePillar"] in i["pillars"]]
        return len(items) > 0
    if op in ("stemMatch", "branchMatch"):
        pmap = {
            "year": chart["pillars"]["year"],
            "month": chart["pillars"]["month"],
            "day": chart["pillars"]["day"],
            "hour": chart["pillars"]["hour"],
            "dayun": chart["selectedDayun"],
            "liunian": chart["selectedLiunian"],
        }
        p = pmap.get(step.get("pillar"))
        if not p:
            return False
        val = p["stem"] if op == "stemMatch" else p["branch"]
        return val in step.get("values", [])
    if op == "pillarCheck":
        return chart["params"].get(step["field"]) in step.get("values", [])
    if op == "dayMasterStrength":
        return chart["dayMasterStrength"]["level"] in step.get("levels", [])
    if op == "tiaoHouCheck":
        plist = [
            chart["pillars"][k] for k in ("year", "month", "day", "hour") if chart["pillars"][k]
        ]
        if scope != "natal":
            plist += chart["extraPillars"]
        need = step["needWuxing"]
        cnt = 0
        for p in plist:
            if p["stemWuxing"] == need:
                cnt += 1
            for hs in p["hiddenStems"]:
                if PRIMITIVES["stems"][hs]["wuxing"] == need:
                    cnt += 1
        has_enough = cnt >= step.get("minCount", 1)
        return (not has_enough) if step.get("mode") == "lack" else has_enough
    if op == "isAdjacent":
        pairs = [
            (chart["pillars"]["year"], chart["pillars"]["month"]),
            (chart["pillars"]["month"], chart["pillars"]["day"]),
        ]
        if chart["pillars"]["hour"]:
            pairs.append((chart["pillars"]["day"], chart["pillars"]["hour"]))
        ga = set(step["groupA"] if isinstance(step["groupA"], list) else [step["groupA"]])
        gb = set(step["groupB"] if isinstance(step["groupB"], list) else [step["groupB"]])
        inc_h = step.get("includeHidden", True)

        def pgods(p):
            gs = [p["tenGod"]] if p["key"] != "day" and p["tenGod"] else []
            gs.extend(
                p["hiddenTenGods"]
                if inc_h
                else ([p["mainHiddenTenGod"]] if p["mainHiddenTenGod"] else [])
            )
            return set(gs)

        for p1, p2 in pairs:
            g1, g2 = pgods(p1), pgods(p2)
            if (g1 & ga and g2 & gb) or (g1 & gb and g2 & ga):
                return True
        return False
    if op == "hasRoot":
        targets = set(step["target"] if isinstance(step["target"], list) else [step["target"]])
        plist = [
            chart["pillars"][k] for k in ("year", "month", "day", "hour") if chart["pillars"][k]
        ]
        if scope != "natal":
            plist += chart["extraPillars"]
        stem_hit = any(p["key"] != "day" and p["tenGod"] in targets for p in plist)
        root_hit = any(any(h in targets for h in p["hiddenTenGods"]) for p in plist)
        return stem_hit and root_hit
    if op == "yongShenMatch":
        target_wx = (
            chart["yongShen"]["jiWuxing"]
            if step.get("matchType") == "ji"
            else chart["yongShen"]["xiWuxing"]
        )
        part = step.get("part", "any")
        cands = (
            [chart["selectedDayun"]]
            if step.get("pillar") == "dayun"
            else [chart["selectedLiunian"]]
            if step.get("pillar") == "liunian"
            else [chart["selectedDayun"], chart["selectedLiunian"]]
        )
        for lp in [c for c in cands if c]:
            if part in ("stem", "any") and lp["stemWuxing"] in target_wx:
                return True
            if part in ("branch", "any") and lp["branchWuxing"] in target_wx:
                return True
        return False
    if op == "logic":
        subs = [_eval_step(s, chart, refs) for s in step.get("steps", [])]
        ltype = step.get("type", "all")
        if ltype == "all":
            return all(subs)
        if ltype == "any":
            return any(subs)
        if ltype == "not":
            return not all(subs)
    return False


def evaluate_all_rules(chart: dict) -> list[dict]:
    refs = evaluate_references(chart)
    results = []
    for rule in RULES:
        if rule.get("requireHour") and chart["unknownHour"]:
            continue
        steps = rule["algorithm"]["steps"]
        mode = rule["algorithm"].get("mode", "all")
        outcomes = [_eval_step(s, chart, refs) for s in steps]
        matched = any(outcomes) if mode == "any" else all(outcomes)
        if matched:
            impact = dict(rule["output"].get("impact", {}))
            gender_delta = GENDER_RULE_IMPACT_DELTA.get(rule["id"], {}).get(
                chart.get("gender", "male"), {}
            )
            for dim_k, delta_v in gender_delta.items():
                new_val = impact.get(dim_k, 0) + delta_v
                if new_val == 0:
                    impact.pop(dim_k, None)
                else:
                    impact[dim_k] = new_val
            results.append(
                {
                    "id": rule["id"],
                    "name": rule["name"],
                    "shortName": rule["output"]["tags"][0]
                    if rule["output"].get("tags")
                    else rule["name"],
                    "category": rule["category"],
                    "level": rule["output"]["level"],
                    "tags": rule["output"].get("tags", []),
                    "impact": impact,
                    "verdict": rule["output"].get("verdict", ""),
                }
            )
    return results


def _compute_spouse_star_delta(chart: dict) -> float:
    """Differentiate natal love score between male (财为妻) and female (官杀为夫)."""
    counts = chart["tenGodSummary"]["natalCounts"]
    day_p = chart["pillars"]["day"]
    spouse_palace = day_p.get("mainHiddenTenGod")
    delta = 0.0
    if chart.get("gender", "male") == "male":
        zc = counts.get("正财", 0)
        pc = counts.get("偏财", 0)
        bj = counts.get("比肩", 0) + counts.get("劫财", 0)
        ss = counts.get("食神", 0) + counts.get("伤官", 0)
        if spouse_palace == "正财":
            delta += 5.0
        elif spouse_palace == "偏财":
            delta += 2.0
        elif spouse_palace == "劫财":
            delta -= 4.0
        if zc > 0 and pc == 0:
            delta += 4.0
        elif pc > 0 and zc == 0:
            delta += 1.0
        elif zc > 0 and pc > 0:
            delta -= 1.0
        else:
            delta -= 5.0
        if bj >= 3 and ss == 0:
            delta -= 3.0
        elif ss > 0 and (zc + pc) > 0:
            delta += 1.5
    else:
        zg = counts.get("正官", 0)
        qs = counts.get("七杀", 0)
        sg = counts.get("伤官", 0)
        yin = counts.get("正印", 0) + counts.get("偏印", 0)
        if spouse_palace == "正官":
            delta += 5.0
        elif spouse_palace == "七杀":
            delta += 1.0
        elif spouse_palace == "伤官":
            delta -= 5.0
        if zg > 0 and qs == 0:
            delta += 5.0
        elif qs > 0 and zg == 0:
            delta += 1.0
        elif zg > 0 and qs > 0:
            delta -= 3.0
        else:
            delta -= 5.0
        if sg >= 2 and yin == 0:
            delta -= 4.0
        elif sg > 0 and yin > 0:
            delta += 2.0
    return delta


def _compute_dayun_trend(chart: dict) -> float:
    """Weighted alignment of the first 6 non-child Dayun steps with natal Xi/Ji."""
    active = [d for d in chart.get("dayunList", []) if not d.get("isChildLimit")][:6]
    if not active:
        return 0.0
    weights = (1.0, 1.2, 1.2, 1.0, 0.8, 0.6)
    xi_wx = set(chart["yongShen"]["xiWuxing"])
    ji_wx = set(chart["yongShen"]["jiWuxing"])
    weighted_sum = 0.0
    weight_total = 0.0
    for d, w in zip(active, weights):
        stem_xi = 1 if d["stemWuxing"] in xi_wx else -1 if d["stemWuxing"] in ji_wx else 0
        branch_xi = 1 if d["branchWuxing"] in xi_wx else -1 if d["branchWuxing"] in ji_wx else 0
        weighted_sum += (stem_xi * 2.5 + branch_xi * 3.5) * w
        weight_total += w
    return weighted_sum / weight_total if weight_total else 0.0


def compute_layer_scores(
    chart: dict, matched_rules: list[dict], extra_weights: dict[str, float] | None = None
) -> dict:
    counts = chart["tenGodSummary"]["natalCounts"]
    dm_level = chart["dayMasterStrength"]["level"]
    is_balanced = dm_level in ("中和", "偏强", "偏弱")
    day_chong = any("day" in r["pillars"] for r in chart["natalRelations"]["liu_chong"])
    day_he = any("day" in r["pillars"] for r in chart["natalRelations"]["liu_he"])
    luck_trend = _compute_dayun_trend(chart)

    scores = {
        "pattern": 62.0
        + (5 if is_balanced else -3)
        + (4 if chart["yongShen"]["tiaoHou"].get("satisfied") else 0)
        + luck_trend * 0.4,
        "career": 62.0 + (4 if (counts.get("正官", 0) + counts.get("七杀", 0)) >= 1 else 0),
        "wealth": 61.0 + (4 if (counts.get("正财", 0) + counts.get("偏财", 0)) >= 1 else 0),
        "love": 65.0
        + (6 if day_he else 0)
        - (8 if day_chong else 0)
        + _compute_spouse_star_delta(chart),
        "personality": 66.0 + (4 if (counts.get("食神", 0) + counts.get("正印", 0)) >= 1 else 0),
        "stability": 66.0
        + (4 if chart["yongShen"]["tiaoHou"].get("satisfied") else 0)
        + luck_trend,
    }

    for r in matched_rules:
        imp = r.get("impact", {})
        for k, _ in DIM_DEFS:
            if k in imp:
                scores[k] += imp[k]

    weights = extra_weights or {"dayun": 1.0, "liunian": 0.85, "liumonth": 0.55, "liuday": 0.65}
    xi_wx = set(chart["yongShen"]["xiWuxing"])
    ji_wx = set(chart["yongShen"]["jiWuxing"])
    gender = chart.get("gender", "male")

    for p in chart["extraPillars"]:
        w = weights.get(p["key"], 0.5)
        stem_xi = 1 if p["stemWuxing"] in xi_wx else -1 if p["stemWuxing"] in ji_wx else 0
        branch_xi = 1 if p["branchWuxing"] in xi_wx else -1 if p["branchWuxing"] in ji_wx else 0
        net = stem_xi * 2.5 + branch_xi * 3.5
        scores["pattern"] += net * 0.6 * w
        scores["stability"] += net * 0.6 * w
        scores["personality"] += net * 0.4 * w

        tg = p["tenGod"]
        main_tg = p["mainHiddenTenGod"]
        if tg in ("正财", "偏财") or main_tg in ("正财", "偏财"):
            scores["wealth"] += (4 if net >= 0 else -2) * w
        elif tg in ("正官", "七杀") or main_tg in ("正官", "七杀"):
            scores["career"] += (4 if net >= 0 else -2) * w
        elif tg in ("食神", "伤官", "正印", "偏印"):
            scores["personality"] += (3 if net >= 0 else -1) * w
        else:
            scores["career"] += net * 0.4 * w
            scores["wealth"] += net * 0.4 * w

        if gender == "male":
            if tg in ("正财", "偏财") or main_tg in ("正财", "偏财"):
                scores["love"] += (3.0 if net >= 0 else -1.5) * w
            elif (tg in ("比肩", "劫财") or main_tg in ("比肩", "劫财")) and net < 0:
                scores["love"] -= 2.0 * w
        else:
            if tg in ("正官", "七杀") or main_tg in ("正官", "七杀"):
                scores["love"] += (3.0 if net >= 0 else -1.5) * w
            elif (tg == "伤官" or main_tg == "伤官") and net < 0:
                scores["love"] -= 2.5 * w

        luck_chong = chart["luckRelations"]["liu_chong"]
        luck_he = chart["luckRelations"]["liu_he"]
        if any(p["key"] in r["pillars"] and "day" in r["pillars"] for r in luck_chong):
            scores["love"] -= 4 * w
        if any(p["key"] in r["pillars"] and "day" in r["pillars"] for r in luck_he):
            scores["love"] += 4 * w
        if p["key"] in ("liumonth", "liuday"):
            if any(p["key"] in r["pillars"] for r in chart["luckRelations"]["tian_ke_di_chong"]):
                scores["stability"] -= 4 * w
            if any(p["key"] in r["pillars"] for r in chart["luckRelations"]["san_he"]):
                scores["pattern"] += 3 * w
                scores["stability"] += 2 * w

    final = {k: clamp_score(scores[k]) for k, _ in DIM_DEFS}
    avg = round(sum(final.values()) / len(DIM_DEFS))
    return {
        "scores": final,
        "avgScore": avg,
        "level": score_to_level(avg),
        "matchedIds": [r["id"] for r in matched_rules],
    }


def pillar_graph_caption(flow_data: dict) -> str:
    pairs = list(dict.fromkeys(x["glyphs"] for x in flow_data["stem_combinations"]))
    branch_notes, keys = [], set()
    for item in flow_data["branch_relations"]:
        key = (frozenset(item["glyphs"]), item["kind"])
        if key not in keys:
            keys.add(key)
            branch_notes.append(item["glyphs"] + item["kind"])
    notes = []
    if pairs:
        notes.append("干合 " + "、".join(pairs) + "（未定化）")
    if branch_notes:
        notes.append(
            "支间 " + "、".join(branch_notes[:2]) + ("等" if len(branch_notes) > 2 else "")
        )
    complete = [x for x in flow_data["branch_groups"] if x["complete"]]
    if complete:
        notes.append(complete[0]["glyphs"] + complete[0]["kind"] + "齐支")
    caption = " · ".join(notes)
    return caption if len(caption) <= 44 else " · ".join(notes[:2])


def _build_natal_graph(natal_chart: dict) -> dict:
    cols = natal_chart["natalFlow"]["columns"]
    return {
        "columns": [
            {
                k: c[k]
                for k in ("label", "stem", "branch", "stem_element", "branch_element", "hidden")
            }
            for c in cols
        ],
        "stem_edges": [
            element_relation(a["stem_element"], b["stem_element"]) for a, b in zip(cols, cols[1:])
        ],
        "branch_edges": [
            element_relation(a["branch_element"], b["branch_element"])
            for a, b in zip(cols, cols[1:])
        ],
        "vertical_edges": [element_relation(c["stem_element"], c["branch_element"]) for c in cols],
        "branch_annotations": [
            " · ".join(
                r["kind"]
                for r in natal_chart["natalFlow"]["branch_relations"]
                if r["indices"] == [idx, idx + 1]
            )
            for idx in range(len(cols) - 1)
        ],
        "combinations": pillar_graph_caption(natal_chart["natalFlow"]),
    }


def _require_birth_params(profile: Profile) -> dict:
    if profile is None or not profile.birth_date:
        raise ValueError(_BIRTH_REQUIRED_MSG)
    parts = profile.birth_date.split("-")
    year, month, day = int(parts[0]), int(parts[1]), int(parts[2])
    if not profile.unknown_hour and profile.birth_time:
        hh, mm = (int(x) for x in profile.birth_time.split(":"))
        unknown_hour = False
    else:
        hh, mm = 12, 0
        unknown_hour = True
    return {
        "year": year,
        "month": month,
        "day": day,
        "hour": hh,
        "minute": mm,
        "gender": profile.gender or "male",
        "unknown_hour": unknown_hour,
        "location": profile.location,
        "longitude": profile.longitude,
        "timezone_offset": profile.timezone,
        "true_solar": profile.true_solar,
    }


def _birth_display(natal_chart: dict) -> str:
    gender_cn = "乾造" if natal_chart["gender"] == "male" else "坤造"
    return f"农历{natal_chart['lunarText']} · {gender_cn}"


def build_natal_report(profile: Profile, boundary: str = "midnight") -> dict:
    """Build natal chart, five-element flow, and overall six-dimension score bundle."""
    birth = _require_birth_params(profile)
    natal_chart = calculate_bazi(**birth, boundary=boundary, ignore_luck=True)
    natal_rules = evaluate_all_rules(natal_chart)
    overall_res = compute_layer_scores(natal_chart, natal_rules)
    return {
        "birth_display": _birth_display(natal_chart),
        "natal_chart": natal_chart,
        "natal_graph": _build_natal_graph(natal_chart),
        "natal_rules": natal_rules,
        "overall_res": overall_res,
    }


def build_year_report(profile: Profile, target_year: int, boundary: str = "midnight") -> dict:
    """Build layered annual & Dayun comparison bundle for a target calendar year."""
    if not 1900 <= target_year <= 2100:
        raise ValueError("查询年份须在 1900–2100 之间。")
    birth = _require_birth_params(profile)

    # Layer 1: Natal
    natal_chart = calculate_bazi(**birth, boundary=boundary, ignore_luck=True)
    natal_rules = evaluate_all_rules(natal_chart)
    overall_res = compute_layer_scores(natal_chart, natal_rules)

    # Layer 2: Natal + Dayun containing target_year (or 童限 -> natal baseline)
    dayun_chart = calculate_bazi(
        **birth, boundary=boundary, target_year=target_year, ignore_liunian=True
    )
    dayun_rules = evaluate_all_rules(dayun_chart)
    dayun_res = compute_layer_scores(dayun_chart, dayun_rules)

    # Layer 3: Natal + Dayun + target_year Liunian
    year_chart = calculate_bazi(**birth, boundary=boundary, target_year=target_year)
    year_rules = evaluate_all_rules(year_chart)
    year_res = compute_layer_scores(year_chart, year_rules)

    natal_ids = set(overall_res["matchedIds"])
    dayun_ids = set(dayun_res["matchedIds"])
    year_badges = []
    for r in year_rules:
        if r["id"] in natal_ids:
            layer_tag = "原局"
        elif r["id"] in dayun_ids:
            layer_tag = "大运"
        else:
            layer_tag = "当年"
        year_badges.append({**r, "layer": layer_tag})

    return {
        "target_year": target_year,
        "birth_display": _birth_display(natal_chart),
        "natal_chart": natal_chart,
        "natal_graph": _build_natal_graph(natal_chart),
        "natal_rules": natal_rules,
        "overall_res": overall_res,
        "dayun_chart": dayun_chart,
        "dayun_res": dayun_res,
        "year_chart": year_chart,
        "year_rules": year_rules,
        "year_badges": year_badges,
        "year_res": year_res,
    }


def build_today_report(profile: Profile, instant: datetime, boundary: str = "midnight") -> dict:
    """Compute 5-layer Bazi stack internally and return strictly today-only outputs."""
    birth = _require_birth_params(profile)
    local_dt = (
        instant.astimezone(BEIJING)
        if instant.tzinfo is not None
        else instant.replace(tzinfo=BEIJING)
    )
    if not 1900 <= local_dt.year <= 2100:
        raise ValueError("目前支持 1900–2100 年。")
    if local_dt.year < birth["year"]:
        raise ValueError("查询日期早于出生年份。")

    today_solar = Solar.fromYmdHms(
        local_dt.year, local_dt.month, local_dt.day, local_dt.hour, local_dt.minute, local_dt.second
    )
    today_lunar = today_solar.getLunar()
    today_ec = today_lunar.getEightChar()
    today_ec.setSect(2 if boundary == "midnight" else 1)

    # Layer 1..3: Natal -> Dayun -> Liunian (internal only)
    natal_chart = calculate_bazi(**birth, boundary=boundary, ignore_luck=True)

    # Layer 4: + Liumonth (internal only, used solely for today-new rule diff)
    month_chart = calculate_bazi(
        **birth,
        boundary=boundary,
        target_year=local_dt.year,
        extra_month_gz=today_ec.getMonth(),
    )
    month_rules = evaluate_all_rules(month_chart)
    month_ids = {r["id"] for r in month_rules}

    # Layer 5: + Liuday
    today_chart = calculate_bazi(
        **birth,
        boundary=boundary,
        target_year=local_dt.year,
        extra_month_gz=today_ec.getMonth(),
        extra_day_gz=today_ec.getDay(),
    )
    today_rules = evaluate_all_rules(today_chart)
    today_res = compute_layer_scores(today_chart, today_rules)

    # Filter out any rule names referencing luck/year/month from view output
    luck_terms = ("岁运", "大运", "流年", "流月")
    today_safe_rules = [
        r
        for r in today_rules
        if not any(kw in r["shortName"] or kw in r["name"] for kw in luck_terms)
    ]

    today_badges = [
        {"name": natal_chart["pattern"]["name"], "level": "吉", "scope": "主格"},
    ]
    for rel_key in ("tian_ke_di_chong", "liu_he", "liu_chong", "san_he", "xiang_xing", "fu_yin"):
        hits = [
            item
            for item in today_chart["luckRelations"][rel_key]
            if "liuday" in item["pillars"]
            and any(pk in item["pillars"] for pk in ("year", "month", "day", "hour"))
        ]
        if hits:
            lvl = (
                "凶"
                if rel_key == "tian_ke_di_chong"
                else "警示"
                if rel_key in ("liu_chong", "xiang_xing", "fu_yin")
                else "吉"
            )
            name = hits[0]["label"] if rel_key != "liu_he" else f"流日{hits[0]['label']}"
            today_badges.append({"name": name, "level": lvl, "scope": "今日"})
    for r in today_safe_rules:
        is_new = r["id"] not in month_ids
        today_badges.append(
            {
                "name": r["shortName"],
                "level": r["level"],
                "scope": "今日新触发" if is_new else "底盘",
            }
        )

    today_day_gz = today_ec.getDay()
    today_god = plugin_ten_god(natal_chart["dayMaster"], today_day_gz[0])
    today_advice = TEN_GODS_DATA[today_god]

    return {
        "birth_display": _birth_display(natal_chart),
        "natal_chart": natal_chart,
        "today_info": {
            "date": local_dt.strftime("%Y.%m.%d"),
            "lunar": f"{today_lunar.getMonthInChinese()}月{today_lunar.getDayInChinese()}",
            "dayGZ": today_day_gz,
            "dayGod": today_god,
            "advice": today_advice,
            "badges": today_badges,
            "all_rules": today_safe_rules,
            "res": today_res,
        },
    }


def build_paipan_report(
    profile: Profile, instant: datetime | None = None, boundary: str = "midnight"
) -> dict:
    """Build pure Bazi charting bundle: natal pillars, five-element flow, Dayun, and active Liunian."""
    birth = _require_birth_params(profile)
    local_dt = (
        instant.astimezone(BEIJING)
        if instant is not None and instant.tzinfo is not None
        else (instant.replace(tzinfo=BEIJING) if instant is not None else datetime.now(BEIJING))
    )
    target_year = local_dt.year
    if target_year < birth["year"]:
        target_year = birth["year"]

    chart = calculate_bazi(**birth, boundary=boundary, target_year=target_year)
    dayun_list = chart["dayunList"]

    active_dayun_idx = 0
    current_age = target_year - birth["year"] + 1
    for i, dy in enumerate(dayun_list):
        if any(ln["year"] == target_year for ln in dy["liuNian"]):
            active_dayun_idx = i
            matched_ln = next(ln for ln in dy["liuNian"] if ln["year"] == target_year)
            current_age = matched_ln["age"]
            break

    active_dayun = dayun_list[active_dayun_idx] if dayun_list else None
    active_liunian_list = active_dayun["liuNian"] if active_dayun else []

    return {
        "birth_display": _birth_display(chart),
        "natal_chart": chart,
        "natal_graph": _build_natal_graph(chart),
        "current_year": target_year,
        "current_age": current_age,
        "active_dayun_index": active_dayun_idx,
        "active_dayun": active_dayun,
        "dayun_display_list": dayun_list[:10],
        "active_liunian_list": active_liunian_list[:10],
    }


def build_dayun_report(
    profile: Profile, instant: datetime | None = None, boundary: str = "midnight"
) -> dict:
    """Build current Dayun scoring, six-dimension deltas, 10-year Liunian, and active rules."""
    birth = _require_birth_params(profile)
    local_dt = (
        instant.astimezone(BEIJING)
        if instant is not None and instant.tzinfo is not None
        else (instant.replace(tzinfo=BEIJING) if instant is not None else datetime.now(BEIJING))
    )
    target_year = max(birth["year"], min(2100, local_dt.year))

    natal_chart = calculate_bazi(**birth, boundary=boundary, ignore_luck=True)
    natal_rules = evaluate_all_rules(natal_chart)
    overall_res = compute_layer_scores(natal_chart, natal_rules)

    dayun_chart = calculate_bazi(
        **birth, boundary=boundary, target_year=target_year, ignore_liunian=True
    )
    dayun_rules = evaluate_all_rules(dayun_chart)
    dayun_res = compute_layer_scores(dayun_chart, dayun_rules)

    dayun_list = dayun_chart["dayunList"]
    active_dayun_idx = 0
    current_age = target_year - birth["year"] + 1
    for i, dy in enumerate(dayun_list):
        if any(ln["year"] == target_year for ln in dy["liuNian"]):
            active_dayun_idx = i
            matched_ln = next(ln for ln in dy["liuNian"] if ln["year"] == target_year)
            current_age = matched_ln["age"]
            break

    active_dayun = dayun_list[active_dayun_idx] if dayun_list else None
    active_liunian_list = active_dayun["liuNian"] if active_dayun else []

    natal_ids = set(overall_res["matchedIds"])
    dayun_badges = [{**r, "layer": "原局" if r["id"] in natal_ids else "大运"} for r in dayun_rules]

    return {
        "birth_display": _birth_display(natal_chart),
        "current_year": target_year,
        "current_age": current_age,
        "natal_chart": natal_chart,
        "dayun_chart": dayun_chart,
        "overall_res": overall_res,
        "dayun_res": dayun_res,
        "dayun_rules": dayun_rules,
        "dayun_badges": dayun_badges,
        "active_dayun_index": active_dayun_idx,
        "active_dayun": active_dayun,
        "active_liunian_list": active_liunian_list[:10],
    }


def format_bazi_text(mode: str, bundle: dict) -> str:
    """Plain-text fallback for render-unavailable environments (never leaks full solar birth date)."""
    chart = bundle["natal_chart"]
    pillars_parts = [
        f"{chart['pillars'][k]['label']}{chart['pillars'][k]['ganZhi']}"
        for k in ("year", "month", "day", "hour")
        if chart["pillars"][k]
    ]
    if chart.get("unknownHour"):
        pillars_parts.append("时柱未知")
    pillars_str = " ".join(pillars_parts)
    gender_cn = "乾造" if chart["gender"] == "male" else "坤造"
    st_info = chart.get("solarTimeInfo") or {}
    solar_line = ""
    if st_info.get("applied"):
        lon_val = st_info.get("longitude", 120.0)
        lon_str = f"{abs(lon_val):.2f}°{'E' if lon_val >= 0 else 'W'}"
        loc_label = f"{st_info['location']} " if st_info.get("location") else ""
        delta = st_info.get("correctionMinutes", 0.0)
        solar_line = f"真太阳时校正：{loc_label}{lon_str}（{delta:+.1f}分）"

    if mode == "paipan":
        dy_list = bundle.get("dayun_display_list", [])
        dy_str = "、".join(
            f"{d['startYear']}{'童限' if d['isChildLimit'] else d['ganZhi']}" for d in dy_list
        )
        ln_str = "、".join(
            f"{ln['year']}{ln['ganZhi']}" for ln in bundle.get("active_liunian_list", [])
        )
        cur_dy = bundle.get("active_dayun")
        cur_dy_name = "童限" if not cur_dy or cur_dy.get("isChildLimit") else cur_dy["ganZhi"]
        lines = [
            f"子平八字 · 专业排盘（{gender_cn} · 农历{chart['lunarText']}）",
            f"四柱：{pillars_str}",
        ]
        if solar_line:
            lines.append(solar_line)
        lines.extend(
            [
                f"日主：{chart['dayMaster']}{chart['dayMasterWuxing']} · {chart['pattern']['name']}",
                f"五行流通：{chart['natalFlow']['display_summary']}",
                f"大运序列：{dy_str}",
                f"当前大运（{cur_dy_name}）流年：{ln_str}",
            ]
        )
        return "\n".join(lines)

    if mode == "dayun":
        ov = bundle["overall_res"]
        dy_res = bundle["dayun_res"]
        cur_dy = bundle.get("active_dayun")
        is_child = not cur_dy or cur_dy.get("isChildLimit")
        dy_title = (
            f"童限（{cur_dy['startYear']}–{cur_dy['endYear']}）"
            if is_child and cur_dy
            else f"{cur_dy['ganZhi']}大运（{cur_dy['startYear']}–{cur_dy['endYear']}）"
            if cur_dy
            else "当前大运"
        )
        dims = " · ".join(
            f"{label}{dy_res['scores'][k]}({dy_res['scores'][k] - ov['scores'][k]:+d})"
            for k, label in DIM_DEFS
        )
        ln_str = "、".join(
            f"{ln['year']}{ln['ganZhi']}" for ln in bundle.get("active_liunian_list", [])
        )
        badges = (
            "、".join(f"[{b['layer']}]{b['shortName']}" for b in bundle.get("dayun_badges", []))
            or "无"
        )
        return "\n".join(
            [
                f"子平八字 · 当前大运（{dy_title}）",
                f"原局：{pillars_str} · {chart['pattern']['name']}",
                f"大运综合：{dy_res['avgScore']}/100（{dy_res['level']}，较原局 {dy_res['avgScore'] - ov['avgScore']:+d}）",
                f"六大维度：{dims}",
                f"十年流年：{ln_str}",
                f"层级技法：{chart['pattern']['name']}、{badges}",
            ]
        )

    if mode in ("bind", "natal"):
        ys = chart["yongShen"]
        th = ys["tiaoHou"]
        th_str = (
            f"调候：{th['needWuxing']}（{'已得' if th['satisfied'] else '待补'}）"
            if th.get("needWuxing")
            else f"调候：{th['season']}"
        )
        rules_str = "、".join(r["shortName"] for r in bundle.get("natal_rules", [])) or "无"
        lines = [
            f"子平八字 · 原局五行流通（{gender_cn} · 农历{chart['lunarText']}）",
            f"四柱：{pillars_str}",
        ]
        if solar_line:
            lines.append(solar_line)
        lines.extend(
            [
                f"日主：{chart['dayMaster']}{chart['dayMasterWuxing']} · {chart['pattern']['name']} · 身{chart['dayMasterStrength']['level']}（同党{chart['dayMasterStrength']['score']}%）",
                f"五行流通：{chart['natalFlow']['display_summary']}",
                f"喜用：{'/'.join(ys['xiWuxing'])} · 忌神：{'/'.join(ys['jiWuxing'])} · {th_str}",
                f"格局与技法：{chart['pattern']['name']}、{rules_str}",
            ]
        )
        return "\n".join(lines)

    if mode in ("overall", "score"):
        ov = bundle["overall_res"]
        dims = " · ".join(f"{label}{ov['scores'][k]}" for k, label in DIM_DEFS)
        rules_str = "、".join(r["shortName"] for r in bundle.get("natal_rules", [])) or "无"
        lines = [
            f"子平八字 · 原局综合评分（{gender_cn} · 农历{chart['lunarText']}）",
            f"四柱：{pillars_str} · {chart['pattern']['name']} · 身{chart['dayMasterStrength']['level']}",
        ]
        if solar_line:
            lines.append(solar_line)
        if chart.get("unknownHour"):
            lines.append("提醒：未提供出生时辰（三柱模式），部分时柱技法已跳过，评分准度有所下降。")
        lines.extend(
            [
                f"综合指数：{ov['avgScore']}/100（{ov['level']}）",
                f"六大维度：{dims}",
                f"调候提示：{chart['yongShen']['tiaoHou']['note']}",
                f"格局与技法：{chart['pattern']['name']}、{rules_str}",
            ]
        )
        return "\n".join(lines)

    if mode == "year":
        yc = bundle["year_chart"]
        ln = yc["selectedLiunian"]
        dy = yc["selectedDayun"]
        dy_res = bundle["dayun_res"]
        yr_res = bundle["year_res"]
        dy_desc = (
            f"{dy['ganZhi']}（{dy['startYear']}–{dy['endYear']}）{dy_res['avgScore']}分"
            if dy
            else f"童限（依原局底盘 {dy_res['avgScore']}分）"
        )
        dims = " · ".join(
            f"{label}{yr_res['scores'][k]}({yr_res['scores'][k] - dy_res['scores'][k]:+d})"
            for k, label in DIM_DEFS
        )
        badges = (
            "、".join(f"[{b['layer']}]{b['shortName']}" for b in bundle.get("year_badges", []))
            or "无"
        )
        return "\n".join(
            [
                f"子平八字 · {ln['year']} {ln['ganZhi']}流年评分",
                f"原局：{pillars_str} · 关联大运：{dy_desc}",
                f"当年综合：{yr_res['avgScore']}/100（{yr_res['level']}，较大运 {yr_res['avgScore'] - dy_res['avgScore']:+d}）",
                f"六大维度：{dims}",
                f"层级技法：{chart['pattern']['name']}、{badges}",
            ]
        )

    if mode == "today":
        ti = bundle["today_info"]
        t_res = ti["res"]
        dims = " · ".join(f"{label}{t_res['scores'][k]}" for k, label in DIM_DEFS)
        badges = "、".join(b["name"] for b in ti["badges"]) or "无"
        return "\n".join(
            [
                f"子平八字 · 今日运势（{ti['date']} 农历{ti['lunar']}）",
                f"今日流日：{ti['dayGZ']} · 主星：{ti['dayGod']}（{ti['advice']['theme']}）",
                f"今日综合：{t_res['avgScore']}/100（{t_res['level']}）",
                f"今日维度：{dims}",
                f"今日宜：{'、'.join(ti['advice']['yi'])} | 今日忌：{'、'.join(ti['advice']['ji'])}",
                f"今日技法：{badges}",
            ]
        )

    raise ValueError(f"未知文本模式：{mode}")


def _evaluate_luck_snapshot(
    natal_chart: dict,
    selected_dayun: dict | None,
    selected_liunian: dict | None = None,
) -> tuple[list[dict], dict]:
    """Fast exact evaluation of Dayun/Liunian layer reusing immutable natal chart fields."""
    pillars_list = [
        natal_chart["pillars"][k]
        for k in ("year", "month", "day", "hour")
        if natal_chart["pillars"].get(k)
    ]
    extra_pillars = [p for p in (selected_dayun, selected_liunian) if p]
    combined_relations = extract_relations(pillars_list + extra_pillars)
    luck_relations = {
        k: [
            item
            for item in v
            if any(pk in item["pillars"] for pk in ("dayun", "liunian", "liumonth", "liuday"))
        ]
        for k, v in combined_relations.items()
    }
    tg_summary = summarize_ten_gods(pillars_list, extra_pillars)
    temp_chart = dict(natal_chart)
    temp_chart.update(
        selectedDayun=selected_dayun,
        selectedLiunian=selected_liunian,
        selectedLiumonth=None,
        selectedLiuday=None,
        extraPillars=extra_pillars,
        combinedRelations=combined_relations,
        luckRelations=luck_relations,
        tenGodSummary=tg_summary,
    )
    matched_rules = evaluate_all_rules(temp_chart)
    layer_res = compute_layer_scores(temp_chart, matched_rules)
    return matched_rules, layer_res


def build_admin_detail(
    profile: Profile, instant: datetime | None = None, boundary: str = "midnight"
) -> dict:
    """Build full natal + all 10 Dayun + nested Liunian scores & rules for the admin page."""
    birth = _require_birth_params(profile)
    local_dt = (
        instant.astimezone(BEIJING)
        if instant is not None and instant.tzinfo is not None
        else (instant.replace(tzinfo=BEIJING) if instant is not None else datetime.now(BEIJING))
    )
    current_year = local_dt.year

    natal_chart = calculate_bazi(**birth, boundary=boundary, ignore_luck=True)
    natal_rules = evaluate_all_rules(natal_chart)
    overall_res = compute_layer_scores(natal_chart, natal_rules)
    natal_ids = set(overall_res["matchedIds"])
    day_master = natal_chart["dayMaster"]

    dayun_entries = []
    active_dayun_index = 0
    for idx, dy in enumerate(natal_chart["dayunList"][:10]):
        is_child = bool(dy.get("isChildLimit"))
        if is_child:
            dy_pillar = None
            dy_rules = natal_rules
            dy_res = overall_res
        else:
            dy_pillar = {
                **build_pillar("dayun", "大运", dy["ganZhi"], day_master),
                "index": dy["index"],
                "startYear": dy["startYear"],
                "endYear": dy["endYear"],
                "startAge": dy["startAge"],
                "endAge": dy["endAge"],
                "isChildLimit": False,
                "liuNianList": dy["liuNian"],
            }
            dy_rules, dy_res = _evaluate_luck_snapshot(natal_chart, dy_pillar, None)
        dy_ids = set(dy_res["matchedIds"])
        dy_badges = [
            {
                "id": r["id"],
                "name": r["name"],
                "shortName": r["shortName"],
                "level": r["level"],
                "layer": "原局" if r["id"] in natal_ids else "大运",
                "impact": r.get("impact", {}),
                "verdict": r.get("verdict", ""),
            }
            for r in dy_rules
        ]

        has_current_year = False
        ln_entries = []
        for ln in dy["liuNian"]:
            ln_pillar = {
                **build_pillar("liunian", "流年", ln["ganZhi"], day_master),
                "year": ln["year"],
                "age": ln["age"],
            }
            ln_rules, ln_res = _evaluate_luck_snapshot(natal_chart, dy_pillar, ln_pillar)
            ln_badges = [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "shortName": r["shortName"],
                    "level": r["level"],
                    "layer": (
                        "原局" if r["id"] in natal_ids else "大运" if r["id"] in dy_ids else "当年"
                    ),
                    "impact": r.get("impact", {}),
                    "verdict": r.get("verdict", ""),
                }
                for r in ln_rules
            ]
            is_cur_year = ln["year"] == current_year
            if is_cur_year:
                has_current_year = True
            ln_entries.append(
                {
                    "year": ln["year"],
                    "age": ln["age"],
                    "ganZhi": ln["ganZhi"],
                    "stem": ln["stem"],
                    "branch": ln["branch"],
                    "stemWuxing": ln["stemWuxing"],
                    "branchWuxing": ln["branchWuxing"],
                    "tenGod": ln["tenGod"],
                    "diShi": ln["diShi"],
                    "scores": ln_res["scores"],
                    "avgScore": ln_res["avgScore"],
                    "level": ln_res["level"],
                    "deltaVsDayun": ln_res["avgScore"] - dy_res["avgScore"],
                    "deltaVsNatal": ln_res["avgScore"] - overall_res["avgScore"],
                    "isCurrent": is_cur_year,
                    "rules": ln_badges,
                }
            )
        if has_current_year:
            active_dayun_index = idx
        dayun_entries.append(
            {
                "index": idx,
                "ganZhi": dy["ganZhi"],
                "isChildLimit": is_child,
                "startYear": dy["startYear"],
                "endYear": dy["endYear"],
                "startAge": dy["startAge"],
                "endAge": dy["endAge"],
                "stem": dy["stem"],
                "branch": dy["branch"],
                "stemWuxing": dy["stemWuxing"],
                "branchWuxing": dy["branchWuxing"],
                "tenGod": dy["tenGod"],
                "diShi": dy["diShi"],
                "scores": dy_res["scores"],
                "avgScore": dy_res["avgScore"],
                "level": dy_res["level"],
                "deltaVsNatal": dy_res["avgScore"] - overall_res["avgScore"],
                "isCurrent": has_current_year,
                "rules": dy_badges,
                "liuNian": ln_entries,
            }
        )

    return {
        "dimensions": [{"key": k, "label": label} for k, label in DIM_DEFS],
        "currentYear": current_year,
        "activeDayunIndex": active_dayun_index,
        "gender": natal_chart["gender"],
        "unknownHour": natal_chart["unknownHour"],
        "lunarText": natal_chart["lunarText"],
        "solarTimeInfo": natal_chart["solarTimeInfo"],
        "startAgeInfo": natal_chart["startAgeInfo"],
        "pillars": natal_chart["pillars"],
        "natalFlow": natal_chart["natalFlow"]["display_summary"],
        "wuxingScores": natal_chart["wuxingScores"],
        "dayMaster": natal_chart["dayMaster"],
        "dayMasterWuxing": natal_chart["dayMasterWuxing"],
        "dayMasterStrength": natal_chart["dayMasterStrength"],
        "pattern": natal_chart["pattern"],
        "yongShen": natal_chart["yongShen"],
        "overall": {
            "scores": overall_res["scores"],
            "avgScore": overall_res["avgScore"],
            "level": overall_res["level"],
            "rules": [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "shortName": r["shortName"],
                    "level": r["level"],
                    "category": r["category"],
                    "impact": r.get("impact", {}),
                    "verdict": r.get("verdict", ""),
                }
                for r in natal_rules
            ],
        },
        "dayunList": dayun_entries,
    }
