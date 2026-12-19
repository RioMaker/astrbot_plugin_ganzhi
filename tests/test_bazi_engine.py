from datetime import date, datetime

import pytest
from astrbot_plugin_ganzhi.bazi_engine import (
    DIM_DEFS,
    RULES,
    build_dayun_report,
    build_natal_report,
    build_paipan_report,
    build_today_report,
    build_year_report,
    calculate_bazi,
    evaluate_all_rules,
    format_bazi_text,
)
from astrbot_plugin_ganzhi.calendar_core import BEIJING, Profile, parse_profile


@pytest.mark.parametrize(
    "raw,expected_date,expected_time,expected_gender,expected_unknown",
    [
        ("19900515 10:30 男", "1990-05-15", "10:30", "male", False),
        ("1990-05-15 10:30 女", "1990-05-15", "10:30", "female", False),
        ("男 10:30 19900515", "1990-05-15", "10:30", "male", False),
        ("19900515 10点 乾", "1990-05-15", "10:00", "male", False),
        ("19900515 巳时 坤", "1990-05-15", "10:00", "female", False),
        ("19900515 子时 男", "1990-05-15", "00:00", "male", False),
        ("19900515 男", "1990-05-15", "", "male", True),
        ("19900515 10:30", "1990-05-15", "10:30", "", False),
    ],
)
def test_parse_profile_flexible_birth_formats_and_roundtrip(
    raw, expected_date, expected_time, expected_gender, expected_unknown
):
    prof = parse_profile(raw, today=date(2026, 12, 18))
    assert prof.source == "birthday"
    assert prof.birth_date == expected_date
    assert prof.birth_time == expected_time
    assert prof.gender == expected_gender
    assert prof.unknown_hour is expected_unknown
    assert parse_profile(prof.value, today=date(2026, 12, 18)) == prof


def test_rules_loaded_and_require_hour_skipped_when_unknown_hour():
    assert len(RULES) == 28
    require_hour_ids = {r["id"] for r in RULES if r.get("requireHour")}
    assert require_hour_ids == {"rule_ri_lu_gui_shi", "rule_shi_shang_pian_guan"}

    # 丙日生于1990-05-21 10:00（癸巳时）：四柱命中「日禄归时」，缺时辰时自动跳过 requireHour 规则
    chart_4 = calculate_bazi(year=1990, month=5, day=21, hour=10, minute=0, unknown_hour=False)
    chart_3 = calculate_bazi(year=1990, month=5, day=21, unknown_hour=True)
    assert chart_3["pillars"]["hour"] is None
    matched_4 = {r["id"] for r in evaluate_all_rules(chart_4)}
    matched_3 = {r["id"] for r in evaluate_all_rules(chart_3)}
    assert "rule_ri_lu_gui_shi" in matched_4
    assert not (matched_3 & require_hour_ids)
    # Also verify 3-pillar graph dimensions
    prof_3 = parse_profile("19900515 男", today=date(2026, 12, 18))
    natal_3 = build_natal_report(prof_3)
    assert natal_3["natal_chart"]["unknownHour"] is True
    assert len(natal_3["natal_graph"]["columns"]) == 3
    assert len(natal_3["natal_graph"]["stem_edges"]) == 2
    assert len(natal_3["natal_graph"]["branch_annotations"]) == 2


def test_four_pillar_natal_year_and_child_limit_reports():
    prof = parse_profile("19900515 10:30 男", today=date(2026, 12, 18))
    natal = build_natal_report(prof)
    pillars = [
        natal["natal_chart"]["pillars"][k]["ganZhi"] for k in ("year", "month", "day", "hour")
    ]
    assert pillars == ["庚午", "辛巳", "庚辰", "辛巳"]
    assert set(natal["overall_res"]["scores"]) == {k for k, _ in DIM_DEFS}

    yr_2026 = build_year_report(prof, 2026)
    assert yr_2026["target_year"] == 2026
    assert yr_2026["year_chart"]["selectedDayun"]["ganZhi"] == "甲申"
    assert yr_2026["year_chart"]["selectedLiunian"]["ganZhi"] == "丙午"
    assert {b["layer"] for b in yr_2026["year_badges"]} <= {"原局", "大运", "当年"}

    # 童限年份（1990 出生，1997 起运，1992 为童限）
    yr_1992 = build_year_report(prof, 1992)
    assert yr_1992["target_year"] == 1992
    assert yr_1992["year_chart"]["selectedDayun"] is None
    assert yr_1992["dayun_res"]["avgScore"] == yr_1992["overall_res"]["avgScore"]
    assert yr_1992["year_chart"]["selectedLiunian"]["year"] == 1992

    with pytest.raises(ValueError):
        build_year_report(prof, 1989)


