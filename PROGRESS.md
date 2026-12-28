# Progress — `feature-prereq-ast-v2`

## Branch & Context

- Branched from `feature-prereq-ast` onto `feature-prereq-ast-v2`.
- Local git identity: `David A <ademoyodavid@gmail.com>`.
- `AGENTS.md` was committed on `main` (`330241d`).
- Review fix round applied on top of `5087a38` (all 7 must-fixes + all should-fixes).

## Done

1. **Empty / `"N/A"` Representation (Q2)**: `parse_prereq_to_ast` emits `{"node_type": "NONE"}`; `evaluate_ast` handles `NONE`, `None`, `{}`, and empty `AND`.
2. **Non-Letter Grade Support (Q4)** + **Review Fix #6 & Evaluator Should-Fixes** (`4546cf3`, `f02bf02`):
   - Aligned parser grade set with evaluator `GRADE_ORDER` (removed `D-`; `"D-"` falls back to `MANUAL_APPROVAL` and never crashes `evaluate_ast`).
   - Added `_normalize_dashes()` in `grade_satisfies()` and `_normalize_taken()`, plus eager `_validate_min_grade()` in `COURSE_CHECK`, `LEVEL_CHECK`, and `CREDIT_CHECK`.
   - Fixed strict-mode `IP` parity (`allow_in_progress=False`) in `LEVEL_CHECK` and `CREDIT_CHECK` so all node types (`COURSE_CHECK`, `LEVEL_CHECK`, `CREDIT_CHECK`, `AT_LEAST_N`) report matching `IP` courses in `in_progress` and prefer completed courses/branches when satisfied.
   - Added level range and `exclude` details to `LEVEL_CHECK` and `CREDIT_CHECK` descriptions.
3. **Structured Rule Nodes & Parser Hardening** + **Review Fixes #1–#4, #7, Should-Fixes** (`4546cf3`, `d390bc8`):
   - `AT_LEAST_N` (`4546cf3`): moved `_group_at_least_n` before implicit-`and` comma conversion, removed `and` as an intra-list separator, stopped on bare commas once `or` appears, moved `_parse_at_least_n` after top-level `OR`/`AND`, and replaced greedy `(.*)` with balanced-paren matching.
   - Uppercase stop-word-guarded department/course regexes (`4546cf3`, `d390bc8`): introduced `NON_DEPT_WORDS`, `DEPT_TOKEN_PATTERN`, and `COURSE_CODE_PATTERN` (never combined with whole-regex `re.IGNORECASE`), preventing lowercase English words and `AND`/`ANY`/`ONE`/`FROM` from becoming dept/course codes or triggering Layer 3 heuristics; fixed multi-department `and`/comma lists in `_protect_dept_lists`.
   - `or higher` / `or above` & multi-level `or` (`4546cf3`, `d390bc8`): added `TOP_LEVEL_OR_RE` and `_protect_level_ranges()` so department restrictions are never dropped; non-contiguous multi-level `or` expands to `OR` of `LEVEL_CHECK` nodes when `count == 1`.
   - Strict exclusions (`d390bc8`): `_protect_exclusions` only consumes `or`-joined course codes (never swallowing a following required `and` course); `_extract_exclusions` validates every exclusion group strictly as course codes and returns `None` (`MANUAL_APPROVAL`) on non-course exclusions; banned keywords are checked against the exclusion-stripped body.
   - Semicolon `OR`, quantifier comma boundary, trailing grade preservation, `and/or`, nested `(Note: ...)`, `"one of the following courses:"`, and 0 counts/credits (`4546cf3`, `d390bc8`): propagated leading grade scope across semicolon `OR` branches, stopped `_group_quantifiers` at `,` and `;`, moved `_tag_trailing_grades` to leaf level so `MANUAL_APPROVAL` preserves trailing grade text, normalized `and/or` to `or`, added balanced-paren `_strip_editorial_notes()`, expanded quantifier/dangling connector patterns for `"the following courses:"`, and rejected `0` (and `>= 100` level-like) counts and `<= 0` credits.
4. **4-Layer Pipeline & Audit Hygiene** + **Review Fix #5, Should-Fixes** (`83efbf5`, `47c98d4`):
   - `load_overrides()` now returns `copy.deepcopy(...)` for the default cache.
   - Extended Layer 2 validation (`_collect_referenced_courses`) to validate excluded course codes in `LEVEL_CHECK` and `CREDIT_CHECK`.
   - Standardized warning schema across all 3 kinds (`kind`, `course_code` = audited course, `raw`, `detail`, plus `unknown_course_code` on `UNKNOWN_COURSE_CODE`).
   - Replaced raw-string `AMBIGUOUS_PRECEDENCE` check with structural detection inside `_parse_expr` (no false positives on `or better`, slashes, or `AT_LEAST_N`; no false negatives when parens, notes, or semicolons are present).
   - Fixed `audit_catalog()` whitespace-only counting and `by_course` override counting on `"N/A"`.
   - Strengthened `test_layer4_ambiguity_warning_and_audit_catalog` with exact assertions on all fields and warning schema checks.
   - Added `.venv/` and `.pytest_cache/` to `.gitignore`.
5. Updated `README.md` to match the fixed implementation.

## In Progress / Not Built

