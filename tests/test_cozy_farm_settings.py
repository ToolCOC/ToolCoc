import importlib
from pathlib import Path

import pytest


def test_uid_list_accepts_commas_across_lines_and_preserves_order() -> None:
    cozy_farm = importlib.import_module("gametool.cozy_farm")

    assert cozy_farm.parse_uids("33212285,\n30623618, 12200354") == (
        "33212285",
        "30623618",
        "12200354",
    )


@pytest.mark.parametrize("text", ["", "33212285,", "33212285\n30623618", "12abc", "１２３"])
def test_uid_list_rejects_missing_or_nonnumeric_entries(text: str) -> None:
    cozy_farm = importlib.import_module("gametool.cozy_farm")

    with pytest.raises(ValueError, match="UID"):
        cozy_farm.parse_uids(text)


def test_uid_list_defaults_and_round_trips_separate_settings(tmp_path: Path) -> None:
    cozy_farm = importlib.import_module("gametool.cozy_farm")
    path = tmp_path / "cozy_farm/settings.json"

    assert cozy_farm.load_uids(path) == ("33212285", "30623618", "12200354")
    cozy_farm.save_uids(path, ("12200354", "33212285"))

    assert cozy_farm.load_uids(path) == ("12200354", "33212285")


def test_growth_threshold_defaults_saves_and_preserves_uids(tmp_path: Path) -> None:
    cozy_farm = importlib.import_module("gametool.cozy_farm")
    path = tmp_path / "cozy_farm/settings.json"

    assert cozy_farm.load_growth_threshold(path) == 220
    cozy_farm.save_cozy_settings(path, ("12200354", "33212285"), 300)

    assert cozy_farm.load_uids(path) == ("12200354", "33212285")
    assert cozy_farm.load_growth_threshold(path) == 300


@pytest.mark.parametrize("text", ["", "-1", "22.5", "abc", "２２０"])
def test_growth_threshold_rejects_nonnegative_whole_number_errors(text: str) -> None:
    cozy_farm = importlib.import_module("gametool.cozy_farm")

    with pytest.raises(ValueError, match="Ngưỡng"):
        cozy_farm.parse_growth_threshold(text)


def test_utc_schedule_defaults_disabled_and_preserves_existing_settings(tmp_path: Path) -> None:
    cozy_farm = importlib.import_module("gametool.cozy_farm")
    path = tmp_path / "cozy_farm/settings.json"

    assert cozy_farm.load_utc_schedule(path) == (False, ("00:00", "07:00"))
    cozy_farm.save_cozy_settings(path, ("33212285",), 220, True, ("00:00", "07:00"))
    assert cozy_farm.load_utc_schedule(path) == (True, ("00:00", "07:00"))

    cozy_farm.save_uids(path, ("30623618",))
    assert cozy_farm.load_utc_schedule(path) == (True, ("00:00", "07:00"))
    assert cozy_farm.load_growth_threshold(path) == 220

    path.write_text('{"uids": ["12200354"], "min_growth_percent": 300}', encoding="utf-8")
    assert cozy_farm.load_utc_schedule(path) == (False, ("00:00", "07:00"))


def test_utc_schedule_parses_distinct_comma_separated_times() -> None:
    cozy_farm = importlib.import_module("gametool.cozy_farm")

    assert cozy_farm.parse_utc_times("00:00,\n07:00, 23:59") == (
        "00:00",
        "07:00",
        "23:59",
    )


@pytest.mark.parametrize("text", ["", "7:00", "24:00", "07:60", "00:00,", "00:00,00:00"])
def test_utc_schedule_rejects_invalid_or_duplicate_slots(text: str) -> None:
    cozy_farm = importlib.import_module("gametool.cozy_farm")

    with pytest.raises(ValueError, match="UTC"):
        cozy_farm.parse_utc_times(text)


def test_last_utc_slot_persists_for_restart_suppression(tmp_path: Path) -> None:
    cozy_farm = importlib.import_module("gametool.cozy_farm")
    path = tmp_path / "cozy_farm/schedule_state.json"

    assert cozy_farm.load_last_utc_slot(path) is None
    cozy_farm.save_last_utc_slot(path, "2026-11-20T07:00Z")
    assert cozy_farm.load_last_utc_slot(path) == "2026-11-20T07:00Z"


def test_utc_slot_claim_is_atomic_and_remembers_earlier_slot(tmp_path: Path) -> None:
    cozy_farm = importlib.import_module("gametool.cozy_farm")
    path = tmp_path / "cozy_farm/schedule_state.json"

    assert cozy_farm.claim_utc_slot(path, "2026-11-20T00:00Z") is True
    assert cozy_farm.claim_utc_slot(path, "2026-11-20T00:00Z") is False
    assert cozy_farm.claim_utc_slot(path, "2026-11-20T07:00Z") is True
    assert cozy_farm.claim_utc_slot(path, "2026-11-20T00:00Z") is False
    assert cozy_farm.load_last_utc_slot(path) == "2026-11-20T07:00Z"
