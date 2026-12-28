# Progress — `feature-prereq-ast-v2`

## Branch & Context

- Branched from `feature-prereq-ast` onto `feature-prereq-ast-v2`.
- Local git identity: `David A <ademoyodavid@gmail.com>`.
- `AGENTS.md` was committed on `main` (`330241d`) after this branch's base `5191d59`; normal merge/rebase preserves `AGENTS.md` when David later merges.
- Six review fix rounds applied on top of `5087a38`:
  - **Round 0** (`4546cf3`, `d390bc8`, `f02bf02`, `83efbf5`, `47c98d4`, `cf80f6e`) addressed the review at `5087a38`.
  - **Round 1** (`03a42dd`, `0a7b92b`, `a70520e`) addressed the review at `cf80f6e`.
  - **Round 2** (`ae37d02`, `486669c`, `764897e`, `297bfab`) addressed the review at `a70520e`.
  - **Round 3** (`43ee13e`, `fba3d37`, `c0d566c`, `4cb2afa`) addressed the named reproductions from review r2 (`297bfab`), though adjacent-path leaks remained in all 4 must-fix invariants and the soft-hyphen override test was tautological.
  - **Round 4** (`a5779f3`, `8349456`, `4e459bc`, `ea3467b`) closed the `4cb2afa` named reproductions, though fresh review at `ea3467b` found 5 remaining must-fix leaks (`_parse_at_least_n` inner parsing, `plus` word-sign grades, Case B `OR`+`AND`/`;` exclusions, multi-department `and` exclusions, and multi-`AND`/synthetic-slash grade propagation) plus 4 should-fix items.
  - **Round 5** (`8a20a47`, `32ae2ed`, plus this docs commit) addresses the 5 must-fix invariants and should-fix items #1–#3 from the `ea3467b` review (in tested shapes) and documents should-fix #4 (`requirements.txt` pinning) without changing dependencies on this branch.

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
   - **`AT_LEAST_N` partial-prefix & leading-`(` leak fixes (`43ee13e`, hardened in Round 4 `a5779f3`)**: Refactored `_group_at_least_n()` into `_group_at_least_n_with_protection()`; restricted leading-`(` bypass to canonical `at least <count> of (...)` (later tightened in `a5779f3` against `; ITEM; or ITEM`); rejected partial prefixes before non-`item_re` options and non-clean trailing modifiers; widened the `and` ambiguity guard; hid declined spans behind `__DECLINED_AT_LEAST_N__` placeholders across Step 6; and replaced both `_parse_expr()` guards with `_is_declined_at_least_n()`.
   - **Multi-branch trailing exclusions, slash/omitted-dept exclusions, and optional `a minimum` (`fba3d37`, hardened in Round 4 `8349456`)**: Moved `_protect_exclusions()` ahead of Step 1 (`expand_chain`) and Step 2 (`expand_slashes`); broadened `STANDALONE_PREREQ_START_RE` with optional `a` before `minimum`; added `_split_trailing_exclusions()` and `_parse_branches_with_trailing_exclusion()` (initially covering `parts[-1]` only; generalized to non-final branches, Case B `OR`+`AND`, parenthesized/same-dept/`, or` exclusions, and non-wildcard `AT_LEAST_N` fail-closed in `8349456`).
   - **Leading grade variants, soft-hyphen override keys, semicolon quantifiers, and ambiguity edge gaps (`c0d566c`, hardened in Round 4 `4e459bc`)**: Added `greater` (not `equivalent`) to `TOP_LEVEL_OR_RE` and grade regexes; made `of` optional in `minimum grade(s) [of]`; expanded `_UNPARSED_GRADE_CORE`; reused `_normalize_dashes()` in `_normalize_override_raw_key()` (tautological test replaced with sentinel AST in `4e459bc`); added `_has_upcoming_semi_or()` (relaxed for prose middle branches in `4e459bc`); routed trailing bare `;` after `; or` to `AND` with `AMBIGUOUS_PRECEDENCE`; and flagged mixed `and`/`or` inside `_parse_at_least_n()` (extended to `;` in `a5779f3`).
