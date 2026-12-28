# Progress — `feature-prereq-ast-v2`

## Branch & Context

- Branched from `feature-prereq-ast` onto `feature-prereq-ast-v2`.
- Local git identity: `David A <ademoyodavid@gmail.com>`.
- `AGENTS.md` was committed on `main` (`330241d`) after this branch's base `5191d59`; normal merge/rebase preserves `AGENTS.md` when David later merges.
- Four review fix rounds applied on top of `5087a38`:
  - **Round 0** (`4546cf3`, `d390bc8`, `f02bf02`, `83efbf5`, `47c98d4`, `cf80f6e`) addressed the review at `5087a38`.
  - **Round 1** (`03a42dd`, `0a7b92b`, `a70520e`) addressed the review at `cf80f6e`.
  - **Round 2** (`ae37d02`, `486669c`, `764897e`, `297bfab`) addressed the review at `a70520e`.
  - **Round 3** (`43ee13e`, `fba3d37`, `c0d566c`, plus this docs commit) addresses all 4 must-fix findings, all 4 should-fix items, and the overstated wording flagged in the `297bfab` review (r2).

## Done

1. **Empty / `"N/A"` Representation (Q2)**: `parse_prereq_to_ast` emits `{"node_type": "NONE"}`; `evaluate_ast` handles `NONE`, `None`, `{}`, and empty `AND`.
2. **Non-Letter Grade Support (Q4) & Evaluator Invariants** (`4546cf3`, `f02bf02`):
   - Aligned parser grade set with evaluator `GRADE_ORDER` (removed `D-`).
   - Added `_normalize_dashes()` in `grade_satisfies()` and `_normalize_taken()`, plus eager `_validate_min_grade()` in `COURSE_CHECK`, `LEVEL_CHECK`, and `CREDIT_CHECK`.
   - Aligned strict-mode `IP` reporting (`allow_in_progress=False`) across `COURSE_CHECK`, `LEVEL_CHECK`, `CREDIT_CHECK`, and `AT_LEAST_N`, with completed courses/branches preferred when satisfied.
   - Added level range and `exclude` details to `LEVEL_CHECK` and `CREDIT_CHECK` descriptions.
3. **Round 0 Parser, 4-Layer Pipeline & Repo Hygiene** (`4546cf3`, `d390bc8`, `83efbf5`, `47c98d4`):
   - Uppercase stop-word-guarded department/course regexes (`NON_DEPT_WORDS`, `DEPT_TOKEN_PATTERN`, `COURSE_CODE_PATTERN`, no whole-regex `re.IGNORECASE`) and Layer 3 `level` suffix guard.
   - `TOP_LEVEL_OR_RE` (`or better`/`or higher`/`or above`), semicolon `OR` leading grade scope propagation, comma/semicolon-stopping `_group_quantifiers()`, balanced-paren `_strip_editorial_notes()`, symmetric `and/or` -> `or`, leaf-level `_tag_trailing_grades()`, `"the following courses:"` handling, rejection of `0` (and `>= 100`) counts and `<= 0` credits.
   - `load_overrides()` returns `copy.deepcopy(...)` for the default cache; Layer 2 validates `exclude` lists; standardized warning schema (`kind`, `course_code` = audited course, `raw`, `detail`, plus `unknown_course_code`); structural `AMBIGUOUS_PRECEDENCE` detection inside `_parse_expr`; `audit_catalog()` whitespace-only and `by_course`-on-`N/A` counting; exact audit test assertions; `.venv/` and `.pytest_cache/` in `.gitignore`.
4. **Round 1 Fixes** (`03a42dd`, `0a7b92b`):
   - Clause-aware `_protect_exclusions()`, `AT_LEAST_N` `len(items) >= count` and word-count support, `_group_quantifiers()` `_has_parseable_rule` guard, `TRAILING_GRADE_RE` `or above`.
   - `(` lookahead + inverted/article-less dept lists in `_protect_dept_lists()`, bare-dept rejection in `_parse_level_check()`, generalized 2+ level `or` chains in `_protect_level_ranges()`, `<range> or higher|above` precedence fix, truncated level fragment rejection, and `[1-9]00` level regexes.
