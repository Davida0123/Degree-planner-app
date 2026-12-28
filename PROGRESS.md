# Progress — `feature-prereq-ast-v2`

## Branch & Context

- Branched from `feature-prereq-ast` onto `feature-prereq-ast-v2`.
- Local git identity: `David A <ademoyodavid@gmail.com>`.
- `AGENTS.md` was committed on `main` (`330241d`) after this branch's base `5191d59`; normal merge/rebase preserves `AGENTS.md` when David later merges.
- Three review fix rounds applied on top of `5087a38`:
  - **Round 0** (`4546cf3`, `d390bc8`, `f02bf02`, `83efbf5`, `47c98d4`, `cf80f6e`) addressed the review at `5087a38`.
  - **Round 1** (`03a42dd`, `0a7b92b`, `a70520e`) addressed the review at `cf80f6e`.
  - **Round 2** (`ae37d02`, `486669c`, `764897e`, plus this docs commit) addresses all 4 must-fix findings, all 4 should-fix items, and the overstated wording flagged in the `a70520e` review.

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
   - **Leading grade scopes & declined `AT_LEAST_N` protection (`486669c`)**: Stripped soft hyphens (`\u00ad`) in `_normalize_dashes()` (fixes `ECON 489` `"C\xad-"`); added `grade(s) of` and optional `or (better|higher|above)` to `LEADING_GRADE_FULL_RE` / `LEADING_GRADE_SHORT_RE`; added `UNPARSED_LEADING_GRADE_RE` + `_protect_unparsed_grade_clauses()` so invalid/unparsed leading grade clauses (e.g. `70%`, `D-` followed by `or`/`;`) fail closed to `MANUAL_APPROVAL` without downgrading RHS options to `D` (stopping before branches with their own valid grade scope or non-course prose like `MATH 114`); broadened `AT_LEAST_N_COUNT_PATTERN` (including `zero`, `0`, `seven..ten`, `\d{2,}`), added negative lookahead `(?!\s+(?:which|those|these|their|its)\b)`, wrapped declined N-of-M clauses in `_group_at_least_n()` (including non-course options and semicolon-introduced `following;`, stopping at `; and`), and moved declined-`AT_LEAST_N` / unparsed-grade guards before Step 1 semicolon splitting in `_parse_expr()`.
   - **Generalized exclusions, comma-after-`)`, and slash exclusions (`764897e`)**: Generalized exclusion keywords to `not including`, `excluding`, `except`, `except for`, and `other than`; added balanced-paren scanning and slash-aware `_normalize_exclusion_inner()` / `_is_valid_exclusion_course_list()` in `_extract_exclusions()` and `_protect_exclusions()`; reordered `normalize_prereq_str()` so `_protect_exclusions()` runs in Step 5a before `_group_quantifiers()` (5b) and `_group_at_least_n()` (5c); taught `_group_quantifiers()` not to break on `,` before exclusions; and guarded Step 6 comma-to-`and` against `(?!\s*(?:exclusion_kw)\b)` so exclusions after any `)` stay attached.
6. Updated `README.md` to match the verified implementation.

## In Progress / Not Built

- Nothing left in progress for Round 2 on `feature-prereq-ast-v2`.
- Explicitly not built (per scope): no UI, no degree/program model or 120-credit cap tracking, no professor ratings, no multi-term simulation, no scraper changes, and no `.env` or Supabase modifications.

## Blocked

- None.

## Test Results

- Command: `.\.venv\Scripts\python.exe -m pytest -v --no-header -q` (Python 3.13.7, pytest 9.2.0)
- Result: **99 passed, 0 failed, 0 skipped** in 0.64s (1 external `PytestRemovedIn10Warning` from installed `anyio.pytest_plugin`):
  - `testing/test_normalizer.py`: **21 passed**
  - `testing/test_prereq_parser.py`: **77 passed**
  - `testing/test_scraper_import.py`: **1 passed**

## Local Catalog Audit (Local-Only / UNVERIFIED on Clean Checkouts)

`MacEwan_courses.json` is gitignored and absent in clean checkouts; the figures below were measured read-only against the local `MacEwan_courses.json` (`2,195` total courses, `1,634` non-`N/A`):

- **At `5087a38`**: `1,182` pure structured ASTs, `452` courses with `MANUAL_APPROVAL` (`611` nodes), `1` override hit (`CMPT 272`), `157` `UNKNOWN_COURSE_CODE`, `105` `AMBIGUOUS_PRECEDENCE`, `1` `HEURISTIC_ADJACENT_COURSES`.
- **At `a70520e`**: `1,256` pure structured ASTs, `378` courses with `MANUAL_APPROVAL` (`489` nodes), `1` override hit (`CMPT 272`), `207` `UNKNOWN_COURSE_CODE`, `90` `AMBIGUOUS_PRECEDENCE`, `1` `HEURISTIC_ADJACENT_COURSES`.
- **After Round 2 (`764897e`)**: `1,256` pure structured ASTs (`gained=0, lost=0, changed_pure=0, changed_manual=3` vs `a70520e`), `378` courses with `MANUAL_APPROVAL` (`487` nodes), `1` override hit (`CMPT 272`), `0` exceptions, `0` `__GRADE_` leaks, `0` stop-word dept codes, `0` unsatisfiable `AT_LEAST_N` (`count > len(children)`).
  - `changed_manual` details vs `a70520e`:
    1. `ECON 489`: soft-hyphen fix (`"C\xad-"` -> `"C-"`) fixed a real silent downgrade from `C-` to `D` on `MATH 115` and `6 credits ECON`, and parsed `ECON 389` as `COURSE_CHECK("ECON 389", "C-")`.
    2. `EASC 323`: Step 5a/5b/6 fix kept `, (not including MATH 160)` attached inside the `OR` branch (`489 -> 487` manual nodes; still `MANUAL_APPROVAL` due to source typo `"a100-level"`).
    3. `MATH 120`: `_protect_unparsed_grade_clauses()` wrapped `(a minimum grade of 80% in Mathematics 30-2)` inside `MANUAL_APPROVAL`.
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

## Known Limitations & UNVERIFIED

- **Known parser limitations**:
  - `90` mixed `AND`/`OR` prerequisite strings in the local catalog (e.g. `ACCT 430`, `ACCT 493`, `HLST 321`, `PNRS 422`) rely on default `AND > OR` precedence until reviewed and promoted into `ingest/prereq_overrides.json`.
  - Mixed-case course typos in source catalog (`SPAN 360` `"Span 230"`, `STAT 322` `"Math 214"`, `STAT 465` `"Math 225"`) intentionally fall back to `MANUAL_APPROVAL` rather than relaxing department case sensitivity.
  - `BIOL 315` (`"...two 200-level or higher Biological Sciences courses (BICM, BIOL, BOTN, GENE, or ZOOL), of which one must be BIOL 207 or BIOL 208."`) rejects unrelated 200-level courses (`ENGL 201` + `ENGL 202`), but the trailing `or BIOL 208` still splits as a top-level `OR` branch until overridden.
  - `EASC 323` contains the source typo `"a100-level"` and remains `MANUAL_APPROVAL`.
  - Unparenthesized exclusion, declined-`AT_LEAST_N`, and unparsed-leading-grade scanners are heuristic boundary scanners verified on the tested shapes and local catalog; unusual prose outside tested forms should still be reviewed via `MANUAL_APPROVAL`/overrides.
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
