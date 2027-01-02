# PROGRESS.md — A2 Corpus Acceptance Gate

Branch: `feature-prereq-ast-v2` (branched from `main` at `b2bed1cb864b6c8dc5930d4fe26fed45a23b68d5`).
Note: Delete `PROGRESS.md` on the branch right before merging to `main` (per repo workflow); the permanent Reviewer Contract and final audit numbers are kept in `README.md`.

## Status

- **Done**:
  - Four invariant-class fixes (one commit per class, no new string-rewriting passes) closing every false-satisfy found in the frozen corpus and template mutations.
  - Golden corpus acceptance gate (`testing/test_corpus_acceptance.py`) covering all `1,229` distinct non-`N/A` strings with adversarial single-course/grade/exclusion/threshold checks and 39 previously false-satisfying repro IDs.
  - Template mutation suite (`testing/test_template_mutations.py`) covering all `493` template clusters across course/department swaps (including `MARK` and `x00` course numbers), valid/invalid grade swaps, `AT_LEAST_N`/`CREDIT_CHECK`/`LEVEL_CHECK` swaps, duplicate-dept `AND` mutations, and 12 out-of-corpus synthetic fail-closed cases.
  - Updated `README.md` with narrowed invariants, final exact audit stats, new test suites, and Reviewer Contract.
- **In progress**: None.
- **Blocked**: None.
- **Questions for David**: None. (Delete `PROGRESS.md` before merging `feature-prereq-ast-v2` into `main`.)
- **Exact next step**: Review and merge `feature-prereq-ast-v2` into `main`, then start `feature-catalog-ast-ingest`.

## Commits Completed

1. `83088ae` — `fix: fail closed on unparenthesized mixed and/or precedence`
2. `54fb8f6` — `fix: guard serial-or normalization against non-course tails`
3. `aca05ab` — `fix: fail closed when or splits prose ending in a course code`
4. `9ff99dd` — `fix: prevent course double-counting across and/at_least_n wildcards`
5. `0b798a2` — `test: add golden corpus acceptance gate and template mutation tests`
6. *(pending commit)* — `docs: add corpus-bounded reviewer contract, audit summary, and merge recommendation`

## Reviewer Contract (Corpus-Bounded Acceptance)

- **Must-fix**: Any reproduction from the frozen golden corpus (`testing/fixtures/macewan_prereq_corpus.json`) or a within-template mutation (swapping course codes, departments, grades, counts, credits, or levels within an existing corpus template) that false-satisfies, crashes, leaks internal markers, or produces an incorrect structured AST.
- **Non-blocking note + fail-closed `MANUAL_APPROVAL` case**: Synthetic out-of-corpus shapes that do not match any frozen corpus template. Do not add new string-rewriting regex passes for out-of-corpus synthetics; verify they fail closed to `MANUAL_APPROVAL` and add a regression case if helpful.
- **Intentional fail-closed corpus items**: Unparenthesized mixed `AND`/`OR` strings and prose-ambiguous strings intentionally fail closed to `MANUAL_APPROVAL` (with `AMBIGUOUS_PRECEDENCE` where applicable) unless explicitly curated in `ingest/prereq_overrides.json`.

## Final Golden Corpus Audit Summary

Verified by `python -m ingest.corpus_audit --check` (`CHECK OK`; frozen `testing/fixtures/macewan_prereq_corpus.json` untouched from `main`):

- **Corpus**: `1,229` distinct non-`N/A` strings (`1,634` non-`N/A` / `2,195` total courses; `561` `N/A`; snapshot `2026-08-11`, catalog year `2026-2027`, SHA-256 `072dbf0db9029eee6dc4bf754d25943135069568a88fbd925f199dae9ca3b06f`).
- **Distinct strings**: `894` `STRUCTURED` (**`72.74%`**), `335` `MANUAL_APPROVAL` (`27.26%`; `172` full, `163` partial, `392` `MANUAL_APPROVAL` nodes).
- **Catalog courses**: `1,231` pure structured (**`75.34%`**), `403` with `MANUAL_APPROVAL` (`24.66%`; `461` `MANUAL_APPROVAL` nodes).
- **Templates**: `493` distinct (`215` structured-only, `278` manual-only, `0` mixed).
- **Overrides & warnings**:
  - `override_hits`: `1` (`CMPT 272` / `P0108`).
  - `AMBIGUOUS_PRECEDENCE`: `89` distinct / `97` courses.
  - `HEURISTIC_ADJACENT_COURSES`: `1` distinct / `1` course.
  - `UNKNOWN_COURSE_CODE`: `119` distinct / `178` courses.

