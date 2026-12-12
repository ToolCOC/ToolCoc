"""Send anonymous usage events and failure diagnostics to PostHog when configured."""

from __future__ import annotations

import atexit
import json
import logging
import os
import platform
import re
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Any, Literal
from uuid import UUID, uuid4

from dotenv import dotenv_values
from posthog import Posthog

from gametool import __version__

SECRET_PATTERN = re.compile(
    r"(?i)(\b(?:authorization|api[_-]?key|password|secret|token)\b[\"']?\s*[:=]\s*"
    r"[\"']?(?:bearer\s+)?)[^\"'\s,;]+"
)

_client: Posthog | None = None
_usage_client: Posthog | None = None
_client_lock = Lock()
_usage_lock = Lock()


@dataclass
class UsageSession:
    client: Posthog
    install_id: str
    entrypoint: Literal["gui", "cli"]
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    module_starts: dict[str, int] = field(default_factory=dict)
    scheduled_starts: int = 0


_usage_session: UsageSession | None = None


def _settings(data_dir: Path) -> dict[str, str | None]:
    bundled: dict[str, str] = {}
    if root := getattr(sys, "_MEIPASS", None):
        try:
            value = json.loads((Path(root) / "posthog_usage.json").read_text(encoding="utf-8"))
            if isinstance(value, dict):
                bundled = {
                    key: item
                    for key, item in value.items()
                    if key in ("POSTHOG_USAGE_PROJECT_TOKEN", "POSTHOG_USAGE_HOST")
                    and isinstance(item, str)
                }
        except (OSError, ValueError):
            pass
    return {
        **bundled,
        **dotenv_values(Path(__file__).resolve().parents[2] / ".env"),
        **dotenv_values(data_dir / ".env"),
        **os.environ,
    }


def _client_from_environment(data_dir: Path) -> Posthog | None:
    global _client
    settings = _settings(data_dir)
    token = settings.get("POSTHOG_PROJECT_TOKEN")
    if not token:
        return None
    with _client_lock:
        if _client is None:
            _client = Posthog(
                token,
                host=settings.get("POSTHOG_HOST") or "https://eu.i.posthog.com",
                flush_at=1,
                timeout=5,
            )
            atexit.register(_client.shutdown)
    return _client


def _usage_client_from_environment(data_dir: Path) -> Posthog | None:
    global _usage_client
    settings = _settings(data_dir)
    token = settings.get("POSTHOG_USAGE_PROJECT_TOKEN")
    if not token:
        return None
    with _client_lock:
        if _usage_client is None:
            _usage_client = Posthog(
                token,
                host=settings.get("POSTHOG_USAGE_HOST") or "https://eu.i.posthog.com",
                flush_at=1,
                timeout=5,
                is_server=False,
            )
            atexit.register(_usage_client.shutdown)
    return _usage_client


def _install_id(data_dir: Path) -> str:
    path = data_dir / "install_id"
    try:
        return str(UUID(path.read_text(encoding="utf-8").strip()))
    except FileNotFoundError:
        data_dir.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x", encoding="utf-8") as destination:
                identifier = str(uuid4())
                destination.write(identifier)
                return identifier
        except FileExistsError:
            return str(UUID(path.read_text(encoding="utf-8").strip()))


def start_usage_session(data_dir: Path, entrypoint: Literal["gui", "cli"]) -> None:
    global _usage_session
    try:
        if (_settings(data_dir).get("POSTHOG_USAGE_ENABLED") or "").lower() in ("0", "false", "no"):
            return
        client = _usage_client_from_environment(data_dir)
        if client is None:
            return
        with _usage_lock:
            if _usage_session is None:
                _usage_session = UsageSession(client, _install_id(data_dir), entrypoint)
                atexit.register(finish_usage_session)
    except Exception:  # Usage telemetry must never interrupt the tool.
        logging.getLogger(__name__).exception("PostHog usage session failed")


def track_module_started(
    module: str,
    *,
    scheduled: bool = False,
) -> None:
    with _usage_lock:
        if _usage_session is not None:
            _usage_session.module_starts[module] = _usage_session.module_starts.get(module, 0) + 1
            if scheduled:
                _usage_session.scheduled_starts += 1


def finish_usage_session() -> None:
    global _usage_session
    with _usage_lock:
        session = _usage_session
        _usage_session = None
    if session is None:
        return
    try:
        ended_at = datetime.now(UTC)
        session.client.capture(
            "app_session",
            distinct_id=session.install_id,
            timestamp=session.started_at,
            properties={
                "gametool_version": __version__,
                "entrypoint": session.entrypoint,
                "started_at": session.started_at.isoformat(),
                "ended_at": ended_at.isoformat(),
                "duration_seconds": max(0, round((ended_at - session.started_at).total_seconds())),
                "modules_used": sorted(session.module_starts),
                "module_start_counts": session.module_starts.copy(),
                "module_starts_total": sum(session.module_starts.values()),
                "scheduled_starts": session.scheduled_starts,
            },
            disable_geoip=False,
            options={"process_person_profile": False},
        )
    except Exception:  # Usage telemetry must never interrupt the tool.
        logging.getLogger(__name__).exception("PostHog usage reporting failed")


def _log_snapshot(path: Path, name: str) -> dict[str, Any] | None:
    try:
        size = path.stat().st_size
        with path.open("rb") as log:
            log.seek(max(0, size - 48_000))
            content = log.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    return {
        "name": name,
        "size_bytes": size,
        "truncated": size > 48_000,
        "content": SECRET_PATTERN.sub(r"\1[REDACTED]", content),
    }


def _attached_logs(output: Path, event: dict[str, Any], data_dir: Path) -> list[dict[str, Any]]:
    paths = [*output.glob("*.jsonl"), *output.glob("*.log"), data_dir / "logs" / "update.log"]
    for key in ("trace", "diagnosis", "frame_log"):
        value = event.get(key)
        if not isinstance(value, str):
            continue
        path = Path(value)
        if not path.resolve().is_relative_to(output.resolve()):
            continue
        if path.is_dir():
            paths.extend(path.glob("*.json"))
            paths.extend(path.glob("*.jsonl"))
        elif path.suffix in (".json", ".jsonl", ".log", ".txt"):
            paths.append(path)
    snapshots = []
    for path in dict.fromkeys(paths):
        try:
            name = str(path.relative_to(output))
        except ValueError:
            name = "logs/update.log"
        snapshot = _log_snapshot(path, name)
        if snapshot is not None:
            snapshots.append(snapshot)
        if len(snapshots) == 8:
            break
    return snapshots


def report_failure(
    output: Path,
    event: dict[str, Any],
    data_dir: Path,
    exception: Exception | None = None,
) -> None:
    """Queue an exception event; telemetry failures never interrupt the tool."""
    if "PYTEST_CURRENT_TEST" in os.environ:
        return
    try:
        client = _client_from_environment(data_dir)
        if client is None:
            return
        client.capture_exception(
            exception or RuntimeError(str(event.get("reason", event["event"]))),
            properties={
                "gametool_event": event,
                "gametool_logs": _attached_logs(output, event, data_dir),
                "gametool_version": __version__,
                "python_version": platform.python_version(),
                "platform": platform.platform(),
                "frozen": bool(getattr(sys, "frozen", False)),
            },
            options={"process_person_profile": False},
        )
    except Exception:  # Reporting must not hide the original failure.
        logging.getLogger(__name__).exception("PostHog error reporting failed")
