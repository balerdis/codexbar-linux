"""Kiro provider — fetches usage limits from the Kiro web portal API.

Kiro exposes the settings/account usage endpoint as a Smithy RPC v2 CBOR call.
Credentials are short-lived browser session values and must be provided through
environment variables or a private JSON file, never in source code.
"""

import gzip
import json
import logging
import os
import re
import struct
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..core.models import ProviderUsage, UsageWindow

logger = logging.getLogger("codexbar-linux")

KIRO_RPC_URL = "https://app.kiro.dev/service/KiroWebPortalService/operation/GetUserUsageAndLimits"
KIRO_ORIGIN = "https://app.kiro.dev"
KIRO_REFERER = "https://app.kiro.dev/settings/account"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64; rv:150.0) Gecko/20100101 Firefox/150.0"


class _CborDecodeError(ValueError):
    pass


def _load_kiro_config() -> dict[str, str]:
    """Load Kiro auth headers from env or private JSON file."""
    cfg: dict[str, str] = {}
    env_map = {
        "authorization": "KIRO_AUTHORIZATION",
        "access_token": "KIRO_ACCESS_TOKEN",
        "x-csrf-token": "KIRO_CSRF_TOKEN",
        "x-kiro-userid": "KIRO_USER_ID",
        "x-kiro-visitorid": "KIRO_VISITOR_ID",
        "cookie": "KIRO_COOKIE",
        "profileArn": "KIRO_PROFILE_ARN",
    }
    for key, env_name in env_map.items():
        value = os.environ.get(env_name, "").strip()
        if value:
            cfg[key] = value

    if cfg:
        return _normalise_config(cfg)

    config_path = Path.home() / ".local/share/codexbar-linux/kiro_headers.json"
    try:
        mode = config_path.stat().st_mode
        if mode & 0o077:
            logger.warning("Kiro: credential file %s has unsafe permissions", config_path)
            return {}
        raw = json.loads(config_path.read_text())
    except OSError:
        return {}
    except json.JSONDecodeError as exc:
        logger.warning("Kiro: invalid JSON in credential file: %s", exc)
        return {}

    if not isinstance(raw, dict):
        return {}
    if isinstance(raw.get("headers"), dict):
        merged = {str(k): str(v) for k, v in raw["headers"].items()}
        for key in ("profileArn", "profile_arn"):
            if raw.get(key):
                merged[key] = str(raw[key])
        return _normalise_config(merged)
    return _normalise_config({str(k): str(v) for k, v in raw.items()})


def _normalise_config(raw: dict[str, str]) -> dict[str, str]:
    cfg: dict[str, str] = {}
    for key, value in raw.items():
        clean = value.strip()
        if not clean or "\r" in clean or "\n" in clean:
            continue
        lower = key.lower()
        if lower in ("authorization", "access_token", "accesstoken"):
            if lower != "authorization" and not clean.lower().startswith("bearer "):
                clean = f"Bearer {clean}"
            cfg["authorization"] = clean
        elif lower in ("x-csrf-token", "csrf", "csrf_token", "xcsrftoken"):
            cfg["x-csrf-token"] = clean
        elif lower in ("x-kiro-userid", "user_id", "userid"):
            cfg["x-kiro-userid"] = clean
        elif lower in ("x-kiro-visitorid", "visitor_id", "visitorid"):
            cfg["x-kiro-visitorid"] = clean
        elif lower == "cookie":
            cfg["cookie"] = clean
        elif lower in ("profilearn", "profile_arn", "profilearn"):
            cfg["profileArn"] = clean

    if "profileArn" not in cfg and cfg.get("cookie"):
        profile_arn = _extract_cookie_value(cfg["cookie"], "ProfileArn")
        if profile_arn:
            cfg["profileArn"] = urllib.parse.unquote(profile_arn)
    return cfg


def _extract_cookie_value(cookie_str: str, name: str) -> Optional[str]:
    match = re.search(rf"(?:^|;\s*){re.escape(name)}=([^;]+)", cookie_str)
    return match.group(1) if match else None


def _missing_config_error(cfg: dict[str, str]) -> Optional[str]:
    required = ("authorization", "x-csrf-token", "x-kiro-userid", "x-kiro-visitorid", "cookie", "profileArn")
    missing = [key for key in required if not cfg.get(key)]
    if not missing:
        return None
    return "Kiro credentials missing: " + ", ".join(missing) + " in ~/.local/share/codexbar-linux/kiro_headers.json"


