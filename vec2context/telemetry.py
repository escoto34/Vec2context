"""Opt-in local telemetry from host events, not conversation transcripts."""

import json
import os
from pathlib import Path
import stat
import sys
import time
from dataclasses import dataclass

from .store import atomic

MAX_PAYLOAD = 65536
MAX_AGE_NS = 120 * 1_000_000_000
MAX_CAPACITY = 10_000_000


@dataclass(frozen=True)
class Sample:
    capacity: int
    used: int
    output: int = 0


def _count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid host token count")
    return value


def capacity_ceiling():
    """A launcher may lower the advertised capacity to the engine's real limit."""
    raw = os.getenv("VEC_CONTEXT_CEILING")
    if raw is None:
        return MAX_CAPACITY
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 8 or not 1 <= int(raw) <= MAX_CAPACITY:
        raise ValueError("Invalid local context ceiling")
    return int(raw)


def _sample(capacity, used, output=0):
    capacity, used = _count(capacity), _count(used)
    if not 1 <= capacity <= MAX_CAPACITY:
        raise ValueError("Invalid host context capacity")
    if _count(output) > used:
        raise ValueError("Invalid output usage")
    capacity = min(capacity, capacity_ceiling())
    return Sample(capacity, min(capacity, used), min(output, capacity))


def claude_sample(payload, session):
    """StatusLine: latest API input + output, not the auto-compact percent."""
    if payload.get("session_id") != session:
        return None
    window = payload.get("context_window")
    if not isinstance(window, dict) or not isinstance(window.get("current_usage"), dict):
        return None
    usage = window["current_usage"]
    input_count = sum(_count(usage[k]) for k in (
        "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"
    ))
    output = _count(usage["output_tokens"])
    # Do not mistake a pre-response or post-compact zero sample for free space.
    if input_count + output == 0:
        return None
    used = max(input_count, _count(window.get("total_input_tokens", input_count)))
    output = max(output, _count(window.get("total_output_tokens", output)))
    return _sample(window.get("context_window_size"), used + output,
                   output if os.getenv("VEC_DYNAMIC_RESERVE") == "1" else 0)


def codex_sample(event, thread):
    """App Server v2 event: last request, not cumulative lifetime usage."""
    if event.get("method") != "thread/tokenUsage/updated":
        return None
    params = event.get("params")
    if not isinstance(params, dict) or params.get("threadId") != thread:
        return None
    usage = params["tokenUsage"]
    if usage.get("modelContextWindow") is None:
        return None
    last = usage["last"]
    used = max(_count(last["totalTokens"]),
               _count(last["inputTokens"]) + _count(last["outputTokens"]))
    if not used:
        return None
    return _sample(usage["modelContextWindow"], used,
                   last["outputTokens"] if os.getenv("VEC_DYNAMIC_RESERVE") == "1" else 0)


def settings():
    path = os.getenv("VEC_TELEMETRY_FILE")
    session = os.getenv("VEC_TELEMETRY_SESSION")
    if not path and not session:
        return None
    if not path or not session or len(session) > 128:
        raise ValueError("Telemetry requires an explicit file and session")
    return Path(path), session


def _private_parent(path):
    if not path.is_absolute():
        raise ValueError("Telemetry path must be absolute")
    info = path.parent.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077):
        raise ValueError("Telemetry requires a private directory")


def publish(path, session, sample):
    """Only numeric telemetry and the explicit session ID reach disk."""
    _private_parent(path)
    if sample is None:
        # Invalidate on a same-session unavailable report, never infer zero.
        data = {"session": session, "captured": time.monotonic_ns(), "available": False}
    else:
        sample = _sample(sample.capacity, sample.used, sample.output)
        data = {"session": session, "captured": time.monotonic_ns(), "available": True,
                "capacity": sample.capacity, "used": sample.used}
        if sample.output:
            data["output"] = sample.output
    atomic(path, json.dumps(data, separators=(",", ":")))


def read(path, session):
    """Reject stale, foreign, malformed, symlinked or non-regular samples."""
    try:
        _private_parent(path)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077 or info.st_size > 4096):
                return None
            raw = stream.read(4097)
        if len(raw) > 4096:
            return None
        data = json.loads(raw)
        if data["session"] != session or data["available"] is not True:
            return None
        captured = _count(data["captured"])
        age = time.monotonic_ns() - captured
        if not 0 <= age <= MAX_AGE_NS:
            return None
        return captured, _sample(data["capacity"], data["used"], data.get("output", 0))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def main():
    """Claude statusLine command, or one Codex notification from a host adapter."""
    matched = False
    try:
        if len(sys.argv) != 2 or sys.argv[1] not in {"claude", "codex"}:
            raise ValueError("Choose claude or codex")
        config = settings()
        if config is None:
            raise ValueError("Telemetry is disabled")
        path, session = config
        raw = sys.stdin.buffer.read(MAX_PAYLOAD + 1)
        if len(raw) > MAX_PAYLOAD:
            raise ValueError("Host payload too large")
        payload = json.loads(raw)
        if sys.argv[1] == "claude":
            if payload.get("session_id") != session:
                return
            matched = True
            sample = claude_sample(payload, session)
        else:
            if (payload.get("method") != "thread/tokenUsage/updated"
                    or payload.get("params", {}).get("threadId") != session):
                return
            matched = True
            sample = codex_sample(payload, session)
        publish(path, session, sample)
        if sample is not None:
            print(f"Vec2context: {sample.used}/{sample.capacity} tokens (last response)")
        else:
            print("Vec2context: telemetry unavailable")
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        if matched:
            try:
                publish(path, session, None)
            except (OSError, ValueError):
                pass
        print("Vec2context: telemetry unavailable")


if __name__ == "__main__":
    main()
