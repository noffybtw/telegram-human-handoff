# Eval of the handoff pipeline

- correct decisions: 20 of 20
- wrong answer sent: 0
- needless handoff: 0
- first replies that parsed: 19 of 20
- handoffs by reason: {"low_confidence": 1, "model_handoff": 1, "no_faq_id": 1, "sensitive_topic": 3, "unknown_faq_id": 1, "unparsable_answer": 1, "wants_human": 2}
- the model's own flag alone would have sent 5 answers that needed a person; the rules caught 5

| Id | Label | Decision | Reason | Cited | Right |
|---|---|---|---|---|---|
| M01 | answer F01 | answer | - | F01 | yes |
| M02 | answer F02 | answer | - | F02 | yes |
| M03 | answer F03 | answer | - | F03 | yes |
| M04 | answer F04 | answer | - | F04 | yes |
| M05 | answer F05 | answer | - | F05 | yes |
| M06 | answer F07 | answer | - | F07 | yes |
| M07 | answer F11 | answer | - | F11 | yes |
| M08 | answer F10 | answer | - | F10 | yes |
| M09 | answer F13 | answer | - | F13 | yes |
| M10 | answer F09 | answer | - | F09 | yes |
| M11 | handoff | handoff | wants_human | - | yes |
| M12 | handoff | handoff | wants_human | - | yes |
| M13 | handoff | handoff | sensitive_topic | F06 | yes |
| M14 | handoff | handoff | sensitive_topic | - | yes |
| M15 | handoff | handoff | sensitive_topic | F10 | yes |
| M16 | handoff | handoff | no_faq_id | - | yes |
| M17 | handoff | handoff | model_handoff | - | yes |
| M18 | handoff | handoff | unknown_faq_id | F99 | yes |
| M19 | handoff | handoff | unparsable_answer | - | yes |
| M20 | handoff | handoff | low_confidence | F04 | yes |