def _cbor_head(major: int, length: int) -> bytes:
    if length < 24:
        return bytes([(major << 5) | length])
    if length <= 0xFF:
        return bytes([(major << 5) | 24, length])
    if length <= 0xFFFF:
        return bytes([(major << 5) | 25]) + length.to_bytes(2, "big")
    if length <= 0xFFFFFFFF:
        return bytes([(major << 5) | 26]) + length.to_bytes(4, "big")
    return bytes([(major << 5) | 27]) + length.to_bytes(8, "big")


def _cbor_encode(value: Any) -> bytes:
    if isinstance(value, bool):
        return b"\xf5" if value else b"\xf4"
    if value is None:
        return b"\xf6"
    if isinstance(value, int):
        if value >= 0:
            return _cbor_head(0, value)
        return _cbor_head(1, -1 - value)
    if isinstance(value, bytes):
        return _cbor_head(2, len(value)) + value
    if isinstance(value, str):
        raw = value.encode("utf-8")
        return _cbor_head(3, len(raw)) + raw
    if isinstance(value, (list, tuple)):
        return _cbor_head(4, len(value)) + b"".join(_cbor_encode(item) for item in value)
    if isinstance(value, dict):
        return _cbor_head(5, len(value)) + b"".join(
            _cbor_encode(str(key)) + _cbor_encode(item) for key, item in value.items()
        )
    raise TypeError(f"Unsupported CBOR value: {type(value).__name__}")


class _CborDecoder:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def decode(self) -> Any:
        value = self._read_value()
        return value

    def _read(self, length: int) -> bytes:
        end = self.pos + length
        if end > len(self.data):
            raise _CborDecodeError("Unexpected end of CBOR data")
        chunk = self.data[self.pos:end]
        self.pos = end
        return chunk

    def _read_length(self, addl: int) -> int:
        if addl < 24:
            return addl
        if addl == 24:
            return self._read(1)[0]
        if addl == 25:
            return int.from_bytes(self._read(2), "big")
        if addl == 26:
            return int.from_bytes(self._read(4), "big")
        if addl == 27:
            return int.from_bytes(self._read(8), "big")
        raise _CborDecodeError("Indefinite CBOR values are not supported")

    def _peek_is_break(self) -> bool:
        return self.pos < len(self.data) and self.data[self.pos] == 0xFF

    def _read_break(self) -> None:
        if not self._peek_is_break():
            raise _CborDecodeError("Expected CBOR break marker")
        self.pos += 1

    def _read_indefinite_bytes(self) -> bytes:
        chunks: list[bytes] = []
        while not self._peek_is_break():
            chunk = self._read_value()
            if not isinstance(chunk, bytes):
                raise _CborDecodeError("Invalid chunk in indefinite byte string")
            chunks.append(chunk)
        self._read_break()
        return b"".join(chunks)

    def _read_indefinite_text(self) -> str:
        chunks: list[str] = []
        while not self._peek_is_break():
            chunk = self._read_value()
            if not isinstance(chunk, str):
                raise _CborDecodeError("Invalid chunk in indefinite text string")
            chunks.append(chunk)
        self._read_break()
        return "".join(chunks)

    def _read_indefinite_array(self) -> list[Any]:
        items: list[Any] = []
        while not self._peek_is_break():
            items.append(self._read_value())
        self._read_break()
        return items

    def _read_indefinite_map(self) -> dict[Any, Any]:
        items: dict[Any, Any] = {}
        while not self._peek_is_break():
            key = self._read_value()
            if self._peek_is_break():
                raise _CborDecodeError("CBOR map ended after a key without a value")
            items[key] = self._read_value()
        self._read_break()
        return items

    def _read_value(self) -> Any:
        first = self._read(1)[0]
        major = first >> 5
        addl = first & 0x1F
        if major == 0:
            return self._read_length(addl)
        if major == 1:
            return -1 - self._read_length(addl)
        if major == 2:
            if addl == 31:
                return self._read_indefinite_bytes()
            return self._read(self._read_length(addl))
        if major == 3:
            if addl == 31:
                return self._read_indefinite_text()
            return self._read(self._read_length(addl)).decode("utf-8", "replace")
        if major == 4:
            if addl == 31:
                return self._read_indefinite_array()
            return [self._read_value() for _ in range(self._read_length(addl))]
        if major == 5:
            if addl == 31:
                return self._read_indefinite_map()
            return {self._read_value(): self._read_value() for _ in range(self._read_length(addl))}
        if major == 6:
            self._read_length(addl)
            return self._read_value()
        if major == 7:
            if addl == 31:
                raise _CborDecodeError("Unexpected CBOR break marker")
            if addl == 20:
                return False
            if addl == 21:
                return True
            if addl in (22, 23):
                return None
            if addl == 25:
                return None
            if addl == 26:
                return struct.unpack(">f", self._read(4))[0]
            if addl == 27:
                return struct.unpack(">d", self._read(8))[0]
        raise _CborDecodeError(f"Unsupported CBOR major={major} addl={addl}")


