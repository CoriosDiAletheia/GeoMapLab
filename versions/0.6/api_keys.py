"""The OpenTopography API key, kept only in the operating system vault.

Windows Credential Manager, macOS Keychain or the Linux Secret Service. It is never written to the settings file.
Without a vault the key is used for this session and then forgotten. OPENTOPOGRAPHY_API_KEY takes precedence.
"""
from __future__ import annotations
import json
import os
import re
from pathlib import Path

SERVICE, NAME, VARIABLE = "GeoMapLab", "opentopography", "OPENTOPOGRAPHY_API_KEY"
OLD_SETTINGS = Path.home() / ".geomaplab_v0.json"  # versions before the public release kept the key here in plain text


def _vault():
    try:
        import keyring
        from keyring.backends import fail, null
        backend = keyring.get_keyring()
        name = type(backend).__module__ + type(backend).__name__
        if isinstance(backend, (fail.Keyring, null.Keyring)) or "plaintext" in name.lower() or getattr(backend, "priority", 0) <= 0:
            return None
        return keyring
    except Exception:
        return None


def available() -> bool:
    return _vault() is not None


def load() -> str:
    value = os.environ.get(VARIABLE, "").strip()
    if value:
        return value
    vault = _vault()
    if not vault:
        return ""
    try:
        return vault.get_password(SERVICE, NAME) or _move_old_key(vault)
    except Exception:
        return ""


def _move_old_key(vault) -> str:
    """Moves a key saved in plain text by an older version into the vault, and removes it from that file."""
    try:
        settings = json.loads(OLD_SETTINGS.read_text(encoding="utf-8"))
        key = str(settings.get("api_key") or "").strip()
        if not key:
            return ""
        vault.set_password(SERVICE, NAME, key)
        if vault.get_password(SERVICE, NAME) == key:
            settings["api_key"] = ""
            OLD_SETTINGS.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
        return key
    except (OSError, ValueError, AttributeError):
        return ""


def save(key: str) -> bool:
    """True if the key was stored in the vault."""
    vault, key = _vault(), key.strip()
    if not vault or not key or os.environ.get(VARIABLE, "").strip():
        return False
    try:
        if vault.get_password(SERVICE, NAME) != key:
            vault.set_password(SERVICE, NAME, key)
        return True
    except Exception:
        return False


def delete() -> None:
    vault = _vault()
    try:
        if vault and vault.get_password(SERVICE, NAME):
            vault.delete_password(SERVICE, NAME)
    except Exception:
        pass


def redact(text, key: str = "") -> str:
    """Error messages from the network include the address, and the service asks for the key in the address."""
    text = re.sub(r"(?i)(api_?key=)[^&\s'\")]+", r"\1***", str(text))
    return text.replace(key.strip(), "***") if len(key.strip()) >= 6 else text
