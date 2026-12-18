# Live run: the twenty labelled messages through the claude-cli provider (run on 2026-12-18)

Status: run on 2026-12-18, once, from a fresh `--no-local` clone of the reviewed commit (4e8b3a5); the files are in
results/live/run-1/, the command output in results/live/run-log.txt, the numbers in docs/RESULTS.md (R12 to R23) and README.
The plan and the rules below are what the run followed.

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

## What happened (run on 2026-12-18)
One run of the commands above, from 15:11 to 15:12 UTC, from a fresh clone of commit 4e8b3a5, with its own counter (cap 25), `claude-sonnet-5-5`
through the Claude Code CLI 2.1.318 on the subscription (not the paid API), on `evals/messages.yaml`. It was not repeated.

| Number | Value | RESULTS row |
|---|---|---|
| messages done, of twenty | 20/20 | R12 |
| correct handoff decisions | 18/20 | R13 |
| wrong answer sent (an extra cited entry counts) | 2 | R14 |
| needless handoff | 0 | R15 |
| first replies valid (parsed, no retry) | 20/20 | R16 |
| handed off by the model's own flag (reason model_handoff) | 5 | R17 |
| handed off by the sensitive-topic list (reason sensitive_topic) | 3 | R18 |
| handed off by a request for a person (reason wants_human) | 2 | R19 |
| retries (timeout or unreadable output) | 0 | R20 |
| counted calls, of the cap of 25 | 20/25 | R21 |
| cost per message | 0.003658 | R22 |
| mean time per call as reported by the CLI | 1710 | R23 |

Costs are the API-equivalent figure reported by the CLI, not money paid.

The two misses, from `results/live/run-1/eval/rows.jsonl`: M01 (label F01, delivery time) cited F01 and F02 (delivery time and
delivery cost); M03 (label F03, countries) cited F03, F01 and F02 (countries, delivery time and delivery cost). `judge` in
`handoff_bot/evaluate.py` counts an answer whose cited ids are not all inside the label's FAQ ids as `wrong_answer_sent`, so both are
wrong answers sent (R14), not needless handoffs. The ten messages labelled handoff were all handed off, each with a reason; none got an
answer.

Reading: twenty synthetic messages written for this repo; one run, one model, no repeat, no spread. 18/20 decisions were right; no
message that needed a person got an answer, and there was no needless handoff. The scorer stays strict, as written before the run (an
answer must stand on the label's entries only). A looser rule (at least one label entry cited) would count both misses as right; this
repo does not switch rules after seeing a run (docs/DECISIONS.md). What the run does not show: real customers, an operator in the loop,
Telegram itself (the Telegram side was the fake session); the cost is an API-equivalent figure.

Not copied into the repo: `run.lock` (the file lock) and the work clone. `results/live/run-log.txt` says what was left out of the log.
