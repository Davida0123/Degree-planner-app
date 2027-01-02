# PROGRESS.md — A3: Degree Model (`feature-degree-model`)

## Done

- Created branch `feature-degree-model` from up-to-date `main` (`31512df`).
- Built `degree/catalog.py` (`CorpusCatalog`, `load_corpus_catalog`, normalization, `can_take()`, `eligible_next()`), wired directly to the frozen golden corpus (`testing/fixtures/macewan_prereq_corpus.json`, 2,195 courses) without requiring `MacEwan_courses.json`. Committed in `60fcaf1`.
- Built `degree/model.py` (`DegreeSpec`, `RequirementRule`, `evaluate_degree`, discrete 3-cap credit solver, GPA/science/regulation checks) and `degree/programs.py` (120-credit MacEwan BSc Computer Science across 4 streams: `general`, `systems_security`, `databases_viz`, `gaming`, embedded verified 2026-2027 lab-course allowlists, mutual exclusions). Committed in `1562333`.
- Built `degree/planner.py` (`DegreePlanner`, `evaluate_student_progress`) unifying degree progress with corpus-AST eligibility and requirement annotations, plus David-like transcript fixture tests and README snippet smoke test. Committed in `3aee77e`.
- Applied 4 fail-closed review hardenings with regression tests (`0030ab1`):
  - **H1**: Replaced fractional LP breakpoint solver in `_compute_capped_credits` with an exact discrete solver over course credit lists per `(is_junior, is_major, is_transfer)` bucket so three 3-credit courses across `JM`/`JT`/`MT` with `(3, 3, 3)` remaining caps yield `3.0` (not `4.5`).
  - **H2**: Guarded blank `raw_text` on `MANUAL_APPROVAL` AST nodes in `collect_manual_texts()` to default to `"Manual approval required"` so they remain `check_manually` (`eligible=False`).
  - **H3**: Added `science_excluded_courses` to `DegreeSpec` and excluded `CMPT 104`, `MATH 160`, and `MATH 170` from automatic Science credits in `get_bsc_cs_degree()` while still allowing them toward open-option total degree credits.
  - **H4**: Made `_mutual_exclusion_blocked()` symmetric in `degree/planner.py` so taking either course in a mutual-exclusion pair blocks the partner from requirement candidate lists and `satisfies_requirements`.
- Updated `README.md` with the Degree Model summary, updated test list, removed outdated "No Degree Model" item, and added a runnable usage example matching `testing/test_degree_planner.py`.
- Verified `python -m ingest.corpus_audit --check` (`CHECK OK`, `1,229` distinct strings, `2,195` total courses, `894` structured / `335` `MANUAL_APPROVAL`, `493` templates, `0` mixed).

## In Progress

- None (ready for review on branch `feature-degree-model`).

## Blocked

- None.

## Questions for David

- Should `PSYC` remain conservatively excluded from automatic Science credits, or would you prefer adding a verified course-level allowlist for Science-designated `PSYC` courses (e.g., `PSYC 104`, `PSYC 275`) after checking the official MacEwan calendar?
- Should residency tracking accept an optional per-course institution flag (e.g., MacEwan vs non-`TR` transfer) in a future task so non-`TR` residency rules can be verified strictly?
- Should `CMPT 398` and `CMPT 498` (independent study) have manual-consent overrides added to `ingest/prereq_overrides.json` in a separate PR, given their consent requirement appears in course notes/restrictions rather than `Prerequisites` in the scraped calendar?

## Deviations, Design Choices & Known Limitations

