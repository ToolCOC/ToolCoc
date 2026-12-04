from __future__ import annotations

import ssl
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from threading import Event
from typing import Any, cast
from urllib.parse import urlsplit

import certifi

from gametool import __version__

from .manifest import ManifestError

CERTIFICATE_VERIFY_MESSAGE = (
    "Không xác thực được chứng chỉ HTTPS của máy chủ cập nhật. "
    "Hãy đồng bộ ngày, giờ và múi giờ Windows rồi thử lại. "
    "Nếu vẫn lỗi, hãy kiểm tra phần mềm bảo mật hoặc proxy trên máy."
)


def _certificate_error(error: BaseException) -> bool:
    if isinstance(error, urllib.error.URLError):
        return isinstance(error.reason, ssl.SSLCertVerificationError)
    return isinstance(error, ssl.SSLCertVerificationError)


def _open_https(url: str, timeout: float) -> Any:
    if urlsplit(url).scheme != "https":
        raise ManifestError("HTTPS required")
    request = urllib.request.Request(url, headers={"User-Agent": f"GameTool/{__version__}"})
    try:
        response = urllib.request.urlopen(
            request, timeout=timeout, context=ssl.create_default_context()
        )
    except (ssl.SSLCertVerificationError, urllib.error.URLError) as error:
        if not _certificate_error(error):
            raise
        try:
            response = urllib.request.urlopen(
                request, timeout=timeout, context=ssl.create_default_context(cafile=certifi.where())
            )
        except (ssl.SSLCertVerificationError, urllib.error.URLError) as retry_error:
            if not _certificate_error(retry_error):
                raise
            raise OSError(CERTIFICATE_VERIFY_MESSAGE) from retry_error
    if urlsplit(response.url).scheme != "https":
        response.close()
        raise ManifestError("Insecure redirect")
    return response


def fetch_manifest(url: str) -> bytes:
    with _open_https(url, 3) as response:
        raw = response.read(65537)
    if len(raw) > 65536:
        raise ManifestError("Manifest too large")
    return cast(bytes, raw)


def download(
    url: str, destination: Path, size: int, progress: Callable[[int, int], None], cancel: Event
) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    part = destination.with_suffix(destination.suffix + ".part")
    part.unlink(missing_ok=True)
    done = 0
    try:
        with _open_https(url, 8) as response, part.open("wb") as output:
            while True:
                if cancel.is_set():
                    raise ManifestError("Download cancelled")
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                done += len(chunk)
                if done > size:
                    raise ManifestError("Download larger than manifest")
                output.write(chunk)
                progress(done, size)
        if done != size:
            raise ManifestError("Download size mismatch")
        part.replace(destination)
        return destination
    except Exception:
        part.unlink(missing_ok=True)
        raise
