# PROGRESS.md — A3: Degree Model (`feature-degree-model`)

## Done

### Initial Implementation (`60fcaf1` – `602d589`)
- Created branch `feature-degree-model` from up-to-date `main` (`31512df`).
- Built `degree/catalog.py` (`CorpusCatalog`, `load_corpus_catalog`, normalization, `can_take()`, `eligible_next()`), wired to `testing/fixtures/macewan_prereq_corpus.json` (2,195 courses) without requiring `MacEwan_courses.json`. (`60fcaf1`)
- Built `degree/model.py` (`DegreeSpec`, `RequirementRule`, `evaluate_degree`) and `degree/programs.py` (120-credit MacEwan BSc CS across 4 streams: `general`, `systems_security`, `databases_viz`, `gaming`, embedded verified 2026-2027 lab-course allowlists, mutual exclusions). (`1562333`)
- Built `degree/planner.py` (`DegreePlanner`, `evaluate_student_progress`) unifying degree progress with corpus-AST eligibility and David-like transcript fixture tests. (`3aee77e`)
- Initial hardenings (`0030ab1`) and README/PROGRESS docs (`602d589`).

### Fix Round 1 (from review of `602d58984c865916c570562aa59f02fe7ef1d50d`)
- **Group 1 — `degree/catalog.py` & `testing/test_catalog_eligibility.py` (`137d0bf`)**:
  - **Must-Fix #3 (self-satisfaction)**: Excluded target `code` from `eval_taken` in `can_take()` for both `strict_catalog=True` and `False` (while preserving `taken_grade` and `already_completed`). Verified with explicit `CMPT 230`/`AGAD 229` repros and a corpus-wide 2,195-course zero-self-satisfaction gate under `A+` and `IP` (`allow_in_progress=True`).
  - **Should-Fix #4 (`departments` filter)**: Applied `exclude_preparatory` and `dept_filter` uniformly in `CorpusCatalog.eligible_next()` whether `candidates` is provided or defaulted to `self.known_courses`.
  - **Should-Fix #2 support & adjacent credit/lab safety**: Added `CorpusCatalog.course_credits` property, `_validate_credit_value()` rejecting booleans/negative/`NaN`/`inf` credits, preserved legitimate `0`-credit courses in `_extract_credits_and_lab()`, excluded malformed/000-level prep codes from `lab_courses`, and returned `0.0` in `get_credits()` for malformed/prep codes.
  - **Minor Polish #1 (`EASC 323`/`POLS 490`)**: Added `collect_unsatisfied_manual_texts()` so already-satisfied `OR`/`AT_LEAST_N` branches do not mask missing `AND` siblings as `check_manually` (direct `AND(..., MANUAL_APPROVAL)` nodes remain fail-closed).
  - **Minor Polish #2 (`raw_text: None`)**: Normalized `None`/whitespace `raw_text` on `MANUAL_APPROVAL` nodes to `"Manual approval required"` instead of `"None"`.
  - **Minor Polish #3 (duplicate normalized keys)**: `CorpusCatalog.from_catalog()` now raises `ValueError` on keys colliding after normalization.
