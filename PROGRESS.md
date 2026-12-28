# Progress — `feature-prereq-ast-v2`

## Branch & Context

- Branched from `feature-prereq-ast` onto `feature-prereq-ast-v2`.
- Local git identity: `David A <ademoyodavid@gmail.com>`.
- `AGENTS.md` was committed on `main` (`330241d`) after this branch's base `5191d59`; normal merge/rebase preserves `AGENTS.md` when David later merges.
- Two review fix rounds applied on top of `5087a38`:
  - **Round 0** (`4546cf3`, `d390bc8`, `f02bf02`, `83efbf5`, `47c98d4`, `cf80f6e`) addressed the review at `5087a38`. A fresh review of `cf80f6e` found 4 remaining must-fix edge cases in exclusions, dept-list/bare-dept interaction, truncated/3+/range+higher level parsing, and `AT_LEAST_N` bounds (plus 4 should-fixes and overstated wording).
  - **Round 1** (`03a42dd`, `0a7b92b`, plus this docs commit) fixes the findings from the `cf80f6e` review.

## Done

1. **Empty / `"N/A"` Representation (Q2)**: `parse_prereq_to_ast` emits `{"node_type": "NONE"}`; `evaluate_ast` handles `NONE`, `None`, `{}`, and empty `AND`.
2. **Non-Letter Grade Support (Q4) & Evaluator Invariants** (`4546cf3`, `f02bf02`):
   - Aligned parser grade set with evaluator `GRADE_ORDER` (removed `D-`; `"D-"` falls back to `MANUAL_APPROVAL` and does not crash `evaluate_ast`).
   - Added `_normalize_dashes()` in `grade_satisfies()` and `_normalize_taken()`, plus eager `_validate_min_grade()` in `COURSE_CHECK`, `LEVEL_CHECK`, and `CREDIT_CHECK`.
   - Aligned strict-mode `IP` reporting (`allow_in_progress=False`) across `COURSE_CHECK`, `LEVEL_CHECK`, `CREDIT_CHECK`, and `AT_LEAST_N`, with completed courses/branches preferred when satisfied.
   - Added level range and `exclude` details to `LEVEL_CHECK` and `CREDIT_CHECK` descriptions.
3. **Structured Rule Nodes & Parser Hardening — Round 0** (`4546cf3`, `d390bc8`):
   - Added uppercase stop-word-guarded department/course regexes (`NON_DEPT_WORDS`, `DEPT_TOKEN_PATTERN`, `COURSE_CODE_PATTERN`, no whole-regex `re.IGNORECASE`) and Layer 3 `level` suffix guard.
   - Added `TOP_LEVEL_OR_RE` (`or better`/`or higher`/`or above`), semicolon `OR` leading grade scope propagation, comma/semicolon-stopping `_group_quantifiers()`, balanced-paren `_strip_editorial_notes()`, symmetric `and/or` -> `or`, leaf-level `_tag_trailing_grades()` (preserving trailing grade text on `MANUAL_APPROVAL`), `"the following courses:"` handling, and rejection of `0` (and `>= 100`) counts and `<= 0` credits.
   - Added strict course-list validation in `_extract_exclusions()` and checked banned keywords on the exclusion-stripped body.
4. **4-Layer Pipeline & Audit Hygiene** (`83efbf5`, `47c98d4`):
   - `load_overrides()` returns `copy.deepcopy(...)` for the default cache.
   - Extended Layer 2 validation (`_collect_referenced_courses`) to validate excluded course codes in `LEVEL_CHECK` and `CREDIT_CHECK`.
   - Standardized warning schema across all 3 kinds (`kind`, `course_code` = audited course, `raw`, `detail`, plus `unknown_course_code` on `UNKNOWN_COURSE_CODE`).
   - Replaced raw-string `AMBIGUOUS_PRECEDENCE` check with structural detection inside `_parse_expr`.
   - Fixed `audit_catalog()` whitespace-only counting and `by_course` override counting on `"N/A"`.
   - Strengthened `test_layer4_ambiguity_warning_and_audit_catalog` with exact assertions on all fields and warning schema checks.
   - Added `.venv/` and `.pytest_cache/` to `.gitignore`.