7. **Round 4 Fixes** (`a5779f3`, `8349456`, `4e459bc`):
   - **`AT_LEAST_N` semicolon-OR, post-`or` comma, and comma-`and` leaks (`a5779f3`)**: Added `_semi_tail_has_parseable_or()` and `_comma_tail_continues_list()`; updated `_is_declined_at_least_n()` and `_group_at_least_n_with_protection()` to decline `; ITEM; or ITEM` and parseable `; or ...` tails (preserving `PSYC 475` and `MARK 440`), post-`or` comma option continuations (preserving `BIOL 421`), and ambiguous comma-only `AT_LEAST_N` lists followed by `, and COURSE` even when `len(items) > count`; also flagged top-level `;` inside `_parse_at_least_n()` as `AMBIGUOUS_PRECEDENCE`.
   - **Non-final multi-branch exclusions and paren/same-dept/`, or` exclusions (`8349456`)**: Added `_is_same_dept_course_start()` and updated `_protect_exclusions()` so any valid pre-parenthesized exclusion group (not just `or`/`/`) stops before `, COURSE`, same-dept `and DEPT NUM` before `seen_list_conj` stays excluded (multi-dept and any-dept `and` exclusions were subsequently fixed in Round 5 `32ae2ed`), and `, or` after `seen_list_conj` breaks on standalone/cross-dept branches; refactored `_parse_branches_with_trailing_exclusion()` to iterate every branch `k > 0` (including wrapped declined `AT_LEAST_N` exclusions), check contradictions only against prefix `0..k`, and fail closed on pure non-wildcard branches (`_count_manual_nodes == 0`) including `AT_LEAST_N` on direct branches (Case B `; and` / `and_subs[1:-1]` / empty `earlier_wildcards` non-wildcard and declined `AT_LEAST_N` / `sub0_body` leading grade and inner `AT_LEAST_N` exclusions were subsequently fixed in Round 5 `8a20a47` and `32ae2ed`).
   - **Leading-grade scope downgrades, non-tautological override test, and semicolon prose (`4e459bc`)**: Allowed optional `of` in `grade(s) [of]` and optional `a` in `minimum of [a]`; expanded `_UNPARSED_GRADE_CORE` with spaced signs (`C -`), parenthesized qualifiers (`(70%)`, `(B-)`, `(or equivalent)`), and `or equivalent grade`; added `_find_clause_start()`, `_paren_depth_at()`, `_first_top_level_clause()`, and `_has_unparsed_leading_grade_clause()` so mid-clause valid grade suffixes inside unrecognized intros no longer skip wrapping (without extra parens around a whole-string sentence); added `_propagated_branch_grade()` / `running_grade` across sibling `OR`/`AND`/`;` branches without leaking past explicit parens (multi-`AND` branches, synthetic slash parens, Case B `rest_and_nodes`, `_parse_at_least_n` inner grades, and `plus` word-sign variants were subsequently fixed in Round 5 `8a20a47` and `32ae2ed`); replaced the tautological soft-hyphen override test with a distinct `B+` sentinel + `override_hits == 1` check; and relaxed `_has_upcoming_semi_or()` via `prefix_has_rule or any(...)` so prose middle branches inside semicolon `One of` lists parse cleanly.
8. **Round 5 Fixes** (`8a20a47`, `32ae2ed`):
   - **`_parse_at_least_n` inner parsing, `plus` word-sign grades, `GPA` phrases, and N-of-M phrasing (`8a20a47`)**: Extracted `_parse_branch_list()` and `_next_running_grade()` from `_parse_branches_with_trailing_exclusion()` and routed `_parse_at_least_n()` through it after checking `_has_unparsed_leading_grade_clause(inner)` and flagging top-level `;` (via `split_at_top_level(inner, r";") > 1`) as `AMBIGUOUS_PRECEDENCE`; added `allow_cr_downgrade` so an outer `C-` scope does not downgrade subsequent `AT_LEAST_N` items to `CR` (preserving `BCSC 426`). Scoped the `plus` -> `and` rewrite in `_preprocess_for_ast()` so `[A-F] plus` grade phrases are preserved and fail closed instead of splitting on synthetic `and`. Added `gpa`/`cgpa`/`average`/`score` (explicitly excluding `mark`, which is a MacEwan department code) and `_GPA_GRADE` to `_UNPARSED_GRADE_CORE`. Added missing word counts (`eleven`, `thirteen`, `fourteen`, `sixteen`, `seventeen`, `nineteen`) to `WORD_TO_INT`, broadened `AT_LEAST_N_COUNT_PATTERN` to match those word counts, and extended `AT_LEAST_N_PREFIX_RE` from `of` to `(?:of|courses?\s+from|from)`.
   - **Case B `OR`+`AND`/`;` exclusions, multi-department `and` exclusions, multi-`AND`/synthetic-slash grade propagation, and level-chain expansion (`32ae2ed`)**: Updated `_split_trailing_exclusions()` to strip trailing `[.;]`, added `_extract_branch_trailing_exclusion()` and `_split_and_subclauses()`, and updated `_parse_branch_list()` so Case B loops across all `and_subs` (catching `and_subs[1:-1]`, trailing `;` after `; or`, non-wildcard and declined-`AT_LEAST_N` branches when `earlier_wildcards` is empty, and `sub0_body` leading grade propagation onto `and_subs[1:]`). Added `_extract_exclusion_target_depts()` and `_is_excluded_dept_course_start()` in `_protect_exclusions()` so multi-department and any-department wildcard exclusions keep excluded `and DEPT NUM` courses inside the exclusion (stopping before a third non-target or post-`seen_list_conj` course). Added `_normalize_prereq_with_metadata()` (with `normalize_prereq_str()` returning `[0]`) and `synthetic_out` on `_group_quantifiers()` to track synthetic parens from slash expansion (when not already wrapped in user parens) and quantifier grouping; updated `_unparen_leading_grade()` / `_propagated_branch_grade()` to cross synthetic slash/quantifier parens (not explicit user parens) and scan all `and_subs` rather than only `and_subs[-1]`. Added `_LEVEL_CHAIN_FOLLOW_PATTERN` to `dept_chain_pattern` and `expand_chain()` so omitted-dept numbers starting trailing level chains/ranges (e.g. `300 or 400-level`, `300-400 level`, `300- or 400-level`) are not prefixed with the preceding department.
