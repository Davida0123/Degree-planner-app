# Degree-planner-app

A Python backend toolkit for scraping the MacEwan University course catalog, parsing prerequisite strings into a logical AST, evaluating prerequisite satisfaction against completed/in-progress courses and grades, and ingesting catalog data into Supabase.

## What Works Now

- **Course Catalog Scraper (`source/scraper.py`)**: Scrapes department course offerings from `calendar.macewan.ca` using `requests` and `BeautifulSoup` and writes `MacEwan_courses.json` (gitignored, generated locally when run as `__main__`).
- **Prerequisite Parser & 4-Layer Confidence Pipeline (`ingest/prereq_parser.py`, `ingest/prereq_overrides.json`)**:
  - `normalize_prereq_str(raw_txt)`: Normalizes Unicode dashes (`–`, `—`, `−`) and soft hyphens (`\u00ad`), converts symmetric `and/or` to `or`, wraps unparenthesized exclusion clauses (`not including`, `excluding`, `except`, `except for`, `other than`) before chain/slash expansion (using `_is_sentence_period()` so decimal credits/GPA do not truncate clauses and recursive `_scan_exclusion_prefix_depts()` across parenthesized/semicolon prefixes; in tested shapes, `and`/`, and` after prose stay inside the exclusion, `and (<target-dept group>)` stays excluded, single-exclusion `, COURSE` / `, (GROUP)` stop before required clauses, slash/paren groups do not eject subsequent target-dept exclusions, any-dept slash exclusions break before cross-dept `, COURSE`, and comma-less `or` breaks on non-excluded `(` or cross-dept courses when wildcarded/dept-scoped), expands omitted department chains using strictly uppercase stop-word-guarded department tokens (skipping omitted-dept numbers that begin trailing `-`, `/`, `or`, or uncomma'd `and` level chains/ranges or 3-digit `credits` counts), standardizes Oxford commas and serial `or` lists, groups `AT_LEAST_N` lists (supporting `WORD_TO_INT` word counts `zero`, `two`–`twenty`, `thirty`, `forty-five`, `sixty` plus `0`/`[2-9]`/`\d{2,}` and `of`/`from`/`courses from`/`courses of`/`courses in` phrasing with bare-dept guard) before slash expansion and quantifier grouping (protecting declined/ambiguous N-of-M lists — including partial prefixes, synthetic-slash or non-canonical leading `(`, `; ITEM; or ITEM`, `; and ...; or` tails, post-`or` comma continuations, comma-only lists followed by `, and COURSE`, non-course options, semicolon-introduced `following;`, and counts outside `[2..M]` — from Step 6 comma-to-`and` conversion in tested shapes), standardizes slashes (marking non-user-parenthesized synthetic groups internally with `\ue000` only during AST parsing), preserves `one of` / `either` / `one of the following:` grouping (including semicolon-separated lists ending in `; or` when at least one segment is parseable, including prose middle branches), and converts remaining implicit `and` commas (keeping `, (exclusion ...)` attached after `)`).
  - `parse_prereq_to_ast(raw, *, course_code=None, overrides=None, known_courses=None, warnings_out=None)`: Strips balanced parenthesized `(Note: ...)` editorial notes (including nested parens), preserves `[A-F] plus`, `%`/`percent`/`cent`/`gpa`/`cgpa plus`, and post-grade `minimum`/`average`/`plus` phrases during `plus` -> `and` rewriting, wraps unparsed/invalid leading grade scopes (checking clause start and ignoring decimal points, covering `70%`, `70 percent`, `C minus`/`C-minus`, `C -`, `B plus`/`B-plus`/`C plus`, `D-`, `gpa`/`cgpa`/`average`/`score` phrases, bare numeric `minimum of`/`at least`, post-grade `minimum`/`average`/`plus`, up to 2 stacked `or better`/`or equivalent [grade]` comparators, and parenthesized grade qualifiers; `mark` is intentionally excluded because `MARK` is a department code; preserves `or` before wrapped middle semicolon segments containing `; or`) so RHS options do not downgrade to `D` in tested shapes (stopping only at sentence-ending `.`, balanced `)`, or a `;`/`and`/`or` branch with its own valid leading grade scope), propagates unparenthesized sibling leading grades recursively across `;`/`OR`/`AND` subclauses, synthetic slash/quantifier parens (tracked per instance via `\ue000`), and `AT_LEAST_N` children (without leaking past explicit user `(...)` or letting `CR` overwrite an active non-`D`, non-`CR` grade across tested shapes), supports `or better`/`or higher`/`or above`/`or greater`, `grade(s) [of]`, `minimum of [a]`, and `minimum grade(s) [of]` in leading grade scopes, collapses 2+ level `or` chains (including after a course-code prefix) and preserves `<range> or higher`/`or above` (`[1-9]00` levels only; `000-level`, reversed `300-200` / `300/100`, multi-hyphen `200-300-400`, and mixed `100/200-300` specs are rejected), rejects truncated level fragments (e.g. `a 200-level`), unquantified plural level fragments (e.g. `300-level MATH courses`), and bare department tokens (e.g. `SOCI (not including ANTH 101)`) while allowing bare singular `300-level DEPT course`, joins multi-department lists before `(` (including inverted `course in DEPT1 or DEPT2` and article-less `300-level DEPT1 or DEPT2 course`), extracts balanced-paren exclusion groups (including slash-expanded courses) validated strictly as course codes, applies valid trailing exclusions recursively across earlier eligible wildcard (`LEVEL_CHECK`/`CREDIT_CHECK`) branches on multi-branch `;`/`OR`/`AND`/synthetic-grouped/dangling-connector/leading-grade-wrapped groups and `AT_LEAST_N` inner branches via `_parse_branch_list()` (preserving leading grade scope into `sub_grade` on parenthesized `or_subs`/`and_subs` and failing closed to `MANUAL_APPROVAL` on non-course, contradictory-prefix, or pure non-wildcard exclusions including `AT_LEAST_N` in tested shapes; unusual unparenthesized prose remains heuristic), rejects `0` counts/credits, duplicate `COURSE_CHECK` items in `AT_LEAST_N`, and `D-` (keeping single- and multi-course `D-` clauses as `MANUAL_APPROVAL`), preserves trailing grade text on `MANUAL_APPROVAL` fallbacks, and applies 4 layered stages:
    1. **Curated Override Map** (`ingest/prereq_overrides.json` `by_course` / `by_raw`) for known ambiguous strings (e.g. `CMPT 272`); `by_raw` keys normalize dashes and soft hyphens (`\u00ad`) via `_normalize_dashes()`, and `load_overrides()` returns deep copies so callers cannot mutate the cache.
    2. **Catalog Validation** against `known_courses` across `COURSE_CHECK` nodes and `LEVEL_CHECK`/`CREDIT_CHECK` `exclude` lists (emits `UNKNOWN_COURSE_CODE` warnings without dropping legacy/retired course codes).
    3. **Safe Heuristic Fallback** for space-separated uppercase adjacent course codes, excluding `level` suffixes (emits `HEURISTIC_ADJACENT_COURSES` warnings).
    4. **Structural Ambiguity Logging** inside `_parse_expr` and `_parse_at_least_n` for mixed `AND`/`OR`, mixed `;`/`or` with `;`/`and` or trailing bare `;`, and mixed `and`/`;` with `or` inside `at least N of (...)` (emitting `AMBIGUOUS_PRECEDENCE` in those tested shapes without false positives on `or better`/`or higher`/`or above`/`or greater`, parenthesized groups, or unambiguous `AT_LEAST_N` lists; unusual mixed prose/nesting remains subject to `MANUAL_APPROVAL`/overrides). All warning kinds use a consistent schema (`kind`, `course_code` for the audited course, `raw`, `detail`, plus `unknown_course_code` on `UNKNOWN_COURSE_CODE`). `audit_catalog(catalog, warning_log_path=...)` excludes whitespace-only entries from `non_na_courses` and counts `by_course` overrides even when raw text is `"N/A"`.
  - **AST Node Types**:
    - `NONE`: Empty or `"N/A"` prerequisites.
    - `AND`, `OR`: Logical combinators over child nodes.
    - `COURSE_CHECK`: Specific course (`course_code`, `min_grade` supporting `CR` and `A+`–`D`; `D-` leading-grade clauses fall back to `MANUAL_APPROVAL`).
    - `LEVEL_CHECK`: Level/department filter (`departments`, `min_level`, `max_level`, `count`, `min_grade`, `exclude`); non-contiguous multi-level `or` (e.g. `100-level or 300-level`) expands to an `OR` of `LEVEL_CHECK` nodes when `count == 1`.
    - `CREDIT_CHECK`: Credit threshold (`min_credits`, `departments`, `min_level`, `max_level`, `min_grade`, `exclude`).
    - `AT_LEAST_N`: N-of-M course list (`count`, `children`), parsed after top-level `OR`/`AND` with word or numeric counts, balanced-paren checking, and `len(children) >= count` enforcement.
    - `MANUAL_APPROVAL`: Non-automatable rules (`raw_text`), such as consent of department, high school prerequisites, non-course exclusions, declined N-of-M lists, unparsed grade scopes, or program admission/standing.
- **Prerequisite Evaluator (`evaluate_ast`)**:
  - Evaluates any AST against `{course_code: grade}` with Unicode dash normalization in both `taken` grades and `grade_satisfies()`, eager `min_grade` validation on `COURSE_CHECK`/`LEVEL_CHECK`/`CREDIT_CHECK` (even when `taken` is empty), MacEwan letter grade order (`A+ > A > A- > B+ > B > B- > C+ > C > C- > D+ > D > F`, no `D-`), and non-letter symbols:
    - `CR` / `TR`: Satisfies `CR` and letter requirements up to `C-`.
    - `IP` (In Progress): Controlled via `allow_in_progress=False` (strict) or `True` (conditional planning). Strict mode reports matching `IP` courses consistently in `in_progress` across `COURSE_CHECK`, `LEVEL_CHECK`, `CREDIT_CHECK`, and `AT_LEAST_N`; lenient mode prefers completed branches/courses when satisfied.
    - `NC`, `NCR`, `W`, `AU`, `AW`, `IN`: Never satisfy prerequisites.
  - Supports `course_credits` lookup (default `3.0` credits per course) for `CREDIT_CHECK` evaluation, includes level range and excluded course codes in `LEVEL_CHECK`/`CREDIT_CHECK` descriptions, and returns `{"satisfied", "missing", "reason", "in_progress"}`.
- **Supabase Catalog Ingest (`ingest/ingest_supabase.py`)**: Reads `MacEwan_courses.json` and upserts course records in batches of 500 into the Supabase `courses` table using environment variables from `.env`.
- **Golden Corpus & Deterministic Audit (`ingest/corpus_audit.py`, `testing/fixtures/macewan_prereq_corpus.json`, `testing/fixtures/macewan_prereq_audit.json`)**: Versioned, deduplicated MacEwan prerequisite corpus (`1,229` distinct non-`N/A` strings plus `561` `N/A` course codes; snapshot `2026-08-11`, catalog year `2026-2027`) with a clean-checkout reproducible audit report containing per-string classifications (`STRUCTURED` / `MANUAL_APPROVAL`), totals, `% structured`, warnings, and template clusters (`493` distinct templates).
- **Automated Tests (`testing/`)**: Offline `pytest` unit tests covering normalization, AST parsing, non-letter grades, `LEVEL_CHECK`/`CREDIT_CHECK`/`AT_LEAST_N`, the 4-layer pipeline, golden corpus audit invariants, and scraper import safety.

## What Is Not Built Yet

- **No UI**: There is no frontend or interactive web/desktop interface yet.
- **No Degree Model**: Major/minor/breadth requirements and 120-credit cap tracking are not implemented yet.
- **No Professor Ratings**: Instructor/professor rating integration does not exist.
- **No Multi-Term Simulation**: Multi-term schedule planning and course sequencing simulations are not built yet.

## Setup & Running Tests

1. Create and activate a virtual environment, then install dependencies:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
2. Run the offline test suite from the repository root:
   ```powershell
   python -m pytest -q
   ```
   `pytest.ini` sets `pythonpath = .` and ignores `testing/test_query.py`, which is a manual Supabase read check that requires `.env` credentials. `.venv/` and `.pytest_cache/` are gitignored.
3. Verify the committed audit report against the frozen golden corpus (no local `MacEwan_courses.json` required):
   ```powershell
   python -m ingest.corpus_audit --check
   ```

## Design Decisions

- **Catalog Storage**: Decided on a relational database (PostgreSQL via Supabase) because degree structures, subjects, major/minor/breadth requirements, and prerequisite relationships are inherently relational.
- **Prerequisite Representation**: Deterministic AST (`NONE`, `AND`, `OR`, `COURSE_CHECK`, `LEVEL_CHECK`, `CREDIT_CHECK`, `AT_LEAST_N`, `MANUAL_APPROVAL`) with curated JSON overrides (`ingest/prereq_overrides.json`) and no LLM calls in the parser path.
- **Scraping Stack**: Uses `requests` and `BeautifulSoup` (`html.parser`) to parse `calendar.macewan.ca` course blocks into `MacEwan_courses.json`.

## Developer Tips

- Run modules from the repo root with `python -m dir.filename` (without `.py`), e.g. `python -m source.scraper` or `python -m ingest.ingest_supabase`.
- Protect top-level script execution with `if __name__ == "__main__":` so importing modules in tests does not trigger network calls or scraping.
