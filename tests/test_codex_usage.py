import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "codex_usage.py")
FIXTURE = os.path.join(HERE, "fixtures", "sessions")


def run(*args, env=None):
    proc = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, env=env)
    return proc.returncode, json.loads(proc.stdout)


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


if __name__ == "__main__":
    unittest.main()
