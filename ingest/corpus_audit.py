"""Extract and deterministically audit the frozen MacEwan prerequisite corpus."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

from ingest.prereq_parser import (
    DEPT_TOKEN_PATTERN,
    audit_catalog,
    load_overrides,
    parse_prereq_to_ast,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CATALOG_PATH = REPO_ROOT / "MacEwan_courses.json"
DEFAULT_CORPUS_PATH = REPO_ROOT / "testing" / "fixtures" / "macewan_prereq_corpus.json"
DEFAULT_AUDIT_PATH = REPO_ROOT / "testing" / "fixtures" / "macewan_prereq_audit.json"

CORPUS_SCHEMA_VERSION = "1.0"
AUDIT_SCHEMA_VERSION = "1.0"
DEFAULT_MAX_EXAMPLES = 3
DEFAULT_CATALOG_URL = "https://calendar.macewan.ca/course-descriptions/"
DEFAULT_CATALOG_YEAR = "2026-2027"
DEFAULT_CATALOG_YEAR_SOURCE = (
    "Inferred from 2026-08-11 calendar.macewan.ca scrape timestamp and "
    "Fall 2026 transition restrictions (ECON 240, ECON 340); scraper does "
    "not record header year."
)

COURSE_TEMPLATE_RE = re.compile(
    rf"\b({DEPT_TOKEN_PATTERN})\s+\d{{3}}(?:-\d|[A-Z])?(?![A-Za-z0-9]|\s*-?\s*(?i:level)\b)"
)
SIGNED_GRADE_RE = re.compile(r"(?<![A-Za-z0-9])(?:[A-D][+-])(?![A-Za-z0-9])")
CONTEXTUAL_GRADE_RE = re.compile(
    r"\b((?i:minimum\s+(?:grades?(?:\s+of)?|of(?:\s+a)?)"
    r"|grades?(?:\s+of(?:\s+at\s+least)?)"
    r"|at\s+least(?:\s+a)?|with(?:\s+a)?|and|or)\s+)"
    r"(CR|[A-DF])(?=\s+(?i:in|for|or)\b|\s*[.,;)]|$)"
)
STANDALONE_GRADE_RE = re.compile(
    r"(?<![A-Za-z0-9])(CR|[A-DF])"
    r"(?=\s+(?:(?i:or\s+(?:better|higher|above|greater))\s+)?(?i:in|for)"
    r"\s+(?:<COURSE>|(?i:any|either|one|at|all|a|an)|\d))"
)
PCT_GRADE_RE = re.compile(r"\b\d+(?:\.\d+)?%")
NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\b")
PLACEHOLDER_SPLIT_RE = re.compile(r"(<[A-Z_]+>)")
DEPT_CODE_RE = re.compile(r"^[A-Z]{3,4}$")


def normalize_dashes(text: str) -> str:
    """Normalize Unicode dashes and strip soft hyphens."""
    return (
        text.replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\u2212", "-")
        .replace("\u00ad", "")
    )


def _normalize_course_code(code: str) -> str:
    return re.sub(r"\s+", " ", str(code).strip()).upper()


def _normalize_raw_override_key(raw: str) -> str:
    return re.sub(r"\s+", " ", normalize_dashes(str(raw)).strip()).lower()


def _normalize_overrides_for_lookup(overrides: dict | None) -> dict:
    raw_overrides = load_overrides() if overrides is None else overrides
    by_raw = {
        _normalize_raw_override_key(str(k))
        for k in raw_overrides.get("by_raw", {})
    }
    by_course = {
        _normalize_course_code(str(k))
        for k in raw_overrides.get("by_course", {})
    }
    return {"by_raw": by_raw, "by_course": by_course}


def _pct(numerator: int, denominator: int) -> float:
    return round(numerator / denominator * 100, 2) if denominator > 0 else 0.0


def extract_corpus(
    catalog: dict,
    *,
    snapshot_date: str,
    catalog_year: str,
    snapshot_mtime_utc: str | None = None,
    snapshot_sha256: str | None = None,
    catalog_year_source: str | None = None,
    local_snapshot_file: str = "MacEwan_courses.json",
    catalog_url: str = DEFAULT_CATALOG_URL,
) -> dict:
    """Deduplicate catalog prerequisite strings into a versioned golden corpus dict."""
    na_courses: list[str] = []
    by_raw: dict[str, list[str]] = defaultdict(list)

    for code, info in sorted(catalog.items()):
        raw = info.get("Prerequisites", "N/A") if isinstance(info, dict) else "N/A"
        raw_stripped = raw.strip() if isinstance(raw, str) else ""
        if not isinstance(raw, str) or not raw_stripped or raw_stripped.lower() == "n/a":
            na_courses.append(code)
        else:
            by_raw[raw].append(code)

    na_courses.sort()
    sorted_items = sorted(by_raw.items(), key=lambda item: item[0])
    width = max(4, len(str(len(sorted_items))))
    entries = [
        {
            "id": f"P{idx:0{width}d}",
            "raw": raw,
            "courses": sorted(codes),
        }
        for idx, (raw, codes) in enumerate(sorted_items, start=1)
    ]

    return {
        "schema_version": CORPUS_SCHEMA_VERSION,
        "source": {
            "institution": "MacEwan University",
            "catalog_url": catalog_url,
            "local_snapshot_file": local_snapshot_file,
            "snapshot_date": snapshot_date,
            "snapshot_mtime_utc": snapshot_mtime_utc,
            "catalog_year": catalog_year,
            "catalog_year_source": catalog_year_source,
            "snapshot_sha256": snapshot_sha256,
        },
        "stats": {
            "total_courses": len(catalog),
            "na_courses": len(na_courses),
            "non_na_courses": sum(len(codes) for codes in by_raw.values()),
            "distinct_prereq_strings": len(entries),
        },
        "na_courses": na_courses,
        "entries": entries,
    }


def extract_corpus_from_file(
    catalog_path: Path | str = DEFAULT_CATALOG_PATH,
    *,
    snapshot_date: str | None = None,
    catalog_year: str = DEFAULT_CATALOG_YEAR,
    catalog_year_source: str | None = DEFAULT_CATALOG_YEAR_SOURCE,
) -> dict:
    """Read a local catalog JSON snapshot and extract its golden corpus fixture."""
    path = Path(catalog_path)
    raw_bytes = path.read_bytes()
    snapshot_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    mtime_dt = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    snapshot_mtime_utc = mtime_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    eff_snapshot_date = snapshot_date or mtime_dt.strftime("%Y-%m-%d")
    catalog = json.loads(raw_bytes.decode("utf-8"))
    return extract_corpus(
        catalog,
        snapshot_date=eff_snapshot_date,
        catalog_year=catalog_year,
        snapshot_mtime_utc=snapshot_mtime_utc,
        snapshot_sha256=snapshot_sha256,
        catalog_year_source=catalog_year_source,
        local_snapshot_file=path.name,
    )


def load_corpus(path: Path | str = DEFAULT_CORPUS_PATH) -> dict:
    """Load a golden prerequisite corpus JSON fixture."""
    with Path(path).open("r", encoding="utf-8") as f:
        return json.load(f)


def build_catalog_from_corpus(corpus: dict) -> dict[str, dict[str, str]]:
    """Reconstruct a minimal catalog mapping from a corpus fixture, rejecting duplicate courses."""
    catalog: dict[str, dict[str, str]] = {}

    for code in corpus.get("na_courses", []):
        if code in catalog:
            raise ValueError(f"Duplicate course code in corpus: {code!r}")
        catalog[code] = {"Prerequisites": "N/A"}

    for entry in corpus.get("entries", []):
        raw = entry["raw"]
        for code in entry["courses"]:
            if code in catalog:
                raise ValueError(f"Duplicate course code in corpus: {code!r}")
            catalog[code] = {"Prerequisites": raw}

    return catalog


def collect_corpus_departments(corpus: dict) -> set[str]:
    """Collect uppercase department prefixes from corpus course codes and referenced prereqs."""
    depts: set[str] = set()
    all_codes = list(corpus.get("na_courses", []))
    for entry in corpus.get("entries", []):
        all_codes.extend(entry.get("courses", []))
        for match in COURSE_TEMPLATE_RE.finditer(entry.get("raw", "")):
            depts.add(match.group(1))

    for code in all_codes:
        parts = str(code).strip().split()
        if parts:
            prefix = parts[0].upper()
            if DEPT_CODE_RE.fullmatch(prefix):
                depts.add(prefix)
    return depts


def abstract_template(
    raw: str,
    *,
    known_depts: set[str] | frozenset[str] | list[str] | None = None,
) -> str:
    """Abstract course codes, grades, known bare department codes, and numbers to placeholders."""
    text = normalize_dashes(raw).replace("\ua4f8", ".")
    text = re.sub(r"\s+", " ", text).strip()

    text = COURSE_TEMPLATE_RE.sub("<COURSE>", text)
    text = SIGNED_GRADE_RE.sub("<GRADE>", text)
    text = CONTEXTUAL_GRADE_RE.sub(r"\1<GRADE>", text)
    text = STANDALONE_GRADE_RE.sub("<GRADE>", text)
    text = PCT_GRADE_RE.sub("<GRADE>", text)

    if known_depts:
        valid_depts = sorted(
            {d for d in known_depts if DEPT_CODE_RE.fullmatch(d)},
            key=lambda d: (-len(d), d),
        )
        if valid_depts:
            dept_re = re.compile(
                r"\b(?:" + "|".join(re.escape(d) for d in valid_depts) + r")\b"
            )
            text = dept_re.sub("<DEPT>", text)

    text = NUMBER_RE.sub("<NUM>", text)

    parts = PLACEHOLDER_SPLIT_RE.split(text)
    return "".join(
        part if part.startswith("<") and part.endswith(">") else part.lower()
        for part in parts
    )


def count_manual_nodes(node: dict) -> int:
    """Count MANUAL_APPROVAL leaf nodes in an AST."""
    if node.get("node_type") == "MANUAL_APPROVAL":
        return 1
    return sum(count_manual_nodes(child) for child in node.get("children", []))


def collect_node_types(node: dict) -> list[str]:
    """Return sorted distinct AST node_type values present in a tree."""
    types: set[str] = set()

    def _walk(curr: dict) -> None:
        node_type = curr.get("node_type")
        if node_type:
            types.add(str(node_type))
        for child in curr.get("children", []):
            _walk(child)

    _walk(node)
    return sorted(types)


def classify_ast(ast: dict) -> str:
    """Classify an AST as NONE, MANUAL_APPROVAL, or STRUCTURED."""
    if not ast or ast.get("node_type") == "NONE":
        return "NONE"
    return "MANUAL_APPROVAL" if count_manual_nodes(ast) > 0 else "STRUCTURED"


def _select_template_examples(items: list[dict], max_examples: int) -> list[dict]:
    sorted_items = sorted(items, key=lambda item: item["id"])
    selected: list[dict] = []
    selected_ids: set[str] = set()

    classes = sorted({item["result_class"] for item in sorted_items})
    if len(classes) > 1:
        for cls in classes:
            if len(selected) >= max_examples:
                break
            match = next(item for item in sorted_items if item["result_class"] == cls)
            selected.append(match)
            selected_ids.add(match["id"])

    for item in sorted_items:
        if len(selected) >= max_examples:
            break
        if item["id"] not in selected_ids:
            selected.append(item)
            selected_ids.add(item["id"])

    return [
        {
            "id": item["id"],
            "raw": item["raw"],
            "courses": list(item["courses"]),
            "result_class": item["result_class"],
        }
        for item in selected
    ]


def audit_corpus(
    corpus: dict,
    *,
    overrides: dict | None = None,
    max_examples: int = DEFAULT_MAX_EXAMPLES,
) -> dict:
    """Audit every distinct string in a golden corpus and cluster results by template."""
    if max_examples < 1:
        raise ValueError(f"max_examples must be >= 1, got {max_examples}")

    catalog = build_catalog_from_corpus(corpus)
    cat_report = audit_catalog(catalog, overrides=overrides)
    known_courses = set(catalog.keys())
    known_depts = collect_corpus_departments(corpus)
    override_lookup = _normalize_overrides_for_lookup(overrides)

    canonical_corpus = {
        "na_courses": corpus.get("na_courses", []),
        "entries": corpus.get("entries", []),
    }
    corpus_sha256 = hashlib.sha256(
        json.dumps(canonical_corpus, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    ).hexdigest()

    results: list[dict] = []
    clusters: dict[str, list[dict]] = defaultdict(list)

    structured_count = 0
    manual_count = 0
    manual_full_count = 0
    manual_partial_count = 0
    manual_nodes_total = 0
    override_hits = 0
    warning_counts: Counter[str] = Counter()

    for entry in corpus.get("entries", []):
        entry_id = entry["id"]
        raw = entry["raw"]
        courses = list(entry["courses"])
        eff_course_code = courses[0] if len(courses) == 1 else None

        by_course_override_courses = [
            code
            for code in courses
            if _normalize_course_code(code) in override_lookup["by_course"]
        ]
        norm_raw = _normalize_raw_override_key(raw)
        override_hit = (
            eff_course_code is not None
            and _normalize_course_code(eff_course_code) in override_lookup["by_course"]
        ) or (norm_raw in override_lookup["by_raw"])
        if override_hit:
            override_hits += 1

        entry_warnings: list[dict] = []
        ast = parse_prereq_to_ast(
            raw,
            course_code=eff_course_code,
            overrides=overrides,
            known_courses=known_courses,
            warnings_out=entry_warnings,
        )

        compact_warnings: list[dict] = []
        for warn in entry_warnings:
            kind = warn["kind"]
            warning_counts[kind] += 1
            item = {"kind": kind, "detail": warn["detail"]}
            if "unknown_course_code" in warn:
                item["unknown_course_code"] = warn["unknown_course_code"]
            compact_warnings.append(item)

        result_class = classify_ast(ast)
        root_node_type = str(ast.get("node_type", "NONE"))
        node_types = collect_node_types(ast)
        manual_node_count = count_manual_nodes(ast)
        ast_sha256 = hashlib.sha256(
            json.dumps(ast, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()[:16]
        template = abstract_template(raw, known_depts=known_depts)

        if result_class == "STRUCTURED":
            structured_count += 1
        elif result_class == "MANUAL_APPROVAL":
            manual_count += 1
            manual_nodes_total += manual_node_count
            if root_node_type == "MANUAL_APPROVAL":
                manual_full_count += 1
            else:
                manual_partial_count += 1

        result_row = {
            "id": entry_id,
            "raw": raw,
            "courses": courses,
            "result_class": result_class,
            "root_node_type": root_node_type,
            "node_types": node_types,
            "manual_node_count": manual_node_count,
            "override_hit": override_hit,
            "template": template,
            "ast_sha256": ast_sha256,
            "warnings": compact_warnings,
        }
        if by_course_override_courses:
            result_row["by_course_override_courses"] = by_course_override_courses

        results.append(result_row)
        clusters[template].append(result_row)

    template_rows: list[dict] = []
    structured_only_templates = 0
    manual_only_templates = 0
    mixed_templates = 0

    for template, items in clusters.items():
        class_counts = Counter(item["result_class"] for item in items)
        distinct_classes = set(class_counts.keys())
        if distinct_classes == {"STRUCTURED"}:
            structured_only_templates += 1
        elif distinct_classes == {"MANUAL_APPROVAL"}:
            manual_only_templates += 1
        elif len(distinct_classes) > 1:
            mixed_templates += 1

        template_rows.append(
            {
                "template": template,
                "count": len(items),
                "course_count": sum(len(item["courses"]) for item in items),
                "result_classes": {k: class_counts[k] for k in sorted(class_counts)},
                "examples": _select_template_examples(items, max_examples),
            }
        )

    template_rows.sort(key=lambda row: (-row["count"], -row["course_count"], row["template"]))

    distinct_total = len(results)
    cat_total = cat_report["total_courses"]
    cat_non_na = cat_report["non_na_courses"]
    cat_structured = cat_report["pure_structured_asts"]
    cat_manual = cat_report["courses_with_manual_approval"]
    source = corpus.get("source", {})

    return {
        "schema_version": AUDIT_SCHEMA_VERSION,
        "corpus_schema_version": corpus.get("schema_version"),
        "corpus_snapshot_date": source.get("snapshot_date"),
        "corpus_catalog_year": source.get("catalog_year"),
        "corpus_sha256": corpus_sha256,
        "summary": {
            "distinct_strings": {
                "total": distinct_total,
                "structured": structured_count,
                "manual_approval": manual_count,
                "manual_full": manual_full_count,
                "manual_partial": manual_partial_count,
                "manual_approval_nodes": manual_nodes_total,
                "pct_structured": _pct(structured_count, distinct_total),
                "pct_manual_approval": _pct(manual_count, distinct_total),
                "override_hits": override_hits,
                "warning_counts": {k: warning_counts[k] for k in sorted(warning_counts)},
            },
            "catalog_courses": {
                "total_courses": cat_total,
                "na_courses": cat_total - cat_non_na,
                "non_na_courses": cat_non_na,
                "pure_structured_asts": cat_structured,
                "courses_with_manual_approval": cat_manual,
                "manual_approval_nodes": cat_report["manual_approval_nodes"],
                "pct_structured": _pct(cat_structured, cat_non_na),
                "pct_manual_approval": _pct(cat_manual, cat_non_na),
                "override_hits": cat_report["override_hits"],
                "warning_counts": {
                    k: cat_report["warning_counts"][k]
                    for k in sorted(cat_report["warning_counts"])
                },
            },
            "templates": {
                "distinct_templates": len(template_rows),
                "structured_only_templates": structured_only_templates,
                "manual_only_templates": manual_only_templates,
                "mixed_templates": mixed_templates,
                "max_examples_per_template": max_examples,
            },
        },
        "templates": template_rows,
        "results": results,
    }


def serialize_json(payload: dict) -> str:
    """Serialize a dict deterministically as ASCII-safe pretty JSON with trailing LF."""
    return json.dumps(payload, indent=2, ensure_ascii=True) + "\n"


def write_json(path: Path | str, payload: dict) -> None:
    """Write deterministic JSON using UTF-8 and LF newlines."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="\n") as f:
        f.write(serialize_json(payload))


