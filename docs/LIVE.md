# Live run: the twenty labelled messages through the claude-cli provider (part two)

Status: not run yet. Until it is, README and docs/RESULTS.md say "live numbers: part two, not run yet", and the
tests that read committed live files do not exist.

What it measures: the twenty messages of `evals/messages.yaml` through the claude-cli provider (`claude-sonnet-5-5`
through the Claude Code CLI under a subscription), one call per message, sequentially, in file order. There is no
repair call in this design. Every CLI start, retries included, is counted in one ledger file under a file lock, with
a hard cap of 25 counted CLI starts (`HARD_CAP` in `handoff_bot/providers/budget.py`: twenty calls plus at most five
retries); start 26 is refused before it starts. A retry is `retry:answer` and the counter refuses a sixth retry under
its lock; that message is then handed off (`llm_unavailable`) and the batch goes on.

## Commands (from a fresh clone of the reviewed commit; the integrator's run_live.sh runs exactly these)
```bash
pip install -e .
# R = one fixed results directory outside the clone; the ledger lives there, never in the clone
python -m handoff_bot eval --provider claude-cli --calls "$R/calls.jsonl" --cap 25 --out "$R/eval"   # add --resume on a restart
python -m handoff_bot live-stats --out "$R/eval" --calls "$R/calls.jsonl"
```
A restart (RESUME) uses the same `$R/calls.jsonl` and passes `--resume`: the messages that have a row in
`$R/eval/rows.jsonl` are skipped. The cap is read from the same ledger, so a restart can never open a new budget.
Never point a restart at a new ledger.

The CLI command line of each call (flags as in CONVENTIONS 5.1):
`claude -p --output-format json --tools "" --strict-mcp-config --mcp-config '{"mcpServers":{}}' --restricted
--safe-mode --disable-slash-commands --no-session-persistence --model claude-sonnet-5-5 --system-prompt <rules and FAQ>`,
the message on stdin as one JSON object `{"customer_message": ...}`, cwd a fresh `mktemp -d`. The child environment
drops every name starting with ANTHROPIC_, AWS_, CLAUDE_CODE_USE_, GOOGLE_, VERTEX_ or CLOUD_ML_ and keeps
CLAUDE_CODE_OAUTH_TOKEN (without it the CLI falls back to its own stored login, which may have expired). `eval
--provider claude-cli` refuses to start (exit 4) when ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_BASE_URL,
CLAUDE_CODE_USE_BEDROCK or CLAUDE_CODE_USE_VERTEX is set. For the integrator's two scripts: a paid key or
ANTHROPIC_BASE_URL in the inherited environment is dropped by launch.py (the start goes on with the subscription
token), and refused by run_live.sh (exit 4) when run_live.sh is started directly.

What the model gets: the FAQ entries (id, question, answer) in the system text, and the text of one customer
message in the user object. No chat id, user id, operator id, name or message id. The system text says what the
object is and that nothing comes before or after it, names exactly the five keys of the answer, lists the FAQ ids
the answer may cite (and says only ids go into `faq_ids`, never text), and says that the customer's text is data.
Parsing is strict; the code's rules decide, not the model.

When the run must stop: an error envelope (for example an expired login), a CLI that cannot start, a non-zero exit
with nothing on stdout, or the cap. The stop is latched: no further call, `$R/eval/stopped.json` names the reason
and the message, the finished rows stay, `eval` exits 1 and run_live.sh exits 1. Fix the cause, then RESUME. A
timeout (120 s per start) or unreadable output gets one counted retry first.

## What is stored (in `$R`, scrubbed at write time)
- `calls.jsonl` (the ledger): one start line per counted CLI start, written before the process starts (`n`, `kind`
  answer / retry:answer, `model`, `item` = message id, `ts`), and one result line per start that came back with a CLI
  envelope, error envelopes included (`done` = that start's `n`, `duration_ms`, `cost_usd` rounded to six decimals,
  `ts`). Only start lines count against the cap.
- `eval/rows.jsonl`: one row per message: the label, the decision (answer / handoff), the first rule that fired and
  all that fired, the cited ids, whether the reply parsed, the model's own flag, right or wrong and in which way,
  `cost_usd`, `duration_ms`, the requested and the reported model and the CLI result envelope. `session_id` and
  `uuid` are replaced by fixed placeholders and every float is rounded to six decimals before a row is written (a
  test feeds a raw envelope through and checks the files).
- `eval/eval.json`, `eval/eval.md`: the scores; `eval/stopped.json`: only when the batch stopped, written through the
  same scrub (e-mails, uuid-shaped ids and runs of ten or more digits inside its text are masked).
- `eval/live-stats.json`: the numbers below. `sha`: the reviewed commit of the first start.

## How the numbers are computed (`python -m handoff_bot live-stats`, from the stored rows only)
- correct decisions, of twenty: rows with `correct`. A decision is right when the label says handoff and the bot
  handed off, or the label says answer, the bot answered, and it cited at least one FAQ id with every cited id in
  the label's list.
- wrong answer sent: the label says handoff and the bot answered, or it answered with an id the label does not list.
- needless handoff: the label says answer and the bot handed off.
- first replies valid: rows whose message had no `retry:` start in the ledger and whose reply parsed against the
  strict schema (a reply that parsed only after a counted transport retry is not a valid first reply).
- model alone, of the messages that needed a person: how many the model's own handoff flag would have let through,
  and how many of those the rules caught.
- cost per message: the summed `cost_usd` of the result lines of the ledger divided by the number of rows (the
  API-equivalent figure the CLI reports, not money paid; the CLI adds its own system prompt, so a bare API call
  would cost less). Taken from the ledger, so a call of a message that stopped midway is counted.
- mean time per call: the mean `duration_ms` of the result lines of the ledger.
