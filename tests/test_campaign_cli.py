import json
from pathlib import Path

import pytest


def test_legacy_campaign_commands_are_not_exposed():
    from gametool.cli import _parser

    for command in ("campaign-recall", "campaign-arrange"):
        with pytest.raises(SystemExit):
            _parser().parse_args([command])


def test_campaign_avd_entrypoint_runs_direct_worker_until_battle(tmp_path, monkeypatch, capsys):
    from gametool import campaign_cli

    calls = []

    def worker(self, *, device, output):
        calls.append((device, output))
        self.messages.put({"event": "campaign_deploy", "deployed": ("Cheerspring",)})
        self.messages.put({"event": "campaign_battle", "started": True})
        self.campaign_control.stop_event.wait(1)

    monkeypatch.setattr(campaign_cli, "find_adb", lambda: Path("/tmp/adb"))
    monkeypatch.setattr(campaign_cli.GameToolWindow, "run_campaign_worker", worker)

    result = campaign_cli.main(["emulator-5554", "--output", str(tmp_path), "--timeout", "2"])

    assert result == 0
    assert calls == [((Path("/tmp/adb"), "emulator-5554", "AVD"), tmp_path)]
    events = [json.loads(line)["event"] for line in capsys.readouterr().out.splitlines()]
    assert events == ["campaign_deploy", "campaign_battle"]


def test_campaign_avd_entrypoint_reports_worker_error(tmp_path, monkeypatch, capsys):
    from gametool import campaign_cli

    def worker(self, *, device, output):
        self.messages.put({"event": "error", "reason": "Sonarbat T3 unavailable"})

    monkeypatch.setattr(campaign_cli, "find_adb", lambda: Path("/tmp/adb"))
    monkeypatch.setattr(campaign_cli.GameToolWindow, "run_campaign_worker", worker)

    result = campaign_cli.main(["emulator-5554", "--output", str(tmp_path), "--timeout", "2"])

    assert result == 1
    assert "Sonarbat T3 unavailable" in capsys.readouterr().out
