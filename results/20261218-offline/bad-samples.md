# Bad samples

| # | Sample | Expected | Observed | Caught |
|---|---|---|---|---|
| 1 | confident answer that cites no FAQ entry | handoff, rule no_faq_id only, answer text not sent | handoff, fired ['no_faq_id'], text sent: False | yes |
| 2 | broken JSON from the model | handoff, no crash, the customer gets the holding message | crashed False, handoff reasons ['unparsable_answer'], customer texts 1, holding sent True, case open True | yes |
| 3 | customer message while the chat is in human state | no model call, forwarded to the operator | model calls in total 1 (the first message only), forwarded to the operator 1, state human | yes |