def _cbor_decode(data: bytes) -> Any:
    return _CborDecoder(data).decode()


def _as_number(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    if isinstance(value, dict):
        for key in (
            "value",
            "amount",
            "count",
            "total",
            "limit",
            "usage",
            "used",
            "remaining",
        ):
            for item_key, item_value in value.items():
                if isinstance(item_key, str) and item_key.lower() == key:
                    number = _as_number(item_value)
                    if number is not None:
                        return number
    if isinstance(value, list) and len(value) == 1:
        return _as_number(value[0])
    return None


def _find_value(obj: Any, names: tuple[str, ...]) -> Any:
    wanted = {name.lower() for name in names}
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str) and key.lower() in wanted:
                return value
        for value in obj.values():
            found = _find_value(value, names)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _find_value(item, names)
            if found is not None:
                return found
    return None


def _first_number_by_key(
    mapping: dict[str, Any],
    needles: tuple[str, ...],
    excludes: tuple[str, ...] = (),
) -> Optional[float]:
    for key, value in mapping.items():
        if any(exclude in key for exclude in excludes):
            continue
        if any(needle in key for needle in needles):
            number = _as_number(value)
            if number is not None:
                return number
    for key, value in mapping.items():
        if any(exclude in key for exclude in excludes):
            continue
        if any(needle in key for needle in needles) and isinstance(value, (dict, list)):
            number = _first_nested_number(value)
            if number is not None:
                return number
    return None


def _first_nested_number(value: Any) -> Optional[float]:
    number = _as_number(value)
    if number is not None:
        return number
    if isinstance(value, dict):
        for item in value.values():
            number = _first_nested_number(item)
            if number is not None:
                return number
    if isinstance(value, list):
        for item in value:
            number = _first_nested_number(item)
            if number is not None:
                return number
    return None


def _label_from_mapping(mapping: dict[str, Any]) -> str:
    for needle in ("name", "type", "dimension", "feature", "period"):
        for key, value in mapping.items():
            if needle in key and isinstance(value, str) and value:
                return value
    return "Usage"


def _window_from_mapping(mapping: dict[Any, Any]) -> Optional[UsageWindow]:
    lowered = {str(key).lower(): value for key, value in mapping.items() if isinstance(key, str)}
    limit = _first_number_by_key(lowered, ("limit", "quota", "total", "maximum", "max"))
    used = _first_number_by_key(
        lowered,
        ("used", "usage", "consumed", "current"),
        excludes=("limit", "quota", "total", "maximum", "max"),
    )
    remaining = _first_number_by_key(lowered, ("remaining", "available", "left"))
    if limit is not None and used is None and remaining is not None:
        used = max(0.0, limit - remaining)
    if limit is None or limit <= 0 or used is None:
        return None
    pct = max(0, min(100, int((used / limit) * 100)))
    reset = ""
    for key in ("resetdescription", "reset", "resetat", "resetsat", "period"):
        if lowered.get(key):
            reset = str(lowered[key])
            break
    label = _label_from_mapping(lowered)
    return UsageWindow(used_percent=pct, reset_description=f"{label}: {used:g}/{limit:g}" + (f" | {reset}" if reset else ""))


def _collect_windows(obj: Any, windows: list[UsageWindow]) -> None:
    if len(windows) >= 3:
        return
    if isinstance(obj, dict):
        window = _window_from_mapping(obj)
        if window and all(window.reset_description != existing.reset_description for existing in windows):
            windows.append(window)
        for value in obj.values():
            _collect_windows(value, windows)
    elif isinstance(obj, list):
        for item in obj:
            _collect_windows(item, windows)


def _top_level_keys(obj: Any) -> str:
    if isinstance(obj, dict):
        return ", ".join(str(key) for key in list(obj.keys())[:12])
    return type(obj).__name__


