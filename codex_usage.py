#!/usr/bin/env python3
"""Show your Codex CLI plan usage (rate limits) from local session logs.

The Codex CLI writes a "rate_limits" object into its session rollout files
(JSONL). This script finds the newest one and prints it as a single JSON line.
No network access, no API key, standard library only.

Exit codes: 0 usage found, 2 no recent log contains rate limit data.
"""
import argparse
import json
import os
import sys
import time

__version__ = "1.0.0"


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
            if name.endswith(".jsonl"):
                path = os.path.join(base, name)
                try:
                    found.append((os.path.getmtime(path), path))
                except OSError:
                    continue
    return [path for _mtime, path in sorted(found, reverse=True)[:limit]]


def last_rate_limits(raw):
    """Return rate_limits from the last complete token_count event with a usable window, or None."""
    for line in reversed(raw.splitlines()):
        if b'"rate_limits"' not in line:
            continue
        try:
            payload = json.loads(line).get("payload")
        except (ValueError, AttributeError):
            continue
        if not isinstance(payload, dict) or payload.get("type") != "token_count":
            continue
        data = payload.get("rate_limits")
        if isinstance(data, dict) and any(isinstance(data.get(k), dict) for k in ("primary", "secondary")):
            return data
    return None


def window(data):
    """Normalize one limit window (primary = short window, secondary = weekly)."""
    if not isinstance(data, dict):
        return None
    resets_at = data.get("resets_at")
    resets_at_utc = None
    if isinstance(resets_at, (int, float)) and not isinstance(resets_at, bool):
        try:
            resets_at_utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(resets_at))
        except (OverflowError, OSError, ValueError):
            pass
    return {
        "used_percent": data.get("used_percent"),
        "window_minutes": data.get("window_minutes"),
        "resets_at_utc": resets_at_utc,
    }


def read_usage(root, limit=20):
    """Return the usage summary from the newest log that has rate limits, or None."""
    for path in newest_logs(root, limit):
        try:
            with open(path, "rb") as fh:
                data = last_rate_limits(fh.read())
            mtime = os.path.getmtime(path)
        except OSError:
            continue
        if data is None:
            continue
        credits = data.get("credits")
        return {
            "source": path,
            "log_age_minutes": int((time.time() - mtime) / 60),
            "primary": window(data.get("primary")),
            "secondary": window(data.get("secondary")),
            "credits_balance": credits.get("balance") if isinstance(credits, dict) else None,
        }
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Show Codex CLI plan usage from local session logs.")
    parser.add_argument("--sessions-dir", default=default_sessions_dir(),
                        help="Codex sessions directory (default: $CODEX_SESSIONS_DIR, "
                             "else $CODEX_HOME/sessions, else ~/.codex/sessions)")
    parser.add_argument("--limit", type=int, default=20,
                        help="how many of the newest log files to search (default: 20)")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)

    usage = read_usage(args.sessions_dir, args.limit)
    if usage is None:
        print(json.dumps({"error": "no rate_limits found", "sessions_dir": args.sessions_dir}))
        return 2
    print(json.dumps(usage))
    return 0


if __name__ == "__main__":
    sys.exit(main())