- **Group 2 — `degree/model.py`, `degree/programs.py` & `testing/test_degree_model.py` (`6521e7d`)**:
  - **Must-Fix #1 (empty `allowed_courses`/`lab_courses`)**: Changed `RequirementRule.allowed_courses` default to `None` (`None` = unrestricted; `frozenset()` = match nothing / fail closed), added `__post_init__` normalization, set `departments` on both lab breadth rules as defense in depth, normalized and stripped 000-level prep codes in `get_bsc_cs_degree(..., lab_courses=...)`, and filtered `missing_courses` through `rule_matches_course()`.
  - **Must-Fix #2 + Should-Fix #1 (joint cap + science feasibility & non-uniform weights)**: Replaced the previous prefix-sum/greedy solver (which had been overstated as "exact" for non-uniform weights in `602d589`) with `solve_degree_caps()`, an exact rational-scaled discrete DP solving `max_total`, `max_science`, and `max_total` subject to `science >= min_science` simultaneously under active `(junior, major, transfer)` caps. Reviewer's 52-course repro now reports `science_earned=72.0`, `unconstrained_applicable=126.0`, `joint_applicable=108.0`, `applicable=108.0`, `remaining=12.0`, `degree_complete=False` with a warning; `{3.0, 6.0}` `MT` repro returns `60.0` (not `57.0`) and `[4.0, 3.0, 3.0]` `JM` returns `6.0` (not `4.0`).
  - **Must-Fix #4 (malformed course codes)**: `evaluate_degree()` now rejects codes where `parse_course_code(code) is None` before credit/GPA classification (`taken["invalid_courses"]`, 0 credits, warning), even when `known_courses=None` or `allow_unknown_courses=True`.
  - **Must-Fix #5 (mutual exclusions with `include_in_progress=True`)**: Initially enforced in a single pass across `completed_raw` and `in_progress_map`; Fix Round 2 (`770a9e3`) replaced that with 3 priority passes so an `IP` course eliminated by a completed partner cannot first eliminate a non-conflicting `IP` course.
  - **Should-Fix #3b support**: Added `capped_subset_earned` and `capped_subset_remaining` to `spec.rules` requirement rows (Fix Round 2 `770a9e3` added `None` defaults on the 4 `degree_totals` rows for uniform schema).
- **Group 3 — `degree/planner.py` & `testing/test_degree_planner.py` (`ba9eb5d`)**:
  - **Should-Fix #2 (catalog credits)**: Merged `self.catalog.course_credits` with caller `course_credits` (caller wins) via `_effective_credits()` and passed to `evaluate_degree()`, `can_take()`, and `eligible_next()`.
  - **Should-Fix #3a & #3b (exact cap & subset-cap advancement)**: Added cached `_build_cap_probe()` using `solve_degree_caps()` so dropped `JM` courses (e.g., `CMPT 101` dropped by the 100-level cap) do not falsely block `CMPT 340` from advancing `total_degree_credits`; skipped `capped_course_subset` rules when `capped_subset_remaining <= 1e-9` (e.g., `CMPT 498` when independent-study cap is `9.0/9.0`). Fix Round 2 (`32350e5`) added guards for 0-credit courses, already-counted courses, and excluded-duplicate `IP` courses.
  - **Minor Polish #4 (single-pass `evaluate`)**: Factored `_eligible_next_from_report()` and `_compute_advances_map()` so `DegreePlanner.evaluate()` calls `evaluate_degree()` once instead of twice (verified via spy test).
- Updated `README.md` with accurate descriptions of Fix Round 1 invariants and solver semantics.

### Fix Round 2 (from review of `2cc3b20a4389e0735fcbad4f00bb41b089bca1a5`)
- **Group 1 — `degree/catalog.py` & `testing/test_catalog_eligibility.py` (`2cb0aa7`)**:
  - **Should-Fix #1 (preparatory `IP` leak into `CREDIT_CHECK`)**: Excluded `000`-level preparatory courses from `eval_taken` in `can_take()` unless explicitly referenced in `explicit_checks`. Verified on `AGAD 203` (`BIOL 030: IP` no longer leaks into `in_progress`) and `BIOL 030` (`BIOL 020: IP` still works).
  - **Should-Fix #3a (synthetic disjoint-allocation `MANUAL_APPROVAL` fallback)**: When `collect_unsatisfied_manual_texts()` returns empty on an unsatisfied AST containing `MANUAL_APPROVAL`, checks whether replacing `MANUAL_APPROVAL` with `NONE` satisfies the AST; if so, surfaces `check_manually` with `manual_only_blocker=True` (while preserving `EASC 323`/`POLS 490` as `ineligible`).
  - **Should-Fix #3b (unknown `explicit_checks` vs sibling wildcards)**: Under `strict_catalog=True`, excludes unknown codes admitted solely for explicit `COURSE_CHECK`s from sibling `LEVEL_CHECK`/`CREDIT_CHECK` nodes via `_exclude_codes_from_wildcards()` (while returning the unmutated AST copy).
  - **Should-Fix #3c (direct `CorpusCatalog(...)` normalization)**: Normalized `raw_prereqs`, `asts` (rejecting colliding normalized keys with `ValueError`), and `lab_courses` (non-prep valid codes only) in `CorpusCatalog.__init__()`.