5. **Round 2 Fixes** (`ae37d02`, `486669c`, `764897e`):
   - **Unquantified plural levels, reversed ranges, and trailing level chains (`ae37d02`)**: `_parse_level_check()` now tracks singular `course` vs plural `courses` and rejects unquantified plural/bare level fragments (preserving bare singular `LEGL 460` `"300-level LEGL course."`); `_parse_level_check()` and `_parse_credit_check()` reject reversed ranges (`lo > hi`, e.g. `300-200 level`) before checking `or higher` and unwrap outer parens after exclusion removal; `_protect_level_ranges()` advances past only the 3-digit course number on a dept-prefix skip so trailing chains like `"CMPT 200 or 300-level or 400-level MATH course"` still collapse, and leaves reversed ranges untouched.
   - **Leading grade scopes & declined `AT_LEAST_N` protection (`486669c`, hardened in Round 3 `43ee13e` / `c0d566c`)**: Stripped soft hyphens (`\u00ad`) in `_normalize_dashes()` (fixes `ECON 489` `"C\xad-"`; extended to `by_raw` override keys in `c0d566c`); added `grade(s) of` and optional `or (better|higher|above)` (plus `greater` in `c0d566c`) to `LEADING_GRADE_FULL_RE` / `LEADING_GRADE_SHORT_RE`; added initial `UNPARSED_LEADING_GRADE_RE` + `_protect_unparsed_grade_clauses()` and declined-`AT_LEAST_N` guards (which still had partial-prefix/leading-`(` and grade-variant gaps fixed in Round 3).
   - **Generalized exclusions, comma-after-`)`, and slash exclusions (`764897e`, hardened in Round 3 `fba3d37`)**: Generalized exclusion keywords to `not including`, `excluding`, `except`, `except for`, and `other than`; added balanced-paren scanning and slash-aware `_normalize_exclusion_inner()` / `_is_valid_exclusion_course_list()`; taught `_group_quantifiers()` and Step 6 not to split `,` before exclusions (multi-branch trailing exclusions, slash exclusions + `, COURSE`, and omitted-dept `and <num>` exclusions were subsequently fixed in Round 3 `fba3d37`).
6. **Round 3 Fixes** (`43ee13e`, `fba3d37`, `c0d566c`):
   - **`AT_LEAST_N` partial-prefix & leading-`(` leak fixes (`43ee13e`)**: Refactored `_group_at_least_n()` into `_group_at_least_n_with_protection()` (keeping `_group_at_least_n()` as a wrapper restoring placeholders); only bypasses leading `(` for canonical `at least <count> of (...)` whose balanced `)` lands on a non-list boundary (not `,`, `or`, or `; or`); rejects partial prefixes when a `,`/`or` separator is followed by a non-`item_re` option, rejects non-clean trailing modifiers, widens the `and` ambiguity guard when `not seen_or and len(items) == count`, hides declined spans behind `__DECLINED_AT_LEAST_N__` placeholders across Step 6 (restored before Step 7), and replaces both `_parse_expr()` guards with `_is_declined_at_least_n()`.
   - **Multi-branch trailing exclusions, slash/omitted-dept exclusions, and optional `a minimum` (`fba3d37`)**: Moved `_protect_exclusions()` ahead of Step 1 (`expand_chain`) and Step 2 (`expand_slashes`) with `OMITTED_COURSE_NUM_RE` / `EXCLUSION_PRE_EXPAND_LIST_RE` / `_is_valid_pre_expand_exclusion_list()` so slash exclusions stop before `, COURSE` and omitted-dept `and <num>` stays inside the exclusion; added `inner_paren_start` tracking for pre-parenthesized `(C1 or C2)` / `(C1 / C2)` exclusions; broadened `STANDALONE_PREREQ_START_RE` with optional `a` before `minimum`; added `_split_trailing_exclusions()`, `_extract_codes_from_exclusion_groups()`, `_collect_wildcard_nodes()`, `_collect_course_check_codes()`, `_apply_exclusions_to_wildcards()`, and `_parse_branches_with_trailing_exclusion()` (wired into Step 1 semicolons, Step 2 parenthesized multi-branch groups, Step 3 `OR`, and Step 4 `AND`) so valid trailing exclusions apply across eligible branches and non-course/contradictory/pure-course exclusions fail closed to `MANUAL_APPROVAL`.
   - **Leading grade variants, soft-hyphen override keys, semicolon quantifiers, and ambiguity edge gaps (`c0d566c`)**: Added `greater` (not `equivalent`, keeping `"BIOL 020 or equivalent."` split on `OR`) to `TOP_LEVEL_OR_RE`, `LEADING_GRADE_FULL_RE`, `LEADING_GRADE_SHORT_RE`, and `TRAILING_GRADE_RE`; made `of` optional in `minimum grade(s) [of]`; replaced `_UNPARSED_GRADE_CORE` / `UNPARSED_LEADING_GRADE_RE` / `LEADING_GRADE_ANY_RE` with a case-sensitive-grade 3-tier pattern covering `or equivalent`/`greater`/`more`/`passing`/`comparable`, `plus`/`minus`, `%`/`percent`/`per cent`, and multi-token grade phrases; simplified `_protect_unparsed_grade_clauses()` to stop only at `.`, balanced `)`, or a `;`/`and`/`or` branch beginning with its own valid leading grade scope; reused `_normalize_dashes()` in `_normalize_override_raw_key()` so `\u00ad` matches in `by_raw` overrides; added `_has_upcoming_semi_or()` in `_group_quantifiers()` for semicolon-separated `"One of the following: ..."` lists (preserving `CHEM 342`); routed trailing bare `;` clauses after `; or` to `AND` with `AMBIGUOUS_PRECEDENCE`; and flagged mixed `and`/`or` inside `_parse_at_least_n()`.
