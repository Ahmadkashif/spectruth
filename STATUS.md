# Status: done (2026-12-30)

- Tests: `45 passed, 1 skipped in 0.90s` from a clean copy. The skipped test needs the recording. With it: `46 passed in 7.41s`.
- Demo: `uv run spectruth demo`, offline, 0.2 s.

| Criterion | Evidence |
|---|---|
| 1. Each kind of difference | `test_each_kind_of_difference`, `test_status_and_content_type`, `test_additional_properties`, `test_swapped_coordinates` |
| 2. Same verdict as an independent validator | `test_same_verdict_as_jsonschema_on_made_up_answers`; on the recording: 1,227 verdicts, 707 bad, 0 different |
| 3. One finding per schema | `test_one_schema_used_in_many_places_is_one_finding_with_counts` |
| 4. Slow, polite recording | `test_recorder_is_slow_and_repeats_nothing` |
| 5. Offline demo re-checks snippets | `test_demo_needs_no_network`, `test_every_stored_snippet_still_shows_its_difference`: 18 of 18 |
| 6. Planted changes against a plain validator | README table: better on 2 of 5 kinds, equal on 3 |
| 7. No bulk data or contact details | `test_stored_results_hold_no_contact_details`; `summarise` refuses to write them |

## Known gaps

- One recording, on one winter day. Season-dependent fields may differ later.
- 3 of 71 endpoints were not asked, and 10 gave nothing that could be compared field by field.
- Response headers are not compared.
