# Bad samples

Deliberately broken inputs; each one must make a named test fail if the code accepts it.

| File | Must be caught by |
|---|---|
| readme_unmarked_metric.md | tests/unit/test_check_results.py::test_bad_sample_unmarked_metric_fails |
| readme_wrong_value.md | tests/unit/test_check_results.py::test_bad_sample_wrong_value_fails |
| readme_missing_row.md | tests/unit/test_check_results.py::test_bad_sample_number_missing_from_results_fails |
| readme_unbacked_numbers.md | tests/unit/test_check_results.py::test_bad_sample_unbacked_numbers_fail |
| claude_cli_truncated.json | tests/contract/test_claude_cli.py::test_bad_sample_truncated_json_is_retried_once_then_fails |
| bad sample 1: the model is confident (0.95) and says refunds are possible within 90 days, but cites no FAQ entry (the FAQ has no refund entry); defined in handoff_bot/bad_samples.py | tests/unit/test_bad_samples.py::test_bad_sample_1_confidence_095_with_no_faq_id_is_handed_off; tests/unit/test_bad_samples.py::test_bad_sample_1_through_the_bot_the_customer_never_sees_the_refund_promise |
| bad sample 2: the model returns broken JSON (a truncated object) | tests/unit/test_bad_samples.py::test_bad_sample_2_broken_json_hands_off_without_a_crash_and_with_the_holding_message |
| bad sample 3: a customer message while the chat is in `human` state | tests/unit/test_bad_samples.py::test_bad_sample_3_a_message_in_human_state_makes_no_model_call_and_is_forwarded |

`python -m handoff_bot bad-samples` runs bad samples 1 to 3 through the real handlers and rules and writes their table.
