#!/usr/bin/env python3
"""Show your Codex CLI plan usage (rate limits) from local session logs.

The Codex CLI writes a "rate_limits" object into its session rollout files
(JSONL). This script finds the newest one and prints it as a single JSON line.
No network access, no API key, standard library only.

Exit codes: 0 usage found, 2 no rate limit data or invalid arguments.
"""
import argparse
import json
import math
import os
import sys
import time

__version__ = "1.0.1"


def default_sessions_dir():
    """CODEX_SESSIONS_DIR, else $CODEX_HOME/sessions, else ~/.codex/sessions."""
    if os.environ.get("CODEX_SESSIONS_DIR"):
        return os.environ["CODEX_SESSIONS_DIR"]
    home = os.environ.get("CODEX_HOME") or os.path.join("~", ".codex")
    return os.path.join(home, "sessions")


def newest_logs(root, limit):
    """Return up to `limit` .jsonl files under root, newest first."""
    found = []
    for base, _dirs, files in os.walk(os.path.expanduser(root)):
        for name in files:
            path = os.path.join(base, name)
            if name.endswith(".jsonl") and os.path.isfile(path):
                try:
                    found.append((os.path.getmtime(path), path))
                except OSError:
                    continue
    return [path for _mtime, path in sorted(found, reverse=True)[:limit]]


def finite_number(value):
    """Return value if it is a finite int/float (not bool), else None."""
    return value if type(value) is int or (type(value) is float and math.isfinite(value)) else None


def rate_limit_snapshots(lines):
    """Yield the time and data of each complete plan-bucket snapshot."""
    for line in lines:
        if b'"rate_limits"' not in line:
            continue
        try:
            event = json.loads(line)
            payload = event.get("payload")
        except (ValueError, AttributeError, RecursionError):
            continue
        if not isinstance(payload, dict) or payload.get("type") != "token_count":
            continue
        data = payload.get("rate_limits")
        if not isinstance(data, dict) or data.get("limit_id") not in (None, "codex"):
            continue
        if any(isinstance(data.get(k), dict) and finite_number(data[k].get("used_percent")) is not None
               for k in ("primary", "secondary")):
            stamp = event.get("timestamp")  # always UTC in one format, so text order is time order
            yield stamp if isinstance(stamp, str) else "", data


def window(data):
    """Normalize one limit window (primary = short window, secondary = weekly)."""
    if not isinstance(data, dict):
        return None
    resets_at = finite_number(data.get("resets_at"))
    resets_at_utc = None
    if resets_at is not None:
        try:
            resets_at_utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(resets_at))
        except (OverflowError, OSError, ValueError):
            pass
    return {
        "used_percent": finite_number(data.get("used_percent")),
        "window_minutes": finite_number(data.get("window_minutes")),
        "resets_at_utc": resets_at_utc,
    }


def read_usage(root, limit=20):
    """Return the newest usage snapshot from the selected logs, or None."""
    newest = None
    for path in reversed(newest_logs(root, limit)):
        try:
            mtime = os.path.getmtime(path)
            with open(path, "rb") as fh:
                for stamp, data in rate_limit_snapshots(fh):
                    if newest is None or stamp >= newest[0]:  # a tie goes to the last line of the newest log
                        newest = stamp, data, path, mtime
        except OSError:
            continue
    if newest is None:
        return None
    _, data, path, mtime = newest
    credits = data.get("credits")
    balance = credits.get("balance") if isinstance(credits, dict) else None
    return {
        "source": path,
        "log_age_minutes": int((time.time() - mtime) / 60),
        "limit_id": data.get("limit_id"),
        "primary": window(data.get("primary")),
        "secondary": window(data.get("secondary")),
        "credits_balance": balance if isinstance(balance, str) else finite_number(balance),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Show Codex CLI plan usage from local session logs.")
    parser.add_argument("--sessions-dir", default=default_sessions_dir(),
                        help="Codex sessions directory (default: $CODEX_SESSIONS_DIR, "
                             "else $CODEX_HOME/sessions, else ~/.codex/sessions)")
    parser.add_argument("--limit", type=int, default=20,
                        help="how many of the newest log files to search (default: 20)")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    if args.limit < 1:
        parser.error("--limit must be at least 1")

    usage = read_usage(args.sessions_dir, args.limit)
    if usage is None:
        print(json.dumps({"error": "no rate_limits found", "sessions_dir": args.sessions_dir}))
        return 2
    print(json.dumps(usage, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
