"""Local data model and persistence for 期末周打卡.

The JSON file is the source of truth. HTML files are derived, shareable views.
No third-party dependencies are used.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any

PROGRAM_DIR = Path(__file__).resolve().parent
ROOT_DIR = PROGRAM_DIR.parent
HTML_DIR = ROOT_DIR / "HTML记录"
DATA_DIR = PROGRAM_DIR / "data"
DATA_FILE = DATA_DIR / "records.json"
BACKUP_FILE = DATA_DIR / "records.backup.json"

MAX_PERIOD_DAYS = 90
MAX_NAME_LENGTH = 40
MAX_DESCRIPTION_LENGTH = 1000
MAX_MARKER_LENGTH = 40
_BULLET_RE = re.compile(r"^[-*•·]\s*")

# Display order used by both the picker and the shareable HTML legend.
COLORS: dict[str, dict[str, str]] = {
    "green": {
        "name": "森林绿",
        "emotion": "轻松",
        "emoji": "🐱",
        "bg": "#b9e4c9",
        "ink": "#173b26",
    },
    "purple": {
        "name": "藤紫",
        "emotion": "高光时刻",
        "emoji": "🎇",
        "bg": "#dcc7f3",
        "ink": "#3b2557",
    },
    "blue": {
        "name": "星空蓝",
        "emotion": "平静",
        "emoji": "🌌",
        "bg": "#bfdaf3",
        "ink": "#17344f",
    },
    "orange": {
        "name": "泥土黄",
        "emotion": "低电量",
        "emoji": "🪫",
        "bg": "#f4d0a2",
        "ink": "#4b2d0a",
    },
    "red": {
        "name": "过载红",
        "emotion": "焦躁",
        "emoji": "🔥",
        "bg": "#f1b9b9",
        "ink": "#4b1919",
    },
}

COLOR_ORDER = ("purple", "green", "blue", "orange", "red")
DEFAULT_COLOR = "green"

_WINDOWS_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_INVALID_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class DataError(Exception):
    """Raised when local data cannot be read, validated, or written."""


def empty_data() -> dict[str, Any]:
    return {"version": 1, "last_period_id": None, "periods": []}


def parse_iso_date(text: str, label: str = "日期") -> date:
    """Parse a strict YYYY-MM-DD date, raising a friendly Chinese error."""
    text = (text or "").strip()
    if not _ISO_DATE_RE.fullmatch(text):
        raise ValueError(f"{label}格式应为 YYYY-MM-DD")
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{label}不是有效日期") from exc
    if parsed.isoformat() != text:
        raise ValueError(f"{label}格式应为 YYYY-MM-DD")
    return parsed


def validate_period_fields(
    name: str, start_text: str, end_text: str, exam_text: str
) -> tuple[str, date, date, date]:
    name = (name or "").strip()
    if not name:
        raise ValueError("请填写记录周期名称")
    if len(name) > MAX_NAME_LENGTH:
        raise ValueError(f"记录周期名称不能超过 {MAX_NAME_LENGTH} 个字符")

    start = parse_iso_date(start_text, "起始日期")
    end = parse_iso_date(end_text, "结束日期")
    exam = parse_iso_date(exam_text, "考试日期")

    if end < start:
        raise ValueError("结束日期不能早于起始日期")
    total_days = (end - start).days + 1
    if total_days > MAX_PERIOD_DAYS:
        raise ValueError(f"记录周期最长 {MAX_PERIOD_DAYS} 天，当前为 {total_days} 天")
    if not (start <= exam <= end):
        raise ValueError("考试日期需要在记录周期范围内")
    return name, start, end, exam


def parse_marker_text(text: str, start_text: str, end_text: str) -> dict[str, str]:
    """Parse optional per-date labels such as ``2027-01-03 星图基础``.

    One marker per date. Leading list bullets (``-``, ``*``, ``•``) and blank
    lines are ignored so the user can paste a simple list.
    """
    start = parse_iso_date(start_text, "周期起始日期")
    end = parse_iso_date(end_text, "周期结束日期")
    markers: dict[str, str] = {}

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        line = _BULLET_RE.sub("", line).strip()
        if not line:
            continue

        parts = line.split(None, 1)
        if len(parts) != 2 or not parts[1].strip():
            raise ValueError(f"标记行格式应为：YYYY-MM-DD 文字（{raw_line.strip()}）")
        day = parse_iso_date(parts[0], "标记日期")
        if not (start <= day <= end):
            raise ValueError(f"标记日期需要在记录周期内：{day.isoformat()}")
        label = parts[1].strip()
        if len(label) > MAX_MARKER_LENGTH:
            raise ValueError(f"标记文字不能超过 {MAX_MARKER_LENGTH} 个字符")
        key = day.isoformat()
        if key in markers:
            raise ValueError(f"同一天只能添加一个标记：{key}")
        markers[key] = label
    return markers


def _normalize_markers(
    raw: Any, start: date, end: date, period_name: str
) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise DataError(f"记录周期“{period_name}”的日期标记格式不正确")

    markers: dict[str, str] = {}
    for date_key, label in raw.items():
        if not isinstance(date_key, str) or not isinstance(label, str):
            raise DataError(f"记录周期“{period_name}”中存在无效日期标记")
        try:
            day = parse_iso_date(date_key)
        except ValueError as exc:
            raise DataError(
                f"记录周期“{period_name}”中存在无效标记日期 {date_key}"
            ) from exc
        if not (start <= day <= end):
            raise DataError(
                f"记录周期“{period_name}”中的标记日期 {date_key} 超出了周期范围"
            )
        label = label.strip()
        if not label:
            raise DataError(f"记录周期“{period_name}”中 {date_key} 的标记文字为空")
        if len(label) > MAX_MARKER_LENGTH:
            raise DataError(f"记录周期“{period_name}”中 {date_key} 的标记文字过长")
        markers[day.isoformat()] = label
    return markers


def validate_record_date(period: dict[str, Any], text: str) -> date:
    day = parse_iso_date(text)
    start = parse_iso_date(period["start"], "周期起始日期")
    end = parse_iso_date(period["end"], "周期结束日期")
    if not (start <= day <= end):
        raise ValueError(f"日期需要在记录周期内（{period['start']} 至 {period['end']}）")
    return day


def validate_time(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError("学习时长需在 0～10 小时之间")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("学习时长需在 0～10 小时之间") from exc
    if not math.isfinite(number) or number < 0 or number > 10:
        raise ValueError("学习时长需在 0～10 小时之间")
    return round(number, 1)


def format_hours(value: float) -> str:
    """Show 6.0 as '6' and 6.5 as '6.5' in the calendar."""
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.1f}".rstrip("0").rstrip(".")


def sanitize_filename(name: str) -> str:
    stem = _INVALID_FILENAME_RE.sub("_", name).strip().rstrip(". ")
    if not stem:
        stem = "期末记录"
    if stem.upper() in _WINDOWS_RESERVED:
        stem = f"_{stem}"
    # Leave room for a collision suffix and the .html extension.
    if len(stem) > 70:
        stem = stem[:70].rstrip(". ")
    return f"{stem}.html"


def _unique_html_name(name: str, periods: list[dict[str, Any]]) -> str:
    candidate = sanitize_filename(name)
    taken = {
        str(period.get("html_file", "")).casefold()
        for period in periods
        if period.get("html_file")
    }
    if HTML_DIR.exists():
        try:
            taken.update(path.name.casefold() for path in HTML_DIR.glob("*.html"))
        except OSError:
            pass
    if candidate.casefold() not in taken:
        return candidate

    stem = candidate[:-5]
    index = 2
    while True:
        suffix = f" ({index}).html"
        trimmed = stem[: max(1, 70 - len(suffix) + 5)]
        candidate = f"{trimmed}{suffix}"
        if candidate.casefold() not in taken:
            return candidate
        index += 1


def next_period_name(data: dict[str, Any]) -> str:
    names = {str(p.get("name", "")).casefold() for p in data["periods"]}
    index = 1
    while f"期末记录{index}".casefold() in names:
        index += 1
    return f"期末记录{index}"


def create_period(
    data: dict[str, Any],
    name: str,
    start_text: str,
    end_text: str,
    exam_text: str,
    marker_text: str = "",
) -> dict[str, Any]:
    name, start, end, exam = validate_period_fields(
        name, start_text, end_text, exam_text
    )
    if any(str(p.get("name", "")).casefold() == name.casefold() for p in data["periods"]):
        raise ValueError("已存在同名记录周期，请换一个名称")

    period = {
        "id": uuid.uuid4().hex,
        "name": name,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "exam": exam.isoformat(),
        "html_file": _unique_html_name(name, data["periods"]),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "markers": parse_marker_text(marker_text, start.isoformat(), end.isoformat()),
        "records": {},
    }
    data["periods"].append(period)
    data["last_period_id"] = period["id"]
    return period


def find_period(data: dict[str, Any], period_id: str | None) -> dict[str, Any] | None:
    if not period_id:
        return None
    for period in data["periods"]:
        if period.get("id") == period_id:
            return period
    return None


def upsert_record(
    period: dict[str, Any],
    day_text: str,
    time_value: Any,
    color: str,
    description: str,
) -> dict[str, Any]:
    day = validate_record_date(period, day_text)
    hours = validate_time(time_value)
    if color not in COLORS:
        raise ValueError("情绪颜色无效")
    description = (description or "").strip()
    if len(description) > MAX_DESCRIPTION_LENGTH:
        raise ValueError(f"文字描述不能超过 {MAX_DESCRIPTION_LENGTH} 个字符")

    record = {"time": hours, "color": color, "description": description}
    period["records"][day.isoformat()] = record
    return record


def _normalize_record(raw: Any, period_name: str, date_key: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise DataError(f"记录周期“{period_name}”中 {date_key} 的记录格式不正确")
    color = raw.get("color", DEFAULT_COLOR)
    if color not in COLORS:
        raise DataError(f"记录周期“{period_name}”中 {date_key} 的情绪颜色无效")
    try:
        hours = validate_time(raw.get("time"))
    except ValueError as exc:
        raise DataError(
            f"记录周期“{period_name}”中 {date_key} 的学习时长无效"
        ) from exc
    description = raw.get("description", "")
    if not isinstance(description, str):
        raise DataError(f"记录周期“{period_name}”中 {date_key} 的文字描述格式不正确")
    description = description.strip()
    if len(description) > MAX_DESCRIPTION_LENGTH:
        raise DataError(f"记录周期“{period_name}”中 {date_key} 的文字描述过长")
    return {"time": hours, "color": color, "description": description}


def normalize_data(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise DataError("数据文件格式不正确")
    periods_raw = raw.get("periods")
    if not isinstance(periods_raw, list):
        raise DataError("数据文件缺少记录周期列表")

    periods: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_names: set[str] = set()

    for index, item in enumerate(periods_raw, start=1):
        if not isinstance(item, dict):
            raise DataError(f"第 {index} 个记录周期格式不正确")
        name = item.get("name")
        start_text = item.get("start")
        end_text = item.get("end")
        exam_text = item.get("exam")
        if not isinstance(name, str) or not isinstance(start_text, str):
            raise DataError(f"第 {index} 个记录周期缺少名称或日期")
        if not isinstance(end_text, str) or not isinstance(exam_text, str):
            raise DataError(f"第 {index} 个记录周期缺少日期")
        try:
            name, start, end, exam = validate_period_fields(
                name, start_text, end_text, exam_text
            )
        except ValueError as exc:
            raise DataError(f"第 {index} 个记录周期：{exc}") from exc

        period_id = item.get("id")
        if not isinstance(period_id, str) or not period_id:
            period_id = uuid.uuid4().hex
        if period_id in seen_ids:
            raise DataError("数据文件中存在重复的记录周期编号")
        seen_ids.add(period_id)
        if name.casefold() in seen_names:
            raise DataError(f"数据文件中存在同名记录周期“{name}”")
        seen_names.add(name.casefold())

        records_raw = item.get("records", {})
        if not isinstance(records_raw, dict):
            raise DataError(f"记录周期“{name}”的每日记录格式不正确")
        records: dict[str, dict[str, Any]] = {}
        for date_key, record_raw in records_raw.items():
            if not isinstance(date_key, str):
                raise DataError(f"记录周期“{name}”中存在无效日期")
            try:
                day = parse_iso_date(date_key)
            except ValueError as exc:
                raise DataError(f"记录周期“{name}”中存在无效日期 {date_key}") from exc
            if not (start <= day <= end):
                raise DataError(f"记录周期“{name}”中的 {date_key} 超出了周期范围")
            records[day.isoformat()] = _normalize_record(
                record_raw, name, date_key
            )

        markers = _normalize_markers(item.get("markers", {}), start, end, name)

        html_file = item.get("html_file")
        if not isinstance(html_file, str) or not html_file:
            html_file = _unique_html_name(name, periods)
        elif Path(html_file).name != html_file or not html_file.casefold().endswith(
            ".html"
        ):
            html_file = _unique_html_name(name, periods)

        periods.append(
            {
                "id": period_id,
                "name": name,
                "start": start.isoformat(),
                "end": end.isoformat(),
                "exam": exam.isoformat(),
                "html_file": html_file,
                "created_at": item.get("created_at")
                if isinstance(item.get("created_at"), str)
                else "",
                "markers": markers,
                "records": records,
            }
        )

    last_period_id = raw.get("last_period_id")
    if not isinstance(last_period_id, str) or not any(
        p["id"] == last_period_id for p in periods
    ):
        last_period_id = periods[-1]["id"] if periods else None

    # Guarantee unique HTML filenames even if an old data file has collisions.
    used_html: set[str] = set()
    for period in periods:
        if period["html_file"].casefold() in used_html:
            period["html_file"] = _unique_html_name(period["name"], periods)
        used_html.add(period["html_file"].casefold())

    return {
        "version": 1,
        "last_period_id": last_period_id,
        "periods": periods,
    }


def _quarantine_corrupt_file() -> Path:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = DATA_DIR / f"records.corrupt-{timestamp}.json"
    try:
        shutil.copy2(DATA_FILE, target)
    except OSError:
        pass
    return target


def load_data() -> tuple[dict[str, Any], str | None]:
    """Load and validate local data.

    Returns (data, warning). If the main file is unreadable but a valid backup
    exists, the backup is used and a warning is returned.
    """
    if not DATA_FILE.exists():
        return empty_data(), None

    raw: Any = None
    main_error: Exception | None = None
    try:
        with DATA_FILE.open("r", encoding="utf-8") as handle:
            raw = json.load(handle)
        return normalize_data(raw), None
    except (OSError, ValueError, DataError) as exc:
        main_error = exc

    _quarantine_corrupt_file()

    if BACKUP_FILE.exists():
        try:
            with BACKUP_FILE.open("r", encoding="utf-8") as handle:
                backup_raw = json.load(handle)
            data = normalize_data(backup_raw)
            return (
                data,
                "主数据文件无法读取，已从上次备份恢复。损坏文件已另存备查。",
            )
        except (OSError, ValueError, DataError) as backup_error:
            raise DataError(
                "主数据文件和备份均无法读取。\n"
                f"主文件：{DATA_FILE}\n备份：{BACKUP_FILE}\n"
                f"主文件错误：{main_error}\n备份错误：{backup_error}"
            ) from backup_error

    raise DataError(
        f"数据文件无法读取：{DATA_FILE}\n{main_error}\n"
        "为避免覆盖数据，程序不会自动重写该文件。"
    ) from main_error


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temp_path = DATA_DIR / f".records-{os.getpid()}.tmp"
    try:
        with temp_path.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    finally:
        try:
            if temp_path.exists():
                temp_path.unlink()
        except OSError:
            pass


def save_data(data: dict[str, Any]) -> None:
    """Validate and atomically write the JSON source of truth.

    The previous valid file is kept as records.backup.json.
    """
    normalized = normalize_data(data)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    if DATA_FILE.exists():
        try:
            with DATA_FILE.open("r", encoding="utf-8") as handle:
                normalize_data(json.load(handle))
            shutil.copy2(DATA_FILE, BACKUP_FILE)
        except (OSError, ValueError, DataError):
            # Never replace a good backup with an unreadable/invalid main file.
            pass

    try:
        _write_json_atomic(DATA_FILE, normalized)
    except OSError as exc:
        raise DataError(f"无法写入数据文件：{DATA_FILE}\n{exc}") from exc

    try:
        if not BACKUP_FILE.exists():
            shutil.copy2(DATA_FILE, BACKUP_FILE)
    except OSError:
        # The backup is a convenience; the successfully written main file is
        # still the source of truth.
        pass


def iter_months(start: date, end: date):
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        yield year, month
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1


def days_in_month(year: int, month: int) -> int:
    if month == 12:
        following = date(year + 1, 1, 1)
    else:
        following = date(year, month + 1, 1)
    return (following - date(year, month, 1)).days
