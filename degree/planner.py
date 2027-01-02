"""Unified degree progress and corpus-backed eligibility planner facade."""

from __future__ import annotations

from typing import Iterable

from degree.catalog import (
    EARNED_GRADES,
    CorpusCatalog,
    _validate_credit_value,
    is_preparatory_course,
    load_corpus_catalog,
    normalize_course_code,
    normalize_transcript,
)
from degree.model import (
    DegreeSpec,
    _credit_for_course,
    _is_junior_course,
    _is_major_course,
    _is_science_course,
    evaluate_degree,
    rule_matches_course,
    solve_degree_caps,
)
from degree.programs import get_bsc_cs_degree
from ingest.prereq_parser import IN_PROGRESS_GRADES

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
) -> tuple[dict[str, set[str]], set[str], set[str], set[str]]:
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

    return disjoint_excluded, remaining_ids, blocked, active_taken


def _build_cap_probe(
    spec: DegreeSpec,
    report: dict,
    taken_norm: dict[str, str],
    remaining_ids: set[str],
    eff_credits: dict[str, float],
    *,
    include_in_progress_credits: bool,
    default_credits: float = 3.0,
):
    active_codes = list(report["taken"]["completed"])
    if include_in_progress_credits:
        active_codes.extend(report["taken"]["in_progress"])

    base_tuples: list[tuple[float, bool, bool, bool, bool]] = []
    for code in active_codes:
        grade = taken_norm.get(code)
        cr = _credit_for_course(code, eff_credits, default_credits)
        base_tuples.append(
            (
                cr,
                _is_junior_course(code),
                _is_major_course(spec, code),
                grade == "TR",
                _is_science_course(spec, code),
            )
        )

    current_applicable = float(report["credits"]["applicable"])
    current_sci = float(report["credits"]["science_earned"])
    want_sci = "science_credits" in remaining_ids
    want_total = "total_degree_credits" in remaining_ids
    cache: dict[tuple[float, bool, bool, bool], tuple[bool, bool]] = {}

    def _probe(cr: float, is_j: bool, is_m: bool, is_s: bool) -> tuple[bool, bool]:
        if not (want_sci and is_s) and not want_total:
            return False, False
        key = (cr, is_j, is_m, is_s)
        if key not in cache:
            new_unc, new_sci, new_joint = solve_degree_caps(
                [*base_tuples, (cr, is_j, is_m, False, is_s)],
                max_junior=spec.max_junior_credits,
                max_major=spec.max_major_credits,
                max_transfer=spec.max_transfer_credits,
                min_science=spec.min_science_credits,
            )
            new_eff = (
                new_joint
                if (new_sci + 1e-9 >= spec.min_science_credits and new_joint is not None)
                else new_unc
            )
            adv_sci = want_sci and is_s and (new_sci > current_sci + 1e-9)
            adv_tot = want_total and (new_eff > current_applicable + 1e-9)
            cache[key] = (adv_sci, adv_tot)
        return cache[key]

    return _probe


