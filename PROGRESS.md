# PROGRESS.md — A4: Minimal UI (`feature-minimal-ui`)

Branch: `feature-minimal-ui` (created from `main` at `1d6b39c`). Delete this file before merging to `main` (durable usage documentation lives in `README.md`).

## Done

- **UI Service Layer (`ui/service.py`, `ui/__init__.py`)** — commit `385c329`, fix `79a3321`
  - Pure cached facade (`PlannerUIService`) sharing one `CorpusCatalog` and pre-built `DegreePlanner` instances for all 4 BSc CS streams (`general`, `systems_security`, `databases_viz`, `gaming`).
  - `DEMO_TRANSCRIPT` matches `DAVID_LIKE_TRANSCRIPT` in `testing/test_degree_planner.py` (14 completed courses = 42.0 credits, 1 `IP`, 1 `W`, 1 `000`-level prep).
  - Strict input validation (types, non-empty codes, conflicting duplicate detection via `normalize_transcript`, boolean checks without truthy coercion, valid streams/scopes).
  - Exact single-category transcript partition (`completed`, `in_progress`, `not_earned`, `preparatory`, `unknown`, `invalid_course`, `invalid_grade`, `excluded_duplicate`).
  - Strips heavy `ast` objects from API course lists, avoids deep-copying `report["next_courses"]` ASTs before overwriting (`79a3321`), and exposes `requirement_titles` for readable chips.
- **Local HTTP Server, CLI Entrypoint, and Static Frontend (`ui/server.py`, `ui/__main__.py`, `ui/static/*`)** — commit `8f0be9e`, layout/favicon polish `ba4bee2`, fix `79a3321`, fix `98abd72`
  - One-command local launch: `python -m ui` (optional `--host`, `--port`, `--open`; defaults to `127.0.0.1:8000`). Wildcard bind hosts (`0.0.0.0`, `""`, `::`) normalize to `127.0.0.1` / `[::1]` for `--open` (`browser_url_for_bind`).
  - Stdlib `ThreadingHTTPServer` with explicit static route allowlist (blocks path traversal and secret paths like `/.env`, `/config.js`, `/static/%2e%2e/%2e%2e/.env`), `X-Content-Type-Options: nosniff`, `Cache-Control: no-store` on `/api/*`, 1 MiB body limit (`413`), and quiet handling of client disconnects (`BrokenPipeError`, `ConnectionResetError`, `ConnectionAbortedError`) in `_send_bytes`, `do_GET`, and `do_POST`.
  - Zero-dependency vanilla HTML/CSS/JS frontend using pure DOM construction (`textContent` only, no `innerHTML`), inline SVG favicon, safe `readJsonResponse()` parsing (handles non-JSON 502/200 bodies cleanly), and pure helper exports when loaded under Node for unit testing.
  - Visibly distinct **Manual-Check Required** panel (`2px dashed #b45309` border, warm amber surface, persistent callout banner, `MANUAL CHECK` badges, `Manual approval only` vs `Manual + missing prereqs` sub-tags) placed beside the solid green **Eligible Next** panel (stacked cleanly on mobile).