def _format_summary(report: dict) -> str:
    ds = report["summary"]["distinct_strings"]
    cc = report["summary"]["catalog_courses"]
    tp = report["summary"]["templates"]
    return (
        f"Corpus: {ds['total']} distinct non-N/A strings "
        f"({cc['non_na_courses']} non-N/A / {cc['total_courses']} total courses; "
        f"snapshot={report['corpus_snapshot_date']}, year={report['corpus_catalog_year']})\n"
        f"Distinct: structured={ds['structured']} ({ds['pct_structured']:.2f}%), "
        f"MANUAL_APPROVAL={ds['manual_approval']} ({ds['pct_manual_approval']:.2f}%; "
        f"full={ds['manual_full']}, partial={ds['manual_partial']}, "
        f"nodes={ds['manual_approval_nodes']})\n"
        f"Courses: structured={cc['pure_structured_asts']} ({cc['pct_structured']:.2f}%), "
        f"MANUAL_APPROVAL={cc['courses_with_manual_approval']} "
        f"({cc['pct_manual_approval']:.2f}%; nodes={cc['manual_approval_nodes']})\n"
        f"Templates: {tp['distinct_templates']} distinct "
        f"(structured_only={tp['structured_only_templates']}, "
        f"manual_only={tp['manual_only_templates']}, mixed={tp['mixed_templates']})"
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extract and audit the frozen MacEwan prerequisite golden corpus."
    )
    parser.add_argument(
        "--corpus",
        type=Path,
        default=DEFAULT_CORPUS_PATH,
        help="Path to the golden corpus JSON fixture.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_AUDIT_PATH,
        help="Path to the audit report JSON output.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify the committed audit report matches the live audit without writing.",
    )
    parser.add_argument(
        "--extract-from-catalog",
        type=Path,
        default=None,
        help="Extract a fresh corpus fixture from a local catalog JSON snapshot.",
    )
    parser.add_argument(
        "--extract-only",
        action="store_true",
        help="Stop after writing the extracted corpus fixture.",
    )
    parser.add_argument(
        "--snapshot-date",
        default=None,
        help="Override snapshot_date metadata during extraction (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--catalog-year",
        default=DEFAULT_CATALOG_YEAR,
        help="Override catalog_year metadata during extraction.",
    )
    parser.add_argument(
        "--max-examples",
        type=int,
        default=DEFAULT_MAX_EXAMPLES,
        help="Maximum example strings kept per template cluster.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for extracting, generating, and checking the corpus audit."""
    args = _build_parser().parse_args(argv)

    if args.extract_from_catalog is not None:
        corpus = extract_corpus_from_file(
            args.extract_from_catalog,
            snapshot_date=args.snapshot_date,
            catalog_year=args.catalog_year,
        )
        write_json(args.corpus, corpus)
        print(
            f"Extracted {corpus['stats']['distinct_prereq_strings']} distinct strings "
            f"({corpus['stats']['total_courses']} courses) to {args.corpus}"
        )
        if args.extract_only:
            return 0

    corpus = load_corpus(args.corpus)
    report = audit_corpus(corpus, max_examples=args.max_examples)

    if args.check:
        if not args.output.exists():
            print(f"CHECK FAILED: audit report missing at {args.output}", file=sys.stderr)
            return 1
        try:
            committed = json.loads(args.output.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"CHECK FAILED: could not read {args.output}: {exc}", file=sys.stderr)
            return 1
        if committed != report:
            print(
                f"CHECK FAILED: {args.output} differs from live audit output. "
                "Re-run without --check to regenerate.",
                file=sys.stderr,
            )
            return 1
        print(f"CHECK OK: {args.output} matches live audit.")
        print(_format_summary(report))
        return 0

    write_json(args.output, report)
    print(f"Wrote audit report to {args.output}")
    print(_format_summary(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
