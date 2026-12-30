# codex-usage

[![CI](https://github.com/AndiF1208/codex-usage/actions/workflows/ci.yml/badge.svg)](https://github.com/AndiF1208/codex-usage/actions/workflows/ci.yml)

**Check how much of your OpenAI Codex CLI plan limit you have used, from the terminal, without an API key.** `codex-usage` reads the rate limit data that the Codex CLI already writes to its local session logs and prints it as one line of JSON: used percent for the 5-hour window and the weekly window, when each window resets, and your credits balance.

This is an independent project and is not affiliated with OpenAI.

- Offline: reads local files only, no network calls, no login, no API key
- One file, Python 3.8+ standard library, no dependencies
- Script-friendly JSON output and exit codes for status bars, cron jobs and CI

## Quick start

```bash
curl -O https://raw.githubusercontent.com/AndiF1208/codex-usage/main/codex_usage.py
python3 codex_usage.py
```

Or clone the repository:

```bash
git clone https://github.com/AndiF1208/codex-usage.git
python3 codex-usage/codex_usage.py
```

Example output (formatted here for reading; the script prints one line):

```json
{
  "source": "/home/example/.codex/sessions/2026/01/15/rollout-2026-01-15T09-00-00-example.jsonl",
  "log_age_minutes": 3,
  "limit_id": null,
  "primary":   {"used_percent": 42.5, "window_minutes": 300,   "resets_at_utc": "2026-01-15T12:00:00Z"},
  "secondary": {"used_percent": 17.0, "window_minutes": 10080, "resets_at_utc": "2026-01-21T08:00:00Z"},
  "credits_balance": "0"
}
```

`primary` is the short window (usually 5 hours, 300 minutes). `secondary` is the weekly window (10080 minutes). A field is `null` when the log does not contain it. `limit_id` names the limit bucket the values come from: `null` or `"codex"` is the plan-wide bucket; model-specific buckets are ignored.

With the default sessions folder, `source` includes the full home directory path, which may contain your local username. Redact the path before sharing output.

## Options

| Option | Default | Meaning |
| --- | --- | --- |
| `--sessions-dir DIR` | see below | Folder with Codex session logs (`*.jsonl`, searched recursively) |
| `--limit N` | `20` | How many of the newest log files to search (at least 1) |
| `--version` | | Print the version |

The sessions folder is chosen in this order:

1. `--sessions-dir`
2. the `CODEX_SESSIONS_DIR` environment variable
3. `$CODEX_HOME/sessions` if `CODEX_HOME` is set
4. `~/.codex/sessions` (the Codex CLI default)

- Exit `0` means usage was found.
- Exit `2` with a JSON object containing an `error` field on stdout means no searched log contained rate limit data.
- Exit `2` with a usage error on stderr and empty stdout means the command-line arguments were invalid.

## Use it in scripts

Show only the 5-hour usage with `jq`:

```bash
python3 codex_usage.py | jq '.primary.used_percent'
```

Warn when the weekly window is above 80 %:

```bash
python3 codex_usage.py | jq -e '.secondary.used_percent > 80' >/dev/null && echo "Codex weekly limit almost used"
```

## How it works

While you use the Codex CLI, it records `token_count` events in rollout files under `~/.codex/sessions/YYYY/MM/DD/`. When the server reports plan usage, the event can carry a `rate_limits` snapshot. Which fields it contains (one or both windows, credits) depends on your plan and Codex version, so any field may be `null`.

`codex-usage` uses modification time to select up to `--limit` log files. It looks for complete `token_count` snapshots from the plan bucket with at least one numeric `used_percent` and returns the one with the latest event timestamp. For tied timestamps, or when no snapshot has a usable timestamp, it uses the search order and takes the last matching line in the first eligible file. Unreadable and non-regular files, malformed lines, other event types, model-specific buckets and empty snapshots are skipped.

`log_age_minutes` is the age of the chosen file's last modification, not the exact time of the snapshot. The values are saved copies from an earlier Codex request, not a live query.

## FAQ

### How do I check my Codex CLI usage limit?

Run `python3 codex_usage.py`. It prints the used percent of your 5-hour and weekly Codex limits and when they reset, from the newest snapshot in the searched logs. For a fresh value from the server, use `/status` inside an interactive Codex session; this tool is for reading the last saved value from scripts, without starting Codex.

### Does it need an OpenAI API key or internet access?

No. It only reads files the Codex CLI has already written on your machine.

### Why does it say "no rate_limits found"?

Either the sessions folder is wrong, or no recent session has received rate limit data yet. Run one Codex request, or point the tool at the right folder with `--sessions-dir` or `CODEX_SESSIONS_DIR`. If you have many sessions without limit data, raise `--limit`. Only uncompressed `.jsonl` files are searched; compressed `.jsonl.zst` rollouts are skipped, even if they hold a newer snapshot.

### What do primary and secondary mean?

They are the two rate limit windows of a ChatGPT plan used with Codex: `primary` is the rolling short window (300 minutes), `secondary` is the weekly window (10080 minutes).

### Is the number live?

No. It is the last snapshot saved in your session logs. `log_age_minutes` shows how long ago that log file was last written; if it is large, your real usage may have changed since.

### Where can I see announced Codex limit resets?

[LimitSlate](https://limitslate.com), a free website by the same author, lists them with the time and the source post.

### Does it work on macOS, Linux and Windows?

Yes, anywhere Python 3.8 or newer runs. On Windows the default folder is `%USERPROFILE%\.codex\sessions`.

### Does it send or change anything?

No. It opens the log files read-only and prints to standard output.

## Tests

```bash
python3 -m unittest discover -s tests
```

The tests use synthetic logs, including a fixture in `tests/fixtures/`.

## License

MIT. See [LICENSE](LICENSE).
