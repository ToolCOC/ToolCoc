import json
from pathlib import Path

from gametool.cli import main


def test_cli_runs_cozy_farm_defaults_through_uid_search(tmp_path: Path, monkeypatch) -> None:
    fixtures = Path(__file__).parent / "fixtures"
    home = (fixtures / "cozy_farm_avd_home.png").read_bytes()
    support_list = (fixtures / "cozy_farm_avd_step2.png").read_bytes()
    search_dialog = (fixtures / "cozy_farm_avd_step3.png").read_bytes()
    devices = []

    class FakeAdb:
        def __init__(self, executable, serial):
            self.taps = []
            self.replacements = []
            devices.append(self)

        def device_state(self):
            return "device"

        def display_density(self):
            return 480

        def screencap(self):
            if len(self.taps) == 0:
                return home
            if len(self.taps) == 1:
                return support_list
            return search_dialog

        def tap(self, x, y):
            self.taps.append((x, y))

        def replace_text(self, x, y, value):
            self.replacements.append((x, y, value))

        def zoom_out(self):
            pass

    monkeypatch.setattr("gametool.cli.AdbClient", FakeAdb)
    monkeypatch.setattr("gametool.cli.data_root", lambda: tmp_path, raising=False)
    output = tmp_path / "run"

    result = main(
        [
            "run",
            "--config",
            str(Path(__file__).resolve().parents[1] / "config/cozy_farm.yaml"),
            "--assets",
            str(Path(__file__).resolve().parents[1] / "assets"),
            "--serial",
            "emulator-5554",
            "--output",
            str(output),
            "--max-frames",
            "250",
        ]
    )

    assert result == 0
    assert len(devices[0].taps) == 3
    assert devices[0].replacements[0][2] == "33212285"
    events = [json.loads(line) for line in (output / "events.jsonl").read_text().splitlines()]
    assert [event["screen"] for event in events if event["event"] == "click"] == [
        "init",
        "support_search",
        "uid_entry",
        "uid_search",
    ]


def test_cli_records_error_and_last_frame_when_adb_capture_fails(
    tmp_path: Path, monkeypatch
) -> None:
    home = (Path(__file__).parent / "fixtures/cozy_farm_avd_home.png").read_bytes()

    class FakeAdb:
        def __init__(self, executable, serial):
            self.captures = 0

        def device_state(self):
            return "device"

        def display_density(self):
            return 480

        def screencap(self):
            self.captures += 1
            if self.captures == 2:
                raise RuntimeError("ADB capture failed")
            return home

        def tap(self, x, y):
            pass

        def zoom_out(self):
            pass

    monkeypatch.setattr("gametool.cli.AdbClient", FakeAdb)
    monkeypatch.setattr("gametool.cli.data_root", lambda: tmp_path, raising=False)
    output = tmp_path / "run"

    result = main(
        [
            "run",
            "--config",
            str(Path(__file__).resolve().parents[1] / "config/cozy_farm.yaml"),
            "--assets",
            str(Path(__file__).resolve().parents[1] / "assets"),
            "--serial",
            "emulator-5554",
            "--output",
            str(output),
        ]
    )

    assert result == 1
    events = [json.loads(line) for line in (output / "errors.jsonl").read_text().splitlines()]
    assert events[-1]["event"] == "error"
    assert events[-1]["reason"] == "ADB capture failed"
    assert Path(events[-1]["frame"]).exists()
    regular = [json.loads(line) for line in (output / "events.jsonl").read_text().splitlines()]
    assert all(event["event"] != "error" for event in regular)


def test_cli_rejects_wrong_density_before_tapping_avd(tmp_path: Path, monkeypatch) -> None:
    home = (Path(__file__).parent / "fixtures/cozy_farm_avd_home.png").read_bytes()

    class FakeAdb:
        def __init__(self, executable, serial):
            pass

        def device_state(self):
            return "device"

        def display_density(self):
            return 320

        def screencap(self):
            return home

        def tap(self, x, y):
            raise AssertionError("wrong-density AVD received a tap")

        def zoom_out(self):
            pass

    monkeypatch.setattr("gametool.cli.AdbClient", FakeAdb)
    monkeypatch.setattr("gametool.cli.data_root", lambda: tmp_path)
    output = tmp_path / "run"

    result = main(
        [
            "run",
            "--config",
            str(Path(__file__).resolve().parents[1] / "config/cozy_farm.yaml"),
            "--assets",
            str(Path(__file__).resolve().parents[1] / "assets"),
            "--serial",
            "emulator-5554",
            "--output",
            str(output),
        ]
    )

    assert result == 1
    events = [json.loads(line) for line in (output / "errors.jsonl").read_text().splitlines()]
    assert "480 DPI" in events[-1]["reason"]
    assert Path(events[-1]["frame"]).exists()


def test_cli_diagnoses_cozy_farm_avd_capture_without_uid_argument(capsys) -> None:
    root = Path(__file__).resolve().parents[1]

    result = main(
        [
            "diagnose",
            "--config",
            str(root / "config/cozy_farm.yaml"),
            "--assets",
            str(root / "assets"),
            "--image",
            str(root / "tests/fixtures/cozy_farm_avd_home.png"),
        ]
    )

    assert result == 0
    report = json.loads(capsys.readouterr().out)
    assert report["screens"]["init"]["found"] is True
