import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest
from astrbot_plugin_ganzhi.calendar_core import (
    BEIJING,
    CYCLE,
    STEMS,
    Profile,
    equation_of_time,
    lookup_location,
    parse_profile,
    snapshot,
)
from astrbot_plugin_ganzhi.engine import (
    TEN_GODS,
    agent_payload,
    branch_links,
    build_report,
    element_relation,
    pillar_graph,
    ten_god,
)


@pytest.mark.parametrize(
    "left,right,kind,direction",
    [
        ("木", "火", "生", 1),
        ("火", "木", "生", -1),
        ("金", "木", "克", 1),
        ("木", "金", "克", -1),
        ("水", "水", "同气", 0),
    ],
)
def test_relation_arrows_point_to_recipient(left, right, kind, direction):
    assert element_relation(left, right) == {"kind": kind, "direction": direction}


def test_pillar_graph_hidden_stems_and_vertical_direction():
    cal = snapshot(datetime(2026, 9, 24, 8, tzinfo=BEIJING))
    graph = pillar_graph(cal)
    assert ["".join(x["stem"] for x in c["hidden"]) for c in graph["columns"]] == [
        "丁己",
        "辛",
        "己癸辛",
        "戊乙癸",
    ]
    assert graph["stem_edges"] == [
        {"kind": "同气", "direction": 0},
        {"kind": "克", "direction": 1},
        {"kind": "生", "direction": 1},
    ]
    assert graph["branch_edges"][1] == {"kind": "生", "direction": -1}  # 丑土生酉金
    assert graph["vertical_edges"][2] == {"kind": "生", "direction": -1}  # 丑土生辛金
    assert graph["vertical_edges"][3] == {"kind": "克", "direction": -1}  # 辰土克壬水
    assert "干合 丙辛、丁壬（未定化）" in graph["combinations"]
    assert "午丑害" in graph["combinations"] and "酉辰合" in graph["combinations"]
    assert build_report(cal)["pillar_graph"] == graph


def test_repeated_pillars_do_not_repeat_combination_labels():
    base = snapshot(datetime(2026, 9, 24, 8, tzinfo=BEIJING))
    graph = pillar_graph(replace(base, year="甲子", month="己丑", day="甲子", hour="己丑"))
    assert graph["combinations"] == "干合 甲己（未定化） · 支间 子丑合"


@pytest.mark.parametrize(
    "ymdhms,expected",
    [
        ((2005, 12, 23, 8, 37, 0), ("乙酉", "戊子", "辛巳", "壬辰")),
        ((2022, 8, 28, 1, 50, 0), ("壬寅", "戊申", "癸丑", "癸丑")),
        ((1988, 2, 15, 23, 30, 0), ("戊辰", "甲寅", "庚子", "戊子")),
    ],
)
def test_upstream_calendar_golden_cases(ymdhms, expected):
    """Fixed examples from 6tail/lunar-python EightCharTest, not self-generated."""
    cal = snapshot(datetime(*ymdhms, tzinfo=BEIJING))
    assert (cal.year, cal.month, cal.day, cal.hour) == expected


def test_li_chun_exact_second_and_solar_month():
    boundary = datetime(2026, 2, 4, 4, 2, 8, tzinfo=BEIJING)
    before, after = snapshot(boundary - timedelta(seconds=1)), snapshot(boundary)
    assert (before.year, before.month) == ("乙巳", "己丑")
    assert (after.year, after.month) == ("丙午", "庚寅")
    assert before.day == after.day


def test_late_zi_both_schools_and_timezone():
    instant = datetime(1988, 2, 15, 23, 30, tzinfo=BEIJING)
    midnight, zi = snapshot(instant), snapshot(instant, "zi")
    assert midnight.day == "庚子"
    assert zi.day == "辛丑"
    assert midnight.hour == zi.hour == "戊子"
    assert snapshot(instant.astimezone(timezone.utc)) == midnight
    assert snapshot(instant + timedelta(minutes=30)).day == zi.day


@pytest.mark.parametrize(
    "hour,branch", [(0, "子"), (1, "丑"), (2, "丑"), (3, "寅"), (21, "亥"), (22, "亥"), (23, "子")]
)
def test_hour_boundaries(hour, branch):
    assert snapshot(datetime(2026, 9, 24, hour, tzinfo=BEIJING)).hour[1] == branch


def test_sixty_days_and_midnight_rollover():
    start = datetime(2024, 2, 1, 12, tzinfo=BEIJING)
    days = [snapshot(start + timedelta(days=i)).day for i in range(61)]
    assert len(set(days[:60])) == 60
    assert days[0] == days[-1]
    assert all(CYCLE[(CYCLE.index(a) + 1) % 60] == b for a, b in zip(days, days[1:]))


