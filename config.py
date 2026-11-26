"""Configuration and authentication helpers for LocalCloud."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"

TOKEN_TTL_SECONDS = 7 * 24 * 3600  # 7 days
PBKDF2_ITERATIONS = 200_000


def _default_config() -> dict[str, Any]:
    return {
        "secret_key": secrets.token_hex(32),
        "password_hash": None,
        "password_salt": None,
        "port": 8420,
        "host": "0.0.0.0",
        "device_name": os.environ.get("COMPUTERNAME") or os.uname().nodename if hasattr(os, "uname") else "Windows-PC",
        "agent_token": secrets.token_urlsafe(24),
    }


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        cfg = _default_config()
        save_config(cfg)
        return cfg
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        cfg = json.load(f)
    changed = False
    for k, v in _default_config().items():
        if k not in cfg:
            cfg[k] = v
            changed = True
    if changed:
        save_config(cfg)
    return cfg


def save_config(cfg: dict[str, Any]) -> None:
    tmp_path = CONFIG_PATH.with_suffix(".tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    tmp_path.replace(CONFIG_PATH)


def is_setup_complete() -> bool:
    cfg = load_config()
    return bool(cfg.get("password_hash") and cfg.get("password_salt"))


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    if salt is None:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    )
    return base64.b64encode(dk).decode("ascii"), salt


def set_password(password: str) -> None:
    cfg = load_config()
    pw_hash, salt = hash_password(password)
    cfg["password_hash"] = pw_hash
    cfg["password_salt"] = salt
    save_config(cfg)


def verify_password(password: str) -> bool:
    cfg = load_config()
    stored_hash = cfg.get("password_hash")
    salt = cfg.get("password_salt")
    if not stored_hash or not salt:
        return False
    candidate_hash, _ = hash_password(password, salt)
    return hmac.compare_digest(stored_hash, candidate_hash)


def create_session_token() -> str:
    cfg = load_config()
    exp = int(time.time()) + TOKEN_TTL_SECONDS
    nonce = secrets.token_hex(8)
    payload = f"{exp}.{nonce}"
    sig = hmac.new(
        cfg["secret_key"].encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{payload}.{sig}"


def verify_session_token(token: str | None) -> bool:
    if not token:
        return False
    parts = token.split(".")
    if len(parts) != 3:
        return False
    exp_str, nonce, sig = parts
    try:
        exp = int(exp_str)
    except ValueError:
        return False
    if exp < int(time.time()):
        return False
    cfg = load_config()
    payload = f"{exp_str}.{nonce}"
    expected = hmac.new(
        cfg["secret_key"].encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(sig, expected)
