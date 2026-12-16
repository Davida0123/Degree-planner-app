# Degree-planner-app

A Python backend toolkit for scraping the MacEwan University course catalog, parsing prerequisite strings into a logical AST, evaluating prerequisite satisfaction against completed courses and grades, and ingesting catalog data into Supabase.

## What Works Now

- **Course Catalog Scraper (`source/scraper.py`)**: Scrapes department course offerings from `calendar.macewan.ca` using `requests` and `BeautifulSoup` and writes `MacEwan_courses.json` (gitignored, generated locally when run as `__main__`).
- **Prerequisite Parser & Evaluator (`ingest/prereq_parser.py`)**:
  - `normalize_prereq_str(raw_txt)`: Expands omitted department chains, standardizes slashes, serial `or` lists, implicit `and` commas, and preserves `one of` / `either` grouping.
  - `parse_prereq_to_ast(raw)`: Deterministically parses raw prerequisite strings into a nested logical AST with `AND`, `OR`, `COURSE_CHECK` (`course_code`, `min_grade`), and `MANUAL_APPROVAL` (`raw_text`) nodes.
  - `evaluate_ast(node, taken)`: Evaluates an AST against a `{course_code: grade}` mapping using MacEwan grade order (`A+ > A > A- > B+ > B > B- > C+ > C > C- > D+ > D > F`) and returns `satisfied`, `missing`, and a human-readable `reason`.
- **Supabase Catalog Ingest (`ingest/ingest_supabase.py`)**: Reads `MacEwan_courses.json` and upserts course records in batches of 500 into the Supabase `courses` table using environment variables from `.env`.
- **Automated Tests (`testing/`)**: Offline `pytest` unit tests covering prerequisite normalization, AST parsing, AST evaluation, and scraper import safety.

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
- **Prerequisite Representation**: Started with raw prerequisite text in the catalog and built a deterministic AST parser (`AND`, `OR`, `COURSE_CHECK`, `MANUAL_APPROVAL`) so eligibility can be evaluated without LLM calls in the parser path.
- **Scraping Stack**: Uses `requests` and `BeautifulSoup` (`html.parser`) to parse `calendar.macewan.ca` course blocks into `MacEwan_courses.json`.

## Developer Tips

- Run modules from the repo root with `python -m dir.filename` (without `.py`), e.g. `python -m source.scraper` or `python -m ingest.ingest_supabase`.
- Protect top-level script execution with `if __name__ == "__main__":` so importing modules in tests does not trigger network calls or scraping.