def test_zi_vs_midnight_boundary_and_today_isolation():
    prof_late = parse_profile("1988-02-15 23:30 男", today=date(2026, 12, 18))
    assert (
        build_natal_report(prof_late, "midnight")["natal_chart"]["pillars"]["day"]["ganZhi"]
        == "庚子"
    )
    assert build_natal_report(prof_late, "zi")["natal_chart"]["pillars"]["day"]["ganZhi"] == "辛丑"

    prof = parse_profile("19900515 10:30 男", today=date(2026, 12, 18))
    today_bundle = build_today_report(prof, datetime(2026, 12, 18, 14, 0, tzinfo=BEIJING))
    assert "dayun_res" not in today_bundle
    assert "year_res" not in today_bundle
    assert "month_res" not in today_bundle
    assert today_bundle["today_info"]["dayGZ"] == "丙寅"
    assert today_bundle["today_info"]["dayGod"] == "七杀"

    today_txt = format_bazi_text("today", today_bundle)
    assert "1990-05-15" not in today_txt and "19900515" not in today_txt
    for forbidden in ("大运", "流年", "流月"):
        assert forbidden not in today_txt

    for mode, bdl in (
        ("bind", build_natal_report(prof)),
        ("overall", build_natal_report(prof)),
        ("year", build_year_report(prof, 2026)),
        ("year", build_year_report(prof, 1992)),
    ):
        txt = format_bazi_text(mode, bdl)
        assert "1990-05-15" not in txt and "19900515" not in txt


def test_non_birthday_profile_rejected_in_bazi_reports():
    for prof in (Profile("pillar", "辛巳", "辛巳"), Profile("stem", "辛", "辛")):
        with pytest.raises(ValueError, match="已停用"):
            build_natal_report(prof)
        with pytest.raises(ValueError, match="已停用"):
            build_paipan_report(prof)
        with pytest.raises(ValueError, match="已停用"):
            build_dayun_report(prof)
        with pytest.raises(ValueError, match="已停用"):
            build_year_report(prof, 2026)
        with pytest.raises(ValueError, match="已停用"):
            build_today_report(prof, datetime(2026, 12, 18, 14, 0, tzinfo=BEIJING))


def test_four_pillar_input_matches_solar_birth_reports():
    today = date(2026, 12, 19)
    instant = datetime(2026, 12, 19, 11, 0, tzinfo=BEIJING)
    for gender in ("男", "女"):
        solar_p = parse_profile(f"19900515 10:30 {gender}", today=today)
        bazi_p = parse_profile(f"庚午 辛巳 庚辰 辛巳 {gender}", today=today)
        assert (
            build_natal_report(bazi_p)["overall_res"] == build_natal_report(solar_p)["overall_res"]
        )
        assert (
            build_paipan_report(bazi_p, instant)["active_dayun"]
            == build_paipan_report(solar_p, instant)["active_dayun"]
        )
        assert (
            build_dayun_report(bazi_p, instant)["dayun_res"]
            == build_dayun_report(solar_p, instant)["dayun_res"]
        )
        assert (
            build_year_report(bazi_p, 2026)["year_res"]
            == build_year_report(solar_p, 2026)["year_res"]
        )
        assert (
            build_today_report(bazi_p, instant)["today_info"]["res"]
            == build_today_report(solar_p, instant)["today_info"]["res"]
        )

    bazi_3 = parse_profile("庚午 辛巳 庚辰 女", today=today)
    txt_3 = format_bazi_text("score", build_natal_report(bazi_3))
    assert "未提供出生时辰" in txt_3 and "准度有所下降" in txt_3


def test_true_solar_cross_hour_cross_day_and_term_isolation():
    today = date(2026, 12, 19)
    # 1. Cross hour: Chengdu 2001-08-23 11:30 -> ~10:24 (午时 -> 巳时)
    p_plain = parse_profile("20010823 11:30 男", today=today)
    p_cd = parse_profile("20010823 11:30 男 成都", today=today)
    r_plain = build_natal_report(p_plain)["natal_chart"]
    r_cd = build_natal_report(p_cd)["natal_chart"]
    assert r_plain["solarTimeInfo"]["applied"] is False
    assert r_cd["solarTimeInfo"]["applied"] is True
    assert r_cd["solarTimeInfo"]["location"] == "成都"
    assert r_plain["pillars"]["hour"]["branch"] == "午"
    assert r_cd["pillars"]["hour"]["branch"] == "巳"

    # 2. Cross day: Urumqi 2001-08-23 01:00 -> 2001-08-22 ~22:48 (日柱退一天，时柱为亥)
    p_ur = parse_profile("20010823 01:00 男 乌鲁木齐", today=today)
    r_ur = build_natal_report(p_ur)["natal_chart"]
    prev_ref = build_natal_report(parse_profile("20010822 22:00 男", today=today))["natal_chart"]
    assert r_ur["pillars"]["day"]["ganZhi"] == prev_ref["pillars"]["day"]["ganZhi"]
    assert r_ur["pillars"]["hour"]["branch"] == "亥"

    # 3. Astronomical solar term isolation:
    # 1990 LiChun was 1990-02-04 10:14 Beijing time. At 10:25 Beijing time in Urumqi,
    # local true solar time is ~08:01 (< 10:14), yet year/month MUST stay 庚午 戊寅.
    p_lc = parse_profile("19900204 10:25 男 乌鲁木齐", today=today)
    r_lc = build_natal_report(p_lc)["natal_chart"]
    assert r_lc["pillars"]["year"]["ganZhi"] == "庚午"
    assert r_lc["pillars"]["month"]["ganZhi"] == "戊寅"
    assert r_lc["pillars"]["hour"]["branch"] == "辰"

    # 4. Text fallback includes desensitized correction note and never leaks birth date
    txt = format_bazi_text("paipan", build_paipan_report(p_cd))
    assert "真太阳时校正" in txt and "成都" in txt
    assert "2001-08-23" not in txt and "20010823" not in txt


