"""Deterministic calendar boundary; all civil instants are converted to UTC+8."""

from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from lunar_python import Solar

BEIJING = timezone(timedelta(hours=8), "北京时间")
STEMS = "甲乙丙丁戊己庚辛壬癸"
BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
CYCLE = tuple(STEMS[i % 10] + BRANCHES[i % 12] for i in range(60))

_DATA_DIR = Path(__file__).resolve().parent / "data"
_CITIES_DATA = json.loads((_DATA_DIR / "cities.json").read_text(encoding="utf-8"))
_CITIES: dict[str, dict] = _CITIES_DATA["cities"]
_PROVINCES: dict[str, str] = _CITIES_DATA["provinces"]
_PROVINCES_SORTED = tuple(sorted(_PROVINCES.keys(), key=len, reverse=True))


def now_beijing() -> datetime:
    return datetime.now(BEIJING)


@dataclass(frozen=True)
class Profile:
    source: str
    value: str
    day_pillar: str
    birth_date: str = ""
    birth_time: str = ""
    gender: str = ""
    unknown_hour: bool = True
    pillars: tuple[str, ...] = ()
    location: str = ""
    longitude: float | None = None
    timezone: float = 8.0
    true_solar: bool = False

    @property
    def stem(self) -> str:
        return self.day_pillar[0]

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class CalendarSnapshot:
    instant: str
    year: str
    month: str
    day: str
    hour: str
    hour_range: str
    lunar_date: str
    boundary: str

    def to_dict(self) -> dict:
        return asdict(self)


def snapshot(instant: datetime, boundary: str = "midnight") -> CalendarSnapshot:
    if boundary not in {"midnight", "zi"}:
        raise ValueError("换日规则只能是 midnight 或 zi。")
    if instant.tzinfo is None:
        raise ValueError("时间必须带时区。")
    local = instant.astimezone(BEIJING)
    if not 1900 <= local.year <= 2100:
        raise ValueError("目前支持 1900–2100 年。")
    lunar = Solar.fromYmdHms(
        local.year, local.month, local.day, local.hour, local.minute, local.second
    ).getLunar()
    # Sect 2 keeps the late Zi hour on the civil day; hour stem follows 五鼠遁
    # as implemented by lunar-python (late Zi uses the following day stem).
    eight = lunar.getEightChar()
    eight.setSect(2 if boundary == "midnight" else 1)
    branch_index = ((local.hour + 1) // 2) % 12
    start = (branch_index * 2 - 1) % 24
    end = (start + 2) % 24
    return CalendarSnapshot(
        instant=local.isoformat(timespec="seconds"),
        year=eight.getYear(),
        month=eight.getMonth(),
        day=eight.getDay(),
        hour=eight.getTime(),
        hour_range=f"{BRANCHES[branch_index]}时 {start:02}:00–{end:02}:00",
        lunar_date=f"{lunar.getMonthInChinese()}月{lunar.getDayInChinese()}",
        boundary=boundary,
    )


_MALE_TOKENS = {"男", "乾", "乾造", "male", "m"}
_FEMALE_TOKENS = {"女", "坤", "坤造", "female", "f"}
_GENDER_TAGS = ("乾造", "坤造", "男", "女", "乾", "坤")
_GANZHI_CHARS = set(STEMS + BRANCHES)
_SINGLE_PILLAR_CLOSED_MSG = (
    "已关闭单独录入/查询日柱或日主功能。"
    "请输入完整阳历生辰（如 199012031030 男 或 20010319）或四柱干支（如 庚午 辛巳 庚辰 辛巳 男）。"
)
_INVALID_PROFILE_MSG = (
    "请输入阳历生辰 YYYYMMDD [HH:MM] [男/女] [城市/经度]（如 199012031030 男 成都），"
    "或四柱干支（如 庚午 辛巳 庚辰 辛巳 男）。生日不支持农历输入。"
)


def equation_of_time(utc: datetime) -> float:
    """Equation of time in minutes using Jean Meeus solar elements."""
    naive_utc = utc.astimezone(timezone.utc).replace(tzinfo=None) if utc.tzinfo is not None else utc
    jd = (naive_utc - datetime(2000, 1, 1, 12)).total_seconds() / 86400 + 2451545
    t = (jd - 2451545) / 36525
    l0 = math.radians((280.46646 + t * (36000.76983 + t * 0.0003032)) % 360)
    anomaly = math.radians(357.52911 + t * (35999.05029 - 0.0001537 * t))
    eccentricity = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    seconds = 21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))
    obliquity = 23 + (26 + seconds / 60) / 60
    obliquity += 0.00256 * math.cos(math.radians(125.04 - 1934.136 * t))
    y = math.tan(math.radians(obliquity) / 2) ** 2
    e = eccentricity
    angle = (
        y * math.sin(2 * l0)
        - 2 * e * math.sin(anomaly)
        + 4 * e * y * math.sin(anomaly) * math.cos(2 * l0)
        - 0.5 * y * y * math.sin(4 * l0)
        - 1.25 * e * e * math.sin(2 * anomaly)
    )
    return 4 * math.degrees(angle)


