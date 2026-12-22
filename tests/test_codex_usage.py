import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import codex_usage

SCRIPT = os.path.join(HERE, "..", "codex_usage.py")
FIXTURE = os.path.join(HERE, "fixtures", "sessions")


def cli(*args, env=None):
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True,
                          env=env, timeout=10)


def run(*args, env=None):
    proc = cli(*args, env=env)
    return proc.returncode, json.loads(proc.stdout)


def snapshot(used, timestamp="2026-01-15T09:00:00Z", **limits):
    return {"timestamp": timestamp, "payload": {"type": "token_count", "rate_limits": {
        "primary": {"used_percent": used}, **limits,
    }}}


def write_log(path, *events, mtime=None):
    path.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))


class CodexUsageTest(unittest.TestCase):
    def test_reads_last_complete_record(self):
        code, out = run("--sessions-dir", FIXTURE)
        self.assertEqual(code, 0)
        self.assertEqual(out["primary"], {"used_percent": 42.5, "window_minutes": 300,
                                          "resets_at_utc": "2026-01-15T12:00:00Z"})
        self.assertEqual(out["secondary"]["used_percent"], 17.0)
        self.assertEqual(out["credits_balance"], "0")
        self.assertIsNone(out["limit_id"])

    def test_env_variable_sets_directory(self):
        code, out = run(env=dict(os.environ, CODEX_SESSIONS_DIR=FIXTURE))
        self.assertEqual(code, 0)
        self.assertEqual(out["primary"]["used_percent"], 42.5)

    def test_no_logs_exits_2(self):
        with tempfile.TemporaryDirectory() as empty:
            code, out = run("--sessions-dir", empty)
        self.assertEqual(code, 2)
        self.assertIn("error", out)

    def test_newest_snapshot_beats_newest_file(self):
        with tempfile.TemporaryDirectory() as root:
            resumed = Path(root) / "resumed.jsonl"
            recent = Path(root) / "recent.jsonl"
            write_log(resumed, snapshot(10, "2026-01-15T01:00:00Z"),
                      {"timestamp": "2026-01-15T10:00:00Z", "payload": {"type": "message"}},
                      mtime=1768471200)
            write_log(recent, snapshot(95, "2026-01-15T09:00:00Z"), mtime=1768467600)
            code, out = run("--sessions-dir", root)
        self.assertEqual(code, 0)
        self.assertEqual(out["source"], str(recent))
        self.assertEqual(out["primary"]["used_percent"], 95)

    def test_newest_snapshot_wins_inside_one_log(self):
        with tempfile.TemporaryDirectory() as root:
            write_log(Path(root) / "example.jsonl", snapshot(95, "2026-01-15T09:00:00.124Z"),
                      snapshot(10, "2026-01-15T09:00:00.123Z"), snapshot(1, None))
            code, out = run("--sessions-dir", root)
        self.assertEqual(code, 0)
        self.assertEqual(out["primary"]["used_percent"], 95)

    def test_tie_between_logs_goes_to_the_newest_log(self):
        with tempfile.TemporaryDirectory() as root:
            write_log(Path(root) / "a.jsonl", snapshot(10), mtime=1768471200)
            write_log(Path(root) / "b.jsonl", snapshot(95), mtime=1768474800)
            code, out = run("--sessions-dir", root)
        self.assertEqual(code, 0)
        self.assertEqual(out["primary"]["used_percent"], 95)

    def test_last_line_wins_for_tied_and_undated_records(self):
        for timestamp in ("2026-01-15T09:00:00Z", ""):
            with self.subTest(timestamp=timestamp), tempfile.TemporaryDirectory() as root:
                write_log(Path(root) / "example.jsonl", snapshot(10, timestamp), snapshot(95, timestamp))
                code, out = run("--sessions-dir", root)
                self.assertEqual(code, 0)
                self.assertEqual(out["primary"]["used_percent"], 95)

    def test_huge_reset_keeps_usage(self):
        with tempfile.TemporaryDirectory() as root:
            event = snapshot(42)
            event["payload"]["rate_limits"]["primary"]["resets_at"] = 10 ** 400
            write_log(Path(root) / "example.jsonl", event)
            code, out = run("--sessions-dir", root)
        self.assertEqual(code, 0)
        self.assertEqual(out["primary"]["used_percent"], 42)
        self.assertIsNone(out["primary"]["resets_at_utc"])

    def test_nan_balance_becomes_null(self):
        with tempfile.TemporaryDirectory() as root:
            write_log(Path(root) / "example.jsonl", snapshot(42, credits={"balance": float("nan")}))
            code, out = run("--sessions-dir", root)
        self.assertEqual(code, 0)
        self.assertIsNone(out["credits_balance"])

    def test_codex_bucket_is_accepted(self):
        with tempfile.TemporaryDirectory() as root:
            write_log(Path(root) / "example.jsonl", snapshot(42, limit_id="codex"))
            code, out = run("--sessions-dir", root)
        self.assertEqual(code, 0)
        self.assertEqual(out["limit_id"], "codex")

    def test_limit_searches_most_recently_modified_file(self):
        with tempfile.TemporaryDirectory() as root:
            older = Path(root) / "older.jsonl"
            newer = Path(root) / "newer.jsonl"
            write_log(older, snapshot(95, "2026-01-15T09:00:00Z"), mtime=1768471200)
            write_log(newer, snapshot(10, "2026-01-15T01:00:00Z"), mtime=1768474800)
            code, out = run("--sessions-dir", root, "--limit", "1")
        self.assertEqual(code, 0)
        self.assertEqual(out["source"], str(newer))
        self.assertEqual(out["primary"]["used_percent"], 10)

    def test_falls_back_to_older_file_and_reports_its_age(self):
        with tempfile.TemporaryDirectory() as root:
            now = int(time.time())
            valid = Path(root) / "valid.jsonl"
            write_log(valid, snapshot(42), mtime=now - 450)
            write_log(Path(root) / "empty.jsonl", mtime=now - 30)
            code, out = run("--sessions-dir", root)
            limited_code, limited_out = run("--sessions-dir", root, "--limit", "1")
        self.assertEqual(code, 0)
        self.assertEqual(out["source"], str(valid))
        self.assertEqual(out["log_age_minutes"], 7)
        self.assertEqual(limited_code, 2)
        self.assertIn("error", limited_out)

    def test_codex_home_sets_directory(self):
        with tempfile.TemporaryDirectory() as root:
            sessions = Path(root) / "sessions"
            sessions.mkdir()
            write_log(sessions / "example.jsonl", snapshot(42))
            env = dict(os.environ, CODEX_HOME=root)
            env.pop("CODEX_SESSIONS_DIR", None)
            code, out = run(env=env)
        self.assertEqual(code, 0)
        self.assertEqual(out["primary"]["used_percent"], 42)

    def test_limit_must_be_positive(self):
        for limit in ("0", "-1"):
            with self.subTest(limit=limit):
                proc = cli("--sessions-dir", FIXTURE, "--limit", limit)
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(proc.stdout, "")
                self.assertIn("--limit must be at least 1", proc.stderr)

    def test_skips_record_when_decoder_reaches_recursion_limit(self):
        with tempfile.TemporaryDirectory() as root:
            write_log(Path(root) / "example.jsonl", snapshot(42), snapshot(95))
            with mock.patch.object(codex_usage.json, "loads", side_effect=[RecursionError(), snapshot(42)]):
                out = codex_usage.read_usage(root)
        self.assertEqual(out["primary"]["used_percent"], 42)

    def test_non_regular_entry_does_not_count_toward_limit(self):
        with tempfile.TemporaryDirectory() as root:
            valid = Path(root) / "valid.jsonl"
            other = Path(root) / "other.jsonl"
            write_log(valid, snapshot(42), mtime=1768471200)
            write_log(other, snapshot(95), mtime=1768474800)
            with mock.patch.object(codex_usage.os.path, "isfile", side_effect=lambda path: Path(path) != other):
                out = codex_usage.read_usage(root, limit=1)
        self.assertEqual(out["source"], str(valid))
        self.assertEqual(out["primary"]["used_percent"], 42)


if __name__ == "__main__":
    unittest.main()
