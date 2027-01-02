# PROGRESS.md — A4: Minimal UI (`feature-minimal-ui`)

Branch: `feature-minimal-ui` (created from `main` at `1d6b39c`). Delete this file before merging to `main` (durable usage documentation lives in `README.md`).

## Done

- **UI Service Layer (`ui/service.py`, `ui/__init__.py`)** — commit `385c329`
  - Pure cached facade (`PlannerUIService`) sharing one `CorpusCatalog` and pre-built `DegreePlanner` instances for all 4 BSc CS streams (`general`, `systems_security`, `databases_viz`, `gaming`).
  - `DEMO_TRANSCRIPT` matches `DAVID_LIKE_TRANSCRIPT` in `testing/test_degree_planner.py` (14 completed courses = 42.0 credits, 1 `IP`, 1 `W`, 1 `000`-level prep).
  - Strict input validation (types, non-empty codes, conflicting duplicate detection via `normalize_transcript`, boolean checks without truthy coercion, valid streams/scopes).
  - Exact single-category transcript partition (`completed`, `in_progress`, `not_earned`, `preparatory`, `unknown`, `invalid_course`, `invalid_grade`, `excluded_duplicate`).
  - Strips heavy `ast` objects from API course lists and exposes `requirement_titles` for readable chips.
- **Local HTTP Server, CLI Entrypoint, and Static Frontend (`ui/server.py`, `ui/__main__.py`, `ui/static/*`)** — commit `8f0be9e`, layout/favicon polish `ba4bee2`
  - One-command local launch: `python -m ui` (optional `--host`, `--port`, `--open`; defaults to `127.0.0.1:8000`).
  - Stdlib `ThreadingHTTPServer` with explicit static route allowlist (blocks path traversal and secret paths like `/.env`, `/config.js`, `/static/%2e%2e/%2e%2e/.env`), `X-Content-Type-Options: nosniff`, `Cache-Control: no-store` on `/api/*`, and 1 MiB body limit (`413`).
  - Zero-dependency vanilla HTML/CSS/JS frontend using pure DOM construction (`textContent` only, no `innerHTML`), inline SVG favicon, monotonic request sequencing + `AbortController`, and transcript rollback on failed `/api/evaluate`.
  - Visibly distinct **Manual-Check Required** panel (`2px dashed #b45309` border, warm amber surface, persistent callout banner, `MANUAL CHECK` badges, `Manual approval only` vs `Manual + missing prereqs` sub-tags) placed beside the solid green **Eligible Next** panel (stacked cleanly on mobile).
- **Automated Tests & Browser Verification**
  - `testing/test_ui_service.py`: 32 unit tests (demo fixture parity, grade set parity, meta, counts/disjointness, transcript partition invariant, streams/scopes, IP toggles, `can_take`, validation errors).
  - `testing/test_ui_server.py`: 21 integration tests (static routes, query strings, `.panel-manual` styles, no `innerHTML`, traversal/secret 404 guards, health/meta/evaluate/can-take routes, 400/413/404 handling, CLI arg parsing, import safety).
  - Headless Chrome CDP E2E run (desktop `1440x1100` + mobile `390x844`): verified preloaded demo state (`42 / 120`, `78 cr remaining`, `14` remaining requirements, `20` eligible, `5` manual-check, dashed vs solid borders, `CMPT 496` only in manual-check), adding `CMPT 395 A-` (`45 / 120`, unlocks `CMPT 464`/`491` while keeping `CMPT 496` manual-only), single-course checker (`CMPT 496`, `FAKE 999`), switching to `systems_security` (`19` remaining requirements), text filter (`1 / 5`), conflicting bulk paste error without mutating state, `Reset demo`, mobile `scrollWidth == innerWidth == 390`, `console_errors=0`, `exceptions=0`, `network_errors=0`.
  - Screenshot captured and visually inspected: `docs/minimal-ui-screenshot.png`.
- **Documentation**
  - Updated `README.md` with embedded screenshot, Minimal Local UI overview, `python -m ui` launch instructions, and updated "What Is Not Built Yet" boundaries.

## Exact Test Results

- `python -m pytest -q`: **`322 passed in 50.38s`** (269 existing + 32 `test_ui_service.py` + 21 `test_ui_server.py`, 0 failed).
- `python -m ingest.corpus_audit --check`: **`CHECK OK`** (`testing/fixtures/macewan_prereq_audit.json` matches live audit; `1,229` distinct non-`N/A` strings, `2,195` total courses, `894` structured / `335` `MANUAL_APPROVAL`, `493` templates, `0` mixed).
- Headless Chrome CDP E2E verification: **`CDP_CHECKS_OK console_errors=0 exceptions=0 network_errors=0`** (verified desktop `1440x1100` and mobile `390x844`).

## Material Implementation Choices & Deviations

1. **Zero-dependency Python stdlib `ThreadingHTTPServer` + vanilla HTML/CSS/JS instead of Flask/FastAPI/React/npm**
   - *Why better*: Meets the "runs locally with one command" acceptance criterion immediately inside the existing Python environment with zero new packages, zero build step, no lockfile drift, and no external CDN/network requirements.
   - *Trade-off*: No hot-reload dev server or component framework; appropriate for a minimal demo-grade UI.
   - *How tested*: 21 HTTP integration tests in `testing/test_ui_server.py` + headless Chrome CDP E2E verification.
2. **Demo fixture defined in Python (`DEMO_TRANSCRIPT` in `ui/service.py`) instead of a `.json` file**
   - *Why better*: `.gitignore` ignores `*.json` with only 3 explicit fixture exceptions; keeping `DEMO_TRANSCRIPT` in Python avoids modifying `.gitignore` while guaranteeing parity with `DAVID_LIKE_TRANSCRIPT`.
   - *Trade-off*: Users edit the transcript through the UI or API rather than swapping a standalone `.json` file on disk.
   - *How tested*: `TestConstantsAndMeta.test_demo_transcript_matches_david_fixture` in `testing/test_ui_service.py`.
3. **Default `next_scope="major"` on initial load (with `degree` and `all` switcher)**
   - *Why better*: Immediately surfaces a focused, scannable set of 20 eligible and 5 manual-check CS major courses (including `CMPT 496`) instead of flooding the initial demo screen with 159 eligible / 181 manual-check degree-wide courses.
   - *Trade-off*: Students looking for breadth electives switch the scope dropdown to `Degree` or `All catalog` (one click).
   - *How tested*: Unit tests for all 3 scopes (`test_ui_service.py`) + initial demo load and scope controls in headless Chrome.
4. **No edits to `degree/`, `ingest/`, `source/`, or `requirements.txt`**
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

- Manual interactive click-through in a non-headless local browser by David (hover/focus feel, `<datalist>` autocomplete UX across Chrome/Edge/Firefox, and `python -m ui --open`).

## Questions for David

- When merging `feature-minimal-ui`, remember to remove `PROGRESS.md` (durable UI usage and screenshot are already in `README.md`).
- Should the next milestone focus on LLM-assisted extraction for the remaining 335 `MANUAL_APPROVAL` prerequisite strings, persistent transcript import/export in the UI, or multi-term course planning?

## Recommended Next Step

Review `docs/minimal-ui-screenshot.png` and try `python -m ui --open` locally in your browser. If approved, merge `feature-minimal-ui` (removing `PROGRESS.md` first) and kick off the next milestone.
