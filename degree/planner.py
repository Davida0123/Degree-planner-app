"""Unified degree progress and corpus-backed eligibility planner facade."""

from __future__ import annotations

from typing import Iterable

from degree.catalog import (
    CorpusCatalog,
    is_preparatory_course,
    load_corpus_catalog,
    normalize_course_code,
    parse_course_code,
)
from degree.model import (
    DegreeSpec,
    _is_junior_course,
    _is_major_course,
    _is_science_course,
    evaluate_degree,
    rule_matches_course,
)
from degree.programs import get_bsc_cs_degree

VALID_SCOPES = ("degree", "major", "all")


def _mutual_exclusion_blocked(
    spec: DegreeSpec,
    active_taken: set[str],
) -> set[str]:
    blocked: set[str] = set()
    for raw_primary, raw_secondary in spec.mutual_exclusion_pairs:
        primary = normalize_course_code(raw_primary)
        secondary = normalize_course_code(raw_secondary)
        if primary in active_taken:
            blocked.add(secondary)
        if secondary in active_taken:
            blocked.add(primary)
    return blocked


def _build_requirement_match_index(
    spec: DegreeSpec,
    report: dict,
    *,
    include_in_progress_credits: bool,
) -> tuple[dict[str, set[str]], set[str], set[str]]:
    req_by_id = {r["id"]: r for r in report["requirements"]}
    remaining_ids = {r["id"] for r in report["remaining"]}

    active_taken = set(report["taken"]["completed"])
    if include_in_progress_credits:
        active_taken.update(report["taken"]["in_progress"])
    blocked = _mutual_exclusion_blocked(spec, active_taken)

    disjoint_excluded: dict[str, set[str]] = {}
    for rule in spec.rules:
        if rule.disjoint_from_rule_id and rule.disjoint_from_rule_id in req_by_id:
            disjoint_excluded[rule.id] = set(
                req_by_id[rule.disjoint_from_rule_id].get("allocated_courses", [])
            )
        else:
            disjoint_excluded[rule.id] = set()

    return disjoint_excluded, remaining_ids, blocked


def _requirements_advanced_by_course(
    code: str,
    spec: DegreeSpec,
    report: dict,
    remaining_ids: set[str],
    disjoint_excluded: dict[str, set[str]],
    blocked: set[str],
) -> list[str]:
    if is_preparatory_course(code) or code in blocked:
        return []
    is_j = _is_junior_course(code)
    is_m = _is_major_course(spec, code)
    jr_rem = report["credits"]["junior_remaining_cap"]
    mj_rem = report["credits"]["major_remaining_cap"]
    can_add_degree_credit = not ((is_j and jr_rem <= 0) or (is_m and mj_rem <= 0))

    hits: list[str] = []
    for rule in spec.rules:
        if rule.id not in remaining_ids:
            continue
        if code in disjoint_excluded.get(rule.id, set()):
            continue
        if rule_matches_course(rule, code):
            hits.append(rule.id)

    if "science_credits" in remaining_ids and _is_science_course(spec, code) and can_add_degree_credit:
        hits.append("science_credits")
    if "total_degree_credits" in remaining_ids and can_add_degree_credit:
        hits.append("total_degree_credits")

    return hits


