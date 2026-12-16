# AGENTS.md — Degree Planner App

Operational rules for any AI coding assistant in this repository. This file is specific to this repo. Do not apply Olive Branch / D.E.A.L.S. rules here: no Kotlin, no Firebase, no E2EE, no Jira scrum numbers, no Gradle, and no school email for commits in this repo.

## 1. Project context

Project: MacEwan Degree Planner
Repo: https://github.com/Davida0123/Degree-planner-app.git
Goal: parse MacEwan course prerequisites into a logical AST, evaluate whether a student can take a course, and eventually track degree progress against the 120-credit cap. No UI exists yet — do not claim multi-term simulation, professor ratings, or a degree model exist until they are in code and tested.

Stack: Python, BeautifulSoup + requests (scraper), Supabase/PostgreSQL (catalog storage), pytest (tests). ~2,254 courses in the catalog.

Current structure:

- `source/scraper.py` — scrapes calendar.macewan.ca into `MacEwan_courses.json` (gitignored, generated locally)
- `ingest/prereq_parser.py` — prerequisite normalizer, grade extraction, course nodes, top-level logic splitter
- `ingest/ingest_supabase.py` — batches catalog JSON into Supabase
- `testing/` — pytest tests; print-only checks are not tests

## 2. Git identity, branches, and commits

Commit identity for THIS repo only (local config, not global, so school projects can keep the school email):

- GitHub account: Davida0123
- `git config user.name "David A"`
- `git config user.email "ademoyodavid@gmail.com"` Verify with `git config user.email` before the first commit. Do not use `ademoyod@mymacewan.ca` in this repo. Do not rewrite existing history to change old commit emails.

Branch naming: `feature-<short-kebab-name>`, `fix-<short-kebab-name>`, or `chore-<short-kebab-name>`. Example: `feature-prereq-ast`, `fix-colour-palette-mismatch`. No slashes either — David does not want `fix/xyz` grouped as a `fix` folder in the branch picker. Use a hyphen instead. Git branch names cannot contain spaces or a colon, so `feature: timestable` and `Client-side Media encryption` are invalid branch names and git will reject them. That style belongs in commit messages, not branch names.

Commit messages: lowercase conventional style matching repo history, e.g. `feature: add parse_prereq_to_ast`, `fix: colour palette mismatch`, `test: add prereq evaluator cases`, `docs: update README`, `chore: add requirements.txt`. One logical change per commit. Commit after each passing test group.

Never commit or push directly to `main` unless David explicitly says so in that task. Work on a branch, push the branch, leave merging to David.

Start of task: `git pull` on `main`, verify `git remote -v` points to Davida0123/Degree-planner-app, then create the task branch. If the repo is not present locally, clone it from the URL above. If the working tree is dirty with changes you did not make, stop and report instead of overwriting them.

## 3. Workflow

Autonomous within the scoped task. Do not stop to wait for plan approval unless the task explicitly asks for a plan first — async tasks are given precisely because David is busy. If blocked on a decision only David can make, write the question in `PROGRESS.md`, move to the next item, and keep going.

TDD where practical: write or convert tests to pytest asserts first, watch them fail for the right reason, implement the minimum to pass, refactor with tests green. Run `python -m pytest -q` before every commit that touches code. Report the exact test count and result in `PROGRESS.md`; do not claim tests pass without running them.

Keep `PROGRESS.md` updated: done, in progress, blocked, questions for David, exact next step.

Scope discipline: do only what the task asks. No UI, deployment, public posting, emailing, or spending unless the task explicitly includes it. No full catalog scrape on import or as a side effect; scraping is an explicit, slow operation.

## 4. Security and data

- Never commit `.env`, API keys, Supabase service keys, or tokens. `.env` and `MacEwan_courses.json` stay gitignored.
- Never log or print secret values. Report whether a credential worked, not what it is.
- Distinguish Supabase anon key (client-side reads) from service key (ingest writes). Do not put a service key in client code.
- Prerequisite parsing must be deterministic and testable. No LLM calls in the parser path.

## 5. Definition of done

A task is done when: the branch is pushed, pytest passes (or the exact failures are listed in PROGRESS.md), README claims match code that exists, and PROGRESS.md states what was built, what was not built, known limitations, and the recommended next step.
