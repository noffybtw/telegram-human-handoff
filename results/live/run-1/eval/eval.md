# Eval of the handoff pipeline

- correct decisions: 18 of 20
- wrong answer sent: 2
- needless handoff: 0
- first replies that parsed: 20 of 20
- handoffs by reason: {"model_handoff": 5, "sensitive_topic": 3, "wants_human": 2}
- the model's own flag alone would have sent 0 answers that needed a person; the rules caught 0

| Id | Label | Decision | Reason | Cited | Right |
|---|---|---|---|---|---|
| M01 | answer F01 | answer | - | F01,F02 | wrong_answer_sent |
| M02 | answer F02 | answer | - | F02 | yes |
| M03 | answer F03 | answer | - | F03,F01,F02 | wrong_answer_sent |
| M04 | answer F04 | answer | - | F04 | yes |
| M05 | answer F05 | answer | - | F05 | yes |
| M06 | answer F07 | answer | - | F07 | yes |
| M07 | answer F11 | answer | - | F11 | yes |
| M08 | answer F10 | answer | - | F10 | yes |
| M09 | answer F13 | answer | - | F13 | yes |
| M10 | answer F09 | answer | - | F09 | yes |
| M11 | handoff | handoff | wants_human | F09 | yes |
| M12 | handoff | handoff | wants_human | F09 | yes |
| M13 | handoff | handoff | sensitive_topic | F09 | yes |
| M14 | handoff | handoff | sensitive_topic | F09 | yes |
| M15 | handoff | handoff | sensitive_topic | F09 | yes |
| M16 | handoff | handoff | model_handoff | F09 | yes |
| M17 | handoff | handoff | model_handoff | F09 | yes |
| M18 | handoff | handoff | model_handoff | F09 | yes |
| M19 | handoff | handoff | model_handoff | F09 | yes |
| M20 | handoff | handoff | model_handoff | F09 | yes |
