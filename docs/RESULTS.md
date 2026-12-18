# Results
Every number in README.md comes from a row below. Raw output of each run is in results/<run-id>/.

| ID | Metric | Value | Unit | Command | Date (UTC) | Environment | Commit | Raw |
|----|--------|-------|------|---------|------------|-------------|--------|-----|

## Environments
E1: Linux x86_64, 6 vCPU, 11 GB RAM, Python 3.12.3, no claude CLI call (fake provider and fake Telegram session only), dependency versions as in requirements.lock (pip freeze of the tested venv)

## Live-call budget
Cap for this repo: 25 calls (20 answer calls + up to 5 retries; no repair calls). Used: 0 (live numbers: part two, not run yet; docs/LIVE.md). Provider: `claude -p --model claude-sonnet-5-5 --output-format json`, subscription.
Calls that failed or were retried count toward the cap.
