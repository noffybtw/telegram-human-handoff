# telegram-human-handoff - a FAQ support bot that hands the chat to a human operator when it should not answer itself

## What it does
A small online shop gets the same questions all day (delivery, payment, invoices, passwords). A customer writes to the Telegram bot; the bot answers from a fixed FAQ and nothing else. When it should not answer on its own (the customer asks for a person, the topic is legal or about money or account security, no FAQ entry fits, or the model is unsure or broken), the bot opens a case card in an operator chat with Take and Close buttons. The operator takes it, replies, and closes it; until then the bot stays silent and makes no model call.

Everything in the repo is synthetic: the shop and its FAQ are invented, the twenty test messages were written by the author, and every chat, user and operator id is a short made-up number.

## Architecture
```mermaid
flowchart LR
  U[customer message] --> H[aiogram handler]
  H --> ST{chat state in SQLite: bot / waiting / human}
  ST -->|bot| LLM[model: answer + confidence + FAQ ids + handoff flag, strict pydantic]
  LLM --> D{rules by code}
  D -->|no rule fires| U2[answer to the customer]
  D -->|a rule fires| CARD[operator card: Take / Close]
  CARD --> OP[operator reply] --> U2
  ST -->|waiting or human: no model call| FW[forward to the case thread]
  FW --> OP
```
The model is called in exactly one place (`handoff_bot/answer.py`) and only when the chat is in `bot` state. The decision to send its answer is never the model's: `handoff_bot/rules.py` reads one table of thresholds and word lists and sends the answer text only when no rule fires. The state machine (`handoff_bot/states.py`, SQLite) allows four moves and raises on any other; Take is one transaction, so of two operators pressing it at once one wins and the other is told "already taken". Bot code runs in tests and in `simulate` against a fake Telegram session built on aiogram's own session class, so nothing needs a token or a network.

## Key decisions
| Decision | Options considered | Why this one | Trade-off |
|---|---|---|---|
| Rules by code decide the handoff; the model's flag is one input | trust the model's own handoff flag; a second model call as judge | the model's slips (a confident answer that cites nothing, an id that does not exist, a sensitive topic answered anyway) are caught by plain checks that cannot be talked around | the rules catch only what they describe; a wrong answer that cites a real entry and sounds sure is sent |
| Broken output is handed off, never repaired | one repair call as in the sibling repos | a repair call doubles the cost and delay of exactly the messages that are already odd; a person is the right fallback for a support chat | a model that often returns broken JSON means many handoffs and the eval shows it |
| SQLite for the chat state, one transaction per write | in-memory state; aiogram's FSM storage | a restart must not lose who is talking to a person; Take needs a real atomic winner; no server to run | one file and one writer at a time; no message text is stored, only ids, states, reasons and times |
| The model sees the FAQ and one message, nothing else | send the chat history, the user's name, ids | it needs nothing more to answer a FAQ question, and nothing private leaves the host | no follow-up questions: every message is answered on its own |
| Operators answer by replying inside the case thread | commands with case numbers; a web panel | one Telegram feature (reply), no extra syntax; the bot maps the replied-to message to the case | anyone who can write in the operator chat can press the buttons |
| Fake Telegram session and fake model by default | a mock library; a real test bot | the real handlers run against aiogram's own types and parsing with no token, and tests are offline by force | the Telegram shapes are docs-based, not captured from Telegram |

Longer notes: [docs/DECISIONS.md](docs/DECISIONS.md).

## How quality is checked
- Tests: unit (the rules table and each rule, the strict reply schema, the FAQ and the eval files, the state machine and the Take race with two threads and two connections, the callback parser, the budget counter), contract (the handlers against the fake Telegram session, update builders against fixtures, the claude-cli provider against an injected runner and the captured envelopes) and a privacy set; run with `pytest`: 271 [R1] tests passed on a fresh clone of the code commit (one skipped: the pin of the raw results, whose files come with the results commit), and 277 [R24] on a fresh clone of the commit that imported the live run (none skipped).
- Bad samples (tests/bad_samples/README.md): first, the model answers with high confidence that refunds are possible within a fixed period while the FAQ has no refund entry and the reply cites no entry: it is handed off and the customer never sees the promise; second, the model returns broken JSON: handed off, no crash, the customer gets the holding message; third, a customer message while the chat is in `human` state makes no model call and is forwarded to the operator. 5/5 [R2] bad-sample tests passed; `python -m handoff_bot bad-samples` runs all three: 3/3 [R3] caught (table: results/20261218-offline-fix/bad-samples.md).
- Eval: `python -m handoff_bot eval` scores the pipeline on twenty labelled synthetic messages, half to answer and half to hand off. With the fake provider the replies are scripted in `evals/fake-answers.yaml`, including the model's slips, so that run checks the rules and the plumbing, not any model. Last fake-provider run: 20/20 [R4] correct decisions, 0 [R5] wrong answers sent, 0 [R6] needless handoffs, 19/20 [R7] first replies parsed; the model's own handoff flag alone would have sent 5 [R8] answers that needed a person, and the rules handed off 5/5 [R9] of them. Full table: results/20261218-offline-fix/eval.md. The simulated day (fourteen steps, transcript in results/20261218-offline-fix/transcript.md) made 5 [R10] model calls, and 0 [R11] while a chat was in waiting or human state.
- Live run (docs/LIVE.md, files in results/live/run-1/, run on 2026-12-18): the same twenty messages through the claude-cli provider (`claude-sonnet-5-5` through the Claude Code CLI 2.1.318), one call per message, a hard cap on counted CLI starts. 20/20 [R12] messages done, 18/20 [R13] correct decisions, 2 [R14] wrong answers sent, 0 [R15] needless handoffs, 20/20 [R16] first replies valid, 0 [R20] retries, 20/25 [R21] counted calls of the cap. Every message labelled handoff was handed off with a reason: 5 [R17] by the model's own flag, 3 [R18] by the sensitive-topic list, 2 [R19] by a request for a person.
- Cost and latency of that run: 0.003658 [R22] USD per message and 1710 [R23] ms mean time per call. The cost is the API-equivalent cost reported by the Claude Code CLI; runs were made under a subscription, so it is not money paid. The CLI adds its own system prompt, so a bare API call would cost less.
- Reading of the live run: twenty synthetic messages written for this repo, one run, one model, no repeat, so no spread. 18/20 [R13] decisions were right, no message that needed a person got an answer, and there was no needless handoff. Both misses are answers that cited FAQ entries outside the label: M01 (delivery time) cited the delivery time and the delivery cost entries, M03 (countries) cited the countries, the delivery time and the delivery cost entries. The scorer stays as it was written before the run: an answer must stand on the label's entries only. A looser rule (at least one label entry cited) would count both as right; this repo does not switch rules after seeing a run (docs/DECISIONS.md). What the run does not show: real customers, an operator in the loop, or Telegram itself (the Telegram side was the fake session); the cost is an API-equivalent figure.
- CI: GitHub Actions, one offline job (ruff, format check, pytest, check_results), no secrets.