def resolve_true_solar(
    year: int,
    month: int,
    day: int,
    hour: int,
    minute: int,
    *,
    longitude: float = 120.0,
    timezone_offset: float = 8.0,
    apply_correction: bool = False,
) -> dict:
    """Compute UT+8 term instant and optional local true-solar datetime."""
    civil = datetime(year, month, day, hour, minute, 0)
    utc = civil - timedelta(hours=timezone_offset)
    bj_dt = utc + timedelta(hours=8)
    if apply_correction:
        correction_minutes = 4.0 * (longitude - 15.0 * timezone_offset) + equation_of_time(utc)
        solar_dt = civil + timedelta(seconds=round(correction_minutes * 60))
    else:
        correction_minutes = 0.0
        solar_dt = civil
    if not 1900 <= solar_dt.year <= 2100 or not 1900 <= bj_dt.year <= 2100:
        raise ValueError("校正后的日期超出 1900–2100 支持范围。")
    return {
        "civil": civil,
        "bj_dt": bj_dt,
        "solar_dt": solar_dt,
        "correction_minutes": round(correction_minutes, 1),
        "applied": apply_correction,
    }


def _strip_admin_suffix(name: str) -> str:
    for suffix in ("特别行政区", "自治区", "省", "市"):
        if name.endswith(suffix) and len(name) > len(suffix):
            return name[: -len(suffix)]
    return name


def lookup_location(token: str) -> tuple[str, float, float] | None:
    """Look up an offline city/province name, returning (display_name, lon, tz)."""
    clean = token.strip()
    if len(clean) < 2:
        return None
    if clean in _CITIES:
        info = _CITIES[clean]
        return clean, float(info["lon"]), float(info["tz"])
    stripped = _strip_admin_suffix(clean)
    if stripped in _CITIES:
        info = _CITIES[stripped]
        return stripped, float(info["lon"]), float(info["tz"])
    for prov in _PROVINCES_SORTED:
        for prefix in (prov + "自治区", prov + "省", prov + "市", prov):
            if clean.startswith(prefix) and len(clean) > len(prefix):
                rest = _strip_admin_suffix(clean[len(prefix) :])
                if rest in _CITIES:
                    info = _CITIES[rest]
                    return rest, float(info["lon"]), float(info["tz"])
    if stripped in _PROVINCES:
        capital = _PROVINCES[stripped]
        info = _CITIES[capital]
        return stripped, float(info["lon"]), float(info["tz"])
    return None


def _parse_solar_option(tok: str) -> tuple[str, object] | None:
    """Parse explicit longitude, timezone, or true-solar toggle tokens."""
    if tok in {"真太阳时=开", "真太阳时=on", "真太阳时=true", "真太阳时"}:
        return ("true_solar", True)
    if tok in {"真太阳时=关", "真太阳时=off", "真太阳时=false", "平太阳时", "钟表时间"}:
        return ("true_solar", False)

    m = re.fullmatch(r"经度[=:：]([-+]?\d+(?:\.\d+)?)", tok)
    if m:
        lon = float(m.group(1))
        if not math.isfinite(lon) or not -180.0 <= lon <= 180.0:
            raise ValueError("经度须在 -180 至 180 之间，东经为正。")
        return ("lon", lon)
    m = re.fullmatch(r"(东经|西经)(\d+(?:\.\d+)?)°?", tok)
    if m:
        val = float(m.group(2))
        lon = val if m.group(1) == "东经" else -val
        if not math.isfinite(lon) or not -180.0 <= lon <= 180.0:
            raise ValueError("经度须在 -180 至 180 之间，东经为正。")
        return ("lon", lon)
    m = re.fullmatch(r"(\d+(?:\.\d+)?)°?([EeWw])", tok)
    if m:
        val = float(m.group(1))
        lon = val if m.group(2).upper() == "E" else -val
        if not math.isfinite(lon) or not -180.0 <= lon <= 180.0:
            raise ValueError("经度须在 -180 至 180 之间，东经为正。")
        return ("lon", lon)

    m = re.fullmatch(r"(?:时区[=:：]|UTC|utc)([-+]?\d+(?:\.\d+)?)", tok)
    if m:
        tz_val = float(m.group(1))
        if not math.isfinite(tz_val) or not -12.0 <= tz_val <= 14.0:
            raise ValueError("时区须在 -12 至 +14 之间。")
        return ("tz", tz_val)
    return None


