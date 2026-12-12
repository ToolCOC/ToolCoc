"""Send failure diagnostics to PostHog when a project token is configured."""

from __future__ import annotations

import atexit
import logging
import os
import platform
import re
import sys
from pathlib import Path
from threading import Lock
from typing import Any

from dotenv import dotenv_values
from posthog import Posthog

from gametool import __version__

SECRET_PATTERN = re.compile(
    r"(?i)(\b(?:authorization|api[_-]?key|password|secret|token)\b[\"']?\s*[:=]\s*"
    r"[\"']?(?:bearer\s+)?)[^\"'\s,;]+"
)

_client: Posthog | None = None
_client_lock = Lock()


def _client_from_environment(data_dir: Path) -> Posthog | None:
    global _client
    settings = {
        **dotenv_values(Path(__file__).resolve().parents[2] / ".env"),
        **dotenv_values(data_dir / ".env"),
        **os.environ,
    }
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
    for field in ("trace", "diagnosis", "frame_log"):
        value = event.get(field)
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
