from __future__ import annotations

from pathlib import Path
from typing import Any

from gametool import observability
from gametool.desktop.session import write_log_event


class FakePosthog:
    def __init__(self) -> None:
        self.captured: list[tuple[Exception, dict[str, Any]]] = []
        self.usage: list[tuple[str, dict[str, Any]]] = []

    def capture(self, event: str, **kwargs: Any) -> None:
        self.usage.append((event, kwargs))

    def capture_exception(self, exception: Exception, **kwargs: Any) -> None:
        self.captured.append((exception, kwargs))

    def shutdown(self) -> None:
        pass


def test_error_report_contains_local_logs_and_trace(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    client = FakePosthog()
    monkeypatch.setattr(observability, "_client_from_environment", lambda _: client)
    monkeypatch.setattr("gametool.desktop.session.data_root", lambda: tmp_path)
    output = tmp_path / "fishing" / "output"
    output.mkdir(parents=True)
    (output / "events.jsonl").write_text(
        'before error\npassword=private\n{"token":"hidden"}\n', encoding="utf-8"
    )
    trace = output / "traces" / "one"
    trace.mkdir(parents=True)
    (trace / "trace.json").write_text('{"frame": 12}', encoding="utf-8")
    error = RuntimeError("capture failed")

    write_log_event(
        output,
        {"event": "error", "reason": str(error), "trace": str(trace)},
        error,
    )

    assert len(client.captured) == 1
    captured_error, kwargs = client.captured[0]
    assert captured_error is error
    assert kwargs["properties"]["gametool_event"]["reason"] == "capture failed"
    logs = {item["name"]: item for item in kwargs["properties"]["gametool_logs"]}
    assert "errors.jsonl" in logs
    assert logs["traces/one/trace.json"]["content"] == '{"frame": 12}'
    assert "password=[REDACTED]" in logs["events.jsonl"]["content"]
    assert "private" not in logs["events.jsonl"]["content"]
    assert '"token":"[REDACTED]"' in logs["events.jsonl"]["content"]


def test_pytest_error_is_logged_locally_without_posthog(tmp_path: Path, monkeypatch: Any) -> None:
    client = FakePosthog()
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "test_campaign_timeout")
    monkeypatch.setattr(observability, "_client_from_environment", lambda _: client)
    monkeypatch.setattr("gametool.desktop.session.data_root", lambda: tmp_path)
    output = tmp_path / "campaign" / "output"

    write_log_event(output, {"event": "campaign_battle_timeout"})

    assert (output / "events.jsonl").read_text(encoding="utf-8") == (
        '{"event": "campaign_battle_timeout"}\n'
    )
    assert client.captured == []


def test_blank_project_token_disables_posthog(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.delenv("POSTHOG_PROJECT_TOKEN", raising=False)
    (tmp_path / ".env").write_text("POSTHOG_PROJECT_TOKEN=\n", encoding="utf-8")
    monkeypatch.setattr(observability, "_client", None)

    assert observability._client_from_environment(tmp_path) is None


def test_env_file_uses_eu_cloud_host(tmp_path: Path, monkeypatch: Any) -> None:
    (tmp_path / ".env").write_text(
        "POSTHOG_PROJECT_TOKEN=project-token\nPOSTHOG_HOST=https://eu.i.posthog.com\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("POSTHOG_PROJECT_TOKEN", raising=False)
    monkeypatch.delenv("POSTHOG_HOST", raising=False)
    monkeypatch.setattr(observability, "_client", None)
    monkeypatch.setattr(observability.atexit, "register", lambda callback: None)
    settings: dict[str, Any] = {}

    def create_client(token: str, **kwargs: Any) -> FakePosthog:
        settings.update(token=token, **kwargs)
        return FakePosthog()

    monkeypatch.setattr(observability, "Posthog", create_client)

    assert observability._client_from_environment(tmp_path) is not None
    assert settings["token"] == "project-token"
    assert settings["host"] == "https://eu.i.posthog.com"


def test_usage_sends_one_session_with_duration_and_module_counts(
    tmp_path: Path, monkeypatch: Any
) -> None:
    client = FakePosthog()
    monkeypatch.setenv("POSTHOG_USAGE_ENABLED", "1")
    monkeypatch.setattr(observability, "_usage_client_from_environment", lambda _: client)
    monkeypatch.setattr(observability, "_usage_session", None)
    monkeypatch.setattr(observability.atexit, "register", lambda callback: None)

    observability.start_usage_session(tmp_path, "gui")
    observability.track_module_started("fishing")
    observability.track_module_started("fishing")
    observability.track_module_started("campaign", scheduled=True)
    assert client.usage == []
    observability.finish_usage_session()
    observability.finish_usage_session()

    assert len(client.usage) == 1
    event, kwargs = client.usage[0]
    assert event == "app_session"
    assert (tmp_path / "install_id").read_text(encoding="utf-8") == kwargs["distinct_id"]
    assert kwargs["timestamp"].isoformat() == kwargs["properties"]["started_at"]
    assert kwargs["properties"]["duration_seconds"] >= 0
    assert kwargs["properties"]["modules_used"] == ["campaign", "fishing"]
    assert kwargs["properties"]["module_start_counts"] == {"fishing": 2, "campaign": 1}
    assert kwargs["properties"]["module_starts_total"] == 3
    assert kwargs["properties"]["scheduled_starts"] == 1
    assert "gametool_logs" not in kwargs["properties"]
    assert kwargs["disable_geoip"] is False
    assert kwargs["options"] == {"process_person_profile": False}

    observability.start_usage_session(tmp_path, "gui")
    observability.finish_usage_session()
    assert len(client.usage) == 2
    assert client.usage[1][1]["distinct_id"] == kwargs["distinct_id"]


def test_usage_opt_out_does_not_create_install_id(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("POSTHOG_USAGE_ENABLED", "false")
    monkeypatch.setattr(
        observability,
        "_usage_client_from_environment",
        lambda _: (_ for _ in ()).throw(AssertionError("client should not load")),
    )

    observability.start_usage_session(tmp_path, "gui")

    assert not (tmp_path / "install_id").exists()


def test_usage_without_token_does_not_create_install_id(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("POSTHOG_USAGE_ENABLED", "1")
    monkeypatch.setenv("POSTHOG_USAGE_PROJECT_TOKEN", "")
    monkeypatch.setattr(observability, "_usage_client", None)

    observability.start_usage_session(tmp_path, "gui")

    assert not (tmp_path / "install_id").exists()


def test_packaged_usage_token_does_not_enable_error_reports(
    tmp_path: Path, monkeypatch: Any
) -> None:
    (tmp_path / "posthog_usage.json").write_text(
        '{"POSTHOG_USAGE_PROJECT_TOKEN":"usage-token","POSTHOG_USAGE_HOST":"https://eu.i.posthog.com"}',
        encoding="utf-8",
    )
    monkeypatch.setattr(observability.sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setenv("POSTHOG_PROJECT_TOKEN", "")
    monkeypatch.delenv("POSTHOG_USAGE_PROJECT_TOKEN", raising=False)
    monkeypatch.setattr(observability, "_usage_client", None)
    monkeypatch.setattr(observability.atexit, "register", lambda callback: None)
    settings: dict[str, Any] = {}

    def create_client(token: str, **kwargs: Any) -> FakePosthog:
        settings.update(token=token, **kwargs)
        return FakePosthog()

    monkeypatch.setattr(observability, "Posthog", create_client)

    assert observability._client_from_environment(tmp_path) is None
    assert observability._usage_client_from_environment(tmp_path) is not None
    assert settings["token"] == "usage-token"
    assert settings["is_server"] is False
