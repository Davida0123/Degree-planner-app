"""Corpus-backed prerequisite AST index and fail-closed eligibility engine."""

from __future__ import annotations

import copy
import math
from pathlib import Path
import re
from typing import Iterable

from ingest.corpus_audit import (
    DEFAULT_CORPUS_PATH,
    build_catalog_from_corpus,
    load_corpus,
    normalize_dashes,
)
from ingest.prereq_parser import (
    FAILING_NON_LETTER_GRADES,
    GRADE_ORDER,
    IN_PROGRESS_GRADES,
    evaluate_ast,
    load_overrides,
    parse_prereq_to_ast,
)

STATUS_ELIGIBLE = "eligible"
STATUS_CHECK_MANUALLY = "check_manually"
STATUS_INELIGIBLE = "ineligible"
STATUS_UNKNOWN = "unknown"

DISPLAY_STATUS_MAP: dict[str, str] = {
    STATUS_ELIGIBLE: "eligible",
    STATUS_CHECK_MANUALLY: "check manually",
    STATUS_INELIGIBLE: "ineligible",
    STATUS_UNKNOWN: "check manually (unknown course)",
}

KNOWN_ARTS_SCIENCE_NON_THREE_CREDITS: dict[str, float] = {
    "ANTH 396": 6.0,
    "ANTH 397": 6.0,
    "CLAS 355": 6.0,
    "SOCI 394": 6.0,
    "SOCI 395": 6.0,
}

VALID_TRANSCRIPT_GRADES: frozenset[str] = (
    frozenset(GRADE_ORDER)
    | frozenset(FAILING_NON_LETTER_GRADES)
    | frozenset(IN_PROGRESS_GRADES)
    | frozenset({"CR", "TR"})
)
EARNED_GRADES: frozenset[str] = (frozenset(GRADE_ORDER) - {"F"}) | frozenset({"CR", "TR"})

_COURSE_CODE_PARSE_RE = re.compile(r"^([A-Z]{3,4})\s+(\d{3,4})(?:[A-Z]|-\d+)?$")
_DEFAULT_CATALOG: CorpusCatalog | None = None


def normalize_course_code(code: str) -> str:
    """Normalize course code whitespace and casing."""
    return re.sub(r"\s+", " ", str(code).strip()).upper()


def normalize_grade(grade: str) -> str:
    """Normalize Unicode dashes, whitespace, and casing on a grade token."""
    return normalize_dashes(str(grade)).strip().upper()


def parse_course_code(code: str) -> tuple[str, int, bool] | None:
    """Parse a course code into (dept, level_num, is_preparatory), or None if invalid."""
    norm = normalize_course_code(code)
    match = _COURSE_CODE_PARSE_RE.fullmatch(norm)
    if not match:
        return None
    dept = match.group(1)
    num_str = match.group(2)
    level_num = int(num_str)
    is_prep = num_str.startswith("0") or level_num < 100
    return dept, level_num, is_prep


def is_preparatory_course(code: str) -> bool:
    """Return True if the course code represents a 000-level preparatory course."""
    parsed = parse_course_code(code)
    return bool(parsed and parsed[2])


def normalize_transcript(taken: dict[str, str] | None) -> dict[str, str]:
    """Normalize transcript keys/grades and reject conflicting duplicate keys."""
    if not taken:
        return {}
    normalized: dict[str, str] = {}
    for raw_code, raw_grade in taken.items():
        code = normalize_course_code(raw_code)
        grade = normalize_grade(raw_grade)
        if code in normalized and normalized[code] != grade:
            raise ValueError(
                f"Conflicting grades for {code}: {normalized[code]!r} vs {grade!r}"
            )
        normalized[code] = grade
    return normalized


