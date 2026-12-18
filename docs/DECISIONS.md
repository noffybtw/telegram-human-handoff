# Decisions

Longer notes behind the README decision table.

## Why rules by code decide the handoff, not the model alone
The model also returns a handoff flag, and the code uses it. But a flag is the model grading itself. The three slips that matter in a support chat are all ones where the model sounds sure: an answer that cites no FAQ entry (it made the fact up), one that cites an id that does not exist, and a sensitive topic (a legal threat, a hacked account) that it answers from the nearest FAQ entry. Each is a plain check on the reply, so `handoff_bot/rules.py` makes them in code, from one table of thresholds and word lists that a test pins as a literal. Every rule that fires is recorded (`fired`), the first in a fixed order is the reason on the operator card, and the answer text is sent only when none fires. The eval counts, per run, how many answers the model's own flag alone would have sent where a person was needed and how many of those the rules caught (the model-alone counter in `eval.json`).

The keyword lists are deliberately short and in English. They are a floor under the model, not a classifier: wording they do not name passes them, and the README says so.

## Why no repair call
The sibling repos of this portfolio send a rejected answer back once for repair. Here a rejected reply is a reply that did not parse or broke a rule, and the right fallback in a support chat is a person, not a second guess by the same model: a repair doubles the cost and the wait of exactly the messages that are already odd, and a repaired answer is still an answer nobody grounded. The reply is strict (one JSON object with exactly five keys, no text around it, a fence tolerated), so a broken one becomes a handoff with the holding message and one more case for an operator. The cost is visible in the eval (first replies valid, handoffs by reason). The claude-cli provider still retries once when the process times out or prints something that is not a CLI envelope, because that is the transport failing, not the model answering badly; such a retry is counted and carries the kind it retries (`retry:answer`), and the counter caps retries under its lock.

## Why SQLite
A chat in `waiting` or `human` must stay there across a restart, and two operators pressing Take at once need one atomic winner. SQLite gives both with the standard library and no server: every write is one `BEGIN IMMEDIATE` transaction on its own connection, the Take is a conditional update (only an `open` case can be taken), and the loser reads back who won. Aiogram's own FSM storage would keep the state per user in memory or in Redis and would not give the atomic Take. The database holds ids, states, reasons and times only; no message text is stored, which a test checks on a simulated day.

## Why a per-chat lock around the decision
A customer can send two messages while the first is still with the model. After the model call, each message takes a per-chat lock, looks at the state again, and either opens the case (the first) or forwards its text to the case thread (the second). A test found the gap before the lock existed: the second message saw a case whose card was not posted yet and was dropped. The forward without a card falls back to a plain line in the operator chat.

## One model call per message in `bot` state
The model is called even when a keyword already says the customer wants a person. A pre-check would save a call, but the live measurement wants one call per message so that the model's own flag and the rules can be compared on all twenty, and a saved call here costs little. A chat in `waiting` or `human` makes no call.

## Dependencies
aiogram (the Telegram layer; the fake session subclasses its `BaseSession`), pydantic (the strict reply schema; aiogram needs it anyway), PyYAML (the FAQ and the eval files). Nothing else at runtime.

## Why an extra citation counts as a wrong answer, and why that did not change after the live run
The scorer (`judge` in `handoff_bot/evaluate.py`) calls an answer right only when it cites at least one FAQ entry and every cited entry is in the label's list. The cited ids are the one thing the code can check about what an answer stands on (the answer text is not compared with the entries), so an entry outside the label is read as an answer that rests on more than the question needs, and an answer that leans on a neighbouring entry can carry a promise the customer did not ask about. That rule was written and committed before the live run. In the run, both misses (M01 and M03) are of this kind: the model cited the neighbouring delivery entries next to the one the label names. A looser rule (at least one label entry cited) would have counted both as right and shown twenty of twenty; but a rule chosen after seeing which messages it saves is no longer a test of anything, so the rule stays, the two misses are reported as the scorer counted them, and a looser rule would need its own label set and its own run.