@pytest.mark.parametrize(
    "value",
    [
        "甲丑",
        "辛子",
        "20010229",
        "20011301",
        "18990101",
        "21010101",
        "99999999",
        "农历20010319",
        "",
        "辛巳/../../",
        "辛巳 甲子",
        "辛巳",
        "辛",
        "辛巳 男",
        "甲子",
        "庚午 辛巳",
        "甲子 甲子 甲子 甲子",
        "19900515 庚午 辛巳 庚辰 辛巳",
    ],
)
def test_reject_invalid_profile(value):
    with pytest.raises(ValueError):
        parse_profile(value, today=date(2026, 9, 24))


def test_bazi_four_and_three_pillar_parsing():
    today = date(2026, 12, 19)
    # Equivalent 4-pillar formats all reverse-resolve to 1990-05-15 10:00
    variants = [
        ("庚午 辛巳 庚辰 辛巳 男", "male"),
        ("庚午辛巳庚辰辛巳男", "male"),
        ("女庚午辛巳庚辰辛巳", "female"),
        ("坤造庚午,辛巳,庚辰,辛巳", "female"),
        ("庚午年辛巳月庚辰日辛巳时 男", "male"),
        ("庚午、辛巳、庚辰、辛巳", ""),
    ]
    for raw, exp_gender in variants:
        prof = parse_profile(raw, today=today)
        assert prof.source == "bazi"
        assert prof.pillars == ("庚午", "辛巳", "庚辰", "辛巳")
        assert prof.day_pillar == "庚辰"
        assert prof.birth_date == "1990-05-15"
        assert prof.birth_time == "10:00"
        assert prof.unknown_hour is False
        assert prof.gender == exp_gender

    # Round-trip normalization preserves profile semantics
    saved = parse_profile("庚午 辛巳 庚辰 辛巳 女", today=today)
    assert parse_profile(saved.value, today=today) == saved

    # Early/late Zi hours distinguish correctly
    early_zi = parse_profile("庚午 辛巳 庚辰 丙子", today=today)
    late_zi = parse_profile("庚午 辛巳 庚辰 戊子", today=today)
    assert early_zi.birth_date == "1990-05-15" and early_zi.birth_time == "00:00"
    assert late_zi.birth_date == "1990-05-15" and late_zi.birth_time == "23:00"

    # 3-pillar Ganzhi input marks unknown_hour=True
    p3 = parse_profile("庚午 辛巳 庚辰 女", today=today)
    assert p3.source == "bazi"
    assert p3.pillars == ("庚午", "辛巳", "庚辰")
    assert p3.day_pillar == "庚辰"
    assert p3.birth_date == "1990-05-15"
    assert p3.birth_time == ""
    assert p3.unknown_hour is True
    assert p3.gender == "female"


def test_birthday_no_time_and_future_rejection():
    a, b = parse_profile("20010319"), parse_profile("2001-03-19")
    assert a == b
    assert a.source == "birthday" and a.day_pillar in CYCLE
    assert parse_profile("20000229").value == "2000-02-29"
    with pytest.raises(ValueError):
        parse_profile("20260925", today=date(2026, 9, 24))


def test_compact_datetime_and_attached_gender_profiles():
    p1 = parse_profile("199012031030")
    assert p1.source == "birthday"
    assert p1.birth_date == "1990-12-03"
    assert p1.birth_time == "10:30"
    assert p1.unknown_hour is False
    assert p1.gender == ""

    p2 = parse_profile("199012031030 男")
    p3 = parse_profile("199012031030男")
    assert p2 == p3
    assert p2.gender == "male" and p2.birth_time == "10:30"

    p4 = parse_profile("199012031030女")
    assert p4.gender == "female" and p4.birth_date == "1990-12-03"

    assert parse_profile("1990120310").birth_time == "10:00"
    assert parse_profile("19901203103045").birth_time == "10:30"
    assert parse_profile("19901203 1030").birth_time == "10:30"
    assert parse_profile("1990/12/03 10:30") == p1

    for bad in (
        "199002301030",
        "199012032530",
        "199012031060",
        "199012031030 14:00",
        "199012031030 19901203",
    ):
        with pytest.raises(ValueError):
            parse_profile(bad, today=date(2026, 12, 18))


