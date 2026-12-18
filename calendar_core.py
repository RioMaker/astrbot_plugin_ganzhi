"""Deterministic calendar boundary; all civil instants are converted to UTC+8."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone

from lunar_python import Solar

BEIJING = timezone(timedelta(hours=8), "北京时间")
STEMS = "甲乙丙丁戊己庚辛壬癸"
BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
CYCLE = tuple(STEMS[i % 10] + BRANCHES[i % 12] for i in range(60))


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
    if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", token):
        try:
            return datetime.strptime(token, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError("阳历生日无效，请检查年月日，例如 2001-03-19。") from exc
    return None


def parse_profile(value: str, today=None) -> Profile:
    text = value.strip()
    if not text:
        raise ValueError(
            "请输入阳历生日 YYYYMMDD [HH:MM] [男/女]（如 19900515 10:30 男），"
            "或六十甲子日柱（如 辛巳），也可只填日主（如 辛）。"
        )
    if text in STEMS and len(text) == 1:
        return Profile("stem", text, text)
    if text in CYCLE:
        return Profile("pillar", text, text)
    if "农历" in text:
        raise ValueError("生日不支持农历输入，请先换算为阳历日期（如 20010319）。")

    tokens = text.split()
    birth = None
    time_hm: tuple[int, int] | None = None
    gender = ""

    for tok in tokens:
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

        raise ValueError(
            "无法识别的生辰参数「"
            + tok
            + "」。请输入阳历生日 YYYYMMDD [HH:MM] [男/女]（如 19900515 10:30 男），"
            "或六十甲子日柱（如 辛巳），也可只填日主（如 辛）。"
        )

    if birth is None:
        raise ValueError(
            "请输入阳历生日 YYYYMMDD [HH:MM] [男/女]（如 20010319），或六十甲子日柱（如 辛巳），"
            "也可只填日主（如 辛）。生日不支持农历输入。"
        )
    if not 1900 <= birth.year <= 2100 or birth > (today or now_beijing().date()):
        raise ValueError("生日须在 1900 年至今天之间，不能填写未来日期。")

    unknown_hour = time_hm is None
    birth_time = f"{time_hm[0]:02d}:{time_hm[1]:02d}" if time_hm is not None else ""
    hh, mm = time_hm if time_hm is not None else (12, 0)
    pillar = snapshot(datetime(birth.year, birth.month, birth.day, hh, mm, tzinfo=BEIJING)).day

    norm_parts = [birth.isoformat()]
    if birth_time:
        norm_parts.append(birth_time)
    if gender:
        norm_parts.append(gender)
    norm_value = " ".join(norm_parts)

    return Profile(
        source="birthday",
        value=norm_value,
        day_pillar=pillar,
        birth_date=birth.isoformat(),
        birth_time=birth_time,
        gender=gender,
        unknown_hour=unknown_hour,
    )
