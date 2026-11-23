from __future__ import annotations

import json
import os
import re
from pathlib import Path

UTC_TIME_PATTERN = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
UTC_SLOT_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\dZ$")


def parse_uids(text: str) -> tuple[str, ...]:
    uids = tuple(part.strip() for part in text.split(","))
    if any(not uid or not uid.isascii() or not uid.isdigit() or len(uid) > 32 for uid in uids):
        raise ValueError("UID phải gồm 1–32 chữ số và cách nhau bằng dấu phẩy")
    return uids


def load_uids(path: Path) -> tuple[str, ...]:
    try:
        values = json.loads(path.read_text(encoding="utf-8"))["uids"]
        if not isinstance(values, list) or any(not isinstance(uid, str) for uid in values):
            raise ValueError("Invalid UID settings")
        return parse_uids(",".join(values))
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return ("33212285", "30623618", "12200354")


def parse_growth_threshold(text: str) -> int:
    value = text.strip()
    if not value or not value.isascii() or not value.isdigit():
        raise ValueError("Ngưỡng tăng trưởng phải là số nguyên không âm")
    return int(value)


def load_growth_threshold(path: Path) -> int:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))["min_growth_percent"]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("Invalid growth threshold")
        return int(value)
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return 220


def parse_utc_times(text: str) -> tuple[str, ...]:
    values = tuple(part.strip() for part in text.split(","))
    if not values or any(UTC_TIME_PATTERN.fullmatch(value) is None for value in values):
        raise ValueError("Giờ chạy UTC phải có dạng HH:MM, cách nhau bằng dấu phẩy")
    if len(values) != len(set(values)):
        raise ValueError("Giờ chạy UTC không được trùng")
    return values


def load_utc_schedule(path: Path) -> tuple[bool, tuple[str, ...]]:
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
        enabled = settings.get("schedule_enabled", False)
        times = settings.get("schedule_times_utc", ["00:00", "07:00"])
        if not isinstance(enabled, bool) or not isinstance(times, list):
            raise TypeError("Invalid UTC schedule")
        if any(not isinstance(value, str) for value in times):
            raise ValueError("Invalid UTC schedule times")
        return enabled, parse_utc_times(",".join(times))
    except (OSError, ValueError, TypeError, AttributeError, json.JSONDecodeError):
        return False, ("00:00", "07:00")


def save_cozy_settings(
    path: Path,
    uids: tuple[str, ...],
    min_growth_percent: int,
    schedule_enabled: bool = False,
    schedule_times_utc: tuple[str, ...] = ("00:00", "07:00"),
) -> None:
    parse_uids(",".join(uids))
    if isinstance(min_growth_percent, bool) or min_growth_percent < 0:
        raise ValueError("Ngưỡng tăng trưởng phải là số nguyên không âm")
    if not isinstance(schedule_enabled, bool):
        raise TypeError("Trạng thái lịch UTC không hợp lệ")
    parse_utc_times(",".join(schedule_times_utc))
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(
            {
                "uids": uids,
                "min_growth_percent": min_growth_percent,
                "schedule_enabled": schedule_enabled,
                "schedule_times_utc": schedule_times_utc,
            }
        ),
        encoding="utf-8",
    )
    temporary.replace(path)


def save_uids(path: Path, uids: tuple[str, ...]) -> None:
    enabled, times = load_utc_schedule(path)
    save_cozy_settings(path, uids, load_growth_threshold(path), enabled, times)


def load_last_utc_slot(path: Path) -> str | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))["last_slot"]
        return value if isinstance(value, str) and UTC_SLOT_PATTERN.fullmatch(value) else None
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None


def save_last_utc_slot(path: Path, slot: str) -> None:
    if UTC_SLOT_PATTERN.fullmatch(slot) is None:
        raise ValueError("Mốc lịch UTC không hợp lệ")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"last_slot": slot}), encoding="utf-8")
    temporary.replace(path)


def claim_utc_slot(path: Path, slot: str) -> bool:
    if UTC_SLOT_PATTERN.fullmatch(slot) is None:
        raise ValueError("Mốc lịch UTC không hợp lệ")
    directory = path.with_suffix(".slots")
    directory.mkdir(parents=True, exist_ok=True)
    marker = directory / slot.replace(":", "-")
    try:
        descriptor = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        output.write(slot)
    save_last_utc_slot(path, slot)
    return True