def _parse_time_token(token: str) -> tuple[int, int] | None:
    if token in {"子时", "早子时"}:
        return (0, 0)
    if token in {"夜子时", "晚子时"}:
        return (23, 30)
    if len(token) == 2 and token[1] == "时" and token[0] in BRANCHES:
        return (BRANCHES.index(token[0]) * 2, 0)
    m = re.fullmatch(r"(\d{1,2})[:：](\d{2})", token)
    if m:
        hh, mm = int(m.group(1)), int(m.group(2))
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return (hh, mm)
        raise ValueError("出生时刻无效，小时须为 0–23，分钟须为 0–59。")
    if re.fullmatch(r"\d{4}", token):
        hh, mm = int(token[:2]), int(token[2:])
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return (hh, mm)
        raise ValueError("出生时刻无效，小时须为 0–23，分钟须为 0–59。")
    m = re.fullmatch(r"(\d{1,2})点半", token)
    if m:
        hh = int(m.group(1))
        if 0 <= hh <= 23:
            return (hh, 30)
        raise ValueError("出生时刻无效，小时须为 0–23。")
    m = re.fullmatch(r"(\d{1,2})[点时](?:(\d{1,2})分?)?", token)
    if m:
        hh = int(m.group(1))
        mm = int(m.group(2)) if m.group(2) is not None else 0
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return (hh, mm)
        raise ValueError("出生时刻无效，小时须为 0–23，分钟须为 0–59。")
    return None