7. Updated `README.md` to match the verified implementation.

## In Progress / Not Built

- Nothing left in progress for Round 3 on `feature-prereq-ast-v2`.
- Explicitly not built (per scope): no UI, no degree/program model or 120-credit cap tracking, no professor ratings, no multi-term simulation, no scraper changes, and no `.env` or Supabase modifications.

## Blocked

- None.

## Test Results

- Command: `.\.venv\Scripts\python.exe -m pytest -v --no-header -q` (Python 3.13.7, pytest 9.2.0)
- Result: **105 passed, 0 failed, 0 skipped** in 0.47s (1 external `PytestRemovedIn10Warning` from installed `anyio.pytest_plugin`):
  - `testing/test_normalizer.py`: **22 passed**
  - `testing/test_prereq_parser.py`: **82 passed**
  - `testing/test_scraper_import.py`: **1 passed**

## Local Catalog Audit (Local-Only / UNVERIFIED on Clean Checkouts)

`MacEwan_courses.json` is gitignored and absent in clean checkouts; the figures below were measured read-only against the local `MacEwan_courses.json` (`2,195` total courses, `1,634` non-`N/A`):

- **At `5087a38`**: `1,182` pure structured ASTs, `452` courses with `MANUAL_APPROVAL` (`611` nodes), `1` override hit (`CMPT 272`), `157` `UNKNOWN_COURSE_CODE`, `105` `AMBIGUOUS_PRECEDENCE`, `1` `HEURISTIC_ADJACENT_COURSES`.
- **At `a70520e`**: `1,256` pure structured ASTs, `378` courses with `MANUAL_APPROVAL` (`489` nodes), `1` override hit (`CMPT 272`), `207` `UNKNOWN_COURSE_CODE`, `90` `AMBIGUOUS_PRECEDENCE`, `1` `HEURISTIC_ADJACENT_COURSES`.
- **At `297bfab` (Round 2)**: `1,256` pure structured ASTs, `378` courses with `MANUAL_APPROVAL` (`487` nodes), `1` override hit (`CMPT 272`), `207` `UNKNOWN_COURSE_CODE`, `90` `AMBIGUOUS_PRECEDENCE`, `1` `HEURISTIC_ADJACENT_COURSES`.
- **After Round 3 (`c0d566c`)**: `1,258` pure structured ASTs (`gained=2, lost=0, changed_pure=0, changed_manual=6` vs `297bfab`), `376` courses with `MANUAL_APPROVAL` (`482` nodes), `1` override hit (`CMPT 272`), `0` exceptions, `0` `__GRADE_` leaks, `0` `__DECLINED_AT_LEAST_` leaks, `0` stop-word dept codes, `0` unsatisfiable `AT_LEAST_N` (`count > len(children)`).
  - `gained` vs `297bfab`:
    1. `NURS 251`: `"Minimum grade C- in PNRS 256, HLSC 124, and HLSC 128."` now parses cleanly as `AND` of three `COURSE_CHECK(..., "C-")` nodes (previously `MANUAL_APPROVAL` + silent `D` downgrade on `HLSC 124`, `HLSC 128`).
    2. `NURS 353`: `"Minimum grade C- in HLST 354, NURS 350, and NURS 346."` now parses cleanly as `AND` of three `COURSE_CHECK(..., "C-")` nodes (previously `MANUAL_APPROVAL` + silent `D` downgrade on `NURS 350`, `NURS 346`).
  - `changed_manual` vs `297bfab`:
    1. `MGTS 401`, `MGTS 417`: `"Minimum grade C+ in MGTS 312 or equivalent."` now parses `MGTS 312` as `COURSE_CHECK("MGTS 312", "C+")` while keeping `equivalent.` as `MANUAL_APPROVAL`.
    2. `PNRS 357`: `"Minimum grade of C - in PNRS 311, PNRS 325, PNRS 321."` now fails closed as a single `MANUAL_APPROVAL` node (fixes silent `D` downgrade on `PNRS 325` and `PNRS 321`).
    3. `MATH 114`: preserves `COURSE_CHECK("MATH 099", "C-")`; collapses the two preceding high-school prose branches (`80% in Mathematics 30-1` and `successful completion (50% or better) of Mathematics 31`) into one `MANUAL_APPROVAL` node.
    4. `ENGL 493`, `ENGL 494`: trailing period stripped inside the wrapped `MANUAL_APPROVAL` text (still `MANUAL_APPROVAL`).