def _requirements_advanced_by_course(
    code: str,
    spec: DegreeSpec,
    req_by_id: dict[str, dict],
    remaining_ids: set[str],
    disjoint_excluded: dict[str, set[str]],
    blocked: set[str],
    active_taken: set[str],
    eff_credits: dict[str, float],
    cap_probe,
    *,
    default_credits: float = 3.0,
) -> list[str]:
    if is_preparatory_course(code) or code in blocked:
        return []
    is_j = _is_junior_course(code)
    is_m = _is_major_course(spec, code)
    is_s = _is_science_course(spec, code)
    cr = _credit_for_course(code, eff_credits, default_credits)

    hits: list[str] = []
    for rule in spec.rules:
        if rule.id not in remaining_ids:
            continue
        if cr <= 0.0 and rule.required_credits > 0.0:
            continue
        if code in disjoint_excluded.get(rule.id, set()):
            continue
        if code in active_taken and code in req_by_id[rule.id].get("matched_courses", []):
            continue
        if (
            rule.capped_course_subset
            and rule.capped_subset_max_credits is not None
            and code in rule.capped_course_subset
        ):
            sub_rem = req_by_id[rule.id].get("capped_subset_remaining")
            if sub_rem is not None and sub_rem <= 1e-9:
                continue
        if rule_matches_course(rule, code):
            hits.append(rule.id)

    if cr > 0.0 and code not in active_taken:
        adv_sci, adv_tot = cap_probe(cr, is_j, is_m, is_s)
        if adv_sci:
            hits.append("science_credits")
        if adv_tot:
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

    def _effective_credits(self, course_credits: dict[str, float] | None) -> dict[str, float]:
        merged = dict(self.catalog.course_credits)
        if course_credits:
            for raw_code, cr in course_credits.items():
                code = normalize_course_code(raw_code)
                merged[code] = _validate_credit_value(cr, f"Credits for {code}")
        return merged

    def can_take(
        self,
        course_code: str,
        taken: dict[str, str] | None,
        *,
        allow_in_progress: bool = False,
        course_credits: dict[str, float] | None = None,
    ) -> dict:
        """Evaluate whether a student can take `course_code` from corpus ASTs."""
        eff_credits = self._effective_credits(course_credits)
        return self.catalog.can_take(
            course_code,
            taken,
            allow_in_progress=allow_in_progress,
            course_credits=eff_credits,
            strict_catalog=self.strict_catalog,
        )

    def _compute_advances_map(
        self,
        report: dict,
        taken_norm: dict[str, str],
        eff_credits: dict[str, float],
        *,
        include_in_progress_credits: bool,
    ) -> tuple[dict[str, list[str]], set[str]]:
        disjoint_excluded, remaining_ids, blocked, active_taken = _build_requirement_match_index(
            self.spec,
            report,
            include_in_progress_credits=include_in_progress_credits,
        )
        req_by_id = {r["id"]: r for r in report["requirements"]}
        cap_probe = _build_cap_probe(
            self.spec,
            report,
            taken_norm,
            remaining_ids,
            eff_credits,
            include_in_progress_credits=include_in_progress_credits,
        )
        advances_map: dict[str, list[str]] = {}
        for code in sorted(self.catalog.known_courses):
            if is_preparatory_course(code):
                continue
            advances_map[code] = _requirements_advanced_by_course(
                code,
                self.spec,
                req_by_id,
                remaining_ids,
                disjoint_excluded,
                blocked,
                active_taken,
                eff_credits,
                cap_probe,
            )
        return advances_map, remaining_ids

    def _eligible_next_from_report(
        self,
        taken_norm: dict[str, str],
        report: dict,
        advances_map: dict[str, list[str]],
        remaining_ids: set[str],
        eff_credits: dict[str, float],
        *,
        scope: str,
        departments: Iterable[str] | None,
        allow_in_progress: bool,
        exclude_taken: bool,
        exclude_in_progress: bool,
    ) -> dict:
        if scope == "all":
            candidates: list[str] | None = None
        elif scope == "major":
            major_set: set[str] = set()
            for code in self.catalog.known_courses:
                if is_preparatory_course(code):
                    continue
                if _is_major_course(self.spec, code):
                    major_set.add(code)
            for rule in self.spec.rules:
                if rule.group in {"major_core", "supporting", "major_stream"} and rule.allowed_courses is not None:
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

        result = self.catalog.eligible_next(
            taken_norm,
            candidates=candidates,
            departments=departments,
            exclude_taken=exclude_taken,
            exclude_in_progress=exclude_in_progress,
            exclude_preparatory=True,
            allow_in_progress=allow_in_progress,
            course_credits=eff_credits,
            strict_catalog=self.strict_catalog,
        )

        for bucket in ("eligible", "check_manually", "ineligible"):
            for item in result[bucket]:
                item["satisfies_requirements"] = list(
                    advances_map.get(item["course_code"], [])
                )

        return result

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

        taken_norm = normalize_transcript(taken)
        eff_credits = self._effective_credits(course_credits)
        report = evaluate_degree(
            self.spec,
            taken_norm,
            known_courses=self.catalog.known_courses if self.strict_catalog else None,
            course_credits=eff_credits,
            include_in_progress=include_in_progress_credits,
        )
        advances_map, remaining_ids = self._compute_advances_map(
            report,
            taken_norm,
            eff_credits,
            include_in_progress_credits=include_in_progress_credits,
        )
        return self._eligible_next_from_report(
            taken_norm,
            report,
            advances_map,
            remaining_ids,
            eff_credits,
            scope=scope,
            departments=departments,
            allow_in_progress=allow_in_progress,
            exclude_taken=exclude_taken,
            exclude_in_progress=exclude_in_progress,
        )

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
        if next_scope not in VALID_SCOPES:
            raise ValueError(
                f"Unknown scope: {next_scope!r}. Expected one of {VALID_SCOPES}."
            )

        taken_norm = normalize_transcript(taken)
        eff_credits = self._effective_credits(course_credits)
        report = evaluate_degree(
            self.spec,
            taken_norm,
            known_courses=self.catalog.known_courses if self.strict_catalog else None,
            course_credits=eff_credits,
            include_in_progress=include_in_progress_credits,
        )
        advances_map, remaining_ids = self._compute_advances_map(
            report,
            taken_norm,
            eff_credits,
            include_in_progress_credits=include_in_progress_credits,
        )

        already_taken_or_ip = {
            c
            for c, g in taken_norm.items()
            if g in EARNED_GRADES or g in IN_PROGRESS_GRADES
        } | set(report["taken"]["excluded_duplicates"])
        candidates_by_req: dict[str, list[str]] = {rid: [] for rid in remaining_ids}
        for code, hits in sorted(advances_map.items()):
            if code in already_taken_or_ip:
                continue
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
        report["next_courses"] = self._eligible_next_from_report(
            taken_norm,
            report,
            advances_map,
            remaining_ids,
            eff_credits,
            scope=next_scope,
            departments=None,
            allow_in_progress=allow_in_progress,
            exclude_taken=True,
            exclude_in_progress=True,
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