## Failure modes and limits
- The FAQ (an invented shop) and the twenty labelled messages were written by the author, who also wrote the rules, so the eval shows that the pipeline does what the rules say on that data, not how it behaves on real customers.
- The fake-provider eval uses replies written to include the model's slips; its score says nothing about any real model. The one live run is quoted above and shows how one model behaved on these twenty messages, once; it has no repeat and no spread, and it is not a measure of real customer traffic.
- The rules catch only what they describe. A request for a person is caught by a short list of English patterns (asking to talk to, want or get a human, person, operator or agent, or a message that is only that word); other wording is left to the model's own flag. The sensitive-topic list is a short fixed English list of word stems: plural, past and -ing forms are caught, other wording, other languages and misspellings pass it, and a name or a place that is one of the words is a needless handoff (a sister called Sue, the food court).
- The answer text is not checked against the cited FAQ entries: a confident answer that cites a real entry and promises more than it says, or cites a real but wrong entry, is sent.
- The bot reads text messages only; a photo or sticker gets a one-line notice and is not forwarded to the operator.
- Whoever can write in the operator chat can press Take and Close; there is no operator allowlist. The chat's membership is the access control.
- The Telegram shapes used by the fake session and the update fixtures come from the aiogram 3.34.0 types (docs-based, not captured from Telegram). `serve` was never run against the real Telegram API from this repo; no real Telegram run is in the results.
- When Telegram refuses the operator card (a rate limit, a wrong operator chat id), the bot closes that case at once (the case records why), the chat goes back to the bot and the customer is told that no person could be reached and to write again in a few minutes. Other refusals (a customer who blocked the bot, a card that cannot be edited, a forwarded line or an operator reply that fails) are not handled specially: the error reaches aiogram's error log and the case state may be ahead of what the chat shows.
- The Take race is tested with two threads on separate SQLite connections in one process; two bot processes on one database file were not tried.
- The success envelope fixture of the claude-cli provider is synthetic (invented values); its top-level keys are all present in every one of the twenty envelopes captured in the live run (a test compares them), but two nested keys under `modelUsage` (two cache counters) are in the fixture and not in the live envelopes; the error envelope there is a real capture.
- `serve` with the claude-cli provider counts every CLI start in a ledger file with a hard cap; a long-running bot needs a new ledger or a different provider, which this repo does not ship.
- Message text goes to the model provider (the claude CLI) in live use; the bot stores no message text, but it does not scrub personal data a customer writes.
- Tests ran on Linux with Python 3.12 only. The shop name is invented and was not checked against trademarks.

## Run it
From a fresh clone, offline, with the fake provider and the fake Telegram session (no token, no network):
```bash
pip install -e .
python -m handoff_bot simulate
python -m handoff_bot eval
python -m handoff_bot bad-samples
```
`simulate` plays one scripted day (answers, a handoff, two operators pressing Take, a reply, messages during `waiting` and `human`, Close) and prints the transcript. For development: `pip install -e ".[dev]"` then `pytest`.

With a real bot (never run from this repo's results): create a bot with @BotFather, put its token in the environment variable `HANDOFF_BOT_TOKEN` (never in a file of the repo, never on a command line), add the bot to an operator group, give the group's id (negative, as Telegram gives it for groups) with `--operator-chat`, and start it with the claude-cli provider (`serve` refuses the fake one, which knows only the scripted eval messages):
```bash
export HANDOFF_BOT_TOKEN=...            # your own bot's token
python -m handoff_bot serve --operator-chat <group id> --provider claude-cli --calls ledger.jsonl
```
The token is read from the environment only and is never printed or stored; `.env*` and `*.db` are in `.gitignore`. Live model runs through the Claude Code CLI: [docs/LIVE.md](docs/LIVE.md).

## Stack
- aiogram - the Telegram handlers, the Bot API types and the session class the fake builds on
- pydantic - the strict schema of the model's reply
- PyYAML - the FAQ and the eval files
- sqlite3, asyncio, argparse, subprocess - Python standard library: the state machine, the event loop, the commands, the claude-cli provider
- pytest, pytest-socket, hypothesis, ruff - dev only (tests offline by force, one property test, lint and format)

## How this was built
Designed and reviewed by Yaroslav Kostyk; code written with Claude Code agents under review (see commit trailers).

## License
MIT
