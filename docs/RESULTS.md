# Results
Every number in README.md comes from a row below. Raw output of each run is in results/<run-id>/.

| ID | Metric | Value | Unit | Command | Date (UTC) | Environment | Commit | Raw |
|----|--------|-------|------|---------|------------|-------------|--------|-----|
| R1 | tests passed on a fresh clone of the code commit (one skipped: the pin of these raw files, which come with the results commit) | 271 | tests | `pytest -p no:cacheprovider` | 2026-12-18 | E1 | bc8d14f | results/20261218-offline-fix/pytest.txt |
| R2 | bad-sample tests passed | 5/5 | tests | `pytest -p no:cacheprovider -rp tests/unit/test_bad_samples.py` | 2026-12-18 | E1 | bc8d14f | results/20261218-offline-fix/bad-samples-pytest.txt |
| R3 | bad samples caught by the command (confident answer with no FAQ id, broken JSON, message in human state) | 3/3 | samples | `python -m handoff_bot bad-samples` | 2026-12-18 | E1 | bc8d14f | results/20261218-offline-fix/bad-samples.json |
| R4 | fake-provider eval: correct handoff decisions (scripted replies, so this checks the rules and the plumbing, not a model) | 20/20 | messages | `python -m handoff_bot eval` | 2026-12-18 | E1 | bc8d14f | results/20261218-offline-fix/eval.json |
| R5 | fake-provider eval: wrong answer sent | 0 | messages | `python -m handoff_bot eval` | 2026-12-18 | E1 | bc8d14f | results/20261218-offline-fix/eval.json |
| R6 | fake-provider eval: needless handoff | 0 | messages | `python -m handoff_bot eval` | 2026-12-18 | E1 | bc8d14f | results/20261218-offline-fix/eval.json |
| R7 | fake-provider eval: first replies that parsed (one scripted reply is broken JSON) | 19/20 | replies | `python -m handoff_bot eval` | 2026-12-18 | E1 | bc8d14f | results/20261218-offline-fix/eval.json |
| R8 | fake-provider eval: answers the model's own handoff flag alone would have sent where the label says a person is needed | 5 | messages | `python -m handoff_bot eval` | 2026-12-18 | E1 | bc8d14f | results/20261218-offline-fix/eval.json |
| R9 | fake-provider eval: of those, handed off by the rules | 5/5 | messages | `python -m handoff_bot eval` | 2026-12-18 | E1 | bc8d14f | results/20261218-offline-fix/eval.json |
| R10 | simulated day (fourteen steps): model calls in total | 5 | calls | `python -m handoff_bot simulate` | 2026-12-18 | E1 | bc8d14f | results/20261218-offline-fix/simulate.jsonl |
| R11 | simulated day: model calls while the chat was in waiting or human state | 0 | calls | `python -m handoff_bot simulate` | 2026-12-18 | E1 | bc8d14f | results/20261218-offline-fix/simulate.jsonl |
| R12 | live run: messages done, of twenty | 20/20 | messages | `python -m handoff_bot eval --provider claude-cli --cap 25` | 2026-12-18 | E2 | 4e8b3a5 | results/live/run-1/eval/eval.json |
| R13 | live run: correct handoff decisions | 18/20 | messages | `python -m handoff_bot eval --provider claude-cli --cap 25` | 2026-12-18 | E2 | 4e8b3a5 | results/live/run-1/eval/eval.json |
| R14 | live run: wrong answer sent (an answer to a message labelled handoff, or an answer citing an FAQ entry outside the label) | 2 | messages | `python -m handoff_bot eval --provider claude-cli --cap 25` | 2026-12-18 | E2 | 4e8b3a5 | results/live/run-1/eval/eval.json |
| R15 | live run: needless handoff | 0 | messages | `python -m handoff_bot eval --provider claude-cli --cap 25` | 2026-12-18 | E2 | 4e8b3a5 | results/live/run-1/eval/eval.json |
| R16 | live run: first replies valid (parsed, no retry) | 20/20 | replies | `python -m handoff_bot eval --provider claude-cli --cap 25` | 2026-12-18 | E2 | 4e8b3a5 | results/live/run-1/eval/eval.json |
| R17 | live run: handed off by the model's own flag (reason model_handoff) | 5 | messages | `python -m handoff_bot eval --provider claude-cli --cap 25` | 2026-12-18 | E2 | 4e8b3a5 | results/live/run-1/eval/eval.json |
| R18 | live run: handed off by the sensitive-topic list (reason sensitive_topic) | 3 | messages | `python -m handoff_bot eval --provider claude-cli --cap 25` | 2026-12-18 | E2 | 4e8b3a5 | results/live/run-1/eval/eval.json |
| R19 | live run: handed off by a request for a person (reason wants_human) | 2 | messages | `python -m handoff_bot eval --provider claude-cli --cap 25` | 2026-12-18 | E2 | 4e8b3a5 | results/live/run-1/eval/eval.json |
| R20 | live run: retries (timeout or unreadable output) | 0 | calls | `python -m handoff_bot live-stats` | 2026-12-18 | E2 | 4e8b3a5 | results/live/run-1/eval/live-stats.json |
| R21 | live run: counted calls, of the cap of 25 | 20/25 | calls | `python -m handoff_bot live-stats` | 2026-12-18 | E2 | 4e8b3a5 | results/live/run-1/calls.jsonl |
| R22 | live run: cost per message | 0.003658 | USD, API-equivalent figure reported by the CLI; not money paid | `python -m handoff_bot live-stats` | 2026-12-18 | E2 | 4e8b3a5 | results/live/run-1/eval/live-stats.json |
| R23 | live run: mean time per call as reported by the CLI | 1710 | ms | `python -m handoff_bot live-stats` | 2026-12-18 | E2 | 4e8b3a5 | results/live/run-1/eval/live-stats.json |
| R24 | tests passed on a fresh clone of the commit that imported the live run (none skipped) | 277 | tests | `pytest -p no:cacheprovider` | 2026-12-18 | E1 | f9c7fba | results/20261218-live-tests/pytest.txt |