## `MANUAL_APPROVAL` List Summary (`335` distinct / `403` courses)

Mutually exclusive primary-reason buckets derived from `testing/fixtures/macewan_prereq_audit.json` (precedence order: `AMBIGUOUS_PRECEDENCE`, consent/permission/approval, high school/placement/language/gateway exam, standing/program/CGPA/non-course requirement, catalog typo/mixed-case/hyphenated prep code, other prose/missing-`or` quantifier lists/`&`, complex credit/level/subject/advisory prose):

| Category | Distinct | Courses | Examples |
| --- | ---: | ---: | --- |
| Consent / permission / approval | 94 | 125 | `P0001` (`BUSN 450`), `P0002` (`BUSN 350`), `P0015` (`ORGA 330`) |
| `AMBIGUOUS_PRECEDENCE` (unparenthesized mixed `AND`/`OR`) | 89 | 97 | `P0003` (`ACCT 493`), `P0019` (`NURS 344`), `P0036` (`EASC 406`) |
| Complex credit / level / subject / advisory prose | 66 | 77 | `P0021` (`MUSC 368`), `P0022` (`ENGL 399`), `P0023` (`INTB 255`) |
| High school / placement / language / gateway exam | 49 | 64 | `P0033` (`MATH 114`), `P0048` (`EOPT 064`), `P0050` (`EOPT 065`) |
| Standing / program / CGPA / non-course requirement | 23 | 24 | `P0065` (`ANTH 210`/`ANTH 251`), `P0112` (`CMPT 310`), `P0175` (`POLS 244`) |
| Other prose / missing-`or` quantifier lists / `&` | 9 | 10 | `P0056` (`ECON 345`), `P0277` (`PHYS 206`), `P0878` (`POLS 471`) |
| Catalog typo / mixed-case / hyphenated prep code | 5 | 6 | `P0165` (`STAT 465`), `P0215` (`SPAN 360`), `P0554` (`MATH 020-1`/`MATH 020-2`) |
| **Total** | **335** | **403** | |

## Exact Test Results

Command: `.\.venv\Scripts\python.exe -m pytest -v` (Python 3.13.7, pytest 9.2.0):

| Test file | Passed |
| --- | ---: |
| `testing/test_corpus_acceptance.py` | 43 |
| `testing/test_corpus_audit.py` | 7 |
| `testing/test_normalizer.py` | 22 |
| `testing/test_prereq_parser.py` | 119 |
| `testing/test_scraper_import.py` | 1 |
| `testing/test_template_mutations.py` | 15 |
| **Total** | **207 passed, 0 failed** |

- Warnings: `1` external warning (`PytestRemovedIn10Warning` from `.venv\Lib\site-packages\anyio\pytest_plugin.py:14`, not in repo code).
- Audit check: `.\.venv\Scripts\python.exe -m ingest.corpus_audit --check` exited `0` (`CHECK OK`).

## Material Deviations

1. **Fail closed on unparenthesized mixed `AND`/`OR` precedence (`83088ae`)**:
   - *What*: `_parse_expr`, `_parse_at_least_n`, and `_parse_branch_list` emit `AMBIGUOUS_PRECEDENCE` and return `MANUAL_APPROVAL` for unparenthesized mixed `AND`/`OR`, mixed `;`/`or` with `;`/`and` or bare `;`, and mixed `and`/`;` with `or` inside `AT_LEAST_N` (without the previous `_has_parseable_rule(p)` bypass).
   - *Why better*: Eliminates silent wrong precedence without guessing intent or adding string-rewriting passes.
   - *Trade-off*: Moved `23` distinct strings / `27` courses from `STRUCTURED` to `MANUAL_APPROVAL`, closing `20` active `STRUCTURED` false-satisfies, `~15` partial-`MANUAL` false-satisfies, and `P0108` mutation false-satisfies.
   - *How tested*: `testing/test_prereq_parser.py`, `testing/test_corpus_audit.py`, `testing/test_corpus_acceptance.py`, `testing/test_template_mutations.py` (`P0108` override-bypass check).
