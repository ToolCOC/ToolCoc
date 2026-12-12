from __future__ import annotations

from pathlib import Path
from typing import Any

from gametool import observability
from gametool.desktop import write_log_event


class FakePosthog:
    def __init__(self) -> None:
        self.captured: list[tuple[Exception, dict[str, Any]]] = []

    def capture_exception(self, exception: Exception, **kwargs: Any) -> None:
        self.captured.append((exception, kwargs))

    def shutdown(self) -> None:
        pass


def test_error_report_contains_local_logs_and_trace(tmp_path: Path, monkeypatch: Any) -> None:
    client = FakePosthog()
    monkeypatch.setattr(observability, "_client_from_environment", lambda _: client)
    monkeypatch.setattr("gametool.desktop.data_root", lambda: tmp_path)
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
