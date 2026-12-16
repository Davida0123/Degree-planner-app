# Progress — `feature-prereq-ast`

## Preflight & Repo Notes

- `AGENTS.md` was **not** present in the repository root locally or on `origin/main` (`5191d59`). This session followed the `AGENTS.md — Degree Planner App` document attached to the task prompt and did not commit `AGENTS.md` unrequested.
- Working branch: `feature-prereq-ast` (branched from `main` at `5191d59`).
- Local git identity configured for this repository only: `David A <ademoyodavid@gmail.com>`.

## Done

1. Fixed `.vscode/settings.json` from two JSON objects into one valid JSON object.
2. Added `requirements.txt` (`beautifulsoup4`, `requests`, `python-dotenv`, `supabase`, `pytest`) and `pytest.ini` (`pythonpath = .`, ignoring manual Supabase script `testing/test_query.py`).
3. Added `if __name__ == "__main__":` guard to `source/scraper.py` without changing scraping behavior, and added `testing/test_scraper_import.py`.
4. Implemented `parse_prereq_to_ast(raw: str) -> dict` in `ingest/prereq_parser.py` wiring `normalize_prereq_str`, `extract_grade_requirements`, `make_course_node`, and `split_at_top_level` (fixing top-level offset matching for `\b`, word boundaries on 3-digit course codes, quantifier grouping for `one of` / `either`, leading and trailing grade scopes, semicolons, slashes, and editorial `(Note: ...)` stripping).
5. Implemented `evaluate_ast(node, taken)` in `ingest/prereq_parser.py` returning `{"satisfied": bool, "missing": list[str], "reason": str}` with grade order `A+ > A > A- > B+ > B > B- > C+ > C > C- > D+ > D > F`.
6. Converted `testing/test_normalizer.py` cases to `@pytest.mark.parametrize` assertions and added AST parse and evaluation unit tests in `testing/test_prereq_parser.py`.
7. Updated `README.md` to document what currently works, how to run tests, and what is not built yet.

## In Progress / Not Built

- Nothing left in progress on `feature-prereq-ast`.
- Explicitly not built (per scope): no UI, no degree/program model or 120-credit cap tracking, no professor ratings, no multi-term simulation, no scraper behavior changes, and no `.env` or Supabase modifications.

## Blocked

- None.

## Test Results

- Command: `python -m pytest -q` (run in `.venv`, Python 3.13.7, pytest 9.2.0)
- Result: **50 passed** in ~0.23s (1 external `PytestRemovedIn10Warning` from installed `anyio.pytest_plugin`).
- Read-only smoke check across local `MacEwan_courses.json` (`2,195` total courses, `1,634` non-`N/A` prerequisites):
  - `1,042` parsed into pure course ASTs (`COURSE_CHECK` + `AND`/`OR`).
  - `592` included at least one `MANUAL_APPROVAL` node (non-course rules, consent, standing, or level/credit rules).
  - `0` unhandled exceptions and `0` `__GRADE_` tag leaks in `MANUAL_APPROVAL` nodes.

## Known Limitations

- **Ambiguous unparenthesized catalog strings**: Strings such as `CMPT 272` (`"A minimum grade of C- in CMPT 101 or CMPT 103 or CMPT 200 and a minimum grade of C- in MATH 114 and C- in MATH 120 or MATH 125."`) lack parentheses in the calendar text, so the parser applies standard `AND > OR` precedence.
- **Non-course rules**: Level-based rules (e.g., `"a 300-level CMPT course"`), credit counts (e.g., `"completion of 60 credits"`), N-of-M lists (e.g., `"two of the following..."`), and program admission/standing fall back to `MANUAL_APPROVAL`.
- **Non-letter grades**: Grades such as `CR`, `IP`, or `W` are treated as unsatisfied for letter-grade `COURSE_CHECK`s.
- **Non-3-digit course codes**: Codes with suffixes/hyphens or 4 digits (e.g., `131A`, `499A`, `010-1`, high school `CSE 2120`) are not matched as standard 3-digit `COURSE_CHECK` nodes.
- **Unparsed metadata**: `Restrictions` and `Notes` fields (and corequisites) are not parsed into prerequisite ASTs yet.
- **`testing/test_query.py`**: Excluded from default `pytest` collection via `pytest.ini` so tests run offline without touching `.env` or Supabase.

## Questions for David

1. Should `AGENTS.md` be committed to the repository root so future sessions find it directly in the repo?
2. Is `{"node_type": "AND", "children": []}` the preferred AST representation for empty / `"N/A"` prerequisites, or would you prefer `None` or a dedicated `NONE` node?
3. Which non-course prerequisite patterns should get structured AST nodes next (`LEVEL_CHECK`, `CREDIT_CHECK`, `AT_LEAST_N`) versus staying `MANUAL_APPROVAL`?
4. Should `evaluate_ast` support non-letter grades like `CR` (Credit) or `IP` (In Progress)?
5. How should ambiguous unparenthesized catalog strings like `CMPT 272` be resolved (curated override map vs heuristic)?

## Exact Next Step

1. Review and merge `feature-prereq-ast` into `main` (and commit `AGENTS.md` to `main` if desired).
2. Create branch `feature-catalog-ast-ingest` to audit `MANUAL_APPROVAL` outputs across `MacEwan_courses.json`, decide on structured nodes or overrides for level-based/ambiguous prerequisites, and store parsed `prereq_ast` JSONB in Supabase via `ingest/ingest_supabase.py`.