def _parse_date_token(token: str):
    if re.fullmatch(r"\d{8}", token):
        try:
            return datetime.strptime(token, "%Y%m%d").date()
        except ValueError as exc:
            raise ValueError("阳历生日无效，请检查年月日，例如 20010319。") from exc
    if re.fullmatch(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}", token):
        try:
            return datetime.strptime(token.replace("/", "-"), "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError("阳历生日无效，请检查年月日，例如 2001-03-19。") from exc
    return None


def _validate_hms(hh: int, mm: int, ss: int = 0) -> tuple[int, int]:
    if not (0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59):
        raise ValueError("出生时刻无效，小时须为 0–23，分钟须为 0–59。")
    return (hh, mm)


def _parse_compact_datetime_token(token: str):
    if re.fullmatch(r"\d{10}", token):
        d = _parse_date_token(token[:8])
        return d, _validate_hms(int(token[8:10]), 0)
    if re.fullmatch(r"\d{12}", token):
        d = _parse_date_token(token[:8])
        return d, _validate_hms(int(token[8:10]), int(token[10:12]))
    if re.fullmatch(r"\d{14}", token):
        d = _parse_date_token(token[:8])
        return d, _validate_hms(int(token[8:10]), int(token[10:12]), int(token[12:14]))
    m = re.fullmatch(r"(\d{4}[-/]\d{1,2}[-/]\d{1,2})[T ](\d{1,2}):(\d{2})(?::(\d{2}))?", token)
    if m:
        d = _parse_date_token(m.group(1))
        ss = int(m.group(4)) if m.group(4) is not None else 0
        return d, _validate_hms(int(m.group(2)), int(m.group(3)), ss)
    return None


def _split_attached_gender(tokens: list[str]) -> list[str]:
    expanded: list[str] = []
    for tok in tokens:
        matched = False
        for tag in _GENDER_TAGS:
            if tok.endswith(tag) and len(tok) > len(tag):
                prefix = tok[: -len(tag)]
                if (
                    any(ch.isdigit() for ch in prefix)
                    or prefix.endswith("时")
                    or any(ch in _GANZHI_CHARS for ch in prefix)
                ):
                    expanded.extend((prefix, tag))
                    matched = True
                    break
            if tok.startswith(tag) and len(tok) > len(tag):
                rest = tok[len(tag) :]
                if any(ch.isdigit() for ch in rest) or any(ch in _GANZHI_CHARS for ch in rest):
                    expanded.extend((tag, rest))
                    matched = True
                    break
        if not matched:
            expanded.append(tok)
    return expanded


def _is_datetime_or_time_token(tok: str) -> bool:
    if _parse_compact_datetime_token(tok) is not None or _parse_date_token(tok) is not None:
        return True
    try:
        return _parse_time_token(tok) is not None
    except ValueError:
        return True


def _extract_pillar_tokens(raw_tokens: list[str]) -> tuple[list[str], str] | None:
    """Parse 3- or 4-pillar Ganzhi input; reject single stem/pillar and mixed date+Ganzhi."""
    expanded: list[str] = []
    for tok in raw_tokens:
        if _is_datetime_or_time_token(tok):
            expanded.append(tok)
            continue
        low = tok.lower()
        if low in _MALE_TOKENS or low in _FEMALE_TOKENS:
            expanded.append(tok)
            continue
        # Handle punctuation-joined Ganzhi strings like "庚午,辛巳,庚辰,辛巳女"
        for part in _split_attached_gender([tok]):
            if part.lower() in _MALE_TOKENS or part.lower() in _FEMALE_TOKENS:
                expanded.append(part)
            elif _is_datetime_or_time_token(part):
                expanded.append(part)
            else:
                pieces = [
                    p
                    for p in re.split(r"[,，、\-/]+|(?:年柱|月柱|日柱|时柱|[年月日时])+", part)
                    if p
                ]
                if pieces:
                    for sub in pieces:
                        expanded.extend(_split_attached_gender([sub]))
                else:
                    expanded.append(part)

    non_gender: list[str] = []
    gender = ""
    for tok in expanded:
        low = tok.lower()
        if low in _MALE_TOKENS or low in _FEMALE_TOKENS:
            if gender:
                raise ValueError("请只指定一次性别（男/女）。")
            gender = "male" if low in _MALE_TOKENS else "female"
            continue
        non_gender.append(tok)

    if not non_gender:
        return None

    has_date_or_time = any(_is_datetime_or_time_token(t) for t in non_gender)
    has_ganzhi_char = any(
        not _is_datetime_or_time_token(t) and any(ch in _GANZHI_CHARS for ch in t)
        for t in non_gender
    )
    if not has_ganzhi_char:
        return None
    if has_date_or_time:
        raise ValueError("请择一提供阳历生辰或四柱干支，不要混填。")

    # Reject non-Ganzhi characters inside suspected Ganzhi input
    if any(not t or any(ch not in _GANZHI_CHARS for ch in t) for t in non_gender):
        raise ValueError(
            "四柱干支格式无效，请输入有效的六十甲子四柱（如 庚午 辛巳 庚辰 辛巳 男）。"
        )

    if len(non_gender) == 1 and len(non_gender[0]) == 1 and non_gender[0] in STEMS:
        raise ValueError(_SINGLE_PILLAR_CLOSED_MSG)

    pillars: list[str] = []
    for tok in non_gender:
        if len(tok) == 2:
            if tok not in CYCLE:
                raise ValueError(
                    f"「{tok}」不是有效的六十甲子干支，请核对四柱（如 庚午 辛巳 庚辰 辛巳 男）。"
                )
            pillars.append(tok)
        elif len(tok) >= 4 and len(tok) % 2 == 0:
            for i in range(0, len(tok), 2):
                pair = tok[i : i + 2]
                if pair not in CYCLE:
                    raise ValueError(
                        f"「{pair}」不是有效的六十甲子干支，请核对四柱（如 庚午 辛巳 庚辰 辛巳 男）。"
                    )
                pillars.append(pair)
        else:
            raise ValueError(
                "四柱干支格式无效，请输入完整的四柱（8字）或三柱（6字），如 庚午 辛巳 庚辰 辛巳 男。"
            )

    if len(pillars) == 1:
        raise ValueError(_SINGLE_PILLAR_CLOSED_MSG)
    if len(pillars) not in (3, 4):
        raise ValueError(
            "请提供完整的四柱（年月日时，8字）或三柱（年月日，6字）干支，例如 庚午 辛巳 庚辰 辛巳 男。"
        )
    return pillars, gender


def _resolve_bazi_to_solar(pillars: tuple[str, ...], today_date: date) -> tuple[str, str, bool]:
    """Reverse-resolve 4 or 3 Ganzhi pillars to the latest valid solar date <= today_date."""
    if len(pillars) == 4:
        y_gz, m_gz, d_gz, h_gz = pillars
        candidates = []
        for sect in (2, 1):
            for s in Solar.fromBaZi(y_gz, m_gz, d_gz, h_gz, sect, 1900):
                yr, mo, dy = s.getYear(), s.getMonth(), s.getDay()
                if 1900 <= yr <= 2100 and date(yr, mo, dy) <= today_date:
                    candidates.append((yr, mo, dy, s.getHour(), s.getMinute()))
            if candidates:
                break
        if not candidates:
            raise ValueError(
                "该四柱干支组合在 1900 年至今历法中无法匹配，"
                "请核对年/月/日/时柱是否符合五虎遁与五鼠遁，或改用阳历生辰（如 199012031030 男）。"
            )
        yr, mo, dy, hh, mm = max(candidates)
        return f"{yr:04d}-{mo:02d}-{dy:02d}", f"{hh:02d}:{mm:02d}", False

    y_gz, m_gz, d_gz = pillars
    day_stem_idx = STEMS.index(d_gz[0])
    seen_dates: set[date] = set()
    for br_idx in (6, 4, 10, 0, 11):  # 午、辰、戌、子、亥
        probe_stem = STEMS[((day_stem_idx % 5) * 2 + br_idx) % 10]
        probe_hour_gz = probe_stem + BRANCHES[br_idx]
        for s in Solar.fromBaZi(y_gz, m_gz, d_gz, probe_hour_gz, 2, 1900):
            yr, mo, dy = s.getYear(), s.getMonth(), s.getDay()
            if 1900 <= yr <= 2100:
                cand = date(yr, mo, dy)
                if cand <= today_date:
                    seen_dates.add(cand)
    if not seen_dates:
        raise ValueError(
            "该三柱干支组合在 1900 年至今历法中无法匹配，"
            "请核对年/月/日柱是否符合五虎遁，或改用阳历生辰（如 20010319）。"
        )
    exact_matches = []
    for cand in sorted(seen_dates):
        snap = snapshot(datetime(cand.year, cand.month, cand.day, 12, 0, tzinfo=BEIJING))
        if (snap.year, snap.month, snap.day) == (y_gz, m_gz, d_gz):
            exact_matches.append(cand)
    chosen = max(exact_matches) if exact_matches else max(seen_dates)
    return chosen.isoformat(), "", True


def parse_profile(value: str, today=None, *, boundary: str = "midnight") -> Profile:
    text = value.strip()
    if not text:
        raise ValueError(_INVALID_PROFILE_MSG)
    if "农历" in text:
        raise ValueError(
            "生日不支持农历输入，请先换算为阳历日期（如 20010319）或直接输入四柱干支（如 庚午 辛巳 庚辰 辛巳 男）。"
        )

    today_date = today or now_beijing().date()
    tokens = _split_attached_gender(text.split())

    # Pre-extract explicit solar options and offline city/province names
    # so city names containing stem/branch characters (e.g. 辛集/酉阳) are never misread as pillars.
    location_name = ""
    city_lon: float | None = None
    city_tz: float | None = None
    explicit_lon: float | None = None
    explicit_tz: float | None = None
    true_solar_opt: bool | None = None
    remaining_tokens: list[str] = []

    for tok in tokens:
        opt = _parse_solar_option(tok)
        if opt is not None:
            kind, val = opt
            if kind == "lon":
                if explicit_lon is not None:
                    raise ValueError("请只指定一次经度。")
                explicit_lon = float(val)
            elif kind == "tz":
                if explicit_tz is not None:
                    raise ValueError("请只指定一次时区。")
                explicit_tz = float(val)
            elif kind == "true_solar":
                if true_solar_opt is not None:
                    raise ValueError("请只指定一次真太阳时开关。")
                true_solar_opt = bool(val)
            continue
        if (
            not _is_datetime_or_time_token(tok)
            and tok.lower() not in _MALE_TOKENS
            and tok.lower() not in _FEMALE_TOKENS
        ):
            loc = lookup_location(tok)
            if loc is not None:
                if location_name:
                    raise ValueError("请只指定一个出生地城市。")
                location_name, city_lon, city_tz = loc
                continue
        remaining_tokens.append(tok)

    pillar_parsed = _extract_pillar_tokens(remaining_tokens)
    if pillar_parsed is not None:
        pillar_list, gender = pillar_parsed
        pillars_tuple = tuple(pillar_list)
        birth_date, birth_time, unknown_hour = _resolve_bazi_to_solar(pillars_tuple, today_date)
        norm_value = " ".join([*pillar_list, *([gender] if gender else [])])
        return Profile(
            source="bazi",
            value=norm_value,
            day_pillar=pillar_list[2],
            birth_date=birth_date,
            birth_time=birth_time,
            gender=gender,
            unknown_hour=unknown_hour,
            pillars=pillars_tuple,
        )

    birth = None
    time_hm: tuple[int, int] | None = None
    gender = ""

    for tok in remaining_tokens:
        dt_pair = _parse_compact_datetime_token(tok)
        if dt_pair is not None:
            if birth is not None:
                raise ValueError("请只提供一个阳历出生日期。")
            if time_hm is not None:
                raise ValueError("请只提供一个出生时刻。")
            birth, time_hm = dt_pair
            continue

        d = _parse_date_token(tok)
        if d is not None:
            if birth is not None:
                raise ValueError("请只提供一个阳历出生日期。")
            birth = d
            continue

        low = tok.lower()
        if low in _MALE_TOKENS or low in _FEMALE_TOKENS:
            if gender:
                raise ValueError("请只指定一次性别（男/女）。")
            gender = "male" if low in _MALE_TOKENS else "female"
            continue

        tm = _parse_time_token(tok)
        if tm is not None:
            if time_hm is not None:
                raise ValueError("请只提供一个出生时刻。")
            time_hm = tm
            continue

        raise ValueError("无法识别的生辰参数「" + tok + "」。" + _INVALID_PROFILE_MSG)

    if birth is None:
        raise ValueError(_INVALID_PROFILE_MSG)
    if not 1900 <= birth.year <= 2100 or birth > today_date:
        raise ValueError("生日须在 1900 年至今天之间，不能填写未来日期。")

    unknown_hour = time_hm is None
    birth_time = f"{time_hm[0]:02d}:{time_hm[1]:02d}" if time_hm is not None else ""
    hh, mm = time_hm if time_hm is not None else (12, 0)

    has_place_or_lon = bool(location_name or explicit_lon is not None)
    effective_lon = explicit_lon if explicit_lon is not None else city_lon
    effective_tz = (
        explicit_tz if explicit_tz is not None else (city_tz if city_tz is not None else 8.0)
    )
    if true_solar_opt is not None:
        use_true_solar = true_solar_opt
    else:
        use_true_solar = has_place_or_lon

    if not unknown_hour and use_true_solar:
        ts = resolve_true_solar(
            birth.year,
            birth.month,
            birth.day,
            hh,
            mm,
            longitude=120.0 if effective_lon is None else effective_lon,
            timezone_offset=effective_tz,
            apply_correction=True,
        )
        sdt = ts["solar_dt"]
        pillar = snapshot(
            datetime(sdt.year, sdt.month, sdt.day, sdt.hour, sdt.minute, tzinfo=BEIJING),
            boundary=boundary,
        ).day
    else:
        pillar = snapshot(
            datetime(birth.year, birth.month, birth.day, hh, mm, tzinfo=BEIJING),
            boundary=boundary,
        ).day

    norm_parts = [birth.isoformat()]
    if birth_time:
        norm_parts.append(birth_time)
    if gender:
        norm_parts.append(gender)
    if location_name:
        norm_parts.append(location_name)
    if explicit_lon is not None:
        norm_parts.append(f"经度={explicit_lon:g}")
    if explicit_tz is not None:
        norm_parts.append(f"时区={explicit_tz:g}")
    if true_solar_opt is True and not has_place_or_lon:
        norm_parts.append("真太阳时=开")
    elif true_solar_opt is False and has_place_or_lon:
        norm_parts.append("真太阳时=关")
    norm_value = " ".join(norm_parts)

    return Profile(
        source="birthday",
        value=norm_value,
        day_pillar=pillar,
        birth_date=birth.isoformat(),
        birth_time=birth_time,
        gender=gender,
        unknown_hour=unknown_hour,
        location=location_name,
        longitude=effective_lon,
        timezone=effective_tz,
        true_solar=use_true_solar,
    )