- **Group 2 — `degree/model.py` & `testing/test_degree_model.py` (`770a9e3`)**:
  - **Must-Fix #1 (mutual-exclusion star bug)**: Replaced single-pass mutual-exclusion loop with 3 priority passes: (1) completed vs completed, (2) completed vs `IP`, (3) `IP` vs `IP`. Verified on `{"CMPT 250": "IP", "DESN 240": "IP", "DESN 242": "A"}` (`completed=["DESN 242"]`, `in_progress=["DESN 240"]`, `excluded_duplicates=["CMPT 250"]`, `applicable=6.0`, `in_progress=3.0`, single consistent warning).
  - **Should-Fix #2 (`DegreeSpec` normalization & row schema)**: Added `DegreeSpec.__post_init__()` normalizing `major_departments`, `science_departments`, `major_excluded_courses`, `science_excluded_courses`, and `mutual_exclusion_pairs` and validating numeric thresholds via `_validate_credit_value()`; updated `alloc_sum + 1e-9 >= rule.required_credits`; excluded `excluded_by_disjoint` from `missing_courses`; added `capped_subset_earned: None` and `capped_subset_remaining: None` to all 4 `degree_totals` rows.
- **Group 3 — `degree/planner.py` & `testing/test_degree_planner.py` (`32350e5`)**:
  - **Must-Fix #2 Repro A (excluded-duplicate `IP` leak)**: Built `already_taken_or_ip` from all `EARNED_GRADES`/`IN_PROGRESS_GRADES` in `taken_norm` union `excluded_duplicates` in `evaluate()`, preventing `STAT 161` in `{"STAT 151": "IP", "STAT 161": "IP"}` from leaking into `candidate_courses`.
  - **Must-Fix #2 Repro B (0-credit courses)**: Guarded `cr <= 0.0` against advancing positive-credit rules (`cr <= 0.0 and rule.required_credits > 0.0`) or degree/science credit caps (`cap_probe` only called when `cr > 0.0`).
  - **Must-Fix #2 Repro C (already-counted courses)**: Prevented courses in `active_taken` from advancing rules they already matched or from calling `cap_probe` (while still letting a completed course with a grade below a stricter `rule.min_grade` advance that specific rule via retake without double-counting degree/science credits).

## In Progress

- None (Fix Round 2 ready for re-review on branch `feature-degree-model`).

## Blocked

- None.

## Questions for David

- Should `PSYC` remain conservatively excluded from automatic Science credits, or would you prefer adding a verified course-level allowlist for Science-designated `PSYC` courses (e.g., `PSYC 104`, `PSYC 275`) after checking the official MacEwan calendar?
- Should residency tracking accept an optional per-course institution flag (e.g., MacEwan vs non-`TR` transfer) in a future task so non-`TR` residency rules can be verified strictly?
- Should `CMPT 398` and `CMPT 498` (independent study) have manual-consent overrides added to `ingest/prereq_overrides.json` in a separate PR, given their consent requirement appears in course notes/restrictions rather than `Prerequisites` in the scraped calendar?

## Deviations, Design Choices & Known Limitations