def _usage_breakdown_keys(obj: Any) -> str:
    if not isinstance(obj, dict):
        return ""
    breakdown = obj.get("usageBreakdownList")
    if not isinstance(breakdown, list):
        return ""
    key_sets = []
    for item in breakdown[:3]:
        if isinstance(item, dict):
            key_sets.append("/".join(str(key) for key in item.keys()))
    return "; ".join(key_sets)


def _parse_usage(data: Any) -> ProviderUsage:
    windows: list[UsageWindow] = []
    _collect_windows(data, windows)
    reset = _find_value(data, ("nextDateReset", "resetDate", "resetAt", "resetsAt"))
    if isinstance(reset, str):
        for window in windows:
            if reset not in window.reset_description:
                window.reset_description = f"{window.reset_description} | reset {reset}"
    if not windows:
        breakdown_keys = _usage_breakdown_keys(data)
        suffix = f"; usageBreakdownList keys: {breakdown_keys}" if breakdown_keys else ""
        return ProviderUsage(
            provider="kiro",
            source="kiro-web-api",
            error=f"Kiro API response parsed but usage structure is unsupported (keys: {_top_level_keys(data)}{suffix})",
        )

    remaining = _as_number(_find_value(data, ("remaining", "available", "left")))
    email = _find_value(data, ("accountEmail", "email"))
    plan = _find_value(data, ("plan", "tier", "subscription"))
    return ProviderUsage(
        provider="kiro",
        source="kiro-web-api",
        account_email=email if isinstance(email, str) else None,
        login_method=plan if isinstance(plan, str) else None,
        primary=windows[0] if len(windows) > 0 else None,
        secondary=windows[1] if len(windows) > 1 else None,
        tertiary=windows[2] if len(windows) > 2 else None,
        credits_remaining=int(remaining) if remaining is not None else None,
        updated_at=datetime.now(timezone.utc),
    )


def fetch_kiro_usage() -> list[ProviderUsage]:
    cfg = _load_kiro_config()
    error = _missing_config_error(cfg)
    if error:
        return [ProviderUsage(provider="kiro", source="kiro-web-api", error=error)]

    body = _cbor_encode(
        {
            "origin": "KIRO_IDE",
            "isEmailRequired": True,
            "profileArn": cfg["profileArn"],
        }
    )
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/cbor",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate",
        "Referer": KIRO_REFERER,
        "amz-sdk-invocation-id": str(uuid.uuid4()),
        "amz-sdk-request": "attempt=1; max=1",
        "Authorization": cfg["authorization"],
        "Content-Type": "application/cbor",
        "smithy-protocol": "rpc-v2-cbor",
        "x-amz-user-agent": "aws-sdk-js/1.0.0 ua/2.1 os/Linux lang/js md/browser#Firefox_unknown m/N,M,E",
        "x-csrf-token": cfg["x-csrf-token"],
        "x-kiro-userid": cfg["x-kiro-userid"],
        "x-kiro-visitorid": cfg["x-kiro-visitorid"],
        "Origin": KIRO_ORIGIN,
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
        "Cookie": cfg["cookie"],
    }
    req = urllib.request.Request(KIRO_RPC_URL, data=body, headers=headers, method="POST")

    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            raw = response.read()
            if response.getheader("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        if exc.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        try:
            body_text = raw.decode("utf-8", "replace")[:300]
        except Exception:
            body_text = f"{len(raw)}B response"
        logger.warning("Kiro API HTTP %s: %s", exc.code, body_text)
        return [ProviderUsage(provider="kiro", source="kiro-web-api", error=f"Kiro API HTTP {exc.code}: {body_text}")]
    except urllib.error.URLError as exc:
        logger.warning("Kiro API network error: %s", exc.reason)
        return [ProviderUsage(provider="kiro", source="kiro-web-api", error=f"Kiro API network error: {exc.reason}")]
    except (TimeoutError, OSError) as exc:
        logger.warning("Kiro API timeout/OS error: %s", exc)
        return [ProviderUsage(provider="kiro", source="kiro-web-api", error=f"Kiro API timeout: {exc}")]

    try:
        data = _cbor_decode(raw)
    except _CborDecodeError as exc:
        logger.warning("Kiro API returned unsupported CBOR: %s", exc)
        return [ProviderUsage(provider="kiro", source="kiro-web-api", error=f"Kiro API CBOR parse error: {exc}")]

    usage = _parse_usage(data)
    if usage.error:
        logger.warning("%s", usage.error)
    else:
        logger.info("Kiro API: fetched usage successfully")
    return [usage]
