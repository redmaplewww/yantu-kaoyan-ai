"""Read-only Chromium LevelDB reader for ZCode's ``zcode-v4-last-session`` workspace key."""

from __future__ import annotations

import os
import re
import struct
import urllib.parse
from pathlib import Path

BLOCK_SIZE = 32768
KEY_PREFIX = "zcode-v4-last-session:v1:"
_SESSION_RE = re.compile(r"sess_[0-9a-fA-F-]{36}")
_MAX_CACHE = 8
_CACHE: dict[str, tuple[tuple[int, int], bytes]] = {}


def leveldb_dir() -> Path:
    """Resolve the Chromium Local Storage leveldb dir; ANCHORLINE_ZCODE_LEVELDB_DIR wins."""
    raw = os.environ.get("ANCHORLINE_ZCODE_LEVELDB_DIR", "").strip()
    if raw:
        return Path(raw).expanduser()
    appdata = os.environ.get("APPDATA", "").strip() or str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / "ZCode" / "session" / "Local Storage" / "leveldb"


def _read_bytes(path: Path) -> bytes:
    return path.read_bytes()


def _norm_workspace(raw: str) -> str:
    text = str(raw or "").strip().rstrip("\\/")
    return os.path.normcase(os.path.normpath(text)) if text else ""


def _varint(data: bytes, pos: int) -> tuple[int, int]:
    value = shift = 0
    while pos < len(data):
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7
        if shift > 63:
            break
    raise ValueError("truncated varint")


def _decode_key(raw: bytes) -> str:
    """Strip ``_`` / ``file://`` / ``\\x00`` / encoding marker, then URL-decode."""
    data = raw[1:] if raw.startswith(b"_") else raw
    if data.startswith(b"file://"):
        data = data[len(b"file://"):]
    if data[:1] == b"\x00":
        data = data[1:]
    encoding = "utf-8"
    if data[:1] == b"\x00":
        data, encoding = data[1:], "utf-16-le"
    elif data[:1] == b"\x01":
        data = data[1:]
    try:
        text = data.decode(encoding, errors="replace")
    except LookupError:
        text = data.decode("utf-8", errors="replace")
    return urllib.parse.unquote(text)


def _parse_batch(payload: bytes) -> list[tuple[int, bytes, bytes]]:
    """Decode one WriteBatch: <Q seq + <I count + tagged varint entries."""
    entries: list[tuple[int, bytes, bytes]] = []
    if len(payload) < 12:
        return entries
    count = struct.unpack_from("<I", payload, 8)[0]
    pos = 12
    for _ in range(count):
        tag = payload[pos]
        pos += 1
        if tag == 1:
            key_len, pos = _varint(payload, pos)
            key = payload[pos:pos + key_len]
            pos += key_len
            value_len, pos = _varint(payload, pos)
            entries.append((1, key, payload[pos:pos + value_len]))
            pos += value_len
        elif tag == 0:
            key_len, pos = _varint(payload, pos)
            entries.append((0, payload[pos:pos + key_len], b""))
            pos += key_len
        else:
            return []
    return entries


def _parse_log(data: bytes) -> dict[str, bytes]:
    """Walk 32KB blocks of ``<IHB`` FULL records and replay their WriteBatches in order."""
    mapping: dict[str, bytes] = {}
    pos = 0
    while pos + 7 <= len(data):
        block_offset = pos % BLOCK_SIZE
        if block_offset > BLOCK_SIZE - 7:
            pos += BLOCK_SIZE - block_offset
            continue
        _crc, length, kind = struct.unpack_from("<IHB", data, pos)
        if length == 0:
            pos += BLOCK_SIZE - block_offset
            continue
        if pos + 7 + length > len(data):
            break
        if kind == 1:
            try:
                entries = _parse_batch(data[pos + 7:pos + 7 + length])
            except (IndexError, ValueError, struct.error):
                entries = []
            for tag, key, value in entries:
                name = _decode_key(key)
                if tag == 1:
                    mapping[name] = value
                else:
                    mapping.pop(name, None)
        pos += 7 + length
    return mapping


def _extract_session(value: bytes) -> str:
    if not value:
        return ""
    for encoding in ("utf-8", "utf-16-le"):
        hits = _SESSION_RE.findall(value.decode(encoding, errors="ignore"))
        if hits:
            return str(hits[-1])
    return ""


def _matches(name: str, target: str) -> bool:
    if not name.startswith(KEY_PREFIX):
        return False
    return _norm_workspace(name[len(KEY_PREFIX):]) == target


def _lookup_log(data: bytes, target: str) -> str:
    found = ""
    for name, value in _parse_log(data).items():
        if _matches(name, target):
            found = _extract_session(value) or found
    return found


def _ldb_needles(raw_workspace: str) -> list[bytes]:
    base = str(raw_workspace).strip()
    variants = set()
    for suffix in (KEY_PREFIX + base, KEY_PREFIX + base.rstrip("\\/")):
        variants.update({suffix, suffix.replace("/", "\\"), urllib.parse.quote(suffix, safe="")})
    return [variant.encode("utf-8") for variant in variants if variant and variant != KEY_PREFIX]


def _lookup_ldb(data: bytes, raw_workspace: str) -> str:
    """SSTable fallback: scan every key occurrence and keep the last sess_* value in file order."""
    best_pos, found = -1, ""
    for needle in _ldb_needles(raw_workspace):
        start = data.find(needle)
        while start >= 0:
            if start >= best_pos:
                hits = _SESSION_RE.findall(data[start:start + 500].decode("utf-8", errors="replace"))
                if hits:
                    best_pos, found = start, str(hits[-1])
            start = data.find(needle, start + 1)
    return found


def _cached_bytes(path: Path) -> bytes:
    key = str(path)
    try:
        stat = path.stat()
    except OSError:
        return b""
    stamp = (stat.st_mtime_ns, stat.st_size)
    hit = _CACHE.get(key)
    if hit and hit[0] == stamp:
        return hit[1]
    try:
        data = _read_bytes(path)
    except OSError:
        return b""
    _CACHE[key] = (stamp, data)
    while len(_CACHE) > _MAX_CACHE:
        _CACHE.pop(next(iter(_CACHE)))
    return data


def _read_last_session(workspace_path: str) -> str:
    raw = str(workspace_path or "").strip()
    target = _norm_workspace(raw)
    if not raw or not target:
        return ""
    try:
        files = [p for p in leveldb_dir().iterdir() if p.is_file() and p.suffix.lower() in (".log", ".ldb")]
        files.sort(key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True)
    except (OSError, ValueError):
        return ""
    for path in files:
        data = _cached_bytes(path)
        if not data:
            continue
        found = _lookup_log(data, target) if path.suffix.lower() == ".log" else _lookup_ldb(data, raw)
        if found:
            return found
    return ""


def read_last_session(workspace_path: str) -> str:
    """Return the newest ``sess_*`` value stored for one workspace path; never raises."""
    try:
        return _read_last_session(workspace_path)
    except Exception:
        return ""


def cache_size() -> int:
    """Diagnostics helper: number of cached leveldb files."""
    return len(_CACHE)


def clear_cache() -> None:
    _CACHE.clear()