- **Strict fail-closed `MANUAL_APPROVAL` semantics**: Any unsatisfied AST with an active/unsatisfied `MANUAL_APPROVAL` node surfaces as `status="check_manually"` (`display_status="check manually"`, `eligible=False`), with `manual_only_blocker` distinguishing consent-only blockers from missing structured prerequisites. Satisfied `OR`/`AT_LEAST_N` branches (e.g., `CMPT 310` with `CMPT 200: C-`, or the `CHEM 102` branch of `EASC 323`) do not report irrelevant manual alternatives.
- **Conservative `PSYC` and excluded-math Science credits**: `PSYC` has dual Arts/Science designation depending on course, so it is conservatively excluded from automatic `SCIENCE_DEPARTMENTS` (it counts toward Social Sciences breadth and total degree credits). `CMPT 104`, `MATH 160`, and `MATH 170` are excluded via `science_excluded_courses`.
- **Embedded 2026-2027 lab-course allowlists**: Verified lab-bearing courses (`Schedule` lab hours > 0) are embedded in `degree/programs.py` (`42` `BIOL`/`EASC`, `32` `CHEM`/`PHYS`) so clean checkouts fail closed without `MacEwan_courses.json`.
- **Exact discrete joint cap solver scaling**: `solve_degree_caps()` scales rational credit weights to exact integers via `fractions.Fraction(str(round(x, 6)))` and drops inactive cap dimensions before sparse DP / Pareto-pruned joint Science DP. On extreme adversarial transcripts with 50+ mixed `{3, 4, 6}`-credit courses binding all 3 caps and Science simultaneously, DP runtime scales with reachable `(j, m, t)` states (hundreds of ms to ~1s in stress benchmarks).
- **`CMPT 398` / `CMPT 498` calendar prerequisites**: Both courses have `Prerequisites: N/A` in the frozen scraped calendar (their department-consent rule lives outside `Prerequisites`), so corpus ASTs evaluate them as `NONE`. `ingest/prereq_parser.py` and frozen fixtures were left untouched.
- **Residency cap limitation**: A `{course_code: grade}` transcript dict only distinguishes transfer credits explicitly graded `TR` (capped at `60.0`). Full MacEwan-vs-transfer residency for letter-graded credits cannot be verified from grades alone.
- **Non-chronological transcript limitation**: Unordered `{course_code: grade}` transcripts cannot detect `CMPT 101` taken *after* `CMPT 103` (both earn credit in the standard `101 -> 103` order).
- **Previous `PROGRESS.md` corrections**:
  - In `602d589`, H1 was overstated as an exact discrete solver for non-uniform weights and fail-closed coverage missed Round 1 M1–M5 (resolved in Round 1).
  - In `2cc3b20`, mutual-exclusion priority missed the `CMPT 250`/`DESN 240`/`DESN 242` star, `capped_subset_earned`/`capped_subset_remaining` were omitted on the 4 `degree_totals` rows, and planner advancement missed 0-credit / already-counted / excluded-duplicate `IP` courses (all resolved in Round 2).

## Test Counts & Verification

- Baseline (on `main` before A3): `207 passed in 29.38s` (`python -m pytest -q`).
- Initial A3 HEAD (`602d589`): `249 passed in 42.03s` (`+18` catalog, `+16` model, `+8` planner).
- Fix Round 1 HEAD (`2cc3b20`): `262 passed in 45.92s` (`22` catalog, `21` model, `12` planner).
- Fix Round 2 Group 1 (`2cb0aa7`): `266 passed in 46.68s` (`26` in `testing/test_catalog_eligibility.py`).
- Fix Round 2 Group 2 (`770a9e3`): `268 passed in 48.08s` (`23` in `testing/test_degree_model.py`).
- Fix Round 2 Group 3 (`32350e5`): `269 passed in 59.34s` (`13` in `testing/test_degree_planner.py`).
- Final verification (`python -m pytest -q`, `python -m ingest.corpus_audit --check`, README snippet): run after docs commit and reported in closing summary.

## UNVERIFIED

- Live Supabase integration / catalog reads (`testing/test_query.py` intentionally ignored offline).
- Multi-term course sequencing and term availability (out of scope for A3).
- Official MacEwan academic advisor sign-off on 2026-2027 calendar edge cases (`PSYC` Arts/Science split, non-`TR` residency rules, `CMPT 398`/`498` consent gating, and stream elective substitutions).
- UI integration and LLM extraction for remaining `MANUAL_APPROVAL` prose (out of scope for A3).

## Recommended Next Step

- Re-review `feature-degree-model` HEAD, merge (removing `PROGRESS.md` before merge per repo convention), then build multi-term simulation / term-offering constraints or add curated overrides for `CMPT 398`/`498` consent gating and `PSYC` Science classification.