- **Review Round 1 Fixes (`79a3321`, `98abd72`)** — addressed all 3 Must-Fix findings, all 3 Should-Fix findings, and the previously overstated rollback claim in `PROGRESS.md`:
  - **Committed-snapshot rollback & atomic state (`98abd72`)**: Prior round's `PROGRESS.md` overstated rollback correctness (inline `<select>` stayed phantom and chained aborts stranded state). Now `state.committed` tracks the last server-confirmed `{transcript, stream, nextScope, allowInProgress, includeInProgressCredits, report}`; any failed `/api/evaluate` calls `restoreCommittedState()` (restores transcript + options, syncs controls, AND re-renders `.tx-grade-select` rows), inputs clear only after a `200` response (via `pendingClears`), and `init()` sets `data-ready="error"` if the initial `/api/evaluate` fails.
  - **Catalog-safe `parseBulkPaste` & uniform `normalizeCode` (`98abd72`)**: Required an explicit separator (`:`, `=`, spaced ` - `, or whitespace) and a grade token starting with `[A-Za-z0-9]` (`[A-Za-z0-9+\-]*`), preventing omitted-grade fabrication on all `2,195` catalog courses (including `OADM 131A`, `NURS 479B`, `BIOL 499A`, `MATH 030-1`, `HLST 0106`) and trailing bare `-` grades. Unified no-space dept+number and Unicode dash/soft-hyphen normalization in `normalizeCode()` across Add Course, Specific Course Checker, and Bulk Paste.
  - **Live-synced, race-free Specific Course Checker (`98abd72`)**: `runEvaluate()` aborts/bumps `checkAbort`/`checkSeq` immediately; `runCanTake()` always queries committed state (`state.committed || state`), clears stale cards on empty input or error, surfaces `already_completed` / `taken_grade`, and `renderReport()` refreshes the active `state.lastCheckedCourse` after transcript/option updates.
  - **Backend cleanup (`79a3321`)**: Skipped redundant `copy.deepcopy` on `report["next_courses"]`; caught client disconnect exceptions cleanly; normalized wildcard bind addresses for `--open`.
  - **Regression tests (`79a3321`, `98abd72`)**: Added tests for deepcopy avoidance, disconnect errors, `browser_url_for_bind`, Node helper checks (including all `2,195` catalog courses omitted-grade safety + all `30` non-standard codes with explicit separators + `readJsonResponse`), and deterministic fault-injected headless Chrome CDP E2E tests (inline `<select>` rollback, all 3 chained abort+failure permutations, slow `/api/can-take` abort race, checker auto-refresh/empty clear, bulk input preservation on non-JSON 502, initial `/api/evaluate` 500 -> `data-ready="error"`, no-space normalization, `already_completed` grade display, mobile `390x844`).
- **Review Round 2 / Concurrency & Hygiene Hardening (`70ae327`)**:
  - **Checker `committedVersion` sync & in-flight check preservation**: Added `state.committedVersion` and `dataset.committedVersion` in `ui/static/app.js` plus `finally` cleanup for `state.checkAbort` and `state.lastCheckedCourse = data.course_code`. On `/api/evaluate` failure, stale checker cards whose version mismatches the committed state are cleared when no check is in flight, while checks started after a failing evaluate started keep `state.lastCheckedCourse` so later transcript edits continue auto-refreshing them.
  - **`pendingClears` hygiene on Reset demo / Clear all**: Both handlers now clear `state.pendingClears = []` before `runEvaluate()` so an abandoned add/bulk text input is not wiped when a superseded request finishes.
  - **Readiness & init error recovery**: `runEvaluate()` now sets `data-ready="true"` on commit and `data-ready="error"` on failure when `!state.committed`, replacing the unconditional post-await assignment in `init()` so aborted initial evaluates are not falsely marked failed and Reset demo recovers cleanly.
  - **CLI startup flush**: Added `flush=True` to the startup `print(...)` calls in `ui/server.py` `main()` for immediate output in non-TTY/piped launches.
  - **Regression tests**: Added `test_checker_version_staleness_and_inflight_check_during_failed_evaluate` and `test_clear_all_preserves_abandoned_add_input_and_init_error_recovers` in `testing/test_ui_frontend.py`.
- **Documentation**
  - `README.md` updated in `ed413f6` with embedded screenshot (`docs/minimal-ui-screenshot.png`), Minimal Local UI overview, `python -m ui` launch instructions, and scope boundaries; updated to also list `testing/test_ui_frontend.py` alongside `testing/test_ui_service.py` and `testing/test_ui_server.py`.

## Exact Test Results

- `node --check ui/static/app.js`: **exit 0**.
- `python -m pytest testing/test_ui_frontend.py testing/test_ui_server.py testing/test_ui_service.py -q`: **`77 passed in 18.95s`** (`33` service + `34` server + `10` frontend).
- `python -m pytest -q`: **`346 passed in 59.47s`** (`269` existing + `33` `test_ui_service.py` + `34` `test_ui_server.py` + `10` `test_ui_frontend.py`, 0 failed).
- `python -m ingest.corpus_audit --check`: **`CHECK OK`** (`testing/fixtures/macewan_prereq_audit.json` matches live audit; `1,229` distinct non-`N/A` strings, `2,195` total courses, `894` structured / `335` `MANUAL_APPROVAL`, `493` templates, `0` mixed).