- Nothing left in progress for this review fix round on `feature-prereq-ast-v2`.
- Explicitly not built (per scope): no UI, no degree/program model or 120-credit cap tracking, no professor ratings, no multi-term simulation, no scraper changes, and no `.env` or Supabase modifications.

## Blocked

- None.

## Test Results

- Command: `.\.venv\Scripts\python.exe -m pytest -v` (Python 3.13.7, pytest 9.2.0)
- Result: **91 passed, 0 failed, 0 skipped** in 0.60s (1 external `PytestRemovedIn10Warning` from installed `anyio.pytest_plugin`):
  - `testing/test_normalizer.py`: **21 passed**
  - `testing/test_prereq_parser.py`: **69 passed**
  - `testing/test_scraper_import.py`: **1 passed**

## Local Catalog Audit (Local-Only / UNVERIFIED on Clean Checkouts)

`MacEwan_courses.json` is gitignored and not present in clean checkouts; the figures below were measured read-only against the local `MacEwan_courses.json` (`2,195` total courses, `1,634` non-`N/A`) after the fix commits above:

- **At `5087a38`**: `1,182` pure structured ASTs, `452` courses with `MANUAL_APPROVAL` (`611` nodes), `1` override hit (`CMPT 272`), `157` `UNKNOWN_COURSE_CODE`, `105` `AMBIGUOUS_PRECEDENCE`, `1` `HEURISTIC_ADJACENT_COURSES` (note: prior counts were affected by AST corruptions, whitespace counting, and raw-string ambiguity detection fixed in this round).
- **After review fixes**: `1,256` pure structured ASTs (**+74**: `75` gained, `1` lost `SPAN 360`), `378` courses with `MANUAL_APPROVAL` (**-74**), `487` `MANUAL_APPROVAL` nodes (**-124**), `1` override hit (`CMPT 272`), `0` exceptions, `0` `__GRADE_` leaks, `0` stop-word dept codes, `8` empty-dept `CREDIT_CHECK` nodes (all legitimate `"60 credits"`).
- Warning counts: `207` `UNKNOWN_COURSE_CODE` (`+50` vs `157`, all `50` in rows mentioning `"not including"` from new Layer 2 `exclude` validation), `90` `AMBIGUOUS_PRECEDENCE`, `1` `HEURISTIC_ADJACENT_COURSES` (`ACUP 112`).
- Node counts: `115` `LEVEL_CHECK`, `100` `CREDIT_CHECK`, `10` `AT_LEAST_N`.

## Deviations

1. Added `parsed >= 100` upper bound alongside `parsed <= 0` in `_parse_level_check` so `"any 200 300 level course"` cannot parse as `count=200`.
2. `"6 credits of core or open courses."` splits on `or` into `OR(MANUAL("6 credits of core"), MANUAL("open courses."))` rather than a single `MANUAL_APPROVAL` node (still never promotes `core`/`open` into department codes or `CREDIT_CHECK`).
3. `_unwrap_expr` keeps stripping a trailing period after `)` on parenthesized expressions (e.g. `MANUAL_APPROVAL("3 credits of ENGL (not including creative writing courses)")`).

## Known Limitations & UNVERIFIED

- **Known parser limitations**:
  - `90` mixed `AND`/`OR` prerequisite strings in the local catalog (e.g. `ACCT 430`, `ACCT 493`) still rely on default `AND > OR` precedence until reviewed and promoted into `ingest/prereq_overrides.json`.
  - Mixed-case course typos in source catalog (`SPAN 360` `"Span 230"`, `STAT 322` `"Math 214"`, `STAT 465` `"Math 225"`) intentionally fall back to `MANUAL_APPROVAL` rather than relaxing department case sensitivity.
  - `BIOL 315` (`"...two 200-level or higher Biological Sciences courses (BICM, BIOL, BOTN, GENE, or ZOOL), of which one must be BIOL 207 or BIOL 208."`) no longer accepts unrelated 200-level courses (`ENGL 201` + `ENGL 202`), but the trailing `or BIOL 208` still splits as a top-level `OR` branch until overridden.
  - Remaining `378` courses with `MANUAL_APPROVAL` are mainly consent/permission, high school/placement, standing, or mixed prose.
  - `Restrictions`, `Notes`, and corequisites are not parsed yet; `testing/test_query.py` remains excluded from default `pytest` runs via `pytest.ini`.
- **UNVERIFIED**:
  - Clean-checkout reproduction of `MacEwan_courses.json` audit numbers (file is gitignored).
  - Live Supabase ingest (`ingest/ingest_supabase.py`) and `testing/test_query.py` (no `.env`/database verification run).
  - UI, deployment, and merge to `main` (out of scope).

## Questions for David

- None blocking; when reviewing `feature-prereq-ast-v2`, you can optionally inspect the `90` `AMBIGUOUS_PRECEDENCE` strings (and consider overrides for `BIOL 315` and the 3 mixed-case calendar typos if desired).

## Exact Next Step

1. Fresh read-only review of this branch HEAD SHA.
2. Delete `PROGRESS.md` before merging `feature-prereq-ast-v2` into `main` (moving anything worth keeping into `README.md`).
3. Next branch: `feature-catalog-ast-ingest` — update `ingest/ingest_supabase.py` to persist `prereq_ast` JSONB and verify with an ingest test.