- **Strict fail-closed `MANUAL_APPROVAL` semantics**: Any unsatisfied AST containing a `MANUAL_APPROVAL` leaf surfaces as `status="check_manually"` (`display_status="check manually"`, `eligible=False`), with `manual_only_blocker` distinguishing consent-only blockers from missing structured prerequisites. Satisfied structured `OR` branches (e.g., `CMPT 310` with `CMPT 200: C-`) resolve cleanly as `eligible`. Verified across all 403 corpus courses containing `MANUAL_APPROVAL` under both empty and all-`A+` transcripts.
- **Conservative `PSYC` and excluded-math Science credits**: `PSYC` has dual Arts/Science designation depending on course, so it is conservatively excluded from automatic `SCIENCE_DEPARTMENTS` (it still counts toward Social Sciences breadth and total degree credits). `CMPT 104`, `MATH 160`, and `MATH 170` are excluded via `science_excluded_courses` so they cannot inflate the 72-credit Science minimum.
- **Embedded 2026-2027 lab-course allowlists**: Verified lab-bearing courses (`Schedule` lab hours > 0) are embedded in `degree/programs.py` (`42` `BIOL`/`EASC`, `32` `CHEM`/`PHYS`) so clean checkouts fail closed without `MacEwan_courses.json`.
- **Discrete 3-cap credit solver**: Single-cap buckets use greedy descending credit packing (conservative/fail-closed if mixed non-uniform weights appear); multi-cap buckets (`JM`, `JT`, `MT`, `JMT`) are solved exactly with prefix sums + `bisect_right`.
- **`CMPT 398` / `CMPT 498` calendar prerequisites**: Both courses have `Prerequisites: N/A` in the frozen scraped calendar (their department-consent rule lives outside the `Prerequisites` field), so corpus ASTs evaluate them as `NONE`. `ingest/prereq_parser.py` and the frozen corpus/audit fixtures were intentionally left untouched.
- **Residency cap limitation**: A `{course_code: grade}` transcript dict only distinguishes transfer credits explicitly graded `TR` (capped at `60.0`). Full MacEwan-vs-transfer residency for letter-graded credits cannot be verified from grades alone.
- **Non-chronological transcript limitation**: Because transcripts are modeled as `{course_code: grade}` dicts without term order, the model cannot detect `CMPT 101` taken *after* `CMPT 103` (both earn credit in the standard `101 -> 103` order).
- **No modifications to parser/audit pipeline**: `ingest/prereq_parser.py`, `ingest/corpus_audit.py`, `testing/fixtures/macewan_prereq_corpus.json`, and `testing/fixtures/macewan_prereq_audit.json` were untouched.

## Test Counts & Verification

- Baseline (on `main` before A3): `207 passed in 29.38s` (`python -m pytest -q`).
- After Step 2 (`60fcaf1`): `224 passed in 39.59s` (`+17` in `testing/test_catalog_eligibility.py`).
- After Step 3 (`1562333`): `239 passed in 39.41s` (`+15` in `testing/test_degree_model.py`).
- After Step 4 (`3aee77e`): `246 passed in 42.15s` (`+7` in `testing/test_degree_planner.py`).
- After hardenings (`0030ab1`): `249 passed in 41.92s` (`+3` regression tests: `test_empty_raw_text_manual_approval_fails_closed`, `test_discrete_3_cap_solver_no_fractional_overcount`, `test_symmetric_mutual_exclusion_blocks_primary_candidates`, plus assertions for `CMPT 104`/`MATH 160` Science exclusions).
- README usage snippet smoke check: `README snippet OK`.
- Corpus audit check (`python -m ingest.corpus_audit --check`): `CHECK OK` (`1229` distinct non-N/A strings, `1634` non-N/A / `2195` total courses; distinct structured=`894` / `72.74%`, `MANUAL_APPROVAL`=`335` / `27.26%`; courses structured=`1231` / `75.34%`, `MANUAL_APPROVAL`=`403` / `24.66%`; templates=`493`, `structured_only=215`, `manual_only=278`, `mixed=0`).

## UNVERIFIED

- Live Supabase integration / catalog reads (`testing/test_query.py` intentionally ignored offline).
- Multi-term course sequencing and term availability (out of scope for A3).
- Official MacEwan academic advisor sign-off on 2026-2027 calendar edge cases (e.g., `PSYC` Arts/Science split, non-`TR` residency rules, `CMPT 398`/`498` consent gating, and exact stream elective substitutions).
- UI integration and LLM extraction for remaining `MANUAL_APPROVAL` prose (out of scope for A3).

## Recommended Next Step

- Review and merge `feature-degree-model` (removing `PROGRESS.md` before merge per repo convention), then build multi-term simulation / term-offering constraints or add curated overrides for `CMPT 398`/`498` consent gating and `PSYC` Science course classification.