def test_paipan_dayun_and_no_hour_score_warning_text():
    prof = parse_profile("200108231230 男", today=date(2026, 12, 18))
    instant = datetime(2026, 12, 18, 14, 0, tzinfo=BEIJING)
    paipan = build_paipan_report(prof, instant)
    assert paipan["current_year"] == 2026
    assert paipan["active_dayun"]["ganZhi"] == "癸巳"
    assert len(paipan["active_liunian_list"]) == 10
    assert paipan["natal_chart"]["pillars"]["day"]["xunKong"]
    assert paipan["natal_chart"]["pillars"]["day"]["ziZuo"]
    paipan_txt = format_bazi_text("paipan", paipan)
    assert "2001-08-23" not in paipan_txt and "20010823" not in paipan_txt
    assert "专业排盘" in paipan_txt and "癸巳" in paipan_txt

    dayun_bdl = build_dayun_report(prof, instant)
    assert dayun_bdl["active_dayun"]["ganZhi"] == "癸巳"
    dayun_txt = format_bazi_text("dayun", dayun_bdl)
    assert "当前大运" in dayun_txt and "癸巳大运" in dayun_txt

    no_hour_prof = parse_profile("20031201", today=date(2026, 12, 18))
    score_txt = format_bazi_text("score", build_natal_report(no_hour_prof))
    assert "未提供出生时辰" in score_txt and "准度有所下降" in score_txt


@pytest.mark.parametrize(
    "birth_str",
    [
        "19900515 10:30",
        "20010823 12:30",
        "20051203 10:30",
        "20031201",
    ],
)
def test_male_and_female_scores_differ_across_layers(birth_str):
    instant = datetime(2026, 12, 18, 14, 0, tzinfo=BEIJING)
    male_prof = parse_profile(f"{birth_str} 男", today=date(2026, 12, 18))
    female_prof = parse_profile(f"{birth_str} 女", today=date(2026, 12, 18))

    m_natal = build_natal_report(male_prof)
    f_natal = build_natal_report(female_prof)
    assert m_natal["overall_res"]["scores"] != f_natal["overall_res"]["scores"]

    m_dayun = build_dayun_report(male_prof, instant)
    f_dayun = build_dayun_report(female_prof, instant)
    assert m_dayun["dayun_res"]["scores"] != f_dayun["dayun_res"]["scores"]

    m_year = build_year_report(male_prof, 2026)
    f_year = build_year_report(female_prof, 2026)
    assert m_year["year_res"]["scores"] != f_year["year_res"]["scores"]

    m_today = build_today_report(male_prof, instant)
    f_today = build_today_report(female_prof, instant)
    assert m_today["today_info"]["res"]["scores"] != f_today["today_info"]["res"]["scores"]


def test_gender_rule_impact_delta_and_attached_gender_parsing():
    # Verify prefix and suffix attached gender tokens parse cleanly
    for raw, expected_gender in (
        ("女200512031030", "female"),
        ("男200512031030", "male"),
        ("坤造200512031030", "female"),
        ("乾造200512031030", "male"),
        ("200512031030女", "female"),
    ):
        prof = parse_profile(raw, today=date(2026, 12, 18))
        assert prof.birth_date == "2005-12-03"
        assert prof.birth_time == "10:30"
        assert prof.gender == expected_gender

    # Verify gender-specific rule impact weights differ when the same rule matches
    from astrbot_plugin_ganzhi.bazi_engine import GENDER_RULE_IMPACT_DELTA, evaluate_all_rules

    matched_diff = 0
    for sample in ("19900515 10:30", "20010823 12:30", "20051203 10:30", "19950620 08:00"):
        m_natal = build_natal_report(parse_profile(f"{sample} 男", today=date(2026, 12, 18)))
        f_natal = build_natal_report(parse_profile(f"{sample} 女", today=date(2026, 12, 18)))
        m_rules = {r["id"]: r["impact"] for r in evaluate_all_rules(m_natal["natal_chart"])}
        f_rules = {r["id"]: r["impact"] for r in evaluate_all_rules(f_natal["natal_chart"])}
        for rid in set(m_rules) & set(f_rules) & set(GENDER_RULE_IMPACT_DELTA):
            assert m_rules[rid] != f_rules[rid], f"{rid} impact did not differ for {sample}"
            matched_diff += 1
    assert matched_diff > 0
