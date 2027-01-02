# Degree-planner-app

A Python backend toolkit for scraping the MacEwan University course catalog, parsing prerequisite strings into a logical AST, evaluating prerequisite satisfaction against completed/in-progress courses and grades, and ingesting catalog data into Supabase.

## What Works Now

- **Course Catalog Scraper (`source/scraper.py`)**: Scrapes department course offerings from `calendar.macewan.ca` using `requests` and `BeautifulSoup` and writes `MacEwan_courses.json` (gitignored, generated locally when run as `__main__`).
- **Prerequisite Parser & 4-Layer Confidence Pipeline (`ingest/prereq_parser.py`, `ingest/prereq_overrides.json`)**:
  - `normalize_prereq_str(raw_txt)`: Normalizes Unicode dashes (`–`, `—`, `−`) and soft hyphens (`\u00ad`), converts symmetric `and/or` to `or`, wraps unparenthesized exclusion clauses (`not including`, `excluding`, `except`, `except for`, `other than`) before chain/slash expansion (using `_is_sentence_period()` so decimal credits/GPA do not truncate clauses and recursive `_scan_exclusion_prefix_depts()` across parenthesized/semicolon prefixes; in tested shapes, `and`/`, and` after prose stay inside the exclusion, `and (<target-dept group>)` stays excluded, single-exclusion `, COURSE` / `, (GROUP)` stop before required clauses, slash/paren groups do not eject subsequent target-dept exclusions, any-dept slash exclusions break before cross-dept `, COURSE`, and comma-less `or` breaks on non-excluded `(` or cross-dept courses when wildcarded/dept-scoped), expands omitted department chains using strictly uppercase stop-word-guarded department tokens (skipping omitted-dept numbers that begin trailing `-`, `/`, `or`, or uncomma'd `and` level chains/ranges or 3-digit `credits` counts), standardizes Oxford commas and serial `or` lists (only when the post-`or` tail begins with a course code, optionally `[GRADE] in`), groups `AT_LEAST_N` lists (supporting `WORD_TO_INT` word counts `zero`, `two`–`twenty`, `thirty`, `forty-five`, `sixty` plus `0`/`[2-9]`/`\d{2,}` and `of`/`from`/`courses from`/`courses of`/`courses in` phrasing with bare-dept guard) before slash expansion and quantifier grouping (protecting declined/ambiguous N-of-M lists — including partial prefixes, synthetic-slash or non-canonical leading `(`, `; ITEM; or ITEM`, `; and ...; or` tails, post-`or` comma continuations, comma-only lists followed by `, and COURSE`, non-course options, semicolon-introduced `following;`, and counts outside `[2..M]` — from Step 6 comma-to-`and` conversion in tested shapes), standardizes slashes (marking non-user-parenthesized synthetic groups internally with `\ue000` only during AST parsing), preserves `one of` / `either` / `one of the following:` grouping (including semicolon-separated lists ending in `; or` when at least one segment is parseable, including prose middle branches), and converts remaining implicit `and` commas (keeping `, (exclusion ...)` attached after `)`).
  - `parse_prereq_to_ast(raw, *, course_code=None, overrides=None, known_courses=None, warnings_out=None)`: Strips balanced parenthesized `(Note: ...)` editorial notes (including nested parens), preserves `[A-F] plus`, `%`/`percent`/`cent`/`gpa`/`cgpa plus`, and post-grade `minimum`/`average`/`plus` phrases during `plus` -> `and` rewriting, wraps unparsed/invalid leading grade scopes (checking clause start and ignoring decimal points, covering `70%`, `70 percent`, `C minus`/`C-minus`, `C -`, `B plus`/`B-plus`/`C plus`, `D-`, `gpa`/`cgpa`/`average`/`score` phrases, bare numeric `minimum of`/`at least`, post-grade `minimum`/`average`/`plus`, up to 2 stacked `or better`/`or equivalent [grade]` comparators, and parenthesized grade qualifiers; `mark` is intentionally excluded because `MARK` is a department code; preserves `or` before wrapped middle semicolon segments containing `; or`) so RHS options do not downgrade to `D` in tested shapes (stopping only at sentence-ending `.`, balanced `)`, or a `;`/`and`/`or` branch with its own valid leading grade scope), propagates unparenthesized sibling leading grades recursively across `;`/`OR`/`AND` subclauses, synthetic slash/quantifier parens (tracked per instance via `\ue000`), and `AT_LEAST_N` children (without leaking past explicit user `(...)` or letting `CR` overwrite an active non-`D`, non-`CR` grade across tested shapes), supports `or better`/`or higher`/`or above`/`or greater`, `grade(s) [of]`, `minimum of [a]`, and `minimum grade(s) [of]` in leading grade scopes, collapses 2+ level `or` chains (including after a course-code prefix) and preserves `<range> or higher`/`or above` (`[1-9]00` levels only; `000-level`, reversed `300-200` / `300/100`, multi-hyphen `200-300-400`, and mixed `100/200-300` specs are rejected), rejects truncated level fragments (e.g. `a 200-level`), unquantified plural level fragments (e.g. `300-level MATH courses`), and bare department tokens (e.g. `SOCI (not including ANTH 101)`) while allowing bare singular `300-level DEPT course`, joins multi-department lists before `(` (including inverted `course in DEPT1 or DEPT2` and article-less `300-level DEPT1 or DEPT2 course`), extracts balanced-paren exclusion groups (including slash-expanded courses) validated strictly as course codes, applies valid trailing exclusions recursively across earlier eligible wildcard (`LEVEL_CHECK`/`CREDIT_CHECK`) branches on multi-branch `;`/`OR`/`AND`/synthetic-grouped/dangling-connector/leading-grade-wrapped groups and `AT_LEAST_N` inner branches via `_parse_branch_list()` (preserving leading grade scope into `sub_grade` on parenthesized `or_subs`/`and_subs` and failing closed to `MANUAL_APPROVAL` on non-course, contradictory-prefix, or pure non-wildcard exclusions including `AT_LEAST_N` in tested shapes; unusual unparenthesized prose remains heuristic), rejects `0` counts/credits, duplicate `COURSE_CHECK` items in `AT_LEAST_N`, and `D-` (keeping single- and multi-course `D-` clauses as `MANUAL_APPROVAL`), preserves trailing grade text on `MANUAL_APPROVAL` fallbacks, and applies 4 layered stages:
    1. **Curated Override Map** (`ingest/prereq_overrides.json` `by_course` / `by_raw`) for known ambiguous strings (e.g. `CMPT 272`); `by_raw` keys normalize dashes and soft hyphens (`\u00ad`) via `_normalize_dashes()`, and `load_overrides()` returns deep copies so callers cannot mutate the cache.
    2. **Catalog Validation** against `known_courses` across `COURSE_CHECK` nodes and `LEVEL_CHECK`/`CREDIT_CHECK` `exclude` lists (emits `UNKNOWN_COURSE_CODE` warnings without dropping legacy/retired course codes).
    3. **Safe Heuristic Fallback** for space-separated uppercase adjacent course codes, excluding `level` suffixes (emits `HEURISTIC_ADJACENT_COURSES` warnings).
    4. **Structural Ambiguity Logging** inside `_parse_expr` and `_parse_at_least_n` for unparenthesized mixed `AND`/`OR`, mixed `;`/`or` with `;`/`and` or trailing bare `;`, and mixed `and`/`;` with `or` inside `at least N of (...)` (emitting `AMBIGUOUS_PRECEDENCE` and failing closed to `MANUAL_APPROVAL` unless resolved by a curated override in `ingest/prereq_overrides.json`, without false positives on `or better`/`or higher`/`or above`/`or greater`, parenthesized groups, or unambiguous `AT_LEAST_N` lists). Non-semicolon `OR` also fails closed to `MANUAL_APPROVAL` when a `MANUAL_APPROVAL` branch ends in a course code followed by a branch without an explicit leading grade scope. All warning kinds use a consistent schema (`kind`, `course_code` for the audited course, `raw`, `detail`, plus `unknown_course_code` on `UNKNOWN_COURSE_CODE`). `audit_catalog(catalog, warning_log_path=...)` excludes whitespace-only entries from `non_na_courses` and counts `by_course` overrides even when raw text is `"N/A"`.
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
  - Supports `course_credits` lookup (default `3.0` credits per course) for `CREDIT_CHECK` evaluation, enforces disjoint course allocation across `AND` and `AT_LEAST_N` siblings when scoped `LEVEL_CHECK`/`CREDIT_CHECK` wildcards are present (preventing a single course from double-counting across both a specific `COURSE_CHECK` or sibling wildcard and a scoped wildcard, while unscoped total-credit checks with `departments=[]`, `min_level=None`, and `max_level=None` continue counting all earned courses), includes level range and excluded course codes in `LEVEL_CHECK`/`CREDIT_CHECK` descriptions, and returns `{"satisfied", "missing", "reason", "in_progress"}`.
- **Supabase Catalog Ingest (`ingest/ingest_supabase.py`)**: Reads `MacEwan_courses.json` and upserts course records in batches of 500 into the Supabase `courses` table using environment variables from `.env`.
- **Golden Corpus & Deterministic Audit (`ingest/corpus_audit.py`, `testing/fixtures/macewan_prereq_corpus.json`, `testing/fixtures/macewan_prereq_audit.json`)**: Versioned, deduplicated MacEwan prerequisite corpus (`1,229` distinct non-`N/A` strings plus `561` `N/A` course codes; `1,634` non-`N/A` / `2,195` total courses; snapshot `2026-08-11`, catalog year `2026-2027`) with a clean-checkout reproducible audit report containing per-string classifications (`STRUCTURED` / `MANUAL_APPROVAL`), totals, `% structured`, warnings, and template clusters (`493` distinct templates: `215` structured-only, `278` manual-only, `0` mixed). Current snapshot: `894 / 1,229` distinct non-`N/A` strings structured (`72.74%`), `335` `MANUAL_APPROVAL` (`27.26%`: `172` full, `163` partial, `392` nodes); `1,231 / 1,634` catalog courses structured (`75.34%`), `403` `MANUAL_APPROVAL` (`24.66%`, `461` nodes); `1` override hit (`CMPT 272`); warnings: `89` `AMBIGUOUS_PRECEDENCE` (`97` courses), `1` `HEURISTIC_ADJACENT_COURSES` (`1` course), `119` `UNKNOWN_COURSE_CODE` (`178` courses).
- **Degree Model & Eligibility Engine (`degree/`)**:
  - `CorpusCatalog` (`degree/catalog.py`): Indexes the frozen golden corpus (`testing/fixtures/macewan_prereq_corpus.json`, `2,195` courses) without requiring `MacEwan_courses.json`, caches parsed ASTs (returning deep copies), rejects duplicate normalized keys and negative/non-finite credits (preserving legitimate `0`-credit courses), enforces fail-closed unknown-course, self-prerequisite exclusion, and `MANUAL_APPROVAL` semantics (`"check manually"`, never `"eligible"`, including blank/`None` `raw_text` nodes and `manual_only_blocker` distinction; satisfied `OR`/`AT_LEAST_N` branches do not mask missing `AND` siblings), normalizes course codes/grades (rejecting conflicting duplicates), excludes 000-level preparatory courses from credit checks and lab sets, blocks unknown courses from satisfying wildcards under `strict_catalog=True`, honors `departments` filters uniformly in `eligible_next()`, and partitions candidates into disjoint `eligible` / `check_manually` / `ineligible` lists.
  - `DegreeSpec` & `evaluate_degree` (`degree/model.py`, `degree/programs.py`): Data-driven 120-credit MacEwan BSc Computer Science degree model across 4 streams (`general`, `systems_security`, `databases_viz`, `gaming`). Tracks major core (15 cr), supporting math/stats (9 cr), stream requirements, major depth (42 CMPT, 36 senior CMPT, 15 300/400 CMPT, 6 400-level CMPT, max 9 independent study from `CMPT 398`/`496`/`498`), 36-credit BSc breadth with disjoint rules, fail-closed `allowed_courses` (`None` = unrestricted, `frozenset()` = match nothing), and embedded verified 2026-2027 lab-science allowlists (`42` `BIOL`/`EASC`, `32` `CHEM`/`PHYS`), Science minimum (`72` cr, conservatively excluding `PSYC` and explicitly excluding `CMPT 104`, `MATH 160`, `MATH 170`), malformed course-code rejection (`invalid_courses`), overall/major GPA (`>= 2.0`, failing closed when `None`), mutual exclusion pairs (always preferring completed courses over `IP`), and an exact discrete joint 3-cap + Science feasibility DP solver (`solve_degree_caps`) over 48 junior, 60 major, and 60 transfer caps (handling non-uniform weights via exact rational scaling).
  - `DegreePlanner` (`degree/planner.py`): Unified facade wired to corpus ASTs providing `evaluate()` (single `evaluate_degree()` pass), `can_take()`, and `eligible_next()` (scopes: `"degree"`, `"major"`, `"all"`). Propagates `catalog.course_credits` into degree evaluation, blocks mutual-exclusion partners symmetrically, and uses exact cached cap-advancement and subset-cap checks for `satisfies_requirements` and `candidate_courses`.
- **Automated Tests (`testing/`)**: Offline `pytest` unit tests covering normalization, AST parsing, non-letter grades, `LEVEL_CHECK`/`CREDIT_CHECK`/`AT_LEAST_N`, the 4-layer pipeline, golden corpus audit invariants, scraper import safety, the golden corpus acceptance gate (`testing/test_corpus_acceptance.py`), within-template mutation checks (`testing/test_template_mutations.py`) verifying zero false-satisfies across all `1,229` corpus strings and all `493` template clusters, corpus-backed eligibility (`testing/test_catalog_eligibility.py`, including the 403-course `MANUAL_APPROVAL` safety gate and 2,195-course zero-self-satisfaction gate), BSc CS degree requirements (`testing/test_degree_model.py`, including joint Science/cap feasibility and non-uniform weight DP tests), `DegreePlanner` with a David-like transcript fixture (`testing/test_degree_planner.py`), and the minimal UI service, HTTP server, and frontend regressions (`testing/test_ui_service.py`, `testing/test_ui_server.py`, `testing/test_ui_frontend.py`).
- **Minimal Local UI (`ui/`)**: Zero-new-dependency local web UI served by Python's stdlib `ThreadingHTTPServer` (`ui/server.py`) with a cached service layer (`ui/service.py`) and vanilla HTML/CSS/JS (`ui/static/`) backed by the frozen golden corpus (no `.env`, no `MacEwan_courses.json`, no auth, no external CDNs).
  - Preloads `DEMO_TRANSCRIPT` (42/120 applicable credits, 78 remaining, 14 remaining requirements, 20 eligible next courses, and 5 manual-check courses on `stream="general"`, `next_scope="major"`).
  - Supports single-course entry/inline grade editing/removal, bulk paste with conflicting-duplicate detection, stream switching across all 4 BSc CS streams, next-course scope switching (`major`, `degree`, `all`), IP toggles (`allow_in_progress`, `include_in_progress_credits`), live text filtering, clickable requirement candidate pills, and single-course lookup (`POST /api/can-take`).
  - Visually separates **Manual-Check Required** (`MANUAL_APPROVAL` / unknown courses) into a distinct dashed amber panel with a callout banner, `MANUAL CHECK` badges, and `Manual approval only` vs `Manual + missing prereqs` sub-tags so manual items are never mixed into **Eligible Next**.

![MacEwan Degree Planner Minimal UI](docs/minimal-ui-screenshot.png)

## What Is Not Built Yet

- **Demo-Grade Local UI Only**: No accounts/authentication, no cloud hosting or deployment, and no persistence beyond the active browser session.
- **No LLM Extraction**: Prerequisite parsing remains deterministic; LLM-based extraction for remaining `MANUAL_APPROVAL` prose is not built yet.
- **No Professor Ratings**: Instructor/professor rating integration does not exist.
- **No Multi-Term Simulation**: Multi-term schedule planning and course sequencing simulations are not built yet.

## Usage Example (Degree Progress & "Can I Take X?")

Run from the repository root (no local `MacEwan_courses.json` or `.env` required):

```python
from degree import DegreePlanner

transcript = {
    "CMPT 101": "A",
    "CMPT 103": "A-",
    "CMPT 200": "B+",
    "CMPT 201": "B+",
    "CMPT 272": "B",
    "CMPT 291": "A-",
    "MATH 114": "B",
    "MATH 120": "B+",
    "STAT 151": "A-",
    "ENGL 102": "B",
    "PHYS 124": "C+",
    "BIOL 107": "B-",
    "PSYC 104": "A-",
    "PHIL 100": "B+",
    "CMPT 229": "IP",
}

planner = DegreePlanner(stream="general")
report = planner.evaluate(transcript)
assert report["credits"]["applicable"] == 42.0
assert report["credits"]["remaining"] == 78.0
assert planner.can_take("CMPT 360", transcript)["display_status"] == "eligible"
assert planner.can_take("CMPT 496", transcript)["display_status"] == "check manually"
next_major = planner.eligible_next(transcript, scope="major")
assert any(r["course_code"] == "CMPT 395" for r in next_major["eligible"])
assert all(r["course_code"] != "CMPT 496" for r in next_major["eligible"])
assert any(r["course_code"] == "CMPT 496" for r in next_major["check_manually"])
```

### Running the Minimal UI

Launch locally with one command (no `.env`, no `MacEwan_courses.json`, and no auth required):

```powershell
python -m ui
```

Open `http://127.0.0.1:8000/` (optional flags: `--host`, `--port`, `--open` to launch your default browser automatically).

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

## Reviewer Contract (Corpus-Bounded Acceptance)

- **Must-fix**: Any reproduction from the frozen golden corpus (`testing/fixtures/macewan_prereq_corpus.json`) or a within-template mutation (swapping course codes, departments, grades, counts, credits, or levels within an existing corpus template) that false-satisfies, crashes, leaks internal markers, or produces an incorrect structured AST.
- **Non-blocking note + fail-closed `MANUAL_APPROVAL` case**: Synthetic out-of-corpus shapes that do not match any frozen corpus template. Do not add new string-rewriting regex passes for out-of-corpus synthetics; verify they fail closed to `MANUAL_APPROVAL` and add a regression case if helpful.
- **Intentional fail-closed corpus items**: Unparenthesized mixed `AND`/`OR` strings and prose-ambiguous strings intentionally fail closed to `MANUAL_APPROVAL` (with `AMBIGUOUS_PRECEDENCE` where applicable) unless explicitly curated in `ingest/prereq_overrides.json`.

## Design Decisions

- **Catalog Storage**: Decided on a relational database (PostgreSQL via Supabase) because degree structures, subjects, major/minor/breadth requirements, and prerequisite relationships are inherently relational.
- **Prerequisite Representation**: Deterministic AST (`NONE`, `AND`, `OR`, `COURSE_CHECK`, `LEVEL_CHECK`, `CREDIT_CHECK`, `AT_LEAST_N`, `MANUAL_APPROVAL`) with curated JSON overrides (`ingest/prereq_overrides.json`) and no LLM calls in the parser path.
- **Scraping Stack**: Uses `requests` and `BeautifulSoup` (`html.parser`) to parse `calendar.macewan.ca` course blocks into `MacEwan_courses.json`.

## Developer Tips

- Run modules from the repo root with `python -m dir.filename` (without `.py`), e.g. `python -m source.scraper` or `python -m ingest.ingest_supabase`.
- Protect top-level script execution with `if __name__ == "__main__":` so importing modules in tests does not trigger network calls or scraping.