def test_equation_of_time_and_location_lookup():
    # Known Equation of Time values (approximate minutes):
    # mid-Feb ~ -14.2m, mid-May ~ +3.7m, late-Jul ~ -6.4m, early-Nov ~ +16.4m
    assert -15.0 < equation_of_time(datetime(2026, 2, 11, 12, 0)) < -13.5
    assert 3.0 < equation_of_time(datetime(2026, 5, 15, 12, 0)) < 4.5
    assert -7.0 < equation_of_time(datetime(2026, 7, 26, 12, 0)) < -5.5
    assert 15.5 < equation_of_time(datetime(2026, 11, 3, 12, 0)) < 17.0

    assert lookup_location("成都") == ("成都", 104.07, 8.0)
    assert lookup_location("成都市") == ("成都", 104.07, 8.0)
    assert lookup_location("四川成都") == ("成都", 104.07, 8.0)
    assert lookup_location("四川省成都市") == ("成都", 104.07, 8.0)
    assert lookup_location("新疆") == ("新疆", 87.62, 8.0)
    assert lookup_location("东京") == ("东京", 139.69, 9.0)


def test_true_solar_default_off_and_city_auto_on():
    today = date(2026, 12, 19)
    # Without city/longitude: defaults to input as true solar time (no offset)
    plain = parse_profile("20010823 11:30 男", today=today)
    assert plain.true_solar is False
    assert plain.location == "" and plain.longitude is None

    # With city: auto-enables true solar time and shifts 11:30 -> ~10:24 (crosses 午->巳)
    cd = parse_profile("20010823 11:30 男 成都", today=today)
    assert cd.true_solar is True
    assert cd.location == "成都"
    assert cd.longitude == 104.07
    assert parse_profile(cd.value, today=today) == cd

    # Explicit longitude and toggle overrides
    lon_p = parse_profile("20010823 11:30 男 经度=104.07", today=today)
    assert lon_p.true_solar is True and lon_p.longitude == 104.07
    assert parse_profile(lon_p.value, today=today) == lon_p

    off_p = parse_profile("20010823 11:30 男 成都 真太阳时=关", today=today)
    assert off_p.true_solar is False
    assert parse_profile(off_p.value, today=today) == off_p

    on_p = parse_profile("20010823 11:30 男 真太阳时=开", today=today)
    assert on_p.true_solar is True
    assert parse_profile(on_p.value, today=today) == on_p

    # Cross-day example: Urumqi 01:00 -> previous day ~22:48 (日柱 shifts back one day)
    bj_01 = parse_profile("20010823 01:00 男", today=today)
    ur_01 = parse_profile("20010823 01:00 男 乌鲁木齐", today=today)
    assert bj_01.day_pillar != ur_01.day_pillar
    prev_day = parse_profile("20010822 22:00 男", today=today)
    assert ur_01.day_pillar == prev_day.day_pillar


def test_ten_gods_known_table_and_all_pairs():
    assert [ten_god("甲", x) for x in STEMS] == [
        "比肩",
        "劫财",
        "食神",
        "伤官",
        "偏财",
        "正财",
        "七杀",
        "正官",
        "偏印",
        "正印",
    ]
    assert [ten_god("辛", x) for x in "壬癸丙丁己戊"] == [
        "伤官",
        "食神",
        "正官",
        "七杀",
        "偏印",
        "正印",
    ]
    for master in STEMS:
        assert {ten_god(master, x) for x in STEMS} == set(TEN_GODS)


def test_day_flow_hour_independent_and_personal_evidence():
    am = snapshot(datetime(2026, 9, 24, 8, tzinfo=BEIJING))
    pm = snapshot(datetime(2026, 9, 24, 14, tzinfo=BEIJING))
    report = build_report(am, Profile("pillar", "辛巳", "辛巳"))
    other = build_report(pm, Profile("pillar", "辛巳", "辛巳"))
    assert report["day_flow"] == other["day_flow"]
    assert report["personal"]["hour_god"] != other["personal"]["hour_god"]
    assert "percent" not in report["day_flow"]
    assert report["current_flow"] != other["current_flow"]
    assert report["personal"]["day_god"] == "比肩"
    assert report["personal"]["hour_god"] == "伤官"
    assert report["day_flow"]["elements"]["金"]["presence"] == "透藏皆见"
    assert report["day_flow"]["season_states"]["金"] == "旺"
    assert report["personal"]["day_hidden"]


def test_reference_payload_and_ten_masters_no_birthday_leak():
    cal = snapshot(datetime(2026, 9, 24, 8, tzinfo=BEIJING))
    payload = agent_payload(build_report(cal, parse_profile("20010319")))
    assert "2001-03-19" not in payload
    loaded = json.loads(payload)
    assert "阳历" in loaded["reference_document"]
    assert len(loaded["ten_god_reference"]) == 10
    daily = build_report(cal, daily=True)
    assert daily["personal"] is None
    assert "".join(x["master"] for x in daily["ten_masters"]) == STEMS


def test_branch_evidence_does_not_invent_combination():
    assert "六冲" in branch_links("巳", "亥")[0]
    assert "合化" in branch_links("巳", "申")[0]
    assert "六害" in branch_links("子", "未")[0]
    assert branch_links("寅", "辰") == []