def _validate_credit_value(value: float, label: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a finite non-negative number, got {value!r}")
    val = float(value)
    if not math.isfinite(val) or val < 0.0:
        raise ValueError(f"{label} must be a finite non-negative number, got {value!r}")
    return val


def _manual_node_text(node: dict) -> str:
    raw_val = node.get("raw_text")
    text = "" if raw_val is None else str(raw_val)
    return text.strip() or "Manual approval required"


def collect_manual_texts(ast: dict | None) -> list[str]:
    """Collect deduplicated raw_text strings from all MANUAL_APPROVAL nodes in order."""
    if not ast:
        return []
    found: list[str] = []

    def _walk(node: dict) -> None:
        if node.get("node_type") == "MANUAL_APPROVAL":
            raw_text = _manual_node_text(node)
            if raw_text not in found:
                found.append(raw_text)
            return
        for child in node.get("children", []):
            _walk(child)

    _walk(ast)
    return found


def collect_unsatisfied_manual_texts(
    ast: dict | None,
    eval_taken: dict[str, str],
    *,
    allow_in_progress: bool,
    course_credits: dict[str, float],
    default_credits: float,
) -> list[str]:
    """Collect active MANUAL_APPROVAL texts, ignoring already-satisfied OR/AT_LEAST_N nodes."""
    if not ast:
        return []
    found: list[str] = []

    def _add(text: str) -> None:
        if text not in found:
            found.append(text)

    def _walk(node: dict) -> None:
        node_type = node.get("node_type")
        if node_type == "MANUAL_APPROVAL":
            _add(_manual_node_text(node))
            return
        if node_type in {"OR", "AT_LEAST_N"}:
            node_eval = evaluate_ast(
                node,
                eval_taken,
                allow_in_progress=allow_in_progress,
                course_credits=course_credits,
                default_credits=default_credits,
            )
            if node_eval["satisfied"]:
                return
            for child in node.get("children", []):
                if node_type == "AT_LEAST_N":
                    child_eval = evaluate_ast(
                        child,
                        eval_taken,
                        allow_in_progress=allow_in_progress,
                        course_credits=course_credits,
                        default_credits=default_credits,
                    )
                    if child_eval["satisfied"]:
                        continue
                _walk(child)
            return
        if node_type == "AND":
            for child in node.get("children", []):
                _walk(child)

    _walk(ast)
    return found


def collect_course_check_codes(ast: dict | None) -> set[str]:
    """Collect normalized course codes explicitly referenced by COURSE_CHECK nodes."""
    if not ast:
        return set()
    codes: set[str] = set()

    def _walk(node: dict) -> None:
        if node.get("node_type") == "COURSE_CHECK":
            code = node.get("course_code")
            if code:
                codes.add(normalize_course_code(code))
            return
        for child in node.get("children", []):
            _walk(child)

    _walk(ast)
    return codes


def _replace_manual_with_none(node: dict | None) -> dict | None:
    if not node:
        return node
    if node.get("node_type") == "MANUAL_APPROVAL":
        return {"node_type": "NONE"}
    updated = dict(node)
    if "children" in node:
        updated["children"] = [_replace_manual_with_none(c) for c in node["children"]]
    return updated


def _exclude_codes_from_wildcards(
    node: dict | None,
    extra_exclude: list[str],
) -> dict | None:
    if not node or not extra_exclude:
        return node
    updated = dict(node)
    if node.get("node_type") in {"LEVEL_CHECK", "CREDIT_CHECK"}:
        existing = [normalize_course_code(c) for c in node.get("exclude", [])]
        updated["exclude"] = list(dict.fromkeys([*existing, *extra_exclude]))
        return updated
    if "children" in node:
        updated["children"] = [
            _exclude_codes_from_wildcards(c, extra_exclude) for c in node["children"]
        ]
    return updated


def _extract_credits_and_lab(info: dict) -> tuple[float | None, bool]:
    credits_val: float | None = None
    raw_credits = info.get("Credits")
    if raw_credits is not None:
        if isinstance(raw_credits, bool):
            raise ValueError(f"Credits must be a finite non-negative number, got {raw_credits!r}")
        try:
            parsed = float(str(raw_credits).strip())
        except (TypeError, ValueError):
            parsed = None
        if parsed is not None:
            if not math.isfinite(parsed) or parsed < 0.0:
                raise ValueError(
                    f"Credits must be a finite non-negative number, got {raw_credits!r}"
                )
            credits_val = parsed

    has_lab = False
    raw_sched = info.get("Schedule")
    if isinstance(raw_sched, str):
        parts = raw_sched.strip().strip("()").split("-")
        if len(parts) >= 2:
            try:
                has_lab = float(parts[1]) > 0
            except ValueError:
                has_lab = False

    return credits_val, has_lab


class CorpusCatalog:
    """In-memory index of catalog courses, parsed prerequisite ASTs, and credits."""

    def __init__(
        self,
        *,
        raw_prereqs: dict[str, str],
        asts: dict[str, dict],
        course_credits: dict[str, float] | None = None,
        lab_courses: frozenset[str] | None = None,
        warnings: list[dict] | None = None,
    ) -> None:
        norm_raw_prereqs: dict[str, str] = {}
        for raw_code, raw_str in raw_prereqs.items():
            code = normalize_course_code(raw_code)
            if code in norm_raw_prereqs:
                raise ValueError(f"Duplicate course code after normalization: {code!r}")
            norm_raw_prereqs[code] = raw_str

        norm_asts: dict[str, dict] = {}
        for raw_code, ast_val in asts.items():
            code = normalize_course_code(raw_code)
            if code in norm_asts:
                raise ValueError(f"Duplicate course code in asts after normalization: {code!r}")
            norm_asts[code] = copy.deepcopy(ast_val)

        norm_labs: frozenset[str] | None = None
        if lab_courses is not None:
            clean_labs: set[str] = set()
            for raw_code in lab_courses:
                code = normalize_course_code(raw_code)
                parsed = parse_course_code(code)
                if parsed is not None and not parsed[2]:
                    clean_labs.add(code)
            norm_labs = frozenset(clean_labs)

        self._raw_prereqs = norm_raw_prereqs
        self._asts = norm_asts
        self._course_credits = {
            normalize_course_code(k): _validate_credit_value(v, f"Credits for {k}")
            for k, v in (course_credits or {}).items()
        }
        self._lab_courses = norm_labs
        self._warnings = list(warnings or [])
        self.known_courses: frozenset[str] = frozenset(self._raw_prereqs.keys())

    @property
    def course_credits(self) -> dict[str, float]:
        """Return a copy of the catalog's extracted per-course credit map."""
        return dict(self._course_credits)

    @property
    def lab_courses(self) -> frozenset[str] | None:
        """Return verified lab-bearing course codes if loaded from a full catalog."""
        return self._lab_courses

    @property
    def warnings(self) -> list[dict]:
        """Return parser warnings collected during catalog indexing."""
        return copy.deepcopy(self._warnings)

    @classmethod
    def from_catalog(
        cls,
        catalog: dict,
        *,
        overrides: dict | None = None,
        course_credits: dict[str, float] | None = None,
    ) -> CorpusCatalog:
        """Build a CorpusCatalog from a catalog mapping of course codes to course dicts."""
        eff_overrides = load_overrides() if overrides is None else copy.deepcopy(overrides)
        by_course_keys = {
            normalize_course_code(k) for k in eff_overrides.get("by_course", {})
        }

        raw_prereqs: dict[str, str] = {}
        extracted_credits: dict[str, float] = {}
        lab_courses: set[str] = set()
        saw_schedule = False

        for raw_code, info in sorted(catalog.items()):
            code = normalize_course_code(raw_code)
            if code in raw_prereqs:
                raise ValueError(f"Duplicate course code after normalization: {code!r}")
            parsed_code = parse_course_code(code)
            if isinstance(info, dict):
                raw = info.get("Prerequisites", "N/A")
                raw_str = raw if isinstance(raw, str) else "N/A"
                if "Schedule" in info:
                    saw_schedule = True
                cr_val, has_lab = _extract_credits_and_lab(info)
                if cr_val is not None:
                    extracted_credits[code] = cr_val
                if has_lab and parsed_code is not None and not parsed_code[2]:
                    lab_courses.add(code)
            else:
                raw_str = "N/A"
            raw_prereqs[code] = raw_str

        if course_credits:
            for raw_code, cr in course_credits.items():
                norm_code = normalize_course_code(raw_code)
                extracted_credits[norm_code] = _validate_credit_value(
                    cr, f"Credits for {norm_code}"
                )

        known = frozenset(raw_prereqs.keys())
        parse_cache: dict[tuple[str, str | None], tuple[dict, list[dict]]] = {}
        asts: dict[str, dict] = {}
        all_warnings: list[dict] = []

        for code, raw_str in sorted(raw_prereqs.items()):
            override_code = code if code in by_course_keys else None
            cache_key = (raw_str, override_code)
            if cache_key not in parse_cache:
                entry_warnings: list[dict] = []
                parsed_ast = parse_prereq_to_ast(
                    raw_str,
                    course_code=override_code,
                    overrides=eff_overrides,
                    known_courses=known,
                    warnings_out=entry_warnings,
                )
                parse_cache[cache_key] = (parsed_ast, entry_warnings)
            parsed_ast, entry_warnings = parse_cache[cache_key]
            asts[code] = copy.deepcopy(parsed_ast)
            for warn in entry_warnings:
                item = dict(warn)
                item["course_code"] = code
                all_warnings.append(item)

        return cls(
            raw_prereqs=raw_prereqs,
            asts=asts,
            course_credits=extracted_credits,
            lab_courses=frozenset(lab_courses) if saw_schedule else None,
            warnings=all_warnings,
        )

    @classmethod
    def from_corpus(
        cls,
        corpus_path: Path | str = DEFAULT_CORPUS_PATH,
        *,
        overrides: dict | None = None,
        course_credits: dict[str, float] | None = None,
    ) -> CorpusCatalog:
        """Build a CorpusCatalog from the frozen golden prerequisite corpus fixture."""
        corpus = load_corpus(corpus_path)
        catalog = build_catalog_from_corpus(corpus)
        return cls.from_catalog(
            catalog,
            overrides=overrides,
            course_credits=course_credits,
        )

    def get_ast(self, course_code: str) -> dict | None:
        """Return a deep copy of the parsed AST for a course code, or None if unknown."""
        code = normalize_course_code(course_code)
        ast = self._asts.get(code)
        return copy.deepcopy(ast) if ast is not None else None

    def get_raw_prereq(self, course_code: str) -> str | None:
        """Return the raw prerequisite string for a course code, or None if unknown."""
        return self._raw_prereqs.get(normalize_course_code(course_code))

    def get_credits(self, course_code: str, *, default_credits: float = 3.0) -> float:
        """Return course credit weight (0.0 for malformed or 000-level preparatory courses)."""
        default_val = _validate_credit_value(default_credits, "default_credits")
        code = normalize_course_code(course_code)
        parsed = parse_course_code(code)
        if parsed is None or parsed[2]:
            return 0.0
        if code in self._course_credits:
            return self._course_credits[code]
        if code in KNOWN_ARTS_SCIENCE_NON_THREE_CREDITS:
            return KNOWN_ARTS_SCIENCE_NON_THREE_CREDITS[code]
        return default_val

    def can_take(
        self,
        course_code: str,
        taken: dict[str, str] | None,
        *,
        allow_in_progress: bool = False,
        course_credits: dict[str, float] | None = None,
        default_credits: float = 3.0,
        strict_catalog: bool = True,
    ) -> dict:
        """Evaluate whether a student can take `course_code` given `taken` courses/grades."""
        default_val = _validate_credit_value(default_credits, "default_credits")
        code = normalize_course_code(course_code)
        taken_norm = normalize_transcript(taken)
        taken_grade = taken_norm.get(code)
        already_completed = taken_grade in EARNED_GRADES if taken_grade is not None else False

        if code not in self.known_courses:
            return {
                "course_code": code,
                "known_in_catalog": False,
                "status": STATUS_UNKNOWN,
                "display_status": DISPLAY_STATUS_MAP[STATUS_UNKNOWN],
                "eligible": False,
                "check_manually": True,
                "manual_only_blocker": False,
                "already_completed": already_completed,
                "taken_grade": taken_grade,
                "satisfied": False,
                "missing": [f"Unknown course {code}"],
                "manual_requirements": [],
                "in_progress": [],
                "conditional": False,
                "reason": f"Course {code} was not found in the catalog; check manually.",
                "raw_prerequisites": None,
                "ast": None,
            }

        ast = self._asts[code]
        raw_prereq = self._raw_prereqs[code]
        explicit_checks = collect_course_check_codes(ast)
        caller_credits = (
            {
                normalize_course_code(k): _validate_credit_value(v, f"Credits for {k}")
                for k, v in course_credits.items()
            }
            if course_credits
            else {}
        )

        # A course may never satisfy its own prerequisite (including wildcard checks).
        # Preparatory 000-level courses only enter eval_taken when explicitly referenced.
        eval_taken = {
            k: v
            for k, v in taken_norm.items()
            if k != code
            and (not is_preparatory_course(k) or k in explicit_checks)
            and (not strict_catalog or k in self.known_courses or k in explicit_checks)
        }

        eff_credits: dict[str, float] = {}
        for k in eval_taken:
            parsed_k = parse_course_code(k)
            if (
                parsed_k is None
                or parsed_k[2]
                or (strict_catalog and k not in self.known_courses)
            ):
                eff_credits[k] = 0.0
            elif k in caller_credits:
                eff_credits[k] = caller_credits[k]
            else:
                eff_credits[k] = self.get_credits(k, default_credits=default_val)

        # Under strict_catalog, unknown codes admitted solely for explicit COURSE_CHECKs
        # must not match sibling LEVEL_CHECK or CREDIT_CHECK wildcards.
        eval_ast = ast
        if strict_catalog:
            unknown_explicit = sorted(k for k in eval_taken if k not in self.known_courses)
            if unknown_explicit:
                eval_ast = _exclude_codes_from_wildcards(ast, unknown_explicit)

        eval_res = evaluate_ast(
            eval_ast,
            eval_taken,
            allow_in_progress=allow_in_progress,
            course_credits=eff_credits,
            default_credits=default_val,
        )
        in_progress = list(eval_res.get("in_progress", []))

        if eval_res["satisfied"]:
            status = STATUS_ELIGIBLE
            eligible = True
            check_manually = False
            manual_only_blocker = False
            manual_requirements: list[str] = []
            reason = eval_res["reason"]
        else:
            manual_texts = collect_unsatisfied_manual_texts(
                eval_ast,
                eval_taken,
                allow_in_progress=allow_in_progress,
                course_credits=eff_credits,
                default_credits=default_val,
            )
            relaxed_satisfied: bool | None = None
            if not manual_texts:
                all_manual_texts = collect_manual_texts(eval_ast)
                if all_manual_texts:
                    relaxed_satisfied = bool(
                        evaluate_ast(
                            _replace_manual_with_none(eval_ast),
                            eval_taken,
                            allow_in_progress=allow_in_progress,
                            course_credits=eff_credits,
                            default_credits=default_val,
                        )["satisfied"]
                    )
                    if relaxed_satisfied:
                        manual_texts = all_manual_texts

            if manual_texts:
                status = STATUS_CHECK_MANUALLY
                eligible = False
                check_manually = True
                if relaxed_satisfied is None:
                    relaxed_satisfied = bool(
                        evaluate_ast(
                            _replace_manual_with_none(eval_ast),
                            eval_taken,
                            allow_in_progress=allow_in_progress,
                            course_credits=eff_credits,
                            default_credits=default_val,
                        )["satisfied"]
                    )
                manual_only_blocker = relaxed_satisfied
                manual_requirements = manual_texts
                reason = f"Check manually: {eval_res['reason']}"
            else:
                status = STATUS_INELIGIBLE
                eligible = False
                check_manually = False
                manual_only_blocker = False
                manual_requirements = []
                reason = eval_res["reason"]

        return {
            "course_code": code,
            "known_in_catalog": True,
            "status": status,
            "display_status": DISPLAY_STATUS_MAP[status],
            "eligible": eligible,
            "check_manually": check_manually,
            "manual_only_blocker": manual_only_blocker,
            "already_completed": already_completed,
            "taken_grade": taken_grade,
            "satisfied": bool(eval_res["satisfied"]),
            "missing": list(eval_res.get("missing", [])),
            "manual_requirements": manual_requirements,
            "in_progress": in_progress,
            "conditional": bool(eval_res["satisfied"] and in_progress),
            "reason": reason,
            "raw_prerequisites": raw_prereq,
            "ast": copy.deepcopy(ast),
        }

    def eligible_next(
        self,
        taken: dict[str, str] | None,
        *,
        candidates: Iterable[str] | None = None,
        departments: Iterable[str] | None = None,
        exclude_taken: bool = True,
        exclude_in_progress: bool = True,
        exclude_preparatory: bool = True,
        allow_in_progress: bool = False,
        course_credits: dict[str, float] | None = None,
        default_credits: float = 3.0,
        strict_catalog: bool = True,
    ) -> dict:
        """Partition candidate courses into eligible, check_manually, and ineligible lists."""
        taken_norm = normalize_transcript(taken)
        dept_filter = (
            {d.strip().upper() for d in departments if d and d.strip()}
            if departments is not None
            else None
        )

        raw_pool = (
            sorted({normalize_course_code(c) for c in candidates})
            if candidates is not None
            else sorted(self.known_courses)
        )
        candidate_codes: list[str] = []
        for code in raw_pool:
            parsed = parse_course_code(code)
            if exclude_preparatory and parsed and parsed[2]:
                continue
            if dept_filter is not None:
                if not parsed or parsed[0] not in dept_filter:
                    continue
            candidate_codes.append(code)

        eligible: list[dict] = []
        check_manually: list[dict] = []
        ineligible: list[dict] = []
        excluded_completed: list[str] = []
        excluded_in_progress: list[str] = []

        for code in candidate_codes:
            grade = taken_norm.get(code)
            if exclude_taken and grade in EARNED_GRADES:
                excluded_completed.append(code)
                continue
            if exclude_in_progress and grade in IN_PROGRESS_GRADES:
                excluded_in_progress.append(code)
                continue

            res = self.can_take(
                code,
                taken_norm,
                allow_in_progress=allow_in_progress,
                course_credits=course_credits,
                default_credits=default_credits,
                strict_catalog=strict_catalog,
            )
            if res["status"] == STATUS_ELIGIBLE:
                eligible.append(res)
            elif res["status"] in {STATUS_CHECK_MANUALLY, STATUS_UNKNOWN}:
                check_manually.append(res)
            else:
                ineligible.append(res)

        return {
            "eligible": eligible,
            "check_manually": check_manually,
            "ineligible": ineligible,
            "excluded_completed": excluded_completed,
            "excluded_in_progress": excluded_in_progress,
            "counts": {
                "eligible": len(eligible),
                "check_manually": len(check_manually),
                "ineligible": len(ineligible),
                "total_evaluated": len(eligible) + len(check_manually) + len(ineligible),
            },
        }


def load_corpus_catalog(
    corpus_path: Path | str = DEFAULT_CORPUS_PATH,
    *,
    overrides: dict | None = None,
    course_credits: dict[str, float] | None = None,
) -> CorpusCatalog:
    """Load the frozen corpus catalog, caching the default configuration."""
    global _DEFAULT_CATALOG
    is_default = (
        Path(corpus_path) == Path(DEFAULT_CORPUS_PATH)
        and overrides is None
        and course_credits is None
    )
    if is_default:
        if _DEFAULT_CATALOG is None:
            _DEFAULT_CATALOG = CorpusCatalog.from_corpus(DEFAULT_CORPUS_PATH)
        return _DEFAULT_CATALOG
    return CorpusCatalog.from_corpus(
        corpus_path,
        overrides=overrides,
        course_credits=course_credits,
    )