- Warning counts: `207` `UNKNOWN_COURSE_CODE`, `90` `AMBIGUOUS_PRECEDENCE`, `1` `HEURISTIC_ADJACENT_COURSES` (`ACUP 112`).
- Node counts: `115` `LEVEL_CHECK`, `100` `CREDIT_CHECK`, `10` `AT_LEAST_N`.

## Deviations

- **Round 0** (carried forward):
  1. Added `parsed >= 100` upper bound alongside `parsed <= 0` in `_parse_level_check` so `"any 200 300 level course"` cannot parse as `count=200`.
  2. `"6 credits of core or open courses."` splits on `or` into `OR(MANUAL("6 credits of core"), MANUAL("open courses."))` rather than a single `MANUAL_APPROVAL` node (does not promote `core`/`open` to department codes or `CREDIT_CHECK`).
  3. `_unwrap_expr` keeps stripping a trailing period after `)` on parenthesized expressions.
- **Round 1**:
  1. Added a course-prefix check in `_protect_level_ranges()` so phrases like `"CMPT 200 or 300-level"` are not mis-collapsed as level ranges (refined in Round 2 to skip only the 3-digit course number).
  2. Prior Round 1 note attributing the `EASC 323` `AND MANUAL("not including ...")` split solely to `"a100-level"` was inaccurate (Step 6 also detached `, (not including ...)` after any `)`); fixed in Round 2 (`764897e`).
- **Round 2**:
  1. Stripped Unicode soft hyphen (`\u00ad`) in `_normalize_dashes()` after spotting catalog `ECON 489` (`"C\xad-"`) during our unparsed-leading-grade scan.
  2. Kept bare singular `"300-level DEPT course"` valid (matching catalog `LEGL 460`) while rejecting unquantified plural `"300-level DEPT courses"` and bare `"300-level DEPT"`.
- **Round 3**:
  1. Made `of` optional in `LEADING_GRADE_FULL_RE` (`minimum grade(s) [of]`) and `STANDALONE_PREREQ_START_RE`, which also resolved catalog `NURS 251`, `NURS 353`, `MGTS 401`, and `MGTS 417` cleanly.
  2. Intentionally excluded `equivalent` from `TOP_LEVEL_OR_RE` so `"BIOL 020 or equivalent."` (and `MGTS 401`/`417`) still splits on `OR` rather than being treated like `or better`.
  3. Routed trailing bare `;` clauses after `; or` (e.g. `"CMPT 101; CMPT 103; or CMPT 200; STAT 151."`) through the mixed-`;` `OR` branch splitter so bare `;` binds as `AND` and emits `AMBIGUOUS_PRECEDENCE`.
  4. Hid declined `AT_LEAST_N` spans behind temporary `__DECLINED_AT_LEAST_N__` placeholders during Step 6 comma-to-`and` conversion and restored them immediately before Step 7 so commas inside declined clauses stay untouched while commas before them still become `and`.

## Known Limitations & UNVERIFIED

- **Known parser limitations**:
  - `90` mixed `AND`/`OR` prerequisite strings in the local catalog (e.g. `ACCT 430`, `ACCT 493`, `HLST 321`, `PNRS 422`) rely on default `AND > OR` precedence until reviewed and promoted into `ingest/prereq_overrides.json`.
  - Mixed-case course typos in source catalog (`SPAN 360` `"Span 230"`, `STAT 322` `"Math 214"`, `STAT 465` `"Math 225"`) intentionally fall back to `MANUAL_APPROVAL` rather than relaxing department case sensitivity.
  - `BIOL 315` (`"...two 200-level or higher Biological Sciences courses (BICM, BIOL, BOTN, GENE, or ZOOL), of which one must be BIOL 207 or BIOL 208."`) rejects unrelated 200-level courses (`ENGL 201` + `ENGL 202`), but the trailing `or BIOL 208` still splits as a top-level `OR` branch until overridden.
  - `EASC 323` contains the source typo `"a100-level"` and remains `MANUAL_APPROVAL`.
  - Unparenthesized exclusion, multi-branch trailing exclusion, declined-`AT_LEAST_N`, semicolon quantifier, and unparsed-leading-grade scanners are heuristic boundary scanners verified on the tested shapes and local catalog; unusual prose outside tested forms should still be reviewed via `MANUAL_APPROVAL`/overrides.
  - Remaining `376` courses with `MANUAL_APPROVAL` are mainly consent/permission, high school/placement, standing, or mixed prose.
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
