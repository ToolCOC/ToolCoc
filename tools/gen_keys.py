"""Generate an encrypted release signing key and embed only its public key."""

from __future__ import annotations

import argparse
import getpass
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "private_key", type=Path, nargs="?", default=Path("release-secrets/release-key.pem")
    )
    args = parser.parse_args()
    if args.private_key.exists():
        raise SystemExit("Private key already exists")
    password = getpass.getpass("New private key password: ").encode()
    if not password:
        raise SystemExit("Password required")
    key = Ed25519PrivateKey.generate()
    args.private_key.parent.mkdir(parents=True, exist_ok=True)
    args.private_key.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(password),
        )
    )
    args.private_key.chmod(0o600)
    public = key.public_key().public_bytes_raw().hex()
    target = Path("src/gametool/updater/trusted_keys.py")
    target.write_text(
        '"""Trusted release public keys. Private keys are never stored here."""\n\n'
        f'PUBLIC_KEYS: list[bytes] = [\n    bytes.fromhex("{public}")\n]\n',
        encoding="utf-8",
    )
    print(f"Private key: {args.private_key}\nPublic key embedded: {target}")


if __name__ == "__main__":
    main()
