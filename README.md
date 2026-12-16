# Degree-planner-app

A Python backend toolkit for scraping the MacEwan University course catalog, parsing prerequisite strings into a logical AST, evaluating prerequisite satisfaction against completed/in-progress courses and grades, and ingesting catalog data into Supabase.

## What Works Now

- **Course Catalog Scraper (`source/scraper.py`)**: Scrapes department course offerings from `calendar.macewan.ca` using `requests` and `BeautifulSoup` and writes `MacEwan_courses.json` (gitignored, generated locally when run as `__main__`).
- **Prerequisite Parser & 4-Layer Confidence Pipeline (`ingest/prereq_parser.py`, `ingest/prereq_overrides.json`)**:
  - `normalize_prereq_str(raw_txt)`: Normalizes Unicode dashes, expands omitted department chains, standardizes slashes, serial `or` lists, implicit `and` commas, and preserves `one of` / `either` grouping.
  - `parse_prereq_to_ast(raw, *, course_code=None, overrides=None, known_courses=None, warnings_out=None)`: Deterministically parses raw prerequisite strings into a nested logical AST using 4 layered stages:
    1. **Curated Override Map** (`ingest/prereq_overrides.json` `by_course` / `by_raw`) for known ambiguous strings (e.g. `CMPT 272`).
    2. **Catalog Validation** against `known_courses` (emits `UNKNOWN_COURSE_CODE` warnings without dropping legacy/retired course codes).
    3. **Safe Heuristic Fallback** for space-separated adjacent course codes (emits `HEURISTIC_ADJACENT_COURSES` warnings).
    4. **Ambiguity Logging** for unparenthesized mixed `AND`/`OR` strings (`AMBIGUOUS_PRECEDENCE` warnings) and `audit_catalog(catalog, warning_log_path=...)` batch auditing.
  - **AST Node Types**:
    - `NONE`: Empty or `"N/A"` prerequisites.
    - `AND`, `OR`: Logical combinators over child nodes.
    - `COURSE_CHECK`: Specific course (`course_code`, `min_grade` supporting letter grades and `CR`).
    - `LEVEL_CHECK`: Level/department filter (`departments`, `min_level`, `max_level`, `count`, `min_grade`, `exclude`).
    - `CREDIT_CHECK`: Credit threshold (`min_credits`, `departments`, `min_level`, `max_level`, `min_grade`, `exclude`).
    - `AT_LEAST_N`: N-of-M course list (`count`, `children`).
    - `MANUAL_APPROVAL`: Non-automatable rules (`raw_text`), such as consent of department, high school prerequisites, or program admission/standing.
- **Prerequisite Evaluator (`evaluate_ast`)**:
  - Evaluates any AST against `{course_code: grade}` with MacEwan letter grade order (`A+ > A > A- > B+ > B > B- > C+ > C > C- > D+ > D > F`) and non-letter symbols:
    - `CR` / `TR`: Satisfies `CR` and letter requirements up to `C-`.
    - `IP` (In Progress): Controlled via `allow_in_progress=False` (strict) or `True` (conditional planning; prefers completed branches in `OR`/`AT_LEAST_N` and reports used `IP` courses in `in_progress`).
    - `NC`, `NCR`, `W`, `AU`, `AW`, `IN`: Never satisfy prerequisites.
  - Supports `course_credits` lookup (default `3.0` credits per course) for `CREDIT_CHECK` evaluation and returns `{"satisfied", "missing", "reason", "in_progress"}`.
- **Supabase Catalog Ingest (`ingest/ingest_supabase.py`)**: Reads `MacEwan_courses.json` and upserts course records in batches of 500 into the Supabase `courses` table using environment variables from `.env`.
- **Automated Tests (`testing/`)**: Offline `pytest` unit tests covering normalization, AST parsing, non-letter grades, `LEVEL_CHECK`/`CREDIT_CHECK`/`AT_LEAST_N`, the 4-layer pipeline, and scraper import safety.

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
   `pytest.ini` sets `pythonpath = .` and ignores `testing/test_query.py`, which is a manual Supabase read check that requires `.env` credentials.

## Design Decisions

- **Catalog Storage**: Decided on a relational database (PostgreSQL via Supabase) because degree structures, subjects, major/minor/breadth requirements, and prerequisite relationships are inherently relational.
- **Prerequisite Representation**: Deterministic AST (`NONE`, `AND`, `OR`, `COURSE_CHECK`, `LEVEL_CHECK`, `CREDIT_CHECK`, `AT_LEAST_N`, `MANUAL_APPROVAL`) with curated JSON overrides (`ingest/prereq_overrides.json`) and no LLM calls in the parser path.
- **Scraping Stack**: Uses `requests` and `BeautifulSoup` (`html.parser`) to parse `calendar.macewan.ca` course blocks into `MacEwan_courses.json`.

## Developer Tips

- Run modules from the repo root with `python -m dir.filename` (without `.py`), e.g. `python -m source.scraper` or `python -m ingest.ingest_supabase`.
- Protect top-level script execution with `if __name__ == "__main__":` so importing modules in tests does not trigger network calls or scraping.