9. Updated `README.md` to match the verified implementation.

## In Progress / Not Built

- Nothing left in progress for Round 5 on `feature-prereq-ast-v2`.
- Explicitly not built (per scope): no UI, no degree/program model or 120-credit cap tracking, no professor ratings, no multi-term simulation, no scraper changes, no `requirements.txt` pinning changes, and no `.env` or Supabase modifications.

## Blocked

- None.

## Test Results

- Command: `.\.venv\Scripts\python.exe -m pytest -v --no-header -q` (Python 3.13.7, pytest 9.2.0)
- Result: **111 passed, 0 failed, 0 skipped** in 0.79s (1 external `PytestRemovedIn10Warning` from installed `anyio.pytest_plugin`):
  - `testing/test_normalizer.py`: **22 passed**
  - `testing/test_prereq_parser.py`: **88 passed**
  - `testing/test_scraper_import.py`: **1 passed**

## Local Catalog Audit (Local-Only / UNVERIFIED on Clean Checkouts)

`MacEwan_courses.json` is gitignored and absent in clean checkouts; the figures below were measured read-only against the local `MacEwan_courses.json` (`2,195` total courses, `1,634` non-`N/A`):

- **At `5087a38`**: `1,182` pure structured ASTs, `452` courses with `MANUAL_APPROVAL` (`611` nodes), `1` override hit (`CMPT 272`), `157` `UNKNOWN_COURSE_CODE`, `105` `AMBIGUOUS_PRECEDENCE`, `1` `HEURISTIC_ADJACENT_COURSES`.
- **At `a70520e`**: `1,256` pure structured ASTs, `378` courses with `MANUAL_APPROVAL` (`489` nodes), `1` override hit (`CMPT 272`), `207` `UNKNOWN_COURSE_CODE`, `90` `AMBIGUOUS_PRECEDENCE`, `1` `HEURISTIC_ADJACENT_COURSES`.
- **At `297bfab` (Round 2)**: `1,256` pure structured ASTs, `378` courses with `MANUAL_APPROVAL` (`487` nodes), `1` override hit (`CMPT 272`), `207` `UNKNOWN_COURSE_CODE`, `90` `AMBIGUOUS_PRECEDENCE`, `1` `HEURISTIC_ADJACENT_COURSES`.
- **At `4cb2afa` (Round 3)**: `1,258` pure structured ASTs, `376` courses with `MANUAL_APPROVAL` (`482` nodes), `1` override hit (`CMPT 272`), `207` `UNKNOWN_COURSE_CODE`, `90` `AMBIGUOUS_PRECEDENCE`, `1` `HEURISTIC_ADJACENT_COURSES`.
- **After Round 4 (`4e459bc` / `ea3467b`)**: `1,258` pure structured ASTs (`gained=0, lost=0, changed_pure=15, changed_manual=18` vs `4cb2afa`), `376` courses with `MANUAL_APPROVAL` (`479` nodes), `1` override hit (`CMPT 272`), `0` exceptions, `0` `__GRADE_` leaks, `0` `__DECLINED_AT_LEAST_` leaks, `0` stop-word dept codes, `0` unsatisfiable `AT_LEAST_N` (`count > len(children)`).
  - `changed_pure` (`15`) vs `4cb2afa`: sibling `running_grade` propagation fixed silent `D` downgrades on `ACCT 430` (`ACCT 322` -> `C-`), `ECCS 170`/`175`/`220`/`225`/`270`/`275` (trailing course -> `C`), `ECDV 170`/`175`/`220`/`225`/`270`/`275` (trailing course -> `C`), `THAS 203` (`THAS 202` -> `C-`), and `THAS 215` (`THAS 234`, `THAS 237` -> `C-`).
  - `changed_manual` (`18`) vs `4cb2afa`: `DESN 395` upgraded `DESN 311`/`313` from `D` to `CR`; `FNCE 201`, `MGTS 315`, and `PSYC 315` stopped downgrading trailing courses to `D` by keeping the unparsed leading-grade prose wrapped in `MANUAL_APPROVAL`; `CHEM 498`, `SOCI 394`, and `SOCI 395` merged adjacent `MANUAL_APPROVAL` nodes (`482 -> 479`); and `CMPT 310`, `CYCW 205`, `ECCS 260`/`310`/`355`/`360`/`425`/`440`, `ENGL 493`/`494`, and `PNRS 357` changed only a trailing period inside `MANUAL_APPROVAL` text.