class DegreePlanner:
    """Facade combining a DegreeSpec and CorpusCatalog for progress and eligibility queries."""

    def __init__(
        self,
        *,
        stream: str = "general",
        spec: DegreeSpec | None = None,
        catalog: CorpusCatalog | None = None,
        strict_catalog: bool = True,
    ) -> None:
        self.catalog = catalog if catalog is not None else load_corpus_catalog()
        self.spec = (
            spec
            if spec is not None
            else get_bsc_cs_degree(stream, lab_courses=self.catalog.lab_courses)
        )
        self.strict_catalog = strict_catalog

    def can_take(
        self,
        course_code: str,
        taken: dict[str, str] | None,
        *,
        allow_in_progress: bool = False,
        course_credits: dict[str, float] | None = None,
    ) -> dict:
        """Evaluate whether a student can take `course_code` from corpus ASTs."""
        return self.catalog.can_take(
            course_code,
            taken,
            allow_in_progress=allow_in_progress,
            course_credits=course_credits,
            strict_catalog=self.strict_catalog,
        )

    def eligible_next(
        self,
        taken: dict[str, str] | None,
        *,
        scope: str = "degree",
        departments: Iterable[str] | None = None,
        allow_in_progress: bool = False,
        include_in_progress_credits: bool = False,
        exclude_taken: bool = True,
        exclude_in_progress: bool = True,
        course_credits: dict[str, float] | None = None,
    ) -> dict:
        """Return eligible, check_manually, and ineligible next courses annotated by degree fit."""
        if scope not in VALID_SCOPES:
            raise ValueError(
                f"Unknown scope: {scope!r}. Expected one of {VALID_SCOPES}."
            )

        report = evaluate_degree(
            self.spec,
            taken,
            known_courses=self.catalog.known_courses if self.strict_catalog else None,
            course_credits=course_credits,
            include_in_progress=include_in_progress_credits,
        )
        disjoint_excluded, remaining_ids, blocked = _build_requirement_match_index(
            self.spec,
            report,
            include_in_progress_credits=include_in_progress_credits,
        )

        dept_filter = (
            {d.strip().upper() for d in departments if d and d.strip()}
            if departments is not None
            else None
        )

        advances_map: dict[str, list[str]] = {}
        for code in sorted(self.catalog.known_courses):
            if is_preparatory_course(code):
                continue
            advances_map[code] = _requirements_advanced_by_course(
                code,
                self.spec,
                report,
                remaining_ids,
                disjoint_excluded,
                blocked,
            )

        if scope == "all":
            candidates = [
                code
                for code in sorted(self.catalog.known_courses)
                if not is_preparatory_course(code)
                and (
                    dept_filter is None
                    or (
                        (parsed := parse_course_code(code)) is not None
                        and parsed[0] in dept_filter
                    )
                )
            ]
        elif scope == "major":
            major_set: set[str] = set()
            for code in self.catalog.known_courses:
                if is_preparatory_course(code):
                    continue
                if _is_major_course(self.spec, code):
                    major_set.add(code)
            for rule in self.spec.rules:
                if rule.group in {"major_core", "supporting", "major_stream"} and rule.allowed_courses:
                    for code in rule.allowed_courses:
                        norm = normalize_course_code(code)
                        if norm in self.catalog.known_courses and not is_preparatory_course(norm):
                            major_set.add(norm)
            candidates = sorted(major_set)
        else:  # scope == "degree"
            specific_remaining = {
                r["id"] for r in report["remaining"] if r.get("is_specific")
            }
            if specific_remaining:
                candidates = [
                    code
                    for code, reqs in sorted(advances_map.items())
                    if any(rid in specific_remaining for rid in reqs)
                ]
            elif "total_degree_credits" in remaining_ids:
                candidates = [
                    code
                    for code, reqs in sorted(advances_map.items())
                    if "total_degree_credits" in reqs
                ]
            else:
                candidates = []

        if dept_filter is not None and scope != "all":
            candidates = [
                code
                for code in candidates
                if (parsed := parse_course_code(code)) is not None
                and parsed[0] in dept_filter
            ]

        result = self.catalog.eligible_next(
            taken,
            candidates=candidates,
            exclude_taken=exclude_taken,
            exclude_in_progress=exclude_in_progress,
            exclude_preparatory=True,
            allow_in_progress=allow_in_progress,
            course_credits=course_credits,
            strict_catalog=self.strict_catalog,
        )

        for bucket in ("eligible", "check_manually", "ineligible"):
            for item in result[bucket]:
                item["satisfies_requirements"] = list(
                    advances_map.get(item["course_code"], [])
                )

        return result

    def evaluate(
        self,
        taken: dict[str, str] | None,
        *,
        allow_in_progress: bool = False,
        include_in_progress_credits: bool = False,
        next_scope: str = "degree",
        course_credits: dict[str, float] | None = None,
    ) -> dict:
        """Compute full degree progress report enriched with candidate and next courses."""
        report = evaluate_degree(
            self.spec,
            taken,
            known_courses=self.catalog.known_courses if self.strict_catalog else None,
            course_credits=course_credits,
            include_in_progress=include_in_progress_credits,
        )
        disjoint_excluded, remaining_ids, blocked = _build_requirement_match_index(
            self.spec,
            report,
            include_in_progress_credits=include_in_progress_credits,
        )

        completed_or_ip = set(report["taken"]["completed"]) | set(
            report["taken"]["in_progress"]
        )
        candidates_by_req: dict[str, list[str]] = {rid: [] for rid in remaining_ids}
        for code in sorted(self.catalog.known_courses):
            if is_preparatory_course(code) or code in completed_or_ip:
                continue
            hits = _requirements_advanced_by_course(
                code,
                self.spec,
                report,
                remaining_ids,
                disjoint_excluded,
                blocked,
            )
            for rid in hits:
                candidates_by_req[rid].append(code)

        enriched_requirements: list[dict] = []
        enriched_satisfied: list[dict] = []
        enriched_remaining: list[dict] = []
        for req in report["requirements"]:
            copy_req = dict(req)
            if copy_req["satisfied"]:
                enriched_satisfied.append(copy_req)
            else:
                copy_req["candidate_courses"] = list(
                    candidates_by_req.get(copy_req["id"], [])
                )
                enriched_remaining.append(copy_req)
            enriched_requirements.append(copy_req)

        report["requirements"] = enriched_requirements
        report["satisfied"] = enriched_satisfied
        report["remaining"] = enriched_remaining
        report["next_courses"] = self.eligible_next(
            taken,
            scope=next_scope,
            allow_in_progress=allow_in_progress,
            include_in_progress_credits=include_in_progress_credits,
            course_credits=course_credits,
        )
        return report


def evaluate_student_progress(
    taken: dict[str, str] | None,
    *,
    stream: str = "general",
    allow_in_progress: bool = False,
    include_in_progress_credits: bool = False,
) -> dict:
    """Convenience helper evaluating student progress against the MacEwan BSc CS model."""
    planner = DegreePlanner(stream=stream)
    return planner.evaluate(
        taken,
        allow_in_progress=allow_in_progress,
        include_in_progress_credits=include_in_progress_credits,
    )