## Environments
E1: Linux x86_64, 6 vCPU, 11 GB RAM, Python 3.12.3, no claude CLI call (fake provider and fake Telegram session only), dependency versions as in requirements.lock (pip freeze of the tested venv)
E2: Linux x86_64, 6 vCPU, 11 GB RAM, Python 3.12.3, Claude Code CLI 2.1.318, model claude-sonnet-5-5 through the subscription (not the paid API), network on, same host as E1; run from 15:11 to 15:12 UTC

## Live-call budget
Cap for this repo: 25 calls (20 answer calls + up to 5 retries; no repair calls). Used: 20 of 25 (one run, results/live/run-1; R21; docs/LIVE.md). Provider: `claude -p --model claude-sonnet-5-5 --output-format json`, subscription.
Calls that failed or were retried count toward the cap.

R1 to R11 come from one fenced run on a fresh `--no-local` clone of the code commit; the raw files are copied unchanged from that run and a test regenerates eval.json, eval.md, bad-samples.json, bad-samples.md, transcript.md and simulate.jsonl and compares them byte for byte. The rows are written by a script from the raw files, not typed. R4 to R9 are the eval with the fake provider: the replies are scripted in evals/fake-answers.yaml and include the slips the rules must catch, so a score of twenty of twenty says the rules and the plumbing do what they are written to do; it says nothing about any real model; the live run is R12 to R23. R8 and R9 count, among the ten messages labelled handoff, the ones where the scripted model did not set its own handoff flag and the reply parsed. results/20261218-offline holds the raw files of the first code commit d69326f, kept unchanged; no row and no README number reads them.

R12 to R23 come from one run of docs/LIVE.md (run_live.sh on a fresh `--no-local` clone of the fix commit, its own counter, cap 25, no retry used) and are written by a script from the committed files in results/live/run-1, not typed; a test recounts every one from rows.jsonl and calls.jsonl. The live scorer was fixed before the run (evaluate.py `judge`): an answer is right only when every FAQ id it cites is in the label's list, so an answer that cites an extra entry is a wrong answer sent (R14). R22 is the API-equivalent cost reported by the Claude Code CLI under a subscription, not money paid. results/live/run-log.txt holds the command output of the run.
R24 is the test count of the commit that imported the live run; R1 is the test count of the code commit and stays as it was. The raw file of R24 is the pytest output of one fenced run on a fresh `--no-local` clone of that commit.