5. **Review Fix Round 1** (`03a42dd`, `0a7b92b`):
   - **Exclusions (`03a42dd`)**: Rewrote `_protect_exclusions()` as a clause-aware scanner and moved it into `normalize_prereq_str` Step 5c (before Step 6 comma-to-`and` conversion) so unparenthesized comma lists (`ENGL 108, ENGL 111`), mixed course/prose lists (`ENGL 108 or creative writing courses`, `CMPT 310 or topics courses`), and prose-first lists (`creative writing or CMPT 310`) are wrapped together and rejected to `MANUAL_APPROVAL` instead of dropping exclusions, turning excluded courses into required `AND`s, or allowing excluded courses to satisfy `OR`. Stops before standalone `and` clauses and standalone `or` prerequisite clauses (`a 200-level ...`, `6 credits ...`, etc.).
   - **`AT_LEAST_N` bounds & word counts (`03a42dd`)**: `_group_at_least_n()` now requires `len(items) >= count` and declines ambiguous `not seen_or and len(items) == count` splits right before `and <course>` (e.g. `"Two of CMPT 101, CMPT 103, and CMPT 200."`, `"Three of CMPT 101, CMPT 103, and CMPT 200."`). `_parse_at_least_n()` enforces `count <= len(parts)` and accepts word counts (`two`..`six`) via shared `AT_LEAST_N_PAREN_START_RE`. Declined/unparenthesized N-of-M clauses stay intact as `MANUAL_APPROVAL` in `_parse_expr` Step 2.
   - **Quantifiers & regex symmetry (`03a42dd`)**: Updated `_group_quantifiers()` to guard with `_has_parseable_rule(inner) or "(" in inner` (so `LEVEL_CHECK`/`CREDIT_CHECK` options group properly), and aligned `TRAILING_GRADE_RE` with `or above`.
   - **Dept lists before `(` and bare dept rejection (`0a7b92b`)**: Added `(` to `_protect_dept_lists()` right lookahead and added support for inverted (`a 100-level course in ANTH or SOCI`) and article-less (`300-level CMPT or ENGL courses`) dept lists; `_parse_level_check()` now rejects bare department tokens lacking a level or `(lead/any + course word)`.
   - **Truncated level fragments, 3+ level chains, `<range> or higher`, and `[1-9]00` levels (`0a7b92b`)**: Generalized `_protect_level_ranges()` to collapse arbitrary 2+ level `or` chains (`200-level or 300-level or 400-level` -> `200-400 level`) while skipping course-code prefixes (`DEPT 200 or 300-level`); checked `or higher|above` before `"-"`/`group(2)` in both `_parse_level_check()` and `_parse_credit_check()` (fixing `200-level or 300-level or higher`); rejected truncated level fragments lacking both department and `course`/`courses`/`coursework`; replaced `\d00` (and level `\d{3}`) level regexes with `[1-9]00` so `000-level` is rejected.
6. Updated `README.md` to match the verified implementation without overstated claims.

## In Progress / Not Built

- Nothing left in progress for Round 1 on `feature-prereq-ast-v2`.
- Explicitly not built (per scope): no UI, no degree/program model or 120-credit cap tracking, no professor ratings, no multi-term simulation, no scraper changes, and no `.env` or Supabase modifications.

## Blocked

- None.

## Test Results

- Command: `.\.venv\Scripts\python.exe -m pytest -v --no-header -q` (Python 3.13.7, pytest 9.2.0)
- Result: **95 passed, 0 failed, 0 skipped** in 0.64s (1 external `PytestRemovedIn10Warning` from installed `anyio.pytest_plugin`):
  - `testing/test_normalizer.py`: **21 passed**
  - `testing/test_prereq_parser.py`: **73 passed**
  - `testing/test_scraper_import.py`: **1 passed**

## Local Catalog Audit (Local-Only / UNVERIFIED on Clean Checkouts)

`MacEwan_courses.json` is gitignored and absent in clean checkouts; the figures below were measured read-only against the local `MacEwan_courses.json` (`2,195` total courses, `1,634` non-`N/A`):

- **At `5087a38`**: `1,182` pure structured ASTs, `452` courses with `MANUAL_APPROVAL` (`611` nodes), `1` override hit (`CMPT 272`), `157` `UNKNOWN_COURSE_CODE`, `105` `AMBIGUOUS_PRECEDENCE`, `1` `HEURISTIC_ADJACENT_COURSES`.
- **At `cf80f6e`**: `1,256` pure structured ASTs (`+74`: `75` gained, `1` lost `SPAN 360`), `378` courses with `MANUAL_APPROVAL` (`487` nodes), `1` override hit (`CMPT 272`), `207` `UNKNOWN_COURSE_CODE` (`+50` from Layer 2 `exclude` validation), `90` `AMBIGUOUS_PRECEDENCE`, `1` `HEURISTIC_ADJACENT_COURSES`.
- **After Round 1 (`0a7b92b`)**: `1,256` pure structured ASTs (`gained=0, lost=0, changed_pure=0` vs `cf80f6e`), `378` courses with `MANUAL_APPROVAL` (`489` nodes; `+2` nodes solely from `EASC 323` splitting its typo-bearing `"a100-level PHYS or MATH course, not including MATH 160."` into `OR(CHEM 102, MANUAL("a100-level PHYS"), MANUAL("MATH course"))` AND `MANUAL("not including MATH 160")`), `1` override hit (`CMPT 272`), `0` exceptions, `0` `__GRADE_` leaks, `0` stop-word dept codes, `0` unsatisfiable `AT_LEAST_N` (`count > len(children)`).
- Warning counts: `207` `UNKNOWN_COURSE_CODE`, `90` `AMBIGUOUS_PRECEDENCE`, `1` `HEURISTIC_ADJACENT_COURSES` (`ACUP 112`).
- Node counts: `115` `LEVEL_CHECK`, `100` `CREDIT_CHECK`, `10` `AT_LEAST_N`.