- **After Round 5 (`32ae2ed`)**: `1,258` pure structured ASTs (`0` changed courses vs `ea3467b`), `376` courses with `MANUAL_APPROVAL` (`479` nodes), `1` override hit (`CMPT 272`), `0` exceptions, `0` `__GRADE_` leaks, `0` `__DECLINED_AT_LEAST_` leaks, `0` stop-word dept codes, `0` unsatisfiable `AT_LEAST_N`.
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
- **Round 4**:
  1. Unwrapped declined `AT_LEAST_N` branch parens inside `_parse_branches_with_trailing_exclusion()` (only when `_is_declined_at_least_n(unwrapped_part)` is True) so trailing exclusions attached after declined `AT_LEAST_N` lists (e.g. `"One of CMPT 200 or at least 2 of (...), not including CMPT 310"`) are still detected and fail closed without altering `CMPT 455`-style parenthesized `AND` branches.
  2. Skipped wrapping in `_protect_unparsed_grade_clauses()` when `wrap_start == 0` and the span covers the whole string (up to an optional trailing period) so single-sentence fallbacks like `"CMPT 101 with a minimum grade of B in the previous term."` do not gain redundant outer parentheses; `_parse_expr()` still catches them via `_has_unparsed_leading_grade_clause()`.
  3. Propagated unparenthesized sibling leading grades (`running_grade`) across `OR`/`AND`/`;` branches (without leaking past explicit `(...)`), which fixed 15 pure catalog ASTs (`ACCT 430`, `ECCS`, `ECDV`, `THAS`) and `DESN 395` (`CR`).

- **Round 5**:
  1. Excluded `mark` from `_UNPARSED_GRADE_CORE` keywords because `MARK` is a real MacEwan department code.
  2. Added `allow_cr_downgrade` to `_parse_branch_list()` (disabled inside `_parse_at_least_n()` when outer `current_grade != "D"`) so an outer `C-` scope is not overwritten by `CR` on a later item while preserving `BCSC 426`.
  3. Kept `requirements.txt` untouched (Should-Fix #4): the unpinned entries (`beautifulsoup4`, `requests`, `python-dotenv`, `supabase`, `pytest`) pre-date this branch (`6e06c48`), and `ingest/prereq_parser.py` uses only Python stdlib. Recommend pinning versions in a separate `chore:` commit before merge.

## Known Limitations & UNVERIFIED

- **Known parser limitations**:
  - `90` mixed `AND`/`OR` prerequisite strings in the local catalog (e.g. `ACCT 430`, `ACCT 493`, `HLST 321`, `PNRS 422`) rely on default `AND > OR` precedence until reviewed and promoted into `ingest/prereq_overrides.json`.
  - Mixed-case course typos in source catalog (`SPAN 360` `"Span 230"`, `STAT 322` `"Math 214"`, `STAT 465` `"Math 225"`) intentionally fall back to `MANUAL_APPROVAL` rather than relaxing department case sensitivity.
  - `BIOL 315` (`"...two 200-level or higher Biological Sciences courses (BICM, BIOL, BOTN, GENE, or ZOOL), of which one must be BIOL 207 or BIOL 208."`) rejects unrelated 200-level courses (`ENGL 201` + `ENGL 202`), but the trailing `or BIOL 208` still splits as a top-level `OR` branch until overridden.
  - `EASC 323` contains the source typo `"a100-level"` and remains `MANUAL_APPROVAL`.
  - Unparenthesized exclusion, multi-branch trailing exclusion, declined-`AT_LEAST_N`, semicolon quantifier, and unparsed-leading-grade scanners are heuristic boundary scanners verified on the tested shapes and local catalog; unusual prose outside tested forms should still be reviewed via `MANUAL_APPROVAL`/overrides.
  - Remaining `376` courses with `MANUAL_APPROVAL` are mainly consent/permission, high school/placement, standing, or mixed prose.
  - `Restrictions`, `Notes`, and corequisites are not parsed yet; `testing/test_query.py` remains excluded from default `pytest` runs via `pytest.ini`.
- Unpinned dependencies in `requirements.txt` (pre-existing from `6e06c48`; outside parser scope on this branch).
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
