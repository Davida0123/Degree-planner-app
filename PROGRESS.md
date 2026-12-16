# Progress — `feature-prereq-ast-v2`

## Branch & Context

- Branched from `feature-prereq-ast` onto `feature-prereq-ast-v2`.
- Local git identity: `David A <ademoyodavid@gmail.com>`.
- `AGENTS.md` was committed on `main` (`330241d`).

## Done

1. **Empty / `"N/A"` Representation (Q2)**: Switched `parse_prereq_to_ast` empty/`"N/A"` output to `{"node_type": "NONE"}` while keeping `evaluate_ast` compatible with `NONE`, `None`, `{}`, and empty `AND`.
2. **Non-Letter Grade Support (Q4)**:
   - Added parsing for `CR` requirements (e.g., `NURS 245`, `BCSC 497`), `"At least a C- in ..."`, `"credit in ..."`, and Unicode en-dash/minus dashes (`C–`).
   - Implemented `grade_satisfies()` and updated `evaluate_ast(..., allow_in_progress=False, course_credits=None, default_credits=3.0)` returning `{"satisfied", "missing", "reason", "in_progress"}`:
     - `CR` / `TR` satisfy `CR` and letter requirements up to `C-` (rejecting `C` and higher).
     - `IP` conditionally satisfies when `allow_in_progress=True`, preferring completed branches in `OR` and `AT_LEAST_N`.
     - `NC`, `NCR`, `W`, `AU`, `AW`, `IN` never satisfy prerequisites.
3. **Structured Rule Nodes (Q3)**:
   - Added `LEVEL_CHECK`, `CREDIT_CHECK`, and `AT_LEAST_N` parsing and evaluation (department filters, level ranges, `not including` exclusions, `course_credits` lookup, and `IP` preference).
   - Added AST preprocessing wins: `, plus ` normalization, trailing advisory sentence stripping (`strongly recommended`, etc.), and `at least (...)` unwrapping.
4. **4-Layer Confidence Pipeline (Q5)**:
   - Added `ingest/prereq_overrides.json` (unignored in `.gitignore`, seeded with `CMPT 272`) and `load_overrides()`.
   - Added `known_courses` validation (`UNKNOWN_COURSE_CODE` warnings without removing legacy codes), space-separated adjacent-course heuristic (`HEURISTIC_ADJACENT_COURSES` warnings), unparenthesized mixed `AND`/`OR` detection (`AMBIGUOUS_PRECEDENCE` warnings), and `audit_catalog()`.
5. Updated `README.md` with the new AST node types, grading rules, and 4-layer pipeline.

## In Progress / Not Built

- Nothing left in progress on `feature-prereq-ast-v2`.
- Explicitly not built (per scope): no UI, no degree/program model or 120-credit cap tracking, no professor ratings, no multi-term simulation, no scraper changes, and no `.env` or Supabase modifications.

## Blocked

- None.

## Test Results

- Command: `python -m pytest -q` (run in `.venv`, Python 3.13.7, pytest 9.2.0)
- Result: **77 passed** in ~0.25s (1 external `PytestRemovedIn10Warning` from installed `anyio.pytest_plugin`).
- Read-only `audit_catalog()` comparison across `MacEwan_courses.json` (`2,195` total courses, `1,634` non-`N/A`):
  - **Before (`feature-prereq-ast`)**: `1,042` pure course ASTs, `592` courses with `MANUAL_APPROVAL` (`783` `MANUAL_APPROVAL` nodes).
  - **After (`feature-prereq-ast-v2`)**: `1,182` pure structured ASTs (**+140**), `452` courses with `MANUAL_APPROVAL` (**-140**), `611` `MANUAL_APPROVAL` nodes (**-172**), `1` override hit (`CMPT 272`), `0` exceptions, `0` `__GRADE_` leaks.
  - Warning breakdown: `157` `UNKNOWN_COURSE_CODE` (mostly retired/legacy codes kept in `OR` clauses), `105` `AMBIGUOUS_PRECEDENCE` (candidates to review and promote into `ingest/prereq_overrides.json`), `1` `HEURISTIC_ADJACENT_COURSES` (`ACUP 112`).

## Known Limitations

- `105` unparenthesized mixed `AND`/`OR` prerequisite strings in `MacEwan_courses.json` (e.g. `ACCT 430`, `BCSC 308`) still rely on default `AND > OR` precedence until reviewed and promoted into `ingest/prereq_overrides.json`.
- Remaining `452` courses with `MANUAL_APPROVAL` are primarily consent/permission (`173`), high school / placement (`~147`), program/year standing (`~43`), or complex mixed prose (e.g., `"one of which must have a lab"`, `"relevant to the special topic"`).
- `Restrictions` and `Notes` fields (and corequisites) are not parsed into ASTs yet.
- `testing/test_query.py` remains excluded from default `pytest` runs via `pytest.ini`.

## Questions for David

- None blocking; when reviewing `feature-prereq-ast-v2`, you can optionally run `audit_catalog` to export `prereq_audit_warnings.json` (gitignored) and add any high-priority `AMBIGUOUS_PRECEDENCE` courses into `ingest/prereq_overrides.json`.

## Exact Next Step

1. Review and merge `feature-prereq-ast-v2` (which includes `feature-prereq-ast`) into `main`.
2. Next branch: `feature-catalog-ast-ingest` — update `ingest/ingest_supabase.py` to persist `prereq_ast` JSONB (and optionally audit warnings / course credit floats) into Supabase and verify with an explicit ingest test.