## Deviations

- **From Round 0** (carried forward):
  1. Added `parsed >= 100` upper bound alongside `parsed <= 0` in `_parse_level_check` so `"any 200 300 level course"` cannot parse as `count=200`.
  2. `"6 credits of core or open courses."` splits on `or` into `OR(MANUAL("6 credits of core"), MANUAL("open courses."))` rather than a single `MANUAL_APPROVAL` node (does not promote `core`/`open` to department codes or `CREDIT_CHECK`).
  3. `_unwrap_expr` keeps stripping a trailing period after `)` on parenthesized expressions (e.g. `MANUAL_APPROVAL("3 credits of ENGL (not including creative writing courses)")`).
- **Round 1**:
  1. Added a course-prefix check in `_protect_level_ranges()` (`if re.search(rf"\b{DEPT_TOKEN_PATTERN}\s+$", text[:match.start()]): return match.group(0)`) so phrases like `"CMPT 200 or 300-level"` are not mis-collapsed as level ranges.
  2. `EASC 323` (typo `"a100-level"`) now splits into an `AND` with `MANUAL_APPROVAL("not including MATH 160")` because `_protect_exclusions()` runs before Step 6 comma-to-`and`; still safely requires manual approval.

## Known Limitations & UNVERIFIED

- **Known parser limitations**:
  - `90` mixed `AND`/`OR` prerequisite strings in the local catalog (e.g. `ACCT 430`, `ACCT 493`) still rely on default `AND > OR` precedence until reviewed and promoted into `ingest/prereq_overrides.json`.
  - Mixed-case course typos in source catalog (`SPAN 360` `"Span 230"`, `STAT 322` `"Math 214"`, `STAT 465` `"Math 225"`) intentionally fall back to `MANUAL_APPROVAL` rather than relaxing department case sensitivity.
  - `BIOL 315` (`"...two 200-level or higher Biological Sciences courses (BICM, BIOL, BOTN, GENE, or ZOOL), of which one must be BIOL 207 or BIOL 208."`) rejects unrelated 200-level courses (`ENGL 201` + `ENGL 202`), but the trailing `or BIOL 208` still splits as a top-level `OR` branch until overridden.
  - `EASC 323` contains the source typo `"a100-level"` and remains `MANUAL_APPROVAL` (split into 3 manual nodes instead of 1 after Step 5c exclusion wrapping).
  - Unparenthesized `not including` scanning stops at standalone `and`/`or` prerequisite prefixes (`a 200-level ...`, `6 credits ...`, etc.); unusually phrased prose exclusions outside tested shapes should still be reviewed via `MANUAL_APPROVAL`/overrides.
  - Remaining `378` courses with `MANUAL_APPROVAL` are mainly consent/permission, high school/placement, standing, or mixed prose.
  - `Restrictions`, `Notes`, and corequisites are not parsed yet; `testing/test_query.py` remains excluded from default `pytest` runs via `pytest.ini`.
- **UNVERIFIED**:
  - Clean-checkout reproduction of `MacEwan_courses.json` audit numbers (file is gitignored).
  - Live Supabase ingest (`ingest/ingest_supabase.py`) and `testing/test_query.py` (no `.env`/database verification run).
  - UI, deployment, and merge to `main` (out of scope).

## Questions for David

- None blocking; when reviewing `feature-prereq-ast-v2`, you can optionally inspect the `90` `AMBIGUOUS_PRECEDENCE` strings (and consider overrides for `BIOL 315`, `EASC 323`, and the 3 mixed-case calendar typos if desired).

## Exact Next Step

1. Fresh read-only review of this branch HEAD SHA.
2. When merging `feature-prereq-ast-v2` into `main`, use a normal merge/rebase so `AGENTS.md` (added on `main` at `330241d`) is preserved, and delete `PROGRESS.md` before merge (moving anything worth keeping into `README.md`).
3. Next branch: `feature-catalog-ast-ingest` — update `ingest/ingest_supabase.py` to persist `prereq_ast` JSONB and verify with an ingest test.