## Material Implementation Choices & Deviations

1. **Zero-dependency Python stdlib `ThreadingHTTPServer` + vanilla HTML/CSS/JS instead of Flask/FastAPI/React/npm**
   - *Why better*: Meets the "runs locally with one command" acceptance criterion immediately inside the existing Python environment with zero new packages, zero build step, no lockfile drift, and no external CDN/network requirements.
   - *Trade-off*: No hot-reload dev server or component framework; appropriate for a minimal demo-grade UI.
   - *How tested*: `34` HTTP integration tests (`testing/test_ui_server.py`) + `10` Node & headless Chrome CDP tests (`testing/test_ui_frontend.py`).
2. **Demo fixture defined in Python (`DEMO_TRANSCRIPT` in `ui/service.py`) instead of a `.json` file**
   - *Why better*: `.gitignore` ignores `*.json` with only 3 explicit fixture exceptions; keeping `DEMO_TRANSCRIPT` in Python avoids modifying `.gitignore` while guaranteeing parity with `DAVID_LIKE_TRANSCRIPT`.
   - *Trade-off*: Users edit the transcript through the UI or API rather than swapping a standalone `.json` file on disk.
   - *How tested*: `TestConstantsAndMeta.test_demo_transcript_matches_david_fixture` in `testing/test_ui_service.py`.
3. **Default `next_scope="major"` on initial load (with `degree` and `all` switcher)**
   - *Why better*: Immediately surfaces a focused, scannable set of 20 eligible and 5 manual-check CS major courses (including `CMPT 496`) instead of flooding the initial demo screen with 159 eligible / 181 manual-check degree-wide courses.
   - *Trade-off*: Students looking for breadth electives switch the scope dropdown to `Degree` or `All catalog` (one click).
   - *How tested*: Unit tests for all 3 scopes (`test_ui_service.py`) + initial demo load in headless Chrome.
4. **Conditional CommonJS export in `ui/static/app.js` + `parseBulkPaste` grade token `[A-Za-z0-9][A-Za-z0-9+\-]*`**
   - *Why better*: Lets pytest run Node unit tests directly against the shipped `app.js` without duplicating logic or adding a bundler; rejecting punctuation-only grade tokens closes the trailing `"CMPT 395 -"` edge case caught while adding regression tests.
   - *Trade-off*: Small `typeof module !== "undefined"` footer guarded cleanly so browser execution is unaffected.
   - *How tested*: `TestFrontendPureHelpersNode` in `testing/test_ui_frontend.py` + Chrome CDP suite.
5. **No edits to `degree/`, `ingest/`, `source/`, or `requirements.txt`**
   - *Why better*: Strict scope discipline; all UI behaviour composes cleanly over `DegreePlanner` and `CorpusCatalog`.

## In Progress / Blocked

- In progress: none.
- Blocked: none.

## Not Built (Out of Scope)

- Accounts / authentication
- Cloud hosting / deployment
- Persistent server-side or local-storage transcript saving across browser restarts
- LLM extraction for remaining `MANUAL_APPROVAL` prose
- Professor ratings or multi-term schedule simulation

## UNVERIFIED

- Manual interactive click-through in a non-headless local browser by David (hover/focus feel, `<datalist>` autocomplete UX across Chrome/Edge/Firefox, and `python -m ui --open` / `--host 0.0.0.0 --open`).
- Screenshot `docs/minimal-ui-screenshot.png` was captured prior to Fix Rounds 1–2 (`ed413f6`); visual layout CSS/HTML did not change in `79a3321`, `98abd72`, or `70ae327`.

## Questions for David

- When merging `feature-minimal-ui`, remember to remove `PROGRESS.md` (durable UI usage and screenshot are already in `README.md`).
- Should the next milestone focus on LLM-assisted extraction for the remaining 335 `MANUAL_APPROVAL` prerequisite strings, persistent transcript import/export in the UI, or multi-term course planning?

## Recommended Next Step

Run a fresh review against the updated `feature-minimal-ui` HEAD and try `python -m ui --open` locally. Once approved, remove `PROGRESS.md` before merging to `main`.