2. **Narrowed Step 4 `serial_or_pattern` lookahead (`54fb8f6`)**:
   - *What*: Narrowed the existing `serial_or_pattern` regex lookahead to require a course code (optionally `[GRADE] in`) after `or` (no new pass).
   - *Why better*: Prevents non-course tails (`OR Program Approval`, `OR consent of the department`) from converting preceding comma-separated required courses into `or`.
   - *Trade-off*: Zero `STRUCTURED` regressions; closes `NURS 384` (`P1072`), `HLST 400` (`P0774`), `CLAS 353` (`P0105`), `ECCS 380` (`P0455`), and `SUST 301` (`P1104`).
   - *How tested*: `test_serial_or_ignores_non_course_tails`, `test_serial_or_preserves_valid_course_and_grade_tails`, and golden corpus acceptance checks.
3. **Fail closed when non-semicolon `OR` splits prose ending in a course code (`aca05ab`)**:
   - *What*: Added `_MANUAL_TRAILING_COURSE_RE`, `_is_manual_ending_in_course_code`, and `is_semi_split` so non-semicolon `OR` fails closed when a `MANUAL_APPROVAL` branch ends in an uppercase course code followed by a branch without an explicit leading grade scope.
   - *Why better*: Prevents orphaned RHS `COURSE_CHECK` branches (e.g., `... who completed CYCS 200 or CYCS 201`) without adding string-rewriting passes.
   - *Trade-off*: Narrows prose-wrapped `OR` branches on `BIOL 315` (`P1046`), `HIST 476` (`P0911`), and `HIST 411` (`P0912`) to `MANUAL_APPROVAL`.
   - *How tested*: `test_or_splitting_prose_ending_in_course_code_fails_closed`, `test_or_prose_course_code_guard_preserves_valid_branches`, and golden corpus acceptance checks.
4. **Disjoint course allocation across `AND`/`AT_LEAST_N` scoped wildcards in `evaluate_ast` (`9ff99dd`)**:
   - *What*: Evaluator-only backtracking allocation enforces distinct course assignment across sibling nodes when scoped `LEVEL_CHECK`/`CREDIT_CHECK` wildcards exist (preserving completed-over-IP preference and strict-mode `in_progress` reporting).
   - *Why better*: Eliminates double-counting without altering AST schemas or breaking unscoped total-credit checks (`departments=[]`, `min_level=None`, `max_level=None`).
   - *Trade-off*: Small backtracking cost only when scoped wildcards appear alongside `AND`/`AT_LEAST_N` siblings; closes `P0964` (`26` `ENGL` courses), `P0486` (`BCSC 205`), `P0271` (`ENGL 488`), and same-dept `AND` mutations.
   - *How tested*: `test_disjoint_course_allocation_prevents_double_counting`, `test_disjoint_corpus_entries_accept_valid_distinct_sets`, and `test_count_credit_and_level_swaps_across_relevant_templates`.

## Known Limitations & `UNVERIFIED`

- **`UNVERIFIED`**:
  - Live Supabase ingest (`ingest/ingest_supabase.py`).
  - Manual live Supabase query (`testing/test_query.py`, ignored by `pytest.ini`).
  - Live catalog scrape (`source/scraper.py`).
  - UI / deployment (none exists in this repository yet).
- **Known limitations**:
  - `requirements.txt` contains pre-existing unpinned packages (out of scope for A2).
  - `ingest/prereq_overrides.json` currently curates only `CMPT 272` (`P0108`); additional ambiguous corpus strings fail closed to `MANUAL_APPROVAL` until curated.

## Merge Recommendation

**RECOMMEND MERGE** of `feature-prereq-ast-v2` into `main` under corpus-bounded acceptance:

- `72.74%` distinct (`894 / 1,229`) and `75.34%` catalog courses (`1,231 / 1,634`) pure structured ASTs.
- `0` false-satisfies across all `1,229` frozen corpus strings and all `493` template clusters (including course/dept/`x00`, grade, count, credit, and level mutations).
- `207 passed, 0 failed` (`pytest -v`), and `corpus_audit --check` exits `0` (`CHECK OK`).
- Before merging, delete `PROGRESS.md` on the branch (the permanent Reviewer Contract and audit summary live in `README.md`).
