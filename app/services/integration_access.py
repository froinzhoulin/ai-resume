"""Revocable, scoped credentials for the browser extension and bookmarklet."""
from __future__ import annotations

import hashlib
import secrets

from .. import config, security

TOKEN_HEADER = "X-Integration-Token"
EXTENSION_SCOPES = frozenset({"match", "clip", "autofill"})
ACCESS_OPTIONS = {"extension": EXTENSION_SCOPES, "bookmarklet": frozenset({"clip"})}


def _key(client: str) -> str:
    return f"{client}_capability_token"


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue(client: str, scopes: list[str]) -> str:
    if client not in ACCESS_OPTIONS or not scopes or not set(scopes) <= ACCESS_OPTIONS[client]:
        raise ValueError("请选择有效的浏览器权限")
    token = secrets.token_urlsafe(32)
    config.update_config({_key(client): {"digest": _digest(token), "scopes": sorted(set(scopes))}})
    return token


def revoke(client: str) -> None:
    if client not in ACCESS_OPTIONS:
        raise ValueError("未知的浏览器客户端")
    config.update_config({_key(client): None})


def granted_scopes(client: str, token: str) -> frozenset[str]:
    if not token or len(token) > 128:
        return frozenset()
    record = config.load_config().get(_key(client))
    if not isinstance(record, dict) or not security.token_matches(_digest(token), str(record.get("digest") or "")):
        return frozenset()
    scopes = record.get("scopes")
    if not isinstance(scopes, list):
        return frozenset()
    return frozenset(s for s in scopes if isinstance(s, str) and s in ACCESS_OPTIONS[client])
